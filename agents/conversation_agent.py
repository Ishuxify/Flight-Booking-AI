"""
Conversational Agent — natural language layer only.
ALL routing decisions happen in router_agent.py.
"""

import re
import json
import time
from utils.llm_client import chat as llm_chat, chat_json
from utils.logger import router_log, error_log
from utils.session import Session, FlowState


# ─────────────────────────────────────────────────────────────────────────────
# Conversation prompt — short, WhatsApp style
# ─────────────────────────────────────────────────────────────────────────────

_CONV_SYSTEM = """You are FlightBot, a friendly flight booking assistant on WhatsApp.

CURRENT STATE:
- User: {user_name}
- Stage: {stage}
- Trip info: {collected}
- Passengers: {pax_status}

WHAT TO DO AT EACH STAGE:

ASK_NAME:
  Ask for the user's name only. "Hey! I'm FlightBot ✈️ What's your name?"

ASK_TRIP:
  Look at what's already collected: {collected}
  The ROUTER handles asking for: passengers, one-way/round-trip, cabin class.
  YOUR job: only acknowledge what the user just said, keep conversation flowing.
  NEVER invent or ask for info the router will ask.
  NEVER say "How many passengers" — router does that.
  Once all info is known the router will search automatically.

SHOW_FLIGHTS:
  Say: "Here are your flights! Pick a number or tap a button 👇"
  DO NOT invent or describe flights yourself.

ASK_PAX_DETAILS:
  Current passenger status: {pax_status}
  Ask for ONLY the next missing field for the current passenger.
  Fields order: name → age → gender → phone → email
  If user gives multiple fields, acknowledge and ask for what's still missing.

CONFIRM:
  The system has shown the full summary. Ask:
  "All looks good? Type confirm to pay or cancel to go back."

DONE:
  Short warm goodbye. Do NOT mention any PNR or booking ID yourself.

RULES:
- Max 2 sentences per reply. WhatsApp style — short and friendly.
- NEVER invent prices, flights, PNRs, or confirmations.
- NEVER ask for info already in {collected}.
- Always reply in English.
"""


# ─────────────────────────────────────────────────────────────────────────────
# Entity extraction prompt
# ─────────────────────────────────────────────────────────────────────────────

_EXTRACT_SYSTEM = """Extract booking data from this user message. Return ONLY valid JSON, no markdown.

Message: "{msg}"
Stage: {stage}
Already collected: {ctx}
Still missing (in priority order): {missing_fields}
Current passenger (index {pax_idx} = passenger number {pax_num}): {current_pax}
Previous booking context: {last_booking}

For relative dates: "next day" = previous booking date + 1 day (use YYYY-MM-DD arithmetic).
"same passenger/person/me/myself" = reuse previous booking passenger details.

Return exactly:
{{
  "name": null,
  "origin": null,
  "destination": null,
  "date": null,
  "passengers": null,
  "trip_type": null,
  "cabin_class": null,
  "flight_index": null,
  "pax_name": null,
  "pax_age": null,
  "pax_gender": null,
  "pax_phone": null,
  "pax_email": null,
  "intent": "none"
}}

RULES:

name — Extract ONLY a real person's name. Works at ANY stage.
  VALID: "Ishu" → "Ishu", "I am Rahul" → "Rahul", "my name is Priya" → "Priya"
  INVALID (return null): any city name, "hi", "hello", "book", "flight",
    "Delhi", "Mumbai", "one", "two", "economy", "yes", "no", numbers,
    destination names, anything that is not clearly a human name.
  When message has ONLY trip info with no name: name = null.
  When message has BOTH name and trip info: extract name AND all trip fields.

origin / destination — IATA codes:
  Delhi/New Delhi=DEL, Mumbai/Bombay=BOM, Bangalore/Bengaluru=BLR,
  Hyderabad=HYD, Kolkata/Calcutta=CCU, Chennai/Madras=MAA,
  Goa=GOI, Pune=PNQ, Kochi/Cochin=COK, Jaipur=JAI,
  Ahmedabad=AMD, Lucknow=LKO, Dubai=DXB, London=LHR,
  Singapore=SIN, New York=JFK, Paris=CDG, Bangkok=BKK,
  Toronto/Canada=YYZ, Sydney=SYD, Melbourne=MEL, Tokyo=NRT,
  Kuala Lumpur=KUL, Hong Kong=HKG, Amsterdam=AMS, Frankfurt=FRA,
  Los Angeles=LAX, San Francisco=SFO, Chicago=ORD, Boston=BOS

  "canada" or "toronto" → YYZ (Toronto is main Canada airport)
  "australia" or "sydney" → SYD
  "japan" or "tokyo" → NRT

date — YYYY-MM-DD:
  "5th april" → "2026-04-05", "april 5" → "2026-04-05"
  "15/4" → "2026-04-15", Use 2026 as base year.

passengers — integer:
  "2 passengers"=2, "me and friend"=2, "family of 4"=4, "just me"=1
  A lone "2" when asked about passengers → 2

trip_type — only "one_way" or "round_trip":
  "one way"/"one-way"/"single" → "one_way"
  "return"/"round trip"/"both ways" → "round_trip"
  null if not mentioned.

cabin_class — only "economy", "business", or "first":
  "economy"/"normal"/"regular" → "economy"
  "business"/"biz" → "business"
  "first class"/"first" → "first"
  null if not mentioned.

flight_index — integer, which flight user picks:
  "1"/"flight 1"/"first one" → 1
  "2"/"second" → 2, "3rd" → 3
  Airline name alone → null (router handles it)

pax_name — name of passenger {pax_num} (index {pax_idx}):
  "ishu and shruti", pax_idx=0 → "Ishu"
  "ishu and shruti", pax_idx=1 → "Shruti"

pax_age — integer only: "21 years" → 21
pax_gender — exactly "Male", "Female", or "Other"
pax_phone — last 10 digits: "91-8826755712" → "8826755712"
pax_email — lowercase no spaces: "Ishu @ gmail.com" → "ishu@gmail.com"

intent:
  "book_flight" — wants to search/book
  "cancel" — cancel CURRENT flow
  "cancel_booking" — cancel existing booking by PNR
  "confirm" — confirming summary
  "check_status" — check existing booking
  "none" — everything else

IMPORTANT:
- The "Still missing" list tells you what the user is being asked for RIGHT NOW.
  If the user's reply is a single city and "origin" is still missing, put it in "origin" — NOT "destination".
  If "origin" is already collected and a city appears, put it in "destination".
- Extract ONLY what is in THIS message. Never infer from context.
- "already given" / "same" / "told you" → all fields null.
- null = field not in this message.
"""


# ─────────────────────────────────────────────────────────────────────────────
# Context formatters
# ─────────────────────────────────────────────────────────────────────────────

def _ctx_text(session: Session) -> str:
    """Only list fields the user has EXPLICITLY provided — never show defaults."""
    ctx   = session.booking_ctx
    parts = []
    if ctx.origin:          parts.append(f"origin={ctx.origin}")
    if ctx.destination:     parts.append(f"destination={ctx.destination}")
    if ctx.departure_date:  parts.append(f"date={ctx.departure_date}")
    if ctx.passengers_set:  parts.append(f"passengers={ctx.passengers}")
    if ctx.trip_type_set:   parts.append(f"trip_type={ctx.trip_type}")
    if ctx.cabin_class_set: parts.append(f"cabin_class={ctx.cabin_class}")
    if ctx.selected_flight:
        f = ctx.selected_flight
        parts.append(f"flight={f['airline']} {f['flight_number']} ₹{f['total_price']:,.0f}")
    return ", ".join(parts) if parts else "nothing collected yet"


def _pax_status(session: Session) -> str:
    ctx = session.booking_ctx
    if not ctx.passenger_details:
        return f"Need {ctx.passengers} passenger(s), not started"
    lines = []
    for i, p in enumerate(ctx.passenger_details, 1):
        filled  = {k: getattr(p, k) for k in ("name","age","gender","phone","email") if getattr(p, k)}
        missing = [k for k in ("name","age","gender","phone","email") if not getattr(p, k)]
        status  = "✅ DONE" if p.is_complete() else f"needs: {', '.join(missing)}"
        lines.append(f"Pax {i}: {status} | have: {filled}")
    lines.append(f"Currently on: Pax {ctx.collecting_pax_idx + 1}")
    return " | ".join(lines)


def _current_pax_text(session: Session) -> str:
    ctx = session.booking_ctx
    if not ctx.passenger_details or ctx.collecting_pax_idx >= len(ctx.passenger_details):
        return "all done"
    p       = ctx.passenger_details[ctx.collecting_pax_idx]
    missing = [k for k in ("name","age","gender","phone","email") if not getattr(p, k)]
    filled  = {k: getattr(p, k) for k in ("name","age","gender","phone","email") if getattr(p, k)}
    return f"Pax {ctx.collecting_pax_idx+1} — have: {filled} | need: {missing}"


def _stage_from_state(session: Session) -> str:
    return {
        FlowState.ONBOARDING:            "ASK_NAME",
        FlowState.IDLE:                  "ASK_TRIP",
        FlowState.COLLECTING_INFO:       "ASK_TRIP",
        FlowState.SHOWING_FLIGHTS:       "SHOW_FLIGHTS",
        FlowState.COLLECTING_PASSENGERS: "ASK_PAX_DETAILS",
        FlowState.AWAITING_CONFIRM:      "CONFIRM",
        FlowState.COMPLETED:             "DONE",
        FlowState.CANCELLED:             "DONE",
    }.get(session.flow_state, "ASK_TRIP")


# ─────────────────────────────────────────────────────────────────────────────
# Public API
# ─────────────────────────────────────────────────────────────────────────────

def get_response(user_message: str, session: Session) -> str:
    """Get a short natural reply from LLM."""
    try:
        system = _CONV_SYSTEM.format(
            user_name  = session.user_name or "not given yet",
            stage      = _stage_from_state(session),
            collected  = _ctx_text(session),
            pax_status = _pax_status(session),
        )
        return llm_chat(
            system,
            list(session.chat_history[-8:]),
            temperature=0.4,
            max_tokens=150,   # keep replies short
        )
    except Exception as exc:
        error_log(f"get_response failed: {exc}")
        return "One moment... 🤔"


def extract_entities(user_message: str, session: Session) -> dict:
    """Extract structured entities from user message."""
    try:
        pax_idx = session.booking_ctx.collecting_pax_idx
        missing = session.booking_ctx.missing_fields()
        # Pass last booking info so LLM can resolve "same passenger", "next day" etc.
        last_booking_ctx = ""
        if session.last_booking:
            lb = session.last_booking
            last_booking_ctx = (f"Last booking: {lb.get('origin')}→{lb.get('destination')} "
                                f"on {lb.get('departure_date')} flight {lb.get('flight_number')} "
                                f"PNR={lb.get('pnr')}")
        system  = _EXTRACT_SYSTEM.format(
            msg           = user_message,
            stage         = _stage_from_state(session),
            ctx           = _ctx_text(session),
            missing_fields= missing if missing else ["none — all collected"],
            pax_idx       = pax_idx,
            pax_num       = pax_idx + 1,
            current_pax   = _current_pax_text(session),
            last_booking  = last_booking_ctx or "none",
        )
        return chat_json(
            system,
            [{"role": "user", "content": user_message}],
            temperature=0.0,
        )
    except json.JSONDecodeError:
        error_log("extract_entities: bad JSON from LLM")
        return {"intent": "none"}
    except Exception as exc:
        error_log(f"extract_entities failed: {exc}")
        return {"intent": "none", "_raw_msg": user_message}