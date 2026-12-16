
import json
import os
import urllib.parse
import urllib.request


def _request_json(url):
    request = urllib.request.Request(
        url,
        headers={
            "User-Agent": os.getenv(
                "GEOCODING_USER_AGENT",
                "DYABROS-DealerLocator/1.0"
            ),
            "Accept": "application/json",
        },
    )

    with urllib.request.urlopen(request, timeout=20) as response:
        return json.loads(response.read().decode("utf-8"))


def _valid_coordinates(latitude, longitude):
    return (
        -90 <= latitude <= 90
        and -180 <= longitude <= 180
    )


def geocode_address(address):
    if not address or not isinstance(address, str):
        return None

    address = address.strip()

    if len(address) < 5:
        return None

    # Provider 1: Photon
    try:
        params = urllib.parse.urlencode({
            "q": address + ", India",
            "limit": 5,
        })

        url = "https://photon.komoot.io/api/?" + params
        data = _request_json(url)

        for feature in data.get("features", []):
            properties = feature.get("properties", {})
            coordinates = feature.get("geometry", {}).get("coordinates", [])

            if len(coordinates) != 2:
                continue

            longitude, latitude = map(float, coordinates)

            if not _valid_coordinates(latitude, longitude):
                continue

            country = str(properties.get("country", "")).lower()

            if country and country != "india":
                continue

            return {
                "latitude": latitude,
                "longitude": longitude,
            }

    except Exception as exc:
        print(f"[PHOTON ERROR] {exc}", flush=True)

    # Provider 2: Nominatim fallback
    try:
        params = urllib.parse.urlencode({
            "q": address + ", India",
            "format": "jsonv2",
            "limit": 1,
            "countrycodes": "in",
        })

        url = "https://nominatim.openstreetmap.org/search?" + params
        results = _request_json(url)

        if results:
            latitude = float(results[0]["lat"])
            longitude = float(results[0]["lon"])

            if _valid_coordinates(latitude, longitude):
                return {
                    "latitude": latitude,
                    "longitude": longitude,
                }

    except Exception as exc:
        print(f"[NOMINATIM ERROR] {exc}", flush=True)

    print(f"[GEOCODING] No coordinates found: {address}", flush=True)
    return None
