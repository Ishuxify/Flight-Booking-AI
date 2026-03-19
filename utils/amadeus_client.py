"""
Flight Search Client — Sky Scrapper API via RapidAPI (Free tier)
────────────────────────────────────────────────────────────────
Free plan: 100 calls/month — enough for testing
Sign up at: https://rapidapi.com/ntd119/api/sky-scrapper
Add to .env: RAPIDAPI_KEY=your_key_here

Falls back to mock data if key not configured.
"""

import os
import requests
from datetime import datetime
# BUG FIX #3: error_log was called on line 126 but never imported — NameError at runtime.
from utils.logger import booking_log, error_log

RAPIDAPI_KEY  = os.getenv("RAPIDAPI_KEY", "")
RAPIDAPI_HOST = "sky-scrapper.p.rapidapi.com"

CITY_DATA = {
    "delhi":     {"iata": "DEL", "entityId": "95673506"},
    "new delhi": {"iata": "DEL", "entityId": "95673506"},
    "mumbai":    {"iata": "BOM", "entityId": "95673329"},
    "bombay":    {"iata": "BOM", "entityId": "95673329"},
    "bangalore": {"iata": "BLR", "entityId": "95673320"},
    "bengaluru": {"iata": "BLR", "entityId": "95673320"},
    "hyderabad": {"iata": "HYD", "entityId": "95673348"},
    "kolkata":   {"iata": "CCU", "entityId": "95673356"},
    "calcutta":  {"iata": "CCU", "entityId": "95673356"},
    "chennai":   {"iata": "MAA", "entityId": "95673370"},
    "madras":    {"iata": "MAA", "entityId": "95673370"},
    "goa":       {"iata": "GOI", "entityId": "95673334"},
    "pune":      {"iata": "PNQ", "entityId": "95673436"},
    "ahmedabad": {"iata": "AMD", "entityId": "95673301"},
    "jaipur":    {"iata": "JAI", "entityId": "95673351"},
    "lucknow":   {"iata": "LKO", "entityId": "95673366"},
    "kochi":     {"iata": "COK", "entityId": "95673359"},
    "cochin":    {"iata": "COK", "entityId": "95673359"},
    "london":        {"iata": "LHR", "entityId": "95565050"},
    "dubai":         {"iata": "DXB", "entityId": "95673506"},
    "singapore":     {"iata": "SIN", "entityId": "95673473"},
    "toronto":       {"iata": "YYZ", "entityId": "95673497"},
    "canada":        {"iata": "YYZ", "entityId": "95673497"},
    "sydney":        {"iata": "SYD", "entityId": "95673481"},
    "australia":     {"iata": "SYD", "entityId": "95673481"},
    "melbourne":     {"iata": "MEL", "entityId": "95673374"},
    "tokyo":         {"iata": "NRT", "entityId": "95673394"},
    "japan":         {"iata": "NRT", "entityId": "95673394"},
    "new york":      {"iata": "JFK", "entityId": "95673369"},
    "newyork":       {"iata": "JFK", "entityId": "95673369"},
    "los angeles":   {"iata": "LAX", "entityId": "95673365"},
    "frankfurt":     {"iata": "FRA", "entityId": "95673332"},
    "germany":       {"iata": "FRA", "entityId": "95673332"},
    "amsterdam":     {"iata": "AMS", "entityId": "95673305"},
    "paris":         {"iata": "CDG", "entityId": "95673431"},
    "bangkok":       {"iata": "BKK", "entityId": "95673317"},
    "thailand":      {"iata": "BKK", "entityId": "95673317"},
    "kuala lumpur":  {"iata": "KUL", "entityId": "95673362"},
    "malaysia":      {"iata": "KUL", "entityId": "95673362"},
    "hong kong":     {"iata": "HKG", "entityId": "95673347"},
    "hongkong":      {"iata": "HKG", "entityId": "95673347"},
    "colombo":       {"iata": "CMB", "entityId": "95673325"},
    "kathmandu":     {"iata": "KTM", "entityId": "95673355"},
    "muscat":        {"iata": "MCT", "entityId": "95673376"},
    "doha":          {"iata": "DOH", "entityId": "95673328"},
    "abu dhabi":     {"iata": "AUH", "entityId": "95673300"},
}

AIRLINE_NAMES = {
    "6E": "IndiGo", "AI": "Air India", "SG": "SpiceJet",
    "UK": "Vistara", "QP": "Akasa Air", "IX": "Air India Express",
    "EK": "Emirates", "QR": "Qatar Airways", "SQ": "Singapore Airlines",
}


def city_to_iata(city: str) -> str:
    data = CITY_DATA.get(city.lower().strip())
    return data["iata"] if data else city.upper()[:3]


def _get_entity_id(city_or_iata: str) -> str:
    data = CITY_DATA.get(city_or_iata.lower().strip())
    if data:
        return data["entityId"]
    for v in CITY_DATA.values():
        if v["iata"] == city_or_iata.upper():
            return v["entityId"]
    return ""


def search_flights(
    origin: str,
    destination: str,
    departure_date: str,
    adults: int = 1,
    max_results: int = 5,
) -> dict:
    """
    Search flights using Sky Scrapper API.
    Falls back to mock data if RAPIDAPI_KEY not set.
    """
    if not RAPIDAPI_KEY:
        return _mock_flights(origin, destination, departure_date, adults)

    origin_entity = _get_entity_id(origin)
    dest_entity   = _get_entity_id(destination)

    if not origin_entity or not dest_entity:
        booking_log(f"Unknown cities: {origin}→{destination} — using mock")
        return _mock_flights(origin, destination, departure_date, adults)

    try:
        url     = f"https://{RAPIDAPI_HOST}/api/v1/flights/searchFlights"
        headers = {
            "X-RapidAPI-Key":  RAPIDAPI_KEY,
            "X-RapidAPI-Host": RAPIDAPI_HOST,
        }
        params = {
            "originSkyId":           origin_entity,
            "destinationSkyId":      dest_entity,
            "originEntityId":        origin_entity,
            "destinationEntityId":   dest_entity,
            "date":                  departure_date,
            "adults":                str(adults),
            "currency":              "INR",
            "countryCode":           "IN",
            "market":                "en-IN",
            "cabinClass":            "economy",
        }

        resp = requests.get(url, headers=headers, params=params, timeout=15)
        resp.raise_for_status()
        data = resp.json()

        flights = _parse_skyscrapper(data, origin, destination, adults, max_results)

        if not flights:
            return _mock_flights(origin, destination, departure_date, adults)

        return {"success": True, "flights": flights, "raw": data, "error": None}

    except requests.exceptions.Timeout:
        return {"success": False, "flights": [], "raw": [],
                "error": "Request timed out. Using demo data."}
    except Exception as e:
        import traceback
        error_log(f"SkyScanner search failed: {type(e).__name__}: {str(e)}\n{traceback.format_exc()}")
        result = _mock_flights(origin, destination, departure_date, adults)
        result["_api_error"] = str(e)
        return result


def _parse_skyscrapper(data: dict, origin: str, dest: str, adults: int, max_results: int) -> list:
    flights = []
    try:
        itineraries = data.get("data", {}).get("itineraries", [])
        for i, item in enumerate(itineraries[:max_results], 1):
            try:
                leg        = item["legs"][0]
                carrier    = leg["carriers"]["marketing"][0]
                carrier_id = carrier.get("alternateId", "??")
                airline    = carrier.get("name", AIRLINE_NAMES.get(carrier_id, carrier_id))
                flight_num = f"{carrier_id}-{leg.get('flightNumber', '???')}"

                dep_raw  = leg.get("departure", "")
                arr_raw  = leg.get("arrival", "")
                dep_time = dep_raw[11:16] if len(dep_raw) > 15 else "??:??"
                arr_time = arr_raw[11:16] if len(arr_raw) > 15 else "??:??"
                stops    = leg.get("stopCount", 0)
                stop_label = "Non-stop" if stops == 0 else f"{stops} stop{'s' if stops > 1 else ''}"

                price_obj = item.get("price", {})
                total_inr = float(price_obj.get("raw", 0))
                if total_inr == 0:
                    formatted = price_obj.get("formatted", "₹0").replace("₹", "").replace(",", "")
                    try:
                        total_inr = float(formatted)
                    except ValueError:
                        total_inr = 4500.0 * adults

                flights.append({
                    "index":          i,
                    "flight_number":  flight_num,
                    "airline":        airline,
                    "carrier_code":   carrier_id,
                    "origin":         origin.upper(),
                    "destination":    dest.upper(),
                    "departure_time": dep_time,
                    "arrival_time":   arr_time,
                    "stops":          stop_label,
                    "total_price":    total_inr,
                    "per_person":     total_inr / adults,
                    "currency":       "INR",
                    "offer_id":       item.get("id", f"SKY_{i}"),
                })
            except (KeyError, IndexError, TypeError):
                continue
    except Exception:
        pass
    return flights


def _mock_flights(origin: str, destination: str, date: str, adults: int) -> dict:
    import random
    random.seed(f"{origin}{destination}{date}")

    carriers = [
        ("6E", "IndiGo"), ("AI", "Air India"), ("SG", "SpiceJet"),
        ("UK", "Vistara"), ("QP", "Akasa Air"),
    ]
    base  = random.randint(3_500, 9_000)
    hours = [6, 8, 10, 13, 16, 19, 21]
    random.shuffle(hours)
    flights = []

    for i, (code, name) in enumerate(carriers, 1):
        dep_h  = hours[i - 1]
        dur    = random.randint(90, 180)
        arr_h  = (dep_h * 60 + dur) // 60 % 24
        arr_m  = (dep_h * 60 + dur) % 60
        price  = (base + i * 400) * adults

        flights.append({
            "index":          i,
            "flight_number":  f"{code}-{random.randint(100, 999)}",
            "airline":        name,
            "carrier_code":   code,
            "origin":         origin.upper(),
            "destination":    destination.upper(),
            "departure_time": f"{dep_h:02d}:00",
            "arrival_time":   f"{arr_h:02d}:{arr_m:02d}",
            "stops":          "Non-stop",
            "total_price":    float(price),
            "per_person":     float(price / adults),
            "currency":       "INR",
            "offer_id":       f"MOCK_{code}_{i}",
        })

    return {"success": True, "flights": flights, "raw": [], "error": None, "_mock": True}