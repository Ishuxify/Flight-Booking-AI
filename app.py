"""
✈️  FlightBot AI — Streamlit Chat Interface
Run with:  streamlit run app.py
"""

import sys
import os
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))

from dotenv import load_dotenv
load_dotenv()

import streamlit as st
from agents.router_agent import route
from utils.session import Session, FlowState

# ── Page config ────────────────────────────────────────────────────────────────
st.set_page_config(
    page_title="FlightBot AI",
    page_icon="✈️",
    layout="wide",
    initial_sidebar_state="expanded",
)

# ── CSS ────────────────────────────────────────────────────────────────────────
st.markdown("""
<style>
@import url('https://fonts.googleapis.com/css2?family=DM+Sans:wght@300;400;500;600&family=Space+Mono:wght@400;700&display=swap');
html, body, [class*="css"] { font-family: 'DM Sans', sans-serif; }

.fb-header {
    display:flex; align-items:center; gap:14px;
    padding:14px 0 18px; border-bottom:1px solid rgba(255,255,255,0.08); margin-bottom:20px;
}
.fb-avatar {
    width:46px; height:46px; border-radius:50%;
    background:linear-gradient(135deg,#1E6FD9,#0EA5E9);
    display:flex; align-items:center; justify-content:center; font-size:22px;
}
.fb-name   { font-size:1.15rem; font-weight:600; color:#F1F5F9; }
.fb-status { font-size:0.75rem; color:#34D399; font-weight:500; }

[data-testid="stSidebar"] { background:#0F172A !important; border-right:1px solid rgba(255,255,255,0.06); }
[data-testid="stSidebar"] * { color:#CBD5E1 !important; }

.info-pill {
    background:#1E293B; border:1px solid rgba(255,255,255,0.07);
    border-radius:10px; padding:10px 14px; margin-bottom:10px; font-size:0.82rem;
}
.info-pill .label { text-transform:uppercase; letter-spacing:0.06em; font-size:0.68rem; color:#64748B !important; margin-bottom:3px; }
.info-pill .value { font-weight:600; color:#E2E8F0 !important; }

.booking-card {
    background:linear-gradient(135deg,#1E3A5F,#1E293B);
    border:1px solid rgba(14,165,233,0.25); border-radius:12px; padding:14px 16px; margin-bottom:12px;
}
.booking-card .pnr  { font-family:'Space Mono',monospace; font-size:1.1rem; font-weight:700; color:#38BDF8 !important; letter-spacing:0.1em; }
.booking-card .route{ font-size:0.88rem; color:#94A3B8 !important; margin-top:4px; }
.status-badge {
    display:inline-block; padding:2px 10px; border-radius:20px; font-size:0.72rem; font-weight:700;
    background:rgba(52,211,153,0.15); color:#34D399 !important; border:1px solid rgba(52,211,153,0.3); margin-top:6px;
}
.status-badge.cancelled { background:rgba(248,113,113,0.15); color:#F87171 !important; border-color:rgba(248,113,113,0.3); }

.stButton > button {
    width:100%; background:#1E3A5F !important; border:1px solid rgba(14,165,233,0.35) !important;
    color:#E2E8F0 !important; border-radius:10px !important; padding:10px 16px !important;
    font-family:'DM Sans',sans-serif !important; font-size:0.88rem !important;
    text-align:left !important; transition:all 0.2s ease !important; margin-bottom:4px !important;
}
.stButton > button:hover { background:#1D4ED8 !important; border-color:#60A5FA !important; }
[data-testid="stChatMessage"] { border-radius:12px !important; }
</style>
""", unsafe_allow_html=True)

# ── Session init ───────────────────────────────────────────────────────────────
if "session"  not in st.session_state: st.session_state.session  = Session()
if "messages" not in st.session_state: st.session_state.messages = []

session: Session = st.session_state.session

STATE_LABELS = {
    FlowState.ONBOARDING:            "🟡 Onboarding",
    FlowState.IDLE:                  "🟢 Idle",
    FlowState.COLLECTING_INFO:       "🟡 Collecting Info",
    FlowState.SHOWING_FLIGHTS:       "🔵 Showing Flights",
    FlowState.COLLECTING_PASSENGERS: "🟣 Collecting Passengers",
    FlowState.AWAITING_CONFIRM:      "🟠 Awaiting Confirm",
    FlowState.PROCESSING_PAYMENT:    "🔴 Processing Payment",
    FlowState.COMPLETED:             "✅ Completed",
    FlowState.CANCELLED:             "❌ Cancelled",
}

def add_msg(role: str, content: str):
    st.session_state.messages.append({"role": role, "content": content})

# ── Sidebar ────────────────────────────────────────────────────────────────────
with st.sidebar:
    st.markdown("""
    <div style="display:flex;align-items:center;gap:10px;padding:16px 0 20px">
        <div style="font-size:2rem">✈️</div>
        <div>
            <div style="font-size:1.1rem;font-weight:700;color:#F1F5F9">FlightBot AI</div>
            <div style="font-size:0.72rem;color:#34D399">● Sky Scrapper + Razorpay</div>
        </div>
    </div>""", unsafe_allow_html=True)
    st.divider()

    st.markdown("**SESSION INFO**")
    c1, c2 = st.columns(2)
    with c1:
        st.markdown(f'<div class="info-pill"><div class="label">Session</div><div class="value">{session.session_id}</div></div>', unsafe_allow_html=True)
    with c2:
        st.markdown(f'<div class="info-pill"><div class="label">User</div><div class="value">{session.user_name or "—"}</div></div>', unsafe_allow_html=True)
    st.markdown(f'<div class="info-pill"><div class="label">Flow State</div><div class="value">{STATE_LABELS.get(session.flow_state, session.flow_state)}</div></div>', unsafe_allow_html=True)

    # Booking context debug panel (helpful during testing)
    ctx = session.booking_ctx
    if ctx.origin or ctx.destination or ctx.departure_date:
        st.markdown("**TRIP CONTEXT**")
        ctx_lines = []
        if ctx.origin:         ctx_lines.append(f"From: **{ctx.origin}**")
        if ctx.destination:    ctx_lines.append(f"To: **{ctx.destination}**")
        if ctx.departure_date: ctx_lines.append(f"Date: **{ctx.departure_date}**")
        ctx_lines.append(f"Pax: **{ctx.passengers}**")
        st.markdown("\n\n".join(ctx_lines))

    st.markdown("**API STATUS**")
    rapidapi_ok = bool(os.getenv("RAPIDAPI_KEY"))
    razorpay_ok = bool(os.getenv("RAZORPAY_KEY_ID") and "rzp_test_" in os.getenv("RAZORPAY_KEY_ID", ""))
    gemini_ok   = bool(os.getenv("GEMINI_API_KEY"))
    groq_ok     = bool(os.getenv("GROQ_API_KEY"))
    openai_ok   = bool(os.getenv("OPENAI_API_KEY") and "sk-" in os.getenv("OPENAI_API_KEY", ""))
    llm_ok      = gemini_ok or groq_ok or openai_ok
    llm_label   = "Gemini Flash" if gemini_ok else "Groq Llama 3" if groq_ok else "OpenAI GPT-4o" if openai_ok else "No LLM!"

    def _s(ok, label):
        c = "#34D399" if ok else "#F87171"
        m = "Live" if ok else "Mock"
        return f'<div style="font-size:0.8rem;margin-bottom:4px"><span style="color:{c}">{"●" if ok else "○"}</span> <span style="color:#CBD5E1">{label}</span> <span style="color:#64748B;font-size:0.72rem">{m}</span></div>'

    st.markdown(_s(llm_ok, llm_label) + _s(rapidapi_ok, "Sky Scrapper") + _s(razorpay_ok, "Razorpay"), unsafe_allow_html=True)
    st.divider()

    st.markdown("**LAST BOOKING**")
    if session.last_booking:
        b = session.last_booking
        bc = "status-badge" if b["status"] == "confirmed" else "status-badge cancelled"
        st.markdown(
            f'<div class="booking-card">'
            f'<div class="pnr">{b["pnr"]}</div>'
            f'<div class="route">{b["flight_number"]} · {b["origin"]} → {b["destination"]}</div>'
            f'<div class="route">📅 {b["departure_date"]} · 👥 {b["passengers"]} pax</div>'
            f'<div class="route">💰 ₹{b["amount_paid"]:,.0f}</div>'
            f'<div class="{bc}">{"✅ CONFIRMED" if b["status"]=="confirmed" else "❌ CANCELLED"}</div>'
            f'</div>', unsafe_allow_html=True)
    else:
        st.caption("No bookings this session.")
    st.divider()

    if st.button("🔄 Reset Session", use_container_width=True):
        st.session_state.session  = Session()
        st.session_state.messages = []
        st.rerun()
    st.caption("Gemini/Groq/OpenAI · Sky Scrapper · Razorpay Test")

# ── Main chat ──────────────────────────────────────────────────────────────────
st.markdown("""
<div class="fb-header">
  <div class="fb-avatar">✈️</div>
  <div><div class="fb-name">FlightBot AI</div><div class="fb-status">● Online</div></div>
</div>""", unsafe_allow_html=True)

if not st.session_state.messages:
    st.info(
        "👋 **Welcome to FlightBot AI!**\n\n"
        "Just say hi or tell me where you want to fly!\n\n"
        "**Example:** _\"Book Delhi to Mumbai on 5th April for 2 people\"_",
        icon="✈️",
    )

# ── Render chat history ────────────────────────────────────────────────────────
for i, msg in enumerate(st.session_state.messages):
    with st.chat_message(msg["role"], avatar="🧑" if msg["role"] == "user" else "✈️"):
        st.markdown(msg["content"])

        # Show flight buttons after the LAST bot message when in SHOWING_FLIGHTS state
        if (msg["role"] == "assistant"
                and i == len(st.session_state.messages) - 1
                and session.flow_state == FlowState.SHOWING_FLIGHTS
                and session.booking_ctx.formatted_flights):

            st.markdown("---\n**Select your flight:**")
            for f in session.booking_ctx.formatted_flights:
                label = (f"✈️ **{f['index']}.** {f['airline']} {f['flight_number']}  |  "
                         f"{f['departure_time']} → {f['arrival_time']}  |  "
                         f"{f['stops']}  |  **₹{f['total_price']:,.0f}**")
                if st.button(label, key=f"btn_hist_{f['index']}_{i}"):
                    sel_msg = f"Select flight {f['index']}"
                    add_msg("user", sel_msg)
                    with st.spinner("Selecting flight..."):
                        reply = route(sel_msg, session)
                    add_msg("assistant", reply)
                    st.rerun()

# ── Chat input ─────────────────────────────────────────────────────────────────
placeholder = "What's your name?" if session.flow_state == FlowState.ONBOARDING else "Type a message..."

if user_input := st.chat_input(placeholder):
    add_msg("user", user_input)

    with st.chat_message("user", avatar="🧑"):
        st.markdown(user_input)

    bot_reply = ""
    with st.chat_message("assistant", avatar="✈️"):
        with st.spinner("Thinking..."):
            try:
                bot_reply = route(user_input, session)
            except Exception as exc:
                import traceback
                bot_reply = f"⚠️ **Error:** `{exc}`\n\nCheck your `.env` API keys and retry."
                error_log(f"Route error: {traceback.format_exc()}")

        st.markdown(bot_reply)

        # Show flight buttons immediately after flight results
        if (session.flow_state == FlowState.SHOWING_FLIGHTS
                and session.booking_ctx.formatted_flights):
            st.markdown("---\n**Select your flight:**")
            msg_idx = len(st.session_state.messages)
            for f in session.booking_ctx.formatted_flights:
                label = (f"✈️ **{f['index']}.** {f['airline']} {f['flight_number']}  |  "
                         f"{f['departure_time']} → {f['arrival_time']}  |  "
                         f"{f['stops']}  |  **₹{f['total_price']:,.0f}**")
                if st.button(label, key=f"btn_new_{f['index']}_{msg_idx}"):
                    add_msg("assistant", bot_reply)          # save flight list first
                    sel_msg = f"Select flight {f['index']}"
                    add_msg("user", sel_msg)
                    with st.spinner("Selecting flight..."):
                        sel_reply = route(sel_msg, session)
                    add_msg("assistant", sel_reply)
                    st.rerun()                               # exits here — no double add

    # Only reached when NO flight button clicked — add assistant reply exactly once
    add_msg("assistant", bot_reply)
    st.rerun()