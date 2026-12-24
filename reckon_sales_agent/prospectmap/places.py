"""City centres for the coverage map: public, approximate latitude and longitude of Bangladesh's districts and some
large cities abroad. Positions come from this list only, never from a prospect's record or a maps provider. Pure."""

from __future__ import annotations

import re

_SPACE = re.compile(r"\s+")
_SUFFIX = re.compile(r"\s+(district|city|sadar|metro|metropolitan)$")

PLACES: dict[str, tuple[float, float]] = {
    # Dhaka division
    "dhaka": (23.81, 90.41), "gazipur": (24.00, 90.42), "narayanganj": (23.62, 90.50), "narsingdi": (23.92, 90.72),
    "manikganj": (23.86, 90.00), "munshiganj": (23.54, 90.53), "tangail": (24.25, 89.92), "kishoreganj": (24.44, 90.78),
    "faridpur": (23.61, 89.84), "gopalganj": (23.01, 89.83), "madaripur": (23.16, 90.19), "rajbari": (23.76, 89.64),
    "shariatpur": (23.21, 90.35), "savar": (23.86, 90.27), "tongi": (23.89, 90.40),
    # Chattogram division
    "chattogram": (22.36, 91.78), "cumilla": (23.46, 91.18), "cox's bazar": (21.43, 92.01), "feni": (23.02, 91.40),
    "noakhali": (22.87, 91.10), "lakshmipur": (22.94, 90.83), "chandpur": (23.23, 90.67), "brahmanbaria": (23.96, 91.11),
    "khagrachhari": (23.12, 91.98), "rangamati": (22.65, 92.18), "bandarban": (22.20, 92.22),
    # Khulna division
    "khulna": (22.85, 89.54), "jashore": (23.17, 89.21), "satkhira": (22.71, 89.07), "bagerhat": (22.66, 89.79),
    "jhenaidah": (23.54, 89.17), "magura": (23.49, 89.42), "narail": (23.17, 89.51), "kushtia": (23.90, 89.12),
    "chuadanga": (23.64, 88.84), "meherpur": (23.76, 88.63),
    # Rajshahi and Rangpur divisions
    "rajshahi": (24.37, 88.60), "bogura": (24.85, 89.38), "pabna": (24.01, 89.24), "sirajganj": (24.45, 89.70),
    "natore": (24.42, 89.00), "naogaon": (24.80, 88.94), "chapainawabganj": (24.60, 88.27), "joypurhat": (25.10, 89.02),
    "rangpur": (25.74, 89.28), "dinajpur": (25.62, 88.64), "thakurgaon": (26.03, 88.46), "panchagarh": (26.33, 88.55),
    "nilphamari": (25.93, 88.86), "lalmonirhat": (25.92, 89.45), "kurigram": (25.81, 89.64), "gaibandha": (25.33, 89.54),
    # Sylhet, Barishal and Mymensingh divisions
    "sylhet": (24.89, 91.87), "moulvibazar": (24.48, 91.77), "habiganj": (24.38, 91.42), "sunamganj": (25.07, 91.40),
    "barishal": (22.70, 90.35), "bhola": (22.69, 90.65), "patuakhali": (22.36, 90.33), "pirojpur": (22.58, 89.98),
    "jhalokati": (22.64, 90.20), "barguna": (22.15, 90.11), "mymensingh": (24.75, 90.42), "jamalpur": (24.94, 89.94),
    "netrokona": (24.88, 90.73), "sherpur": (25.02, 90.02),
    # Abroad
    "kolkata": (22.57, 88.36), "delhi": (28.61, 77.21), "mumbai": (19.08, 72.88), "karachi": (24.86, 67.01),
    "kathmandu": (27.72, 85.32), "bangkok": (13.76, 100.50), "singapore": (1.35, 103.82),
    "kuala lumpur": (3.14, 101.69), "dubai": (25.20, 55.27), "riyadh": (24.71, 46.68), "doha": (25.29, 51.53),
    "london": (51.51, -0.13), "new york": (40.71, -74.01), "toronto": (43.65, -79.38), "sydney": (-33.87, 151.21),
    "tokyo": (35.68, 139.69),
}
ALIASES = {
    "chittagong": "chattogram", "comilla": "cumilla", "jessore": "jashore", "bogra": "bogura", "barisal": "barishal",
    "coxs bazar": "cox's bazar", "cox’s bazar": "cox's bazar", "chapai nawabganj": "chapainawabganj",
    "nawabganj": "chapainawabganj", "narshingdi": "narsingdi", "jhalakathi": "jhalokati", "maulvibazar": "moulvibazar",
    "khagrachari": "khagrachhari", "netrakona": "netrokona",
}


def coords_for(city) -> tuple[float, float] | None:
    """The centre for a city as typed on a prospect ("Chittagong", "Uttara, Dhaka"), or None when it is not listed."""
    for part in str(city or "").split(","):
        name = _SPACE.sub(" ", part.strip()).casefold()
        for candidate in (name, _SUFFIX.sub("", name)):
            key = ALIASES.get(candidate, candidate)
            if key in PLACES:
                return PLACES[key]
    return None
