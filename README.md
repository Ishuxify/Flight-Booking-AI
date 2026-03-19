# ✈️ FlightBot AI — Prototype

A full-stack AI flight booking chatbot built with Python, Streamlit, GPT-4o,
Amadeus Test API, and Razorpay Test Mode. The complete agent pipeline runs
end-to-end locally with zero production costs.

---

## 🏗️ Architecture

```
User Message
     │
     ▼
Streamlit UI  ──────────────────────────────────────────  (Mock WhatsApp Gateway)
     │
     ▼
Session Manager  (FlowState machine)
     │
     ▼
Intent Detection Agent  (GPT-4o → JSON: intent + entities)
     │
     ├─── book_flight ──────────────────────────────────────────────────┐
     │         │                                                         │
     │         ▼                                                         │
     │    Booking Agent  (Amadeus Test API → 5 flights)                  │
     │         │                                                         │
     │         ▼                                                         │
     │    User selects flight (Streamlit buttons)                        │
     │         │                                                         │
     │         ▼                                                         │
     │    Payment Agent  (Razorpay Test Mode → order + simulate)         │
     │         │                                                         │
     │         ▼                                                         │
     │    Ticket Agent  (PNR → SQLite bookings table)                    │
     │         │                                                         │
     │         ▼                                                         │
     │    Notification Agent  (Streamlit UI + terminal print)            │
     │                                                                   │
     ├─── check_status ────────────────► SQLite lookup by PNR            │
     ├─── cancel_booking ──────────────► SQLite UPDATE status            │
     └─── general_query ───────────────► GPT-4o freeform reply          │
```

---

## 📁 Project Structure

```
flight_booking_bot/
├── app.py                      # Streamlit UI (mock messaging gateway)
├── agents/
│   ├── __init__.py
│   ├── intent_agent.py         # GPT-4o intent + entity extraction
│   ├── router_agent.py         # State machine orchestrator
│   ├── booking_agent.py        # Amadeus flight search + formatting
│   ├── payment_agent.py        # Razorpay order creation + simulation
│   ├── ticket_agent.py         # PNR generation + SQLite storage
│   └── notification_agent.py  # UI + terminal mock notification
├── db/
│   ├── __init__.py
│   ├── database.py             # SQLite auto-setup + CRUD helpers
│   └── models.py               # Re-exports for clean imports
├── utils/
│   ├── __init__.py
│   ├── session.py              # Session dataclass + FlowState enum
│   ├── amadeus_client.py       # Amadeus SDK wrapper + city→IATA map
│   └── razorpay_client.py      # Razorpay order + mock payment
├── .env                        # API keys (NEVER commit this)
├── .gitignore
├── requirements.txt
└── README.md
```

---

## 🚀 Setup & Installation

### Step 1 — Open in VS Code

```bash
# Clone or create the folder
git clone <repo-url> flight_booking_bot
cd flight_booking_bot
code .
```

**Recommended VS Code Extensions:**
- Python (Microsoft)
- Pylance
- GitLens
- REST Client (for manual API testing)

---

### Step 2 — Create virtual environment

```bash
# macOS / Linux
python3 -m venv venv
source venv/bin/activate

# Windows (PowerShell)
python -m venv venv
venv\Scripts\activate
```

You should see `(venv)` in your terminal prompt.

---

### Step 3 — Install dependencies

```bash
pip install -r requirements.txt
```

---

### Step 4 — Get your free API keys

#### 🔑 OpenAI (GPT-4o)
1. Go to https://platform.openai.com/api-keys
2. Click **+ Create new secret key**
3. Copy the key (starts with `sk-`)

#### 🔑 Amadeus Test Environment (FREE — Real flight data, no charges)
1. Go to https://developers.amadeus.com
2. Click **Get started for free** → Sign up
3. Go to **My Self-Service Workspace** → **Create new app**
4. Name it anything (e.g. `FlightBotPrototype`)
5. Copy **API Key** and **API Secret** from the Test credentials section

> The test environment returns real flight schedules and prices but does not
> process actual bookings. Perfect for prototyping.

#### 🔑 Razorpay Test Mode (FREE — No real money)
1. Go to https://dashboard.razorpay.com → Sign up (or log in)
2. Make sure you're in **Test Mode** (toggle in the top-left)
3. Go to **Settings** → **API Keys** → **Generate Test Key**
4. Copy **Key ID** (starts with `rzp_test_`) and **Key Secret**

> Test mode creates real order objects in Razorpay's system but never
> charges any money. All transactions are simulated.

---

### Step 5 — Configure .env

Edit the `.env` file in the project root:

```env
OPENAI_API_KEY=sk-your-real-key-here

AMADEUS_CLIENT_ID=your_amadeus_test_client_id
AMADEUS_CLIENT_SECRET=your_amadeus_test_client_secret

RAZORPAY_KEY_ID=rzp_test_xxxxxxxxxxxx
RAZORPAY_KEY_SECRET=your_razorpay_test_secret
```

> If you skip Amadeus/Razorpay keys, the bot automatically falls back to
> **mock data** so you can still test the full pipeline.

---

### Step 6 — Run the app

```bash
streamlit run app.py
```

Opens automatically at: **http://localhost:8501**

---

## 💬 Using FlightBot

### Conversation flow

| Step | What happens |
|------|-------------|
| 1 | Bot asks for your name → saved to SQLite users table |
| 2 | Type your booking request |
| 3 | Intent agent extracts origin, destination, date, passengers |
| 4 | If info is incomplete, bot asks follow-up questions |
| 5 | Amadeus API returns 5 real flights (or mock data) |
| 6 | Click a flight button to select it |
| 7 | Bot shows selected flight and asks for confirmation |
| 8 | Type `confirm` → Razorpay order created → payment simulated |
| 9 | Ticket generated with PNR → saved to SQLite |
| 10 | Booking confirmation shown in UI + printed to terminal |

### Sample messages to try

```
Book a flight from Delhi to Mumbai on 15th April for 2 passengers
Book DEL to BOM on 2025-04-15 for 1 adult
I want to fly from Bangalore to Hyderabad next week
Check booking PNR BK7X2Q
Cancel my booking ABC123
What airlines fly from Mumbai to Dubai?
```

### After selecting a flight

Type `confirm` to proceed with payment, or `cancel` to go back.

---

## 🗄️ Database

SQLite database auto-created at `db/flight_bookings.db`.

**Inspect from terminal:**
```bash
sqlite3 db/flight_bookings.db

# View tables
.tables

# View all bookings
SELECT pnr, origin, destination, airline, departure_date,
       amount_paid, status FROM bookings;

# View users
SELECT * FROM users;

# Exit
.quit
```

---

## 💳 Razorpay Test Card

For manual payment form testing (if you build a Razorpay Checkout UI):

| Field | Value |
|-------|-------|
| Card Number | `4111 1111 1111 1111` |
| Expiry | Any future date (e.g. 12/27) |
| CVV | Any 3 digits |
| OTP | `1234` (Razorpay test OTP) |

> In this prototype, payment is **auto-simulated** — no card entry needed.

---

## 🔌 API Status Indicators

The sidebar shows live API status:

| Indicator | Meaning |
|-----------|---------|
| ● Live | API keys configured and valid |
| ○ Mock | Keys missing — using demo data |

The bot works fully with all indicators showing Mock — just without real
flight data and real Razorpay order IDs.

---

## 🤖 Agent Reference

| Agent | File | Model/API |
|-------|------|-----------|
| Intent Detection | `intent_agent.py` | GPT-4o (JSON mode) |
| Router / Orchestrator | `router_agent.py` | State machine + GPT-4o |
| Flight Search | `booking_agent.py` | Amadeus Test API |
| Payment | `payment_agent.py` | Razorpay Test Mode |
| Ticket Generation | `ticket_agent.py` | SQLite |
| Notification | `notification_agent.py` | Streamlit UI |

---

## 🔧 Conversation States

```
ONBOARDING → IDLE → COLLECTING_INFO → SHOWING_FLIGHTS
                                              │
                                    AWAITING_CONFIRMATION
                                              │
                                    PROCESSING_PAYMENT
                                              │
                                           COMPLETED
```

---

## 🚢 Production Migration Guide

Swap these components one at a time when you're ready to go live:

### 1. Messaging Gateway
| | Detail |
|-|--------|
| **Prototype** | Streamlit local UI |
| **Production** | Twilio WhatsApp Business API |
| **How** | Build `FastAPI POST /webhook`, register URL in Twilio console |
| **Install** | `pip install fastapi uvicorn twilio` |

### 2. Flight Search
| | Detail |
|-|--------|
| **Prototype** | Amadeus TEST environment |
| **Production** | Amadeus PRODUCTION (same SDK, live credentials) |
| **Alternative** | Kiwi Tequila API (https://tequila.kiwi.com) — strong on Indian routes |
| **Change** | Update `.env` with production `AMADEUS_CLIENT_ID` + `SECRET` |

### 3. Payments
| | Detail |
|-|--------|
| **Prototype** | Razorpay TEST (`rzp_test_` keys) |
| **Production** | Razorpay LIVE (`rzp_live_` keys) — identical SDK |
| **Change** | Swap key pair in `.env`; add webhook verification |

### 4. Notifications
| | Detail |
|-|--------|
| **Prototype** | Streamlit UI + terminal print |
| **Production** | Twilio `send_message()` for WhatsApp; SendGrid for email |
| **Install** | `pip install sendgrid` |
| **Free tier** | SendGrid: 100 emails/day free |

### 5. Database
| | Detail |
|-|--------|
| **Prototype** | SQLite local file |
| **Production** | PostgreSQL on Railway (free tier) or Supabase |
| **Change** | Replace `sqlite3` with `psycopg2` or SQLAlchemy |

### 6. Deployment
| | Detail |
|-|--------|
| **Prototype** | `localhost:8501` |
| **Production** | Railway.app, Render.com, or AWS EC2 t2.micro |
| **Why Railway** | Free tier, auto-deploys from GitHub, gives public URL for Twilio webhook |

---

## 📄 License

MIT — free to use and modify for educational and commercial purposes.
