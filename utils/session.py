"""
Session state and conversation context management.
"""

import uuid
from dataclasses import dataclass, field
from typing import Optional


class FlowState:
    ONBOARDING            = "onboarding"
    IDLE                  = "idle"
    COLLECTING_INFO       = "collecting_info"
    SHOWING_FLIGHTS       = "showing_flights"
    COLLECTING_PASSENGERS = "collecting_passengers"
    AWAITING_CONFIRM      = "awaiting_confirmation"
    PROCESSING_PAYMENT    = "processing_payment"
    COMPLETED             = "completed"
    CANCELLED             = "cancelled"


@dataclass
class PassengerDetail:
    name:   Optional[str] = None
    age:    Optional[int] = None
    gender: Optional[str] = None
    phone:  Optional[str] = None
    email:  Optional[str] = None

    def is_complete(self) -> bool:
        return all([self.name, self.age, self.gender, self.phone, self.email])

    def next_missing_field(self) -> Optional[str]:
        for f in ("name", "age", "gender", "phone", "email"):
            if not getattr(self, f):
                return f
        return None


@dataclass
class BookingContext:
    origin:             Optional[str]  = None
    destination:        Optional[str]  = None
    departure_date:     Optional[str]  = None
    passengers:         int            = 1
    trip_type:          str            = "one_way"   # "one_way" | "round_trip"
    cabin_class:        str            = "economy"   # "economy" | "business" | "first"
    # Track whether user EXPLICITLY provided these (vs just being defaults)
    passengers_set:     bool           = False
    trip_type_set:      bool           = False
    cabin_class_set:    bool           = False
    passenger_name:     Optional[str]  = None
    passenger_details:  list           = field(default_factory=list)
    collecting_pax_idx: int            = 0
    # Pax data collected BEFORE flight selection (e.g. user gave all info upfront)
    # Format: [{"name":..,"age":..,"gender":..,"phone":..,"email":..}, ...]
    prefilled_pax_data: list           = field(default_factory=list)
    available_flights:  list           = field(default_factory=list)
    formatted_flights:  list           = field(default_factory=list)
    selected_flight:    Optional[dict] = None
    payment_result:     Optional[dict] = None
    booking_record:     Optional[dict] = None

    def missing_fields(self) -> list:
        out = []
        if not self.origin:         out.append("origin")
        if not self.destination:    out.append("destination")
        if not self.departure_date: out.append("departure_date")
        return out

    def is_complete(self) -> bool:
        return not self.missing_fields()

    def init_passengers(self):
        if not self.passenger_details:
            self.passenger_details  = [PassengerDetail() for _ in range(self.passengers)]
            self.collecting_pax_idx = 0

    def passengers_complete(self) -> bool:
        if not self.passenger_details:
            return False
        return all(p.is_complete() for p in self.passenger_details)

    def current_passenger(self) -> Optional[PassengerDetail]:
        if self.passenger_details and self.collecting_pax_idx < len(self.passenger_details):
            return self.passenger_details[self.collecting_pax_idx]
        return None


@dataclass
class Session:
    session_id:   str            = field(default_factory=lambda: str(uuid.uuid4())[:8].upper())
    user_id:      Optional[int]  = None
    user_name:    Optional[str]  = None
    flow_state:   str            = FlowState.ONBOARDING
    booking_ctx:  BookingContext = field(default_factory=BookingContext)
    chat_history: list           = field(default_factory=list)
    last_booking: Optional[dict] = None

    def add_message(self, role: str, content: str):
        self.chat_history.append({"role": role, "content": content})
        if len(self.chat_history) > 24:
            self.chat_history = self.chat_history[-24:]

    def reset_booking(self):
        self.flow_state  = FlowState.IDLE
        self.booking_ctx = BookingContext()