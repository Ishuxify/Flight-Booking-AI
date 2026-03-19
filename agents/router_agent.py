"""
Router Agent — Python state machine.
ALL state decisions made here. LLM only generates natural language replies.
"""

import re
from utils.logger import router_log, error_log
from utils.session import Session, FlowState
from agents.conversation_agent import get_response, extract_entities
from agents.booking_agent import find_flights
from agents.payment_agent import process_payment
from agents.ticket_agent import generate_ticket
from agents.notification_agent import send_booking_notification, send_cancellation_notification
from db.database import insert_user, get_booking_by_pnr, cancel_booking


# ─────────────────────────────────────────────────────────────────────────────
# Words that must NEVER be treated as a person's name
# FIX: City names were being extracted as user name e.g. "Delhi" from
# "Book Delhi to Mumbai..." — added all city names + common trip words.
# ─────────────────────────────────────────────────────────────────────────────

_BAD_NAMES = {
    # Greetings / common words
    "hi", "hello", "hey", "yo", "yes", "no", "ok", "okay", "sure",
    "thanks", "thank", "please", "help", "start", "book", "flight",
    "ticket", "bot", "agent", "one", "two", "three", "me", "i",
    # Trip-related words that are NOT names
    "from", "to", "on", "for", "and", "with", "the", "a", "an",
    "people", "person", "passenger", "passengers", "adult", "adults",
    "way", "class", "economy", "business", "first", "return", "round",
    "single", "trip", "date", "april", "march", "may", "june", "july",
    # All city names (full + aliases)
    "delhi", "new", "mumbai", "bombay", "bangalore", "bengaluru",
    "hyderabad", "kolkata", "calcutta", "chennai", "madras", "goa",
    "pune", "kochi", "cochin", "jaipur", "ahmedabad", "lucknow",
    "london", "dubai", "singapore", "york", "paris", "bangkok", "toronto",
    # IATA codes
    "del", "bom", "blr", "hyd", "ccu", "maa", "goi", "pnq", "cok",
    "jai", "amd", "lko", "lhr", "dxb", "sin", "jfk", "cdg", "bkk",
}


# ─────────────────────────────────────────────────────────────────────────────
# Helpers
# ─────────────────────────────────────────────────────────────────────────────

def _is_valid_name(n: str) -> bool:
    return bool(n) and len(n) >= 2 and n.lower() not in _BAD_NAMES and n.replace(" ", "").isalpha()


def _extract_name_robust(msg: str, e: dict) -> str:
    """
    Extract user name — Python-first, LLM-assisted.
    Tries: LLM name field → LLM pax_name → Python regex → first valid word.
    Always validates against _BAD_NAMES so city names are never accepted.
    """
    # 1. LLM name field
    llm_name = str(e.get("name") or "").strip().title()
    if _is_valid_name(llm_name):
        return llm_name

    # 2. LLM pax_name (LLM sometimes puts name here by mistake in early turns)
    pax_name = str(e.get("pax_name") or "").strip().title()
    if _is_valid_name(pax_name):
        return pax_name

    # 3. Python regex patterns — most reliable for single-word/short intro messages
    patterns = [
        r"(?:my name is|i am|i'm|this is|call me|it's)\s+([A-Za-z]{2,25})",
        r"([A-Za-z]{2,25})\s+(?:here|this side|speaking|calling)",
        r"^([A-Za-z]{2,25})$",   # single word message — most common onboarding case
    ]
    for pat in patterns:
        m = re.search(pat, msg.strip(), re.IGNORECASE)
        if m:
            candidate = m.group(1).strip().title()
            if _is_valid_name(candidate):
                return candidate

    # 4. First valid word in message (last resort)
    for word in msg.strip().split():
        clean = re.sub(r'[^A-Za-z]', '', word).title()
        if _is_valid_name(clean):
            return clean

    return ""


# Extended city → IATA mapping for router-level normalization
_CITY_IATA = {
    "canada": "YYZ", "toronto": "YYZ",
    "australia": "SYD", "sydney": "SYD", "melbourne": "MEL",
    "japan": "NRT", "tokyo": "NRT",
    "usa": "JFK", "america": "JFK",
    "uk": "LHR", "england": "LHR",
    "germany": "FRA", "frankfurt": "FRA",
    "france": "CDG",
    "thailand": "BKK",
    "malaysia": "KUL",
    "hongkong": "HKG", "hong kong": "HKG",
}

def _normalize_iata(val: str) -> str:
    """Convert country names / city names to IATA if not already 3-letter code."""
    if not val:
        return val
    if len(val) == 3 and val.isupper():
        return val  # already IATA
    return _CITY_IATA.get(val.lower().strip(), val.upper()[:3])


def _apply_entities_to_context(session: Session, e: dict):
    """Save extracted trip-level entities into booking context."""
    ctx = session.booking_ctx

    # ── Origin / destination smart assignment ────────────────────────────
    # The LLM often puts a lone city answer into "destination" even when
    # the user is answering "where are you flying FROM?".
    # Rule: if origin is still empty and only destination was extracted,
    # treat it as origin (the user was answering the origin question).
    # Exception: if origin is already set, a new city really is the destination.
    got_origin = e.get("origin")
    got_dest   = e.get("destination")

    if got_origin and got_dest:
        # Both extracted — straightforward
        ctx.origin      = _normalize_iata(got_origin)
        ctx.destination = _normalize_iata(got_dest)
    elif got_origin:
        ctx.origin = _normalize_iata(got_origin)
    elif got_dest:
        if not ctx.origin:
            ctx.origin = _normalize_iata(got_dest)
        else:
            ctx.destination = _normalize_iata(got_dest)

    if e.get("date"):         ctx.departure_date = e["date"]
    if e.get("passengers"):
        try:
            ctx.passengers = max(1, int(e["passengers"]))
            ctx.passengers_set = True
        except (ValueError, TypeError):
            pass
    if e.get("trip_type") in ("one_way", "round_trip"):
        ctx.trip_type = e["trip_type"]
        ctx.trip_type_set = True
    if e.get("cabin_class") in ("economy", "business", "first"):
        ctx.cabin_class = e["cabin_class"]
        ctx.cabin_class_set = True
    if not ctx.passenger_name and session.user_name:
        ctx.passenger_name = session.user_name

    # Buffer any pax fields given early (before flight selection)
    # so we can apply them once COLLECTING_PASSENGERS starts
    pax_fields = {
        "name":   e.get("pax_name"),
        "age":    e.get("pax_age"),
        "gender": e.get("pax_gender"),
        "phone":  e.get("pax_phone"),
        "email":  e.get("pax_email"),
    }
    if any(v for v in pax_fields.values()):
        # Determine which pax slot this belongs to
        pax_idx = ctx.collecting_pax_idx if ctx.passenger_details else len(ctx.prefilled_pax_data)
        # Expand list if needed
        while len(ctx.prefilled_pax_data) <= pax_idx:
            ctx.prefilled_pax_data.append({})
        slot = ctx.prefilled_pax_data[pax_idx]
        if pax_fields["name"]:   slot["name"]   = str(pax_fields["name"]).strip().title()
        if pax_fields["age"]:
            try: slot["age"] = int(pax_fields["age"])
            except: pass
        if pax_fields["gender"]:
            g = str(pax_fields["gender"]).strip().title()
            if g in ("Male","Female","Other"): slot["gender"] = g
        if pax_fields["phone"]:
            ph = re.sub(r"\D","",str(pax_fields["phone"]))
            if len(ph) >= 10: slot["phone"] = ph[-10:]
        if pax_fields["email"]:
            em = str(pax_fields["email"]).replace(" ","").lower()
            if "@" in em: slot["email"] = em
        router_log(f"Buffered pax[{pax_idx}]: {slot}")

    router_log(f"ctx → origin={ctx.origin} dest={ctx.destination} date={ctx.departure_date} pax={ctx.passengers} pax_set={ctx.passengers_set}")


def _apply_pax_field(pax, e: dict):
    """Write a single passenger's extracted fields."""
    if e.get("pax_name"):
        pax.name = str(e["pax_name"]).strip().title()
    if e.get("pax_age"):
        try:
            pax.age = int(e["pax_age"])
        except (ValueError, TypeError):
            pass
    if e.get("pax_gender"):
        g = str(e["pax_gender"]).strip().title()
        if g in ("Male", "Female", "Other"):
            pax.gender = g
    if e.get("pax_phone"):
        ph = re.sub(r'\D', '', str(e["pax_phone"]))
        if len(ph) >= 10:
            pax.phone = ph[-10:]
    if e.get("pax_email"):
        em = str(e["pax_email"]).replace(" ", "").lower()
        if "@" in em:
            pax.email = em


def _apply_pax_data(session: Session, e: dict):
    """
    Save passenger data. Handles:
    - Normal single-passenger fill
    - "same for both/all" propagation of phone/email/gender
    - Bulk name input like "ishu and shruti"
    """
    ctx = session.booking_ctx
    if not ctx.passenger_details:
        return

    msg_lower       = e.get("_raw_msg", "").lower()
    is_same_for_all = any(kw in msg_lower for kw in (
        "same for both", "same for all", "same number", "same email",
        "same phone", "both same", "all same", "same contact",
    ))

    idx = min(ctx.collecting_pax_idx, len(ctx.passenger_details) - 1)
    pax = ctx.passenger_details[idx]
    _apply_pax_field(pax, e)
    router_log(f"Pax {idx+1} → name={pax.name} age={pax.age} gender={pax.gender} phone={pax.phone} email={pax.email}")

    # Propagate shared fields to all other passengers
    if is_same_for_all:
        for i, other in enumerate(ctx.passenger_details):
            if i == idx:
                continue
            if e.get("pax_phone"):
                ph = re.sub(r'\D', '', str(e["pax_phone"]))
                if len(ph) >= 10:
                    other.phone = ph[-10:]
            if e.get("pax_email"):
                em = str(e["pax_email"]).replace(" ", "").lower()
                if "@" in em:
                    other.email = em
            if e.get("pax_gender"):
                g = str(e["pax_gender"]).strip().title()
                if g in ("Male", "Female", "Other"):
                    other.gender = g
            router_log(f"  ↳ Propagated to Pax {i+1}: phone={other.phone} email={other.email}")

    # Bulk name: "ishu and shruti" → distribute across passenger slots
    name_match = re.search(r'([A-Za-z]+)\s+and\s+([A-Za-z]+)', msg_lower)
    if name_match and ctx.passengers > 1:
        names = [name_match.group(1).title(), name_match.group(2).title()]
        for i, p in enumerate(ctx.passenger_details):
            if i < len(names) and not p.name and _is_valid_name(names[i]):
                p.name = names[i]
                router_log(f"  ↳ Bulk name: Pax {i+1} = {p.name}")

    # Advance index past completed passengers
    while (ctx.collecting_pax_idx < len(ctx.passenger_details) and
           ctx.passenger_details[ctx.collecting_pax_idx].is_complete()):
        done = ctx.collecting_pax_idx
        ctx.collecting_pax_idx += 1
        router_log(f"✅ Pax {done+1} complete | next idx={ctx.collecting_pax_idx}")


def _trip_info_complete(ctx) -> bool:
    """All 6 required fields collected before searching flights."""
    return bool(
        ctx.origin and
        ctx.destination and
        ctx.departure_date and
        ctx.trip_type and    # always has default "one_way" — never None
        ctx.cabin_class      # always has default "economy" — never None
    )


def _search_and_show(session: Session) -> str:
    ctx = session.booking_ctx
    if not (ctx.origin and ctx.destination and ctx.departure_date):
        missing = [lbl for lbl, val in [
            ("origin city", ctx.origin),
            ("destination", ctx.destination),
            ("travel date", ctx.departure_date),
        ] if not val]
        return f"I still need: {', '.join(missing)}."

    result = find_flights(session)
    # Always set SHOWING_FLIGHTS — booking_agent guarantees flights via mock fallback
    session.flow_state = FlowState.SHOWING_FLIGHTS
    return result["message"]


def _full_summary(session: Session) -> str:
    """Confirmation screen — shows full booking details."""
    ctx    = session.booking_ctx
    flight = ctx.selected_flight
    trip   = "✈️ One-way" if ctx.trip_type == "one_way" else "🔄 Round-trip"
    cabin  = ctx.cabin_class.title()

    lines = [
        "📋 **Please confirm your booking:**\n\n"
        f"✈️ **{flight['airline']} {flight['flight_number']}**\n"
        f"🛫 {flight['origin']} → {flight['destination']}\n"
        f"📅 {ctx.departure_date} | 🕐 {flight['departure_time']} – {flight['arrival_time']}\n"
        f"🎫 {trip} | 💺 {cabin} | 👥 {ctx.passengers} pax\n"
        f"💰 **₹{flight['total_price']:,.0f}** total\n\n"
        "**Passengers:**"
    ]
    for i, p in enumerate(ctx.passenger_details, 1):
        lines.append(
            f"\n**{i}.** {p.name} | Age {p.age} | {p.gender} | 📱 {p.phone} | 📧 {p.email}"
        )
    lines.append("\n\n---\nType **confirm** to pay or **cancel** to abort.")
    return "".join(lines)


def _prompt_next_pax_field(session: Session) -> str:
    """Deterministic prompt for next missing passenger field."""
    ctx = session.booking_ctx
    idx = ctx.collecting_pax_idx
    if idx >= len(ctx.passenger_details):
        return ""
    pax     = ctx.passenger_details[idx]
    missing = pax.next_missing_field()
    pax_num = idx + 1
    name    = pax.name or f"passenger {pax_num}"
    prompts = {
        "name":   f"What's the name of passenger {pax_num}?",
        "age":    f"How old is {name}?",
        "gender": f"What's {name}'s gender? (Male / Female / Other)",
        "phone":  f"📱 Phone number for {name}? (10 digits)",
        "email":  f"📧 Email address for {name}?",
    }
    return prompts.get(missing, "")


def _run_pipeline(session: Session) -> str:
    """Payment → Ticket → Notification — returns combined UI message."""
    pay_ok, pay_msg = process_payment(session)
    router_log(f"Payment: {'✅' if pay_ok else '❌'}")
    if not pay_ok:
        session.flow_state = FlowState.AWAITING_CONFIRM
        return pay_msg

    tick_ok, ticket_str, booking = generate_ticket(session)
    router_log(f"Ticket: {'✅' if tick_ok else '❌'} PNR={booking.get('pnr','—')}")
    if not tick_ok:
        return f"{pay_msg}\n\n{ticket_str}"

    # FIX: notification was being returned but router was discarding it in some
    # paths. Now always concatenated and returned as one block so UI shows it.
    notif = send_booking_notification(booking, session.user_name or "Passenger")
    return f"{pay_msg}\n\n{ticket_str}\n\n{notif}"


# ─────────────────────────────────────────────────────────────────────────────
# MAIN ROUTER
# ─────────────────────────────────────────────────────────────────────────────

def route(user_message: str, session: Session) -> str:
    session.add_message("user", user_message)
    router_log(f"State={session.flow_state} | Msg='{user_message[:80]}'")

    # Extract entities FIRST so context is up-to-date before LLM sees it
    e = extract_entities(user_message, session)
    e["_raw_msg"] = user_message
    router_log(f"Entities: {e}")

    intent = e.get("intent", "none")

    # Apply entities to context immediately (before generating any reply)
    # so that get_response() sees the updated state
    if session.flow_state not in (FlowState.ONBOARDING,):
        _apply_entities_to_context(session, e)

    # Only call LLM for states where natural language reply is needed.
    # SHOWING_FLIGHTS is 100% deterministic — never let LLM respond there.
    _LLM_STATES = {
        FlowState.ONBOARDING, FlowState.IDLE, FlowState.COLLECTING_INFO,
        FlowState.COLLECTING_PASSENGERS,
        # AWAITING_CONFIRM and SHOWING_FLIGHTS: 100% deterministic — no LLM
        # (LLM said "Thanks for booking" before pipeline even ran)
        FlowState.COMPLETED,
    }
    if session.flow_state in _LLM_STATES:
        bot_reply = get_response(user_message, session)
        router_log(f"Conv: {bot_reply[:100]}")
    else:
        bot_reply = ""  # SHOWING_FLIGHTS, PROCESSING_PAYMENT — router handles everything

    final_reply = bot_reply

    # ── ONBOARDING ───────────────────────────────────────────────────────
    if session.flow_state == FlowState.ONBOARDING:

        name = _extract_name_robust(user_message, e)

        if name:
            session.user_name  = name
            session.user_id    = insert_user(name=name)
            session.flow_state = FlowState.IDLE
            router_log(f"✅ Name={name} ID={session.user_id}")

            # Save any trip info given in the same message
            _apply_entities_to_context(session, e)

            ctx = session.booking_ctx
            # Check what's still missing after applying everything user gave
            missing = ctx.missing_fields()  # [origin, destination, departure_date]

            if not missing:
                # User gave name + complete trip info — go straight to follow-up questions
                # (passengers/trip_type/cabin) or search if those are set too
                session.flow_state = FlowState.COLLECTING_INFO
                # Re-use COLLECTING_INFO logic by falling through — but first greet
                greet = f"Nice to meet you, {name}! ✈️ "
                # Ask next required field
                if not ctx.passengers_set:
                    final_reply = greet + "👥 How many passengers are travelling?"
                elif not ctx.trip_type_set:
                    final_reply = greet + "✈️ One-way or round trip?"
                elif not ctx.cabin_class_set:
                    final_reply = greet + "💺 Which cabin class? Economy / Business / First"
                else:
                    # Everything provided — search immediately
                    router_log(f"✅ Full info in first message → searching")
                    final_reply = greet + "Searching flights now! 🔍"
                    session.add_message("assistant", final_reply)
                    final_reply = _search_and_show(session)
                session.add_message("assistant", final_reply)
                return final_reply

            # Some trip info missing — greet and ask first missing field
            field_prompts = {
                "origin":         f"Nice to meet you, {name}! ✈️ Which city are you flying **from**?",
                "destination":    f"Nice to meet you, {name}! ✈️ Where are you flying **to**?",
                "departure_date": f"Nice to meet you, {name}! ✈️ What's your travel date?",
            }
            final_reply = field_prompts.get(missing[0],
                          f"Nice to meet you, {name}! ✈️ Which city are you flying from?")
        else:
            # Name not found yet — ask again
            final_reply = "Hey! I'm FlightBot ✈️ What's your name?"

        session.add_message("assistant", final_reply)
        return final_reply

    # ── IDLE / COLLECTING_INFO ───────────────────────────────────────────
    if session.flow_state in (FlowState.IDLE, FlowState.COLLECTING_INFO):
        session.flow_state = FlowState.COLLECTING_INFO

        # "Same passenger" detection — reuse last booking's pax data
        msg_lower_check = user_message.lower()
        same_pax_keywords = ("same passenger", "same person", "same details",
                             "same traveller", "same traveler", "for me", "myself")
        if (session.last_booking and
                session.booking_ctx.prefilled_pax_data == [] and
                any(kw in msg_lower_check for kw in same_pax_keywords)):
            # Reuse pax from last booking
            lb = session.last_booking
            if lb.get("passenger_details"):
                for p in lb["passenger_details"]:
                    session.booking_ctx.prefilled_pax_data.append({
                        "name":   getattr(p, "name",   None),
                        "age":    getattr(p, "age",    None),
                        "gender": getattr(p, "gender", None),
                        "phone":  getattr(p, "phone",  None),
                        "email":  getattr(p, "email",  None),
                    })
                router_log(f"♻️ Reusing {len(lb['passenger_details'])} pax from last booking")

        if intent == "cancel":
            session.reset_booking()
            session.flow_state = FlowState.IDLE
            final_reply = "Booking cancelled. Tell me where you want to fly anytime! ✈️"
            session.add_message("assistant", final_reply)
            return final_reply

        # Entities already applied above — just read context
        ctx = session.booking_ctx

        # Need origin, destination, date collected before asking follow-up questions
        if ctx.origin and ctx.destination and ctx.departure_date:

            # Step 1 — Ask passengers count (only once, use history to avoid re-asking)
            if not ctx.passengers_set:
                asked_pax = any(
                    "how many passenger" in m["content"].lower() or "👥 how many" in m["content"].lower()
                    for m in session.chat_history if m["role"] == "assistant"
                )
                if not asked_pax:
                    final_reply = "👥 How many passengers are travelling?"
                    session.add_message("assistant", final_reply)
                    return final_reply
                # Already asked but no answer received — default to 1 and move on
                router_log("Passengers not answered — defaulting to 1")

            # Step 2 — Ask trip type (one-way or round trip)
            if not ctx.trip_type_set:
                asked_trip = any(
                    "one-way or round" in m["content"].lower() or "round trip" in m["content"].lower()
                    for m in session.chat_history if m["role"] == "assistant"
                )
                if not asked_trip:
                    final_reply = "✈️ One-way or round trip?"
                    session.add_message("assistant", final_reply)
                    return final_reply
                router_log("Trip type not answered — defaulting to one_way")

            # Step 3 — Ask cabin class
            if not ctx.cabin_class_set:
                asked_cabin = any(
                    "cabin class" in m["content"].lower() or "economy / business" in m["content"].lower()
                    for m in session.chat_history if m["role"] == "assistant"
                )
                if not asked_cabin:
                    final_reply = "💺 Which cabin class? Economy / Business / First"
                    session.add_message("assistant", final_reply)
                    return final_reply
                router_log("Cabin class not answered — defaulting to economy")

            # All info collected — search!
            router_log(f"✅ Searching → {ctx.origin}→{ctx.destination} {ctx.departure_date} "
                       f"{ctx.passengers}pax {ctx.trip_type} {ctx.cabin_class}")
            final_reply = _search_and_show(session)

        else:
            # Deterministic prompts — no LLM drift, no hallucinated defaults
            missing = ctx.missing_fields()
            router_log(f"Still collecting trip info: {missing}")
            field_prompts = {
                "origin":         "Which city are you flying **from**? ✈️",
                "destination":    "Where are you flying **to**?",
                "departure_date": "What's your travel date? (e.g. 10th April)",
            }
            if missing:
                final_reply = field_prompts.get(missing[0], bot_reply)

        session.add_message("assistant", final_reply)
        return final_reply

    # ── SHOWING_FLIGHTS ──────────────────────────────────────────────────
    if session.flow_state == FlowState.SHOWING_FLIGHTS:

        if intent == "cancel":
            session.reset_booking()
            final_reply = "❌ Booking cancelled. Start a new search anytime!"
            session.add_message("assistant", final_reply)
            return final_reply

        # Passenger count change → re-search
        if e.get("passengers") is not None:
            new_count = max(1, int(e["passengers"]))
            if new_count != session.booking_ctx.passengers:
                session.booking_ctx.passengers        = new_count
                session.booking_ctx.formatted_flights = []
                session.booking_ctx.available_flights = []
                router_log(f"Pax changed → {new_count} — re-searching")
                final_reply = _search_and_show(session)
                session.add_message("assistant", final_reply)
                return final_reply

        # Date change → re-search
        if e.get("date") and e["date"] != session.booking_ctx.departure_date:
            session.booking_ctx.departure_date    = e["date"]
            session.booking_ctx.formatted_flights = []
            session.booking_ctx.available_flights = []
            router_log(f"Date changed → {e['date']} — re-searching")
            final_reply = _search_and_show(session)
            session.add_message("assistant", final_reply)
            return final_reply

        # Flight selection — STEP 1: direct digit extraction (most reliable)
        # Handles: "3", "Select flight 3", "flight 3", "option 3", "3rd"
        flight_idx = None
        msg_stripped = user_message.strip()
        flights      = session.booking_ctx.formatted_flights

        # Pure digit message (from button click: route("3", session))
        if msg_stripped.isdigit():
            flight_idx = int(msg_stripped)
            router_log(f"Direct digit → flight_idx={flight_idx}")
        else:
            # Regex: find number after "flight", "select", "option", "number", "pick"
            m = re.search(
                r'(?:flight|select|option|number|pick|choose|no\.?|#)[\s\-]*(\d+)',
                msg_stripped, re.IGNORECASE
            )
            if m:
                flight_idx = int(m.group(1))
                router_log(f"Keyword+digit match → flight_idx={flight_idx}")
            else:
                # Standalone digit anywhere in message: "I want 3", "3 please"
                m2 = re.search(r'\b(\d+)\b', msg_stripped)
                if m2:
                    candidate = int(m2.group(1))
                    if 1 <= candidate <= len(flights):
                        flight_idx = candidate
                        router_log(f"Standalone digit → flight_idx={flight_idx}")

        # STEP 2: LLM extracted flight_index (fallback)
        if not flight_idx and e.get("flight_index"):
            flight_idx = int(e["flight_index"])
            router_log(f"LLM flight_index → {flight_idx}")

        # STEP 3: airline name match
        if not flight_idx:
            msg_lower = user_message.lower()
            for f in flights:
                if (f["airline"].lower() in msg_lower or
                        f["carrier_code"].lower() in msg_lower):
                    flight_idx = f["index"]
                    router_log(f"Airline match '{f['airline']}' → idx {flight_idx}")
                    break

        # STEP 4: shortcut keywords — NOTE: "first" only matches as standalone word
        # to avoid conflict with "first class" cabin selection
        if not flight_idx:
            msg_lower = user_message.lower()
            if any(w in msg_lower for w in ("cheapest", "lowest", "cheap")):
                flight_idx = min(flights, key=lambda f: f["total_price"])["index"]
            elif any(w in msg_lower for w in ("earliest",)):
                flight_idx = flights[0]["index"] if flights else None
            elif re.search(r'\bfirst\b', msg_lower) and "class" not in msg_lower:
                flight_idx = flights[0]["index"] if flights else None
            elif any(w in msg_lower for w in ("last", "latest")):
                flight_idx = flights[-1]["index"] if flights else None

        if flight_idx:
            flights = session.booking_ctx.formatted_flights
            idx     = int(flight_idx)
            if 1 <= idx <= len(flights):
                selected = flights[idx - 1]
                session.booking_ctx.selected_flight = selected
                session.booking_ctx.init_passengers()
                ctx_inner = session.booking_ctx
                n = ctx_inner.passengers

                # Apply any pax data collected BEFORE flight selection
                if ctx_inner.prefilled_pax_data:
                    for i, slot in enumerate(ctx_inner.prefilled_pax_data):
                        if i < len(ctx_inner.passenger_details) and slot:
                            p = ctx_inner.passenger_details[i]
                            if slot.get("name")   and not p.name:   p.name   = slot["name"]
                            if slot.get("age")    and not p.age:    p.age    = slot["age"]
                            if slot.get("gender") and not p.gender: p.gender = slot["gender"]
                            if slot.get("phone")  and not p.phone:  p.phone  = slot["phone"]
                            if slot.get("email")  and not p.email:  p.email  = slot["email"]
                    router_log(f"Applied prefilled pax data to {len(ctx_inner.prefilled_pax_data)} slot(s)")

                # Advance collecting_pax_idx past already-complete passengers
                while (ctx_inner.collecting_pax_idx < len(ctx_inner.passenger_details) and
                       ctx_inner.passenger_details[ctx_inner.collecting_pax_idx].is_complete()):
                    ctx_inner.collecting_pax_idx += 1

                router_log(f"✅ Flight {idx} selected: {selected['flight_number']} | {n} pax")

                sel_summary = (
                    f"✅ **{selected['airline']} {selected['flight_number']}** selected!\n"
                    f"🛫 {selected['origin']} → {selected['destination']} | "
                    f"🕐 {selected['departure_time']} – {selected['arrival_time']} | "
                    f"💰 ₹{selected['total_price']:,.0f}"
                )

                if ctx_inner.passengers_complete():
                    # All pax details already given — skip straight to confirmation
                    session.flow_state = FlowState.AWAITING_CONFIRM
                    router_log("✅ All pax prefilled → skipping to AWAITING_CONFIRM")
                    final_reply = sel_summary + "\n\n" + _full_summary(session)
                else:
                    # Still need some pax details
                    session.flow_state = FlowState.COLLECTING_PASSENGERS
                    next_idx = ctx_inner.collecting_pax_idx
                    done = sum(1 for p in ctx_inner.passenger_details if p.is_complete())
                    if done > 0:
                        progress = f" ({done}/{n} passengers already filled)"
                    else:
                        progress = ""
                    final_reply = (
                        sel_summary + f"\n\n"
                        f"Now I need details for **{n - done} more passenger{'s' if n-done>1 else ''}**{progress}.\n"
                        f"**Passenger {next_idx+1}** — name, age, gender, phone, email _(all at once is fine!)_"
                    )
            else:
                final_reply = f"Please pick a number between 1 and {len(flights)}."
        else:
            # No valid flight selected — ALWAYS show the flight list, never let LLM take over
            flights = session.booking_ctx.formatted_flights
            if flights:
                lines = ["✈️ **Please pick a flight — type a number (1–" + str(len(flights)) + "):**\n"]
                for f in flights:
                    lines.append(
                        f"**{f['index']}.** {f['airline']} {f['flight_number']} | "
                        f"{f['departure_time']} – {f['arrival_time']} | "
                        f"{f['stops']} | **₹{f['total_price']:,.0f}**"
                    )
                final_reply = "\n".join(lines)
            else:
                # Flights not loaded yet (shouldn't happen) — re-search
                router_log("SHOWING_FLIGHTS but no flights in ctx — re-searching")
                final_reply = _search_and_show(session)

        session.add_message("assistant", final_reply)
        return final_reply

    # ── COLLECTING_PASSENGERS ────────────────────────────────────────────
    if session.flow_state == FlowState.COLLECTING_PASSENGERS:

        if intent == "cancel":
            session.reset_booking()
            final_reply = "❌ Booking cancelled. Start over anytime!"
            session.add_message("assistant", final_reply)
            return final_reply

        ctx       = session.booking_ctx
        msg_lower = user_message.strip().lower()

        # "already given" shortcut
        if any(kw in msg_lower for kw in (
            "already given", "already told", "told you", "given already", "already provided"
        )):
            if ctx.passengers_complete():
                session.flow_state = FlowState.AWAITING_CONFIRM
                router_log("✅ All pax complete → AWAITING_CONFIRM")
                final_reply = _full_summary(session)
            else:
                missing_info = []
                for i, p in enumerate(ctx.passenger_details, 1):
                    f = p.next_missing_field()
                    if f:
                        missing_info.append(f"Passenger {i} ({p.name or '?'}) still needs: **{f}**")
                final_reply = "Still need a few things:\n\n" + "\n".join(missing_info)
            session.add_message("assistant", final_reply)
            return final_reply

        _apply_pax_data(session, e)

        if ctx.passengers_complete():
            session.flow_state = FlowState.AWAITING_CONFIRM
            router_log("✅ All pax complete → AWAITING_CONFIRM")
            final_reply = _full_summary(session)
        else:
            # Give deterministic field-level prompt instead of relying on LLM
            prompt = _prompt_next_pax_field(session)
            if ctx.passengers > 1:
                done     = sum(1 for p in ctx.passenger_details if p.is_complete())
                progress = f"({done}/{ctx.passengers} done) "
                final_reply = f"{progress}{prompt}" if prompt else bot_reply
            else:
                final_reply = prompt if prompt else bot_reply

        session.add_message("assistant", final_reply)
        return final_reply

    # ── AWAITING_CONFIRM ─────────────────────────────────────────────────
    if session.flow_state == FlowState.AWAITING_CONFIRM:
        msg_lower     = user_message.strip().lower()
        confirm_words = {
            "confirm", "yes", "ok", "sure", "proceed", "book", "go",
            "yep", "yeah", "yup", "haan", "ha", "correct", "right",
            "ryt", "yess", "fine", "do it", "pay", "continue",
        }
        cancel_words = {
            "cancel", "no", "back", "nope", "nahi", "nhi",
            "stop", "abort", "quit",
        }

        is_confirm = any(w in msg_lower for w in confirm_words)
        is_cancel  = any(w in msg_lower for w in cancel_words)

        if is_confirm and not is_cancel:
            router_log("✅ Confirmed → running pipeline")
            final_reply = _run_pipeline(session)
            session.add_message("assistant", final_reply)
            if session.flow_state == FlowState.COMPLETED:
                session.reset_booking()
            return final_reply
        elif is_cancel:
            session.reset_booking()
            final_reply = "❌ Booking cancelled. Start a new search anytime!"
        else:
            final_reply = "Type **confirm** to pay or **cancel** to go back."

        session.add_message("assistant", final_reply)
        return final_reply

    # ── PROCESSING_PAYMENT ───────────────────────────────────────────────
    if session.flow_state == FlowState.PROCESSING_PAYMENT:
        router_log("Resuming from PROCESSING_PAYMENT")
        final_reply = _run_pipeline(session)
        session.add_message("assistant", final_reply)
        return final_reply

    # ── COMPLETED ────────────────────────────────────────────────────────
    if session.flow_state == FlowState.COMPLETED:
        msg_lower = user_message.lower()

        if intent == "check_status" and e.get("pnr"):
            rec = get_booking_by_pnr(e["pnr"].upper())
            if rec:
                icon = "✅" if rec["status"] == "confirmed" else "❌"
                final_reply = (
                    f"📋 **Booking Found**\n\n"
                    f"• PNR    : `{rec['pnr']}`\n"
                    f"• Flight : {rec['airline']} {rec['flight_number']}\n"
                    f"• Route  : {rec['origin']} → {rec['destination']}\n"
                    f"• Date   : {rec['departure_date']} at {rec['departure_time']}\n"
                    f"• Paid   : ₹{rec['amount_paid']:,.0f}\n"
                    f"• Status : {icon} {rec['status'].title()}"
                )
            else:
                final_reply = f"❌ No booking found for PNR `{e['pnr']}`."

        elif intent == "cancel_booking" and e.get("pnr"):
            ok = cancel_booking(e["pnr"].upper())
            if ok:
                send_cancellation_notification(e["pnr"].upper(), session.user_name or "User")
                final_reply = f"✅ Booking `{e['pnr']}` cancelled."
            else:
                final_reply = f"❌ No active booking for PNR `{e['pnr']}`."

        elif any(w in msg_lower for w in ("book", "new flight", "another", "fly again")):
            session.reset_booking()
            session.flow_state = FlowState.IDLE
            final_reply = "Sure! Where do you want to fly to? 😊"

        session.add_message("assistant", final_reply)
        return final_reply

    # ── FALLBACK ─────────────────────────────────────────────────────────
    if intent == "check_status" and e.get("pnr"):
        rec = get_booking_by_pnr(e["pnr"].upper())
        if rec:
            icon = "✅" if rec["status"] == "confirmed" else "❌"
            final_reply = (
                f"📋 **Booking Found**\n\n"
                f"• PNR    : `{rec['pnr']}`\n"
                f"• Flight : {rec['airline']} {rec['flight_number']}\n"
                f"• Route  : {rec['origin']} → {rec['destination']}\n"
                f"• Date   : {rec['departure_date']} at {rec['departure_time']}\n"
                f"• Paid   : ₹{rec['amount_paid']:,.0f}\n"
                f"• Status : {icon} {rec['status'].title()}"
            )
        else:
            final_reply = f"❌ No booking found for PNR `{e.get('pnr','')}`."

    elif intent == "cancel_booking" and e.get("pnr"):
        ok = cancel_booking(e["pnr"].upper())
        if ok:
            send_cancellation_notification(e["pnr"].upper(), session.user_name or "User")
            final_reply = f"✅ Booking `{e['pnr']}` cancelled."
        else:
            final_reply = f"❌ No active booking for PNR `{e['pnr']}`."

    session.add_message("assistant", final_reply)
    return final_reply