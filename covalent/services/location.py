"""Location privacy (requirement PR-02).

Members pick a neighbourhood, never share GPS. The server stores only a ~1 km
grid cell and only ever returns a distance *band*, so trilateration is useless.
"""
import math

# Approximate neighbourhood centres (public map knowledge, rounded).
CITY_AREAS = {
    "Hyderabad": {
        "Gachibowli": (17.440, 78.348), "Hitec City": (17.447, 78.376), "Madhapur": (17.448, 78.391),
        "Kondapur": (17.469, 78.364), "Jubilee Hills": (17.432, 78.407), "Banjara Hills": (17.414, 78.438),
        "Kukatpally": (17.494, 78.399), "Begumpet": (17.444, 78.462), "Secunderabad": (17.439, 78.498),
        "LB Nagar": (17.350, 78.552),
    },
    "Bengaluru": {
        "Koramangala": (12.935, 77.624), "HSR Layout": (12.912, 77.638), "Indiranagar": (12.978, 77.641),
        "Whitefield": (12.970, 77.750), "Electronic City": (12.845, 77.660), "Marathahalli": (12.956, 77.701),
        "BTM Layout": (12.917, 77.610), "Jayanagar": (12.925, 77.583), "Hebbal": (13.035, 77.597),
        "Bellandur": (12.926, 77.676),
    },
    "Pune": {"Hinjewadi": (18.591, 73.739), "Kharadi": (18.551, 73.940), "Baner": (18.559, 73.786), "Viman Nagar": (18.567, 73.914)},
    "Chennai": {"OMR": (12.901, 80.227), "Guindy": (13.007, 80.220), "Velachery": (12.976, 80.221), "Porur": (13.035, 80.157)},
}
LIVE_CITIES = ["Hyderabad", "Bengaluru"]
CELL_DEG = 0.009  # ~1 km


def snap(city: str, area: str):
    lat, lng = CITY_AREAS[city][area]
    lng_scale = math.cos(math.radians(lat))
    return round(lat / CELL_DEG), round(lng * lng_scale / CELL_DEG)


def distance_band(a, b) -> str:
    """Coarse band between two users. Never returns a number."""
    if a.city != b.city:
        if a.moving_city and a.moving_city == b.city:
            return f"In {b.city}, where you're moving"
        return "Different city"
    if a.grid_x is None or b.grid_x is None:
        return "Same city"
    km = math.hypot(a.grid_x - b.grid_x, a.grid_y - b.grid_y)  # 1 cell ≈ 1 km
    if km < 5:
        return "Under 5 km"
    if km < 15:
        return "5–15 km"
    return "Same city"
