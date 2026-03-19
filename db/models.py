"""
Re-export all DB helpers from database.py for clean imports elsewhere.
Usage: from db.models import insert_user, insert_booking, get_booking_by_pnr
"""

from .database import (
    init_db,
    get_connection,
    insert_user,
    get_user,
    insert_booking,
    get_booking_by_pnr,
    get_user_bookings,
    cancel_booking,
)

__all__ = [
    "init_db",
    "get_connection",
    "insert_user",
    "get_user",
    "insert_booking",
    "get_booking_by_pnr",
    "get_user_bookings",
    "cancel_booking",
]
