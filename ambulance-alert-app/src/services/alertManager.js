let lastIncidentId = null;
let lastAlertLevel = null;
let lastAlertTime = 0;

const priority = {
  SOFT: 1,
  WARNING: 2,
  URGENT: 3,
};

export function getAlertLevel(distanceMeters) {
  if (distanceMeters < 200) {
    return "URGENT";
  }
  if (distanceMeters < 500) {
    return "WARNING";
  }
  return "SOFT";
}

export function resetAlertState() {
  lastIncidentId = null;
  lastAlertLevel = null;
  lastAlertTime = 0;
}

export function shouldTriggerAlert(incidentId, level, now = Date.now()) {
  if (incidentId !== lastIncidentId) {
    lastIncidentId = incidentId;
    lastAlertLevel = null;
  }

  const isEscalation = !lastAlertLevel || priority[level] > priority[lastAlertLevel];
  if (!isEscalation) {
    return false;
  }

  lastAlertLevel = level;
  lastAlertTime = now;
  return true;
}

export function getAlertMeta() {
  return {
    incidentId: lastIncidentId,
    level: lastAlertLevel,
    lastAlertTime,
  };
}
