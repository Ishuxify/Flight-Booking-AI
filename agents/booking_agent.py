"""
Booking Agent — English only, clean output.
"""

from utils.amadeus_client import search_flights
from utils.session import Session, FlowState
from utils.logger import booking_log, error_log


def find_flights(session: Session) -> dict:
    ctx = session.booking_ctx
    booking_log(f"Searching: {ctx.origin} → {ctx.destination} | {ctx.departure_date} | {ctx.passengers} pax")

    result = search_flights(
        origin=ctx.origin,
        destination=ctx.destination,
        departure_date=ctx.departure_date,
        adults=ctx.passengers,
        max_results=5,
    )

    if not result["success"] or not result["flights"]:
        # API failed or returned nothing — always fall back to mock data
        error_log(f"Flight search failed or empty: {result.get('error','no flights')} — switching to mock data")
        from utils.amadeus_client import _mock_flights
        result = _mock_flights(ctx.origin, ctx.destination, ctx.departure_date, ctx.passengers)
        result["_fallback"] = True

    source = "MOCK" if result.get("_mock") else "RAPIDAPI"
    booking_log(f"✅ Found {len(result['flights'])} flights [{source}]")
    for f in result["flights"]:
        booking_log(f"  {f['index']}. {f['airline']} {f['flight_number']} | {f['departure_time']}–{f['arrival_time']} | ₹{f['total_price']:,.0f}")

    ctx.formatted_flights = result["flights"]
    ctx.available_flights = result.get("raw", [])
    session.flow_state    = FlowState.SHOWING_FLIGHTS

    is_mock = result.get("_mock", False) or result.get("_fallback", False)
    return {"success": True, "flights": result["flights"], "message": _format_options(result["flights"], ctx, is_mock), "_mock": is_mock}


def _format_options(flights: list, ctx, is_mock: bool = False) -> str:
    mock_note = " _(demo prices — add RapidAPI key for live data)_" if is_mock else ""
    lines = [f"✈️ Found **{len(flights)} flights** — **{ctx.origin} → {ctx.destination}** | 📅 {ctx.departure_date} | 👥 {ctx.passengers} pax{mock_note}\n"]
    for f in flights:
        lines.append(
            f"**{f['index']}.** {f['airline']} {f['flight_number']} | "
            f"{f['departure_time']} – {f['arrival_time']} | "
            f"{f['stops']} | **₹{f['total_price']:,.0f}**"
        )
    lines.append("\nType the flight number to select (1–5):")
    return "\n".join(lines)


def select_flight(session: Session, choice) -> tuple:
    flights = session.booking_ctx.formatted_flights

    if isinstance(choice, str):
        c = choice.strip().lower()
        if c in ("cancel", "no", "back"):
            session.reset_booking()
            return False, "❌ Booking cancelled. Start over anytime!"
        try:
            choice = int(c)
        except ValueError:
            # Let LLM handle it in router — try to extract number
            import re
            nums = re.findall(r'\d+', choice)
            if nums:
                choice = int(nums[0])
            else:
                return False, f"Please type a number between 1 and {len(flights)} to select a flight."

    if not (1 <= choice <= len(flights)):
        return False, f"Please choose between 1 and {len(flights)}."

    selected = flights[choice - 1]
    session.booking_ctx.selected_flight = selected
    session.flow_state = FlowState.AWAITING_CONFIRM

    booking_log(f"✅ Selected: {selected['airline']} {selected['flight_number']} | ₹{selected['total_price']:,.0f}")

    msg = (
        f"✅ You selected:\n\n"
        f"✈️ **{selected['airline']} {selected['flight_number']}**\n"
        f"🛫 {selected['origin']} → {selected['destination']}\n"
        f"📅 {session.booking_ctx.departure_date} | 🕐 {selected['departure_time']} – {selected['arrival_time']}\n"
        f"👥 {session.booking_ctx.passengers} passenger(s) | 💰 **₹{selected['total_price']:,.0f} total**"
    )
    return True, msg