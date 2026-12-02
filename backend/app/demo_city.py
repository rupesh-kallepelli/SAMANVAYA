"""FICTIONAL demo city "Navapur" — wards, streets and landmarks used for seed data and offline geocoding.

All names are invented. Coordinates are only used to place demo markers on an OpenStreetMap basemap; they do
not describe real municipal infrastructure.
"""

CITY_NAME = "Navapur Municipal Corporation (fictional demo city)"
CENTER = (17.4320, 78.4490)

WARDS = {
    "Ward 12 – Gulmohar Colony": (17.4352, 78.4471),
    "Ward 7 – Lakshmi Nagar": (17.4268, 78.4559),
    "Ward 3 – Old Market": (17.4221, 78.4432),
    "Ward 15 – Riverside Layout": (17.4405, 78.4588),
    "Ward 9 – Station Road": (17.4310, 78.4380),
    "Ward 18 – Hilltop Extension": (17.4450, 78.4420),
}

# name -> (lat, lng, ward)
PLACES = {
    "3rd cross, gulmohar colony": (17.4356, 78.4466, "Ward 12 – Gulmohar Colony"),
    "gulmohar colony": (17.4352, 78.4471, "Ward 12 – Gulmohar Colony"),
    "gulmohar park": (17.4361, 78.4478, "Ward 12 – Gulmohar Colony"),
    "sai baba temple": (17.4347, 78.4459, "Ward 12 – Gulmohar Colony"),
    "lakshmi nagar main road": (17.4270, 78.4552, "Ward 7 – Lakshmi Nagar"),
    "lakshmi nagar": (17.4268, 78.4559, "Ward 7 – Lakshmi Nagar"),
    "government girls school": (17.4262, 78.4566, "Ward 7 – Lakshmi Nagar"),
    "old market bus stop": (17.4224, 78.4428, "Ward 3 – Old Market"),
    "old market": (17.4221, 78.4432, "Ward 3 – Old Market"),
    "hanuman temple": (17.4215, 78.4441, "Ward 3 – Old Market"),
    "riverside bridge": (17.4411, 78.4597, "Ward 15 – Riverside Layout"),
    "riverside layout": (17.4405, 78.4588, "Ward 15 – Riverside Layout"),
    "navapur railway station": (17.4306, 78.4372, "Ward 9 – Station Road"),
    "station road": (17.4310, 78.4380, "Ward 9 – Station Road"),
    "city hospital": (17.4318, 78.4395, "Ward 9 – Station Road"),
    "hilltop extension": (17.4450, 78.4420, "Ward 18 – Hilltop Extension"),
    "water tank": (17.4456, 78.4413, "Ward 18 – Hilltop Extension"),
}


def geocode(text: str) -> tuple[float, float, str, str] | None:
    """Offline lookup against the fictional gazetteer. Returns (lat, lng, ward, matched_place)."""
    t = (text or "").lower()
    for name in sorted(PLACES, key=len, reverse=True):
        if name in t:
            lat, lng, ward = PLACES[name]
            return lat, lng, ward, name
    for ward, (lat, lng) in WARDS.items():
        short = ward.split("–")[-1].strip().lower()
        if short in t or ward.lower().split("–")[0].strip() in t:
            return lat, lng, ward, ward
    return None


def nearest_ward(lat: float, lng: float) -> str:
    return min(WARDS, key=lambda w: (WARDS[w][0] - lat) ** 2 + (WARDS[w][1] - lng) ** 2)


SERVICE_RADIUS_M = 6000  # the fictional corporation's area around CENTER


def describe_point(lat: float, lng: float) -> dict:
    """Human description of a coordinate: nearest landmark, distance, ward, and whether it is inside the city."""
    from app.services.common import haversine_m

    name, (plat, plng, ward) = min(PLACES.items(), key=lambda kv: haversine_m(lat, lng, kv[1][0], kv[1][1]))
    dist = haversine_m(lat, lng, plat, plng)
    from_center = haversine_m(lat, lng, *CENTER)
    return {"nearest_place": name.title(), "distance_m": round(dist), "ward": ward,
            "in_service_area": from_center <= SERVICE_RADIUS_M, "km_from_city_centre": round(from_center / 1000, 1),
            "label": (f"near {name.title()}" if dist < 400
                      else f"about {round(dist)} m from {name.title()}" if from_center <= SERVICE_RADIUS_M
                      else f"outside Navapur, {round(from_center / 1000)} km away")}
