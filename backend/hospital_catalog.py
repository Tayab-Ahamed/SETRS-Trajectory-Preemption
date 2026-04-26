from utils import haversine_distance


HOSPITALS = [
    {
        "id": "H1",
        "name": "St John's Hospital",
        "lat": 12.9542,
        "lng": 77.6130,
        "beds_available": 18,
        "icu_available": 5,
        "specialization": "trauma",
    },
    {
        "id": "H2",
        "name": "Apollo Spectra Hospital",
        "lat": 12.9356,
        "lng": 77.6242,
        "beds_available": 11,
        "icu_available": 2,
        "specialization": "emergency",
    },
    {
        "id": "H3",
        "name": "Manipal Hospital Koramangala Clinic",
        "lat": 12.9348,
        "lng": 77.6207,
        "beds_available": 9,
        "icu_available": 1,
        "specialization": "general",
    },
    {
        "id": "H4",
        "name": "NIMHANS Hospital",
        "lat": 12.9433,
        "lng": 77.5968,
        "beds_available": 14,
        "icu_available": 4,
        "specialization": "neuro",
    },
    {
        "id": "H5",
        "name": "Jayadeva Hospital",
        "lat": 12.9346,
        "lng": 77.5994,
        "beds_available": 16,
        "icu_available": 3,
        "specialization": "cardiac",
    },
    {
        "id": "H6",
        "name": "Sagar Hospitals Jayanagar",
        "lat": 12.9291,
        "lng": 77.5930,
        "beds_available": 13,
        "icu_available": 3,
        "specialization": "trauma",
    },
]


def build_hospital_allocation(
    patient_lat: float,
    patient_lng: float,
    destination_lat: float,
    destination_lng: float,
    average_speed_mps: float,
) -> dict:
    scored = []
    for hospital in HOSPITALS:
        distance_to_patient = haversine_distance(patient_lat, patient_lng, hospital["lat"], hospital["lng"])
        distance_to_destination = haversine_distance(destination_lat, destination_lng, hospital["lat"], hospital["lng"])
        eta_sec = distance_to_patient / max(average_speed_mps, 0.1)
        capacity_score = hospital["beds_available"] + hospital["icu_available"] * 3
        destination_bonus = max(0, 2500 - distance_to_destination)
        score = eta_sec - capacity_score * 4 - destination_bonus / 12
        scored.append({
            **hospital,
            "distance_m": round(distance_to_patient, 1),
            "eta_sec": round(eta_sec, 1),
            "score": round(score, 1),
        })

    ranked = sorted(scored, key=lambda hospital: hospital["score"])
    assigned = ranked[0]
    alternatives = ranked[1:3]
    return {
        "assigned": {
            **assigned,
            "role": "assigned",
            "reason": "best viable ETA + capacity score",
        },
        "alternatives": [
            {
                **hospital,
                "role": f"alt_{index}",
                "reason": "viable fallback",
            }
            for index, hospital in enumerate(alternatives, start=1)
        ],
        "pool_size": len(HOSPITALS),
    }
