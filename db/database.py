"""
SQLite database setup.
Tables are auto-created on first run — zero manual setup needed.
"""

import sqlite3
from pathlib import Path
from typing import Optional

DB_PATH = Path(__file__).parent / "flight_bookings.db"


def get_connection() -> sqlite3.Connection:
    conn = sqlite3.connect(str(DB_PATH))
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    return conn


def init_db():
    conn = get_connection()
    conn.executescript("""
        CREATE TABLE IF NOT EXISTS users (
            id          INTEGER PRIMARY KEY AUTOINCREMENT,
            name        TEXT    NOT NULL,
            phone       TEXT,
            email       TEXT,
            created_at  TIMESTAMP DEFAULT CURRENT_TIMESTAMP
        );

        CREATE TABLE IF NOT EXISTS bookings (
            id                    INTEGER PRIMARY KEY AUTOINCREMENT,
            user_id               INTEGER REFERENCES users(id),
            pnr                   TEXT    UNIQUE NOT NULL,
            origin                TEXT    NOT NULL,
            destination           TEXT    NOT NULL,
            flight_number         TEXT,
            airline               TEXT,
            departure_date        TEXT,
            departure_time        TEXT,
            arrival_time          TEXT,
            passengers            INTEGER DEFAULT 1,
            amount_paid           REAL,
            currency              TEXT    DEFAULT 'INR',
            razorpay_order_id     TEXT,
            razorpay_payment_id   TEXT,
            status                TEXT    DEFAULT 'confirmed',
            created_at            TIMESTAMP DEFAULT CURRENT_TIMESTAMP
        );
    """)
    conn.commit()
    conn.close()


# ── Users ────────────────────────────────────────────────────────────────────

def insert_user(name: str, phone: str = "SIMULATED", email: str = "") -> int:
    conn = get_connection()
    cur  = conn.execute(
        "INSERT INTO users (name, phone, email) VALUES (?, ?, ?)",
        (name, phone, email),
    )
    conn.commit()
    uid = cur.lastrowid
    conn.close()
    return uid


def get_user(user_id: int) -> Optional[dict]:
    conn = get_connection()
    row  = conn.execute("SELECT * FROM users WHERE id = ?", (user_id,)).fetchone()
    conn.close()
    return dict(row) if row else None


# ── Bookings ─────────────────────────────────────────────────────────────────

def insert_booking(
    user_id: int,
    pnr: str,
    origin: str,
    destination: str,
    flight_number: str,
    airline: str,
    departure_date: str,
    departure_time: str,
    arrival_time: str,
    passengers: int,
    amount_paid: float,
    currency: str = "INR",
    razorpay_order_id: str = "",
    razorpay_payment_id: str = "",
    status: str = "confirmed",
) -> int:
    conn = get_connection()
    cur  = conn.execute(
        """
        INSERT INTO bookings
            (user_id, pnr, origin, destination, flight_number, airline,
             departure_date, departure_time, arrival_time, passengers,
             amount_paid, currency, razorpay_order_id, razorpay_payment_id, status)
        VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)
        """,
        (user_id, pnr, origin, destination, flight_number, airline,
         departure_date, departure_time, arrival_time, passengers,
         amount_paid, currency, razorpay_order_id, razorpay_payment_id, status),
    )
    conn.commit()
    bid = cur.lastrowid
    conn.close()
    return bid


def get_booking_by_pnr(pnr: str) -> Optional[dict]:
    conn = get_connection()
    row  = conn.execute("SELECT * FROM bookings WHERE pnr = ?", (pnr.upper(),)).fetchone()
    conn.close()
    return dict(row) if row else None


def get_user_bookings(user_id: int) -> list:
    conn = get_connection()
    rows = conn.execute(
        "SELECT * FROM bookings WHERE user_id = ? ORDER BY created_at DESC",
        (user_id,),
    ).fetchall()
    conn.close()
    return [dict(r) for r in rows]


def cancel_booking(pnr: str) -> bool:
    conn = get_connection()
    cur  = conn.execute(
        "UPDATE bookings SET status = 'cancelled' WHERE pnr = ?", (pnr.upper(),)
    )
    conn.commit()
    ok = cur.rowcount > 0
    conn.close()
    return ok


# Auto-init when module is first imported
init_db()
