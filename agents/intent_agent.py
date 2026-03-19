"""
Intent Detection Agent — with terminal logging.
"""

import json
from utils.llm_client import chat_json
from utils.logger import intent_log, error_log

SYSTEM_PROMPT = """You are an intent detection engine for a flight booking chatbot.

Given a user message return ONLY a valid JSON object (no markdown, no extra text):
{
  "intent": "<book_flight | check_status | cancel_booking | general_query>",
  "entities": {
    "origin":          "<IATA code (3 letters) or null>",
    "destination":     "<IATA code (3 letters) or null>",
    "departure_date":  "<YYYY-MM-DD or null>",
    "passengers":      <integer, default 1>,
    "pnr":             "<booking reference or null>"
  },
  "confidence": <0.0-1.0>,
  "missing_fields": ["list of fields still needed"],
  "follow_up": "<friendly question for first missing field, or null>"
}

Intent definitions:
  book_flight     — user wants to search for or book a flight
  check_status    — user wants to check an existing booking
  cancel_booking  — user wants to cancel a booking
  general_query   — greetings, help, anything else

Rules:
- Convert city names to IATA: Delhi=DEL, Mumbai=BOM, Bangalore=BLR,
  Hyderabad=HYD, Kolkata=CCU, Chennai=MAA, Goa=GOI, Pune=PNQ,
  Ahmedabad=AMD, Jaipur=JAI, Kochi=COK, London=LHR, Dubai=DXB,
  Singapore=SIN, New York=JFK, Paris=CDG, Tokyo=NRT, Bangkok=BKK
- Parse natural dates → YYYY-MM-DD. Use 2025 as base year if ambiguous.
- Default passengers = 1 if not mentioned.
- follow_up asks for exactly ONE missing field at a time.
"""


def detect_intent(user_message: str, history: list = None) -> dict:
    intent_log(f"Processing: '{user_message[:60]}...' " if len(user_message) > 60 else f"Processing: '{user_message}'")

    messages = []
    if history:
        messages.extend(history[-8:])
    messages.append({"role": "user", "content": user_message})

    try:
        result = chat_json(SYSTEM_PROMPT, messages, temperature=0.1)

        # Normalise passengers
        ents = result.setdefault("entities", {})
        try:
            ents["passengers"] = int(ents.get("passengers") or 1)
        except (ValueError, TypeError):
            ents["passengers"] = 1

        # Uppercase IATA
        for field in ("origin", "destination"):
            v = ents.get(field)
            if v:
                ents[field] = v.upper().strip()

        intent_log(
            f"✅ Intent={result.get('intent')} | "
            f"Origin={ents.get('origin')} | Dest={ents.get('destination')} | "
            f"Date={ents.get('departure_date')} | Pax={ents.get('passengers')} | "
            f"Confidence={result.get('confidence', 0)}"
        )
        return result

    except Exception as exc:
        error_log(f"Intent detection failed: {exc}")
        return {
            "intent": "general_query",
            "entities": {
                "origin": None, "destination": None,
                "departure_date": None, "passengers": 1, "pnr": None,
            },
            "confidence": 0.0,
            "missing_fields": [],
            "follow_up": None,
            "_error": str(exc),
        }