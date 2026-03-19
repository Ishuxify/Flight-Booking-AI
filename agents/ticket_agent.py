"""
Ticket Agent — generates PNR, saves to SQLite, formats ticket.
"""

import random
import string
from db.database import insert_booking, get_booking_by_pnr
from utils.session import Session, FlowState
from utils.logger import ticket_log, error_log


def _generate_pnr() -> str:
    """Generate unique PNR — retries if collision in DB."""
    for _ in range(20):
        pnr = "".join(random.choices(string.ascii_uppercase + string.digits, k=6))
        if not get_booking_by_pnr(pnr):
            return pnr
    return "".join(random.choices(string.ascii_uppercase + string.digits, k=8))


def _safe(val, default="—") -> str:
    if val is None or str(val).strip() == "":
        return default
    return str(val)


def generate_ticket(session: Session) -> tuple:
    ctx     = session.booking_ctx
    flight  = ctx.selected_flight
    payment = ctx.payment_result

    if not flight or not payment or payment.get("status") != "captured":
        error_log("Cannot generate ticket — payment not confirmed")
        return False, "❌ Cannot generate ticket — payment not confirmed.", {}

    pnr  = _generate_pnr()
    name = ctx.passenger_name or session.user_name or "Passenger"

    # Collect passenger names for record
    pax_names = ""
    if ctx.passenger_details:
        pax_names = ", ".join(_safe(p.name) for p in ctx.passenger_details if p.name)

    ticket_log(f"Generating | PNR: {pnr} | Flight: {flight['flight_number']} | Pax: {ctx.passengers}")

    try:
        bid = insert_booking(
            user_id             = session.user_id,
            pnr                 = pnr,
            origin              = flight["origin"],
            destination         = flight["destination"],
            flight_number       = flight["flight_number"],
            airline             = flight["airline"],
            departure_date      = ctx.departure_date or "",
            departure_time      = flight["departure_time"],
            arrival_time        = flight["arrival_time"],
            passengers          = ctx.passengers,
            amount_paid         = float(flight["total_price"] or 0),
            currency            = flight.get("currency", "INR"),
            razorpay_order_id   = payment.get("order_id", ""),
            razorpay_payment_id = payment.get("payment_id", ""),
            status              = "confirmed",
        )
        ticket_log(f"✅ Saved to DB | ID: {bid} | PNR: {pnr}")
    except Exception as exc:
        import traceback
        error_log(f"DB insert_booking failed: {type(exc).__name__}: {str(exc)}\n{traceback.format_exc()}")
        return False, f"❌ Database error: {exc}", {}

    record = {
        "booking_id":       bid,
        "pnr":              pnr,
        "passenger_name":   pax_names or name,
        "flight_number":    flight["flight_number"],
        "airline":          flight["airline"],
        "origin":           flight["origin"],
        "destination":      flight["destination"],
        "departure_date":   ctx.departure_date or "",
        "departure_time":   flight["departure_time"],
        "arrival_time":     flight["arrival_time"],
        "passengers":       ctx.passengers,
        "amount_paid":      float(flight["total_price"] or 0),
        "currency":         flight.get("currency", "INR"),
        "order_id":         payment.get("order_id", ""),
        "payment_id":       payment.get("payment_id", ""),
        "status":           "confirmed",
        "passenger_details": ctx.passenger_details,
    }

    session.last_booking = record
    session.flow_state   = FlowState.COMPLETED
    return True, _format_ticket(record, ctx), record


def _format_ticket(r: dict, ctx) -> str:
    sep    = "═" * 46
    amount = float(r.get("amount_paid") or 0)

    pax_lines = ""
    if ctx.passenger_details:
        for i, p in enumerate(ctx.passenger_details, 1):
            name   = _safe(p.name, "Unknown")[:14].ljust(14)
            age    = _safe(p.age, "?")
            gender = _safe(p.gender, "—")[:6].ljust(6)
            phone  = _safe(p.phone, "—")
            pax_lines += f"║  {i}. {name} | {age:<3} | {gender} | {phone:<12}║\n"
    else:
        pax_lines = f"║  {_safe(r.get('passenger_name')):<43}║\n"

    return (
        f"\n```\n"
        f"╔{sep}╗\n"
        f"║{'  ✈  BOOKING CONFIRMED  ✈  ':^46}║\n"
        f"╠{sep}╣\n"
        f"║  PNR        : {_safe(r.get('pnr')):<31}║\n"
        f"║  Flight     : {_safe(r.get('airline'))} {_safe(r.get('flight_number')):<23}║\n"
        f"║  Route      : {_safe(r.get('origin'))} → {_safe(r.get('destination')):<25}║\n"
        f"║  Date       : {_safe(r.get('departure_date')):<31}║\n"
        f"║  Departure  : {_safe(r.get('departure_time')):<31}║\n"
        f"║  Arrival    : {_safe(r.get('arrival_time')):<31}║\n"
        f"╠{sep}╣\n"
        f"{pax_lines}"
        f"╠{sep}╣\n"
        f"║  Passengers : {str(r.get('passengers', 1)):<31}║\n"
        f"║  Amount     : ₹{amount:,.0f}{'':<27}║\n"
        f"║  Status     : ✅ CONFIRMED{'':<19}║\n"
        f"╠{sep}╣\n"
        f"║  Payment ID : {_safe(r.get('payment_id'))[:31]:<31}║\n"
        f"╚{sep}╝\n"
        f"```"
    )