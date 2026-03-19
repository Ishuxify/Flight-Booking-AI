"""
Notification Agent — with terminal logging.
"""

import sys
from datetime import datetime
from utils.logger import notify_log


def send_booking_notification(booking: dict, user_name: str) -> str:
    ts = datetime.now().strftime("%Y-%m-%d %H:%M:%S")

    notify_log(f"Dispatching confirmation | PNR: {booking['pnr']} | To: {user_name}")

    # Passenger details for terminal log
    pax_details = ""
    if booking.get("passenger_details"):
        for i, p in enumerate(booking["passenger_details"], 1):
            pax_details += f"\n    Pax {i}: {p.name} | Age: {p.age} | {p.gender} | {p.phone} | {p.email}"

    print("\n" + "=" * 62, flush=True)
    print("📲  [MOCK] WhatsApp Message Dispatched", flush=True)
    print(f"    To       : {user_name} (+91-XXXXXXXXXX simulated)", flush=True)
    print(f"    PNR      : {booking['pnr']}", flush=True)
    print(f"    Flight   : {booking['airline']} {booking['flight_number']}", flush=True)
    print(f"    Route    : {booking['origin']} → {booking['destination']}", flush=True)
    print(f"    Date     : {booking['departure_date']} at {booking['departure_time']}", flush=True)
    print(f"    Amount   : ₹{booking['amount_paid']:,.0f}", flush=True)
    if pax_details:
        print(f"    Pax      :{pax_details}", flush=True)
    print(f"    Sent at  : {ts}", flush=True)
    print("=" * 62 + "\n", flush=True)

    # Build passenger summary for UI
    pax_summary = ""
    if booking.get("passenger_details"):
        for i, p in enumerate(booking["passenger_details"], 1):
            pax_summary += f"\n  {i}. {p.name} | Age {p.age} | {p.gender} | 📱 {p.phone}"

    return (
        f"📲 **Mock WhatsApp Sent!** _(check terminal for log)_\n\n"
        f"**Booking Confirmed ✅**\n"
        f"• PNR      : `{booking['pnr']}`\n"
        f"• Flight   : {booking['airline']} {booking['flight_number']}\n"
        f"• Route    : {booking['origin']} → {booking['destination']}\n"
        f"• Date     : {booking['departure_date']} at {booking['departure_time']}\n"
        f"• Arrival  : {booking['arrival_time']}\n"
        f"• Amount   : ₹{booking['amount_paid']:,.0f}\n"
        f"• Payment  : `{booking['payment_id']}`\n"
        + (f"\n**Passengers:**{pax_summary}" if pax_summary else "")
        + "\n\n_Booking database mein save ho gayi! Have a great flight! ✈️_"
    )


def send_cancellation_notification(pnr: str, user_name: str) -> str:
    notify_log(f"Cancellation | PNR: {pnr} | User: {user_name}")
    print(f"\n📲  [MOCK] Cancellation WhatsApp sent | PNR: {pnr} | To: {user_name}\n", flush=True)
    return f"📲 PNR `{pnr}` cancel ho gayi. Mock WhatsApp dispatch ho gaya."