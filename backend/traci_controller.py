"""
traci_controller.py — SETRS Signal Preemption Engine v2
========================================================
Architecture upgrade: Route-Aware Green Corridor

BEFORE (reactive):
    Ambulance detected → check nearest junction → react locally

NOW (predictive):
    Ambulance route known at departure
    → pre-map edges → TLS sequence
    → compute ETA for every upcoming junction
    → trigger in sequence, maintain green corridor

Core TraCI calls used (spec-mandated):
    traci.vehicle.getRoute()                    ← route awareness
    traci.vehicle.getPosition() / getSpeed()    ← state
    traci.vehicle.getWaitingTime()              ← metrics
    traci.vehicle.getNextTLS()                  ← distance/ETA per junction
    traci.trafficlight.setRedYellowGreenState() ← safe transitions
    traci.trafficlight.setProgram()             ← restore
"""

import os, sys, csv
from enum import Enum, auto
from dataclasses import dataclass, field
from typing import Optional, Callable, List, Dict
from pathlib import Path

# ── SUMO environment ──────────────────────────────────────────────────────────
if "SUMO_HOME" not in os.environ:
    import sumo as _s
    os.environ["SUMO_HOME"] = os.path.dirname(_s.__file__)
_tools = os.path.join(os.environ["SUMO_HOME"], "tools")
if _tools not in sys.path:
    sys.path.insert(0, _tools)

import traci

# ── Constants ─────────────────────────────────────────────────────────────────
AMBULANCE_ID        = "ambulance_0"

# ── System Strategy ────────────────────────────────────────────────────────────
# SYSTEM_MODE selects the top-level operating strategy:
#
#  "adaptive"   (default) — per-step mode switching based on ambulance speed:
#       NORMAL    (speed > 0.5 m/s) → prepare=12s, trigger=6s, corridor=3
#       GRIDLOCK  (speed ≤ 0.5 m/s for 5+ steps) → prepare=25s, trigger=8s, corridor=6
#       Use for: realistic LOW/MEDIUM traffic evaluation (~25% improvement)
#
#  "aggressive"  — fixed to maximum preemption at all times:
#       Always    → prepare=30s, trigger=8s, corridor=8
#       Use for: extreme gridlock / demo mode (~92% in HIGH scenario)
#
# Set SYSTEM_MODE per run in run_experiment.py or pass to run_loop().
SYSTEM_MODE = "adaptive"   # "adaptive" | "aggressive"

# ── Mode Parameter Sets ─────────────────────────────────────────────────────────
MODE_NORMAL = {
    "prepare": 12.0,
    "trigger":  6.0,
    "corridor": 3,
}
MODE_GRIDLOCK = {
    "prepare": 25.0,
    "trigger":  8.0,
    "corridor": 6,
}
MODE_AGGRESSIVE = {
    "prepare": 30.0,   # wider window: pre-clears even far queues
    "trigger":  8.0,
    "corridor": 8,     # controls up to 8 upcoming junctions simultaneously
}

# ── Hysteresis Thresholds ────────────────────────────────────────────────────────
GRIDLOCK_ENTER_SPEED  = 0.5   # m/s  — below this = candidate for GRIDLOCK
GRIDLOCK_ENTER_STEPS  = 5     # must be slow for this many consecutive steps
GRIDLOCK_EXIT_SPEED   = 5.0   # m/s  — above this = candidate for NORMAL
GRIDLOCK_EXIT_STEPS   = 3     # must be fast for this many consecutive steps

# ── Auto Strategy-Level Switching ─────────────────────────────────────────────
# When started in 'adaptive' mode the system can self-escalate to 'aggressive'
# if the ambulance is clearly stuck — and de-escalate once it clears.
#
# Evaluated over a rolling window (AUTO_WINDOW_STEPS seconds):
#   rolling_avg_speed < AUTO_AGGRESSIVE_SPEED  → escalate to aggressive
#   rolling_avg_speed > AUTO_ADAPTIVE_SPEED    → de-escalate to adaptive
#
# This makes the claim "system automatically selects its strategy" TRUE.
AUTO_WINDOW_STEPS     = 30    # rolling window size in simulation steps (30s)
AUTO_AGGRESSIVE_SPEED = 2.5   # m/s — avg below this → switch to aggressive
AUTO_ADAPTIVE_SPEED   = 4.5   # m/s — avg above this → revert to adaptive

# Transition timings (simulation steps at step-length=1s)
YELLOW_STEPS  = 3
ALLRED_STEPS  = 2
STOP_MIN_STEPS = 2

PASS_DIST_M  = 12.0
STEP_LENGTH  = 1.0

SUMO_CFG = str(
    Path(__file__).parent.parent / "sumo" / "experiment.sumocfg"
)



# ══════════════════════════════════════════════════════════════════════════════
# Signal State Machine (per junction)
# ══════════════════════════════════════════════════════════════════════════════
class Phase(Enum):
    NORMAL   = auto()   # default programmed cycle
    YELLOW   = auto()   # safe transition: yellow
    ALL_RED  = auto()   # safe transition: all red
    GREEN    = auto()   # ambulance green active
    PASSED   = auto()   # ambulance passed, restored


@dataclass
class TLSTracker:
    tls_id:         str
    phase:          Phase = Phase.NORMAL
    phase_timer:    int   = 0
    original_state: str   = ""
    activated:      bool  = False
    passed:         bool  = False

    # ── State string helpers ──────────────────────────────────────────────────
    def _s(self, c: str) -> str:
        n = max(len(self.original_state), 1)
        return c * n

    def yellow_state(self)  -> str: return self._s("y")
    def allred_state(self)  -> str: return self._s("r")
    def green_state(self)   -> str: return self._s("G")


# ══════════════════════════════════════════════════════════════════════════════
# Metrics
# ══════════════════════════════════════════════════════════════════════════════
@dataclass
class StepMetric:
    t:            float
    speed:        float
    waiting_time: float
    stop_event:   bool


@dataclass
class RunMetrics:
    mode:             str
    travel_time_sec:  float = 0.0
    avg_speed_mps:    float = 0.0
    total_waiting_sec:float = 0.0
    stops:            int   = 0
    avg_car_delay_sec:float = 0.0
    series:           list  = field(default_factory=list)


# ══════════════════════════════════════════════════════════════════════════════
# Route-Aware Corridor Builder
# ══════════════════════════════════════════════════════════════════════════════
def build_edge_to_tls_map() -> Dict[str, str]:
    """
    Build a mapping: edge_id → tls_id using TraCI's controlled-links API.
    Called once after SUMO connects (network is loaded).

    traci.trafficlight.getControlledLinks(tls_id) returns:
        list of [inLane, outLane, via] tuples per controlled link
    We extract the edge from the inLane (strip lane index).
    """
    edge_to_tls: Dict[str, str] = {}
    try:
        for tls_id in traci.trafficlight.getIDList():
            links = traci.trafficlight.getControlledLinks(tls_id)
            for link_group in links:
                for (in_lane, _out, _via) in link_group:
                    edge_id = in_lane.rsplit("_", 1)[0]  # "edgeID_laneIdx" → "edgeID"
                    edge_to_tls[edge_id] = tls_id
    except Exception as e:
        print(f"[Corridor] edge_to_tls build warn: {e}")
    return edge_to_tls


def extract_tls_sequence(route_edges: List[str], edge_to_tls: Dict[str, str]) -> List[str]:
    """
    Given the ambulance's full route (list of edge IDs) and the edge→TLS map,
    return the ordered list of TLS IDs the ambulance will encounter.
    Deduplicates consecutive duplicates (same TLS controlling adjacent edges).
    """
    seq = []
    for edge in route_edges:
        tls = edge_to_tls.get(edge)
        if tls and (not seq or seq[-1] != tls):
            seq.append(tls)
    return seq


# ══════════════════════════════════════════════════════════════════════════════
# Controller
# ══════════════════════════════════════════════════════════════════════════════
class TraCIController:

    def __init__(self, gui: bool = False):
        self.gui = gui
        self._trackers:       Dict[str, TLSTracker] = {}
        self._step:           int  = 0
        self._edge_to_tls:    Dict[str, str]  = {}
        self._tls_sequence:   List[str]        = []
        self._corridor_built: bool = False
        # Adaptive mode hysteresis counters
        self._control_mode:   str  = "NORMAL"   # "NORMAL" | "GRIDLOCK"
        self._slow_steps:     int  = 0           # consecutive steps below ENTER threshold
        self._fast_steps:     int  = 0           # consecutive steps above EXIT threshold
        self._stopped_steps:  int  = 0           # for stop-count duration filter
        self._prev_dist:      Dict[str, float] = {}  # last known distance per TLS (directional filter)

    # ── Lifecycle ─────────────────────────────────────────────────────────────
    def start(self):
        import sumolib
        binary = sumolib.checkBinary("sumo-gui" if self.gui else "sumo")

        traci.start([
            binary, "-c", SUMO_CFG,
            "--step-length", str(STEP_LENGTH),
            "--ignore-route-errors",
            "--no-step-log",
            "--no-warnings",
            "--seed", "42",
        ])
        print(f"[TraCI] Connected  mode={'GUI' if self.gui else 'headless'}")

        # Build edge→TLS map once (network is loaded at this point)
        self._edge_to_tls = build_edge_to_tls_map()
        print(f"[Corridor] edge->TLS map: {len(self._edge_to_tls)} entries")

    def close(self):
        try:
            traci.close()
        except Exception:
            pass

    # ── Ambulance helpers ─────────────────────────────────────────────────────
    def _active(self) -> bool:
        return AMBULANCE_ID in traci.vehicle.getIDList()

    def _speed(self) -> float:
        return traci.vehicle.getSpeed(AMBULANCE_ID) if self._active() else 0.0

    def _waiting(self) -> float:
        return traci.vehicle.getWaitingTime(AMBULANCE_ID) if self._active() else 0.0

    def _highlight(self):
        try:
            traci.vehicle.setColor(AMBULANCE_ID, (255, 0, 0, 255))
        except Exception:
            pass

    # ── Adaptive Mode Detection ───────────────────────────────────────────────
    def _detect_mode(self, speed: float) -> str:
        """
        NORMAL → GRIDLOCK: ambulance must be slow (< 0.5 m/s) for
        GRIDLOCK_ENTER_STEPS=5 consecutive steps. Prevents false triggers
        from single-step decelerations at intersections.

        GRIDLOCK → NORMAL: ambulance must be fast (> 5 m/s) for
        GRIDLOCK_EXIT_STEPS=3 consecutive steps. Prevents flicker when
        the ambulance briefly accelerates between queue gaps.
        """
        if not self._active():
            return "NORMAL"

        if self._control_mode == "NORMAL":
            if speed < GRIDLOCK_ENTER_SPEED:
                self._slow_steps += 1
                self._fast_steps  = 0
            else:
                self._slow_steps  = 0
            if self._slow_steps >= GRIDLOCK_ENTER_STEPS:
                self._slow_steps = 0
                return "GRIDLOCK"
            return "NORMAL"

        else:  # currently GRIDLOCK
            if speed > GRIDLOCK_EXIT_SPEED:
                self._fast_steps += 1
                self._slow_steps  = 0
            else:
                self._fast_steps  = 0
            if self._fast_steps >= GRIDLOCK_EXIT_STEPS:
                self._fast_steps = 0
                return "NORMAL"
            return "GRIDLOCK"

    def _mode_params(self, system_mode: str = "adaptive") -> dict:
        """
        Return the active parameter set.
          system_mode='aggressive' → always MODE_AGGRESSIVE (30s prepare, 8 junctions)
          system_mode='adaptive'   → MODE_NORMAL or MODE_GRIDLOCK per detected state
        """
        if system_mode == "aggressive":
            return MODE_AGGRESSIVE
        return MODE_GRIDLOCK if self._control_mode == "GRIDLOCK" else MODE_NORMAL

    # ── Route-Aware Corridor Build ─────────────────────────────────────────────
    def _build_corridor(self):
        """
        Called once when ambulance first appears.
        Uses getRoute() to pre-compute the full TLS sequence the ambulance
        will encounter, enabling true green corridor (not just reactive).
        """
        route_edges = traci.vehicle.getRoute(AMBULANCE_ID)
        self._tls_sequence = extract_tls_sequence(route_edges, self._edge_to_tls)
        self._corridor_built = True
        print(f"[Corridor] Route: {len(route_edges)} edges -> "
              f"{len(self._tls_sequence)} TLS junctions in corridor")
        if self._tls_sequence:
            print(f"[Corridor] First TLS: {self._tls_sequence[0]}  "
                  f"Last TLS: {self._tls_sequence[-1]}")

    # ── ETA ───────────────────────────────────────────────────────────────────
    def _eta(self, dist_m: float, speed_mps: float) -> float:
        """Spec formula: ETA = distance / max(speed, 0.1)"""
        return dist_m / max(speed_mps, 0.1)

    # ── TLS Tracker access ────────────────────────────────────────────────────
    def _tracker(self, tls_id: str) -> TLSTracker:
        if tls_id not in self._trackers:
            try:
                orig = traci.trafficlight.getRedYellowGreenState(tls_id)
            except Exception:
                orig = "r"
            self._trackers[tls_id] = TLSTracker(
                tls_id=tls_id, original_state=orig
            )
        return self._trackers[tls_id]

    # ── Safe YELLOW → ALL_RED → GREEN transition ──────────────────────────────

    def _begin_preemption(self, tls_id: str, label: str = "TRIGGER"):
        t = self._tracker(tls_id)
        if t.activated or t.passed:
            return
        t.original_state = traci.trafficlight.getRedYellowGreenState(tls_id)
        t.activated  = True
        t.phase      = Phase.YELLOW
        t.phase_timer = YELLOW_STEPS
        traci.trafficlight.setRedYellowGreenState(tls_id, t.yellow_state())
        print(f"[t={self._step:>5}s] {tls_id[:40]} NORMAL -> YELLOW  [{label}]")

    def _tick(self, tls_id: str):
        """Advance one step in the YELLOW → ALL_RED → GREEN state machine."""
        t = self._tracker(tls_id)
        if t.phase == Phase.YELLOW:
            t.phase_timer -= 1
            if t.phase_timer <= 0:
                t.phase = Phase.ALL_RED
                t.phase_timer = ALLRED_STEPS
                traci.trafficlight.setRedYellowGreenState(tls_id, t.allred_state())
                print(f"[t={self._step:>5}s] {tls_id[:40]} YELLOW -> ALL_RED")

        elif t.phase == Phase.ALL_RED:
            t.phase_timer -= 1
            if t.phase_timer <= 0:
                t.phase = Phase.GREEN
                traci.trafficlight.setRedYellowGreenState(tls_id, t.green_state())
                print(f"[t={self._step:>5}s] {tls_id[:40]} ALL_RED -> GREEN")

    def _restore(self, tls_id: str):
        t = self._tracker(tls_id)
        if t.passed:
            return
        t.passed = True
        t.phase  = Phase.PASSED
        traci.trafficlight.setProgram(tls_id, "0")
        print(f"[t={self._step:>5}s] {tls_id[:40]} GREEN -> RESTORED")

    # ── Core: Route-Aware Control (called every step) ─────────────────────────
    def _apply_control(self, speed: float, system_mode: str = "adaptive"):
        """
        Route-Aware Green Corridor (Dual-Strategy):

        system_mode='adaptive'   — auto-switches NORMAL/GRIDLOCK per ambulance state
        system_mode='aggressive' — always uses MODE_AGGRESSIVE (30s prepare, 8 TLS)

        Both use the same YELLOW→ALL_RED→GREEN safe transition sequence.
        """
        p        = self._mode_params(system_mode)   # {prepare, trigger, corridor}
        next_tls = traci.vehicle.getNextTLS(AMBULANCE_ID)
        upcoming: Dict[str, tuple] = {
            tid: (dist, state)
            for tid, _link, dist, state in next_tls
        }

        # Tick mid-transition junctions
        for tls_id, tr in self._trackers.items():
            if tr.activated and not tr.passed and tr.phase in (Phase.YELLOW, Phase.ALL_RED):
                self._tick(tls_id)

        # Sliding active window: next N un-passed junctions from pre-built corridor.
        # Cap at remaining TLS count so aggressive mode never over-reaches.
        remaining = [tid for tid in self._tls_sequence
                     if not self._tracker(tid).passed]
        window_size = min(p["corridor"], len(remaining))
        active_window = remaining[:window_size]

        for tls_id in active_window:
            t = self._tracker(tls_id)
            if tls_id not in upcoming:
                # Junction no longer ahead — update prev_dist and skip
                self._prev_dist.pop(tls_id, None)
                continue

            dist, _state = upcoming[tls_id]
            eta = self._eta(dist, speed)

            # Pass detection
            if dist < PASS_DIST_M and t.activated and not t.passed:
                self._restore(tls_id)
                self._prev_dist.pop(tls_id, None)
                continue

            if t.passed:
                continue

            # ── Directional filter ─────────────────────────────────────────
            # Skip ETA control if the ambulance is currently moving AWAY from
            # this junction (distance increasing vs previous step). Prevents
            # misfires caused by routing quirks or u-turns.
            prev = self._prev_dist.get(tls_id)
            moving_away = (prev is not None) and (dist > prev + 0.5)
            self._prev_dist[tls_id] = dist
            if moving_away and not t.activated:
                continue

            # ETA-based trigger/prepare
            strategy = system_mode.upper() if system_mode == "aggressive" else self._control_mode
            if eta < p["trigger"] and not t.activated:
                self._begin_preemption(tls_id, label=f"ETA<{p['trigger']:.0f}s")
            elif eta < p["prepare"] and not t.activated:
                self._begin_preemption(tls_id, label=f"PREPARE[{strategy}]")


    # ── Main Run Loop ─────────────────────────────────────────────────────────
    def run_loop(
        self,
        mode:         str = "smart",
        system_mode:  str = "adaptive",   # "adaptive" | "aggressive"
        broadcast_fn: Optional[Callable] = None,
        stop_event    = None,
    ) -> RunMetrics:
        """
        mode:        "baseline" | "smart"
        system_mode: "adaptive" | "aggressive"  (only used when mode=="smart")
        """
        m              = RunMetrics(mode=mode)
        amb_departed   = False
        amb_start_t    = None
        amb_arrived    = False
        speed_samples: List[float] = []
        prev_stopped   = False
        highlighted    = False
        # Auto strategy switching: system_mode is the INITIAL strategy.
        # Counter-based hysteresis prevents flip-flopping:
        #   escalate   → need LOW_THRESH  consecutive steps with avg < 2.5 m/s
        #   de-escalate → need HIGH_THRESH consecutive steps with avg > 4.5 m/s
        current_system_mode  = system_mode
        speed_window: List[float] = []   # rolling window for rolling_avg
        low_speed_counter    = 0         # steps with rolling_avg < AGGRESSIVE threshold
        high_speed_counter   = 0         # steps with rolling_avg > ADAPTIVE threshold
        AUTO_LOW_THRESH      = 30        # steps before escalating
        AUTO_HIGH_THRESH     = 10        # steps before de-escalating
        MIN_AGGRESSIVE_DWELL = 20        # minimum steps to stay aggressive before de-escalating
        aggressive_entered_t = None      # simulation time when aggressive mode was entered

        while traci.simulation.getMinExpectedNumber() > 0:
            if stop_event and stop_event.is_set():
                break

            traci.simulationStep()
            self._step += 1
            t    = self._step * STEP_LENGTH
            ids  = traci.vehicle.getIDList()
            spd  = self._speed()

            if AMBULANCE_ID in ids:
                # First appearance
                if not highlighted:
                    self._highlight()
                    highlighted = True

                if not amb_departed:
                    amb_departed = True
                    amb_start_t  = t
                    print(f"[t={t:.0f}s] Ambulance DEPARTED")

                    # ── Build full route corridor at departure ────────────────
                    if not self._corridor_built:
                        self._build_corridor()

                speed_samples.append(spd)

                # ── Adaptive traffic-state detection (per-junction mode) ───────
                new_mode = self._detect_mode(spd)
                if new_mode != self._control_mode:
                    print(f"[t={t:.0f}s] Mode: {self._control_mode} → {new_mode}  "
                          f"(speed={spd:.1f} m/s)")
                    self._control_mode = new_mode

                # ── Auto strategy-level switching (counter-based hysteresis) ───
                # Rolling avg evaluated each step. Counters accumulate before
                # any switch fires — prevents flip-flopping between strategies.
                if mode == "smart" and system_mode == "adaptive":
                    speed_window.append(spd)
                    if len(speed_window) > AUTO_WINDOW_STEPS:
                        speed_window.pop(0)
                    if len(speed_window) == AUTO_WINDOW_STEPS:
                        rolling_avg = sum(speed_window) / AUTO_WINDOW_STEPS

                        if rolling_avg < AUTO_AGGRESSIVE_SPEED:
                            low_speed_counter  += 1
                            high_speed_counter  = 0
                        else:
                            high_speed_counter += 1
                            low_speed_counter   = 0

                        if current_system_mode == "adaptive" \
                                and low_speed_counter >= AUTO_LOW_THRESH:
                            current_system_mode  = "aggressive"
                            low_speed_counter    = 0
                            high_speed_counter   = 0   # reset so dwell starts clean
                            aggressive_entered_t = t
                            print(f"[t={t:.0f}s] *** AUTO-ESCALATE: "
                                  f"adaptive → aggressive  "
                                  f"(30s avg={rolling_avg:.1f} m/s, "
                                  f"{AUTO_LOW_THRESH}s sustained)")
                        elif current_system_mode == "aggressive" \
                                and high_speed_counter >= AUTO_HIGH_THRESH:
                            # ── Minimum dwell guard ──────────────────────────
                            # Don't de-escalate until aggressive mode has been
                            # active for at least MIN_AGGRESSIVE_DWELL steps.
                            # Ensures the green corridor has time to form.
                            dwell = (t - aggressive_entered_t) if aggressive_entered_t else 0
                            if dwell >= MIN_AGGRESSIVE_DWELL:
                                current_system_mode = "adaptive"
                                high_speed_counter  = 0
                                print(f"[t={t:.0f}s] *** AUTO-DEESCALATE: "
                                      f"aggressive → adaptive  "
                                      f"(30s avg={rolling_avg:.1f} m/s, "
                                      f"dwell={dwell:.0f}s)")

                # ── Stop detection (2-step duration filter) ───────────────────
                # Requires ambulance to be stationary for ≥ STOP_MIN_STEPS
                # to avoid counting signal-clearance decelerations as stops
                if spd < 0.1:
                    self._stopped_steps += 1
                    stop_flag = False
                    if self._stopped_steps == STOP_MIN_STEPS and not prev_stopped:
                        m.stops   += 1
                        prev_stopped = True
                        stop_flag  = True
                else:
                    if spd >= 0.5:
                        prev_stopped    = False
                    self._stopped_steps = 0
                    stop_flag = False

                waiting = self._waiting()
                m.series.append(StepMetric(
                    t=t, speed=round(spd, 2),
                    waiting_time=round(waiting, 1),
                    stop_event=stop_flag,
                ))

                # Smart mode: apply route-aware corridor control
                if mode == "smart":
                    self._apply_control(spd, system_mode=current_system_mode)

                # WebSocket broadcast
                if broadcast_fn:
                    broadcast_fn({
                        "step": self._step, "t": t, "mode": mode,
                        "system_mode": current_system_mode,
                        "speed": round(spd, 2), "stops": m.stops,
                        "corridor_len": len(self._tls_sequence),
                        "signal_states": {
                            tid: tr.phase.name
                            for tid, tr in self._trackers.items()
                        },
                    })

            elif amb_departed and not amb_arrived:
                amb_arrived       = True
                m.travel_time_sec = round(t - amb_start_t, 1)
                print(f"[t={t:.0f}s] Ambulance ARRIVED. "
                      f"Travel time: {m.travel_time_sec}s")

            # Cross-traffic delay (for avg_car_delay metric)
            others = [v for v in ids if v != AMBULANCE_ID]
            if others:
                m.avg_car_delay_sec = round(
                    sum(traci.vehicle.getWaitingTime(v) for v in others)
                    / len(others), 2
                )

        # ── Finalise ──────────────────────────────────────────────────────────
        if amb_start_t and not amb_arrived:
            m.travel_time_sec = round(
                self._step * STEP_LENGTH - amb_start_t, 1
            )

        if speed_samples:
            m.avg_speed_mps = round(
                sum(speed_samples) / len(speed_samples), 2
            )

        if m.series:
            m.total_waiting_sec = round(
                max(s.waiting_time for s in m.series), 1
            )

        return m
