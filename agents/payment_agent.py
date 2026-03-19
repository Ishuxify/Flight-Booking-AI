"""
Payment Agent — with terminal logging.
"""

import uuid
from utils.razorpay_client import create_order, simulate_payment
from utils.session import Session, FlowState
from utils.logger import payment_log, error_log


def process_payment(session: Session) -> tuple:
    flight = session.booking_ctx.selected_flight
    if not flight:
        error_log("No flight selected for payment")
        return False, "❌ Koi flight select nahi ki. Dobara try karein."

    amount  = flight["total_price"]
    receipt = f"booking_{uuid.uuid4().hex[:8]}"

    payment_log(f"Creating order | Amount: ₹{amount:,.0f} | Receipt: {receipt}")

    order_res = create_order(amount_inr=amount, receipt_id=receipt)
    if not order_res["success"]:
        error_log(f"Order creation failed: {order_res['error']}")
        return False, f"❌ Payment order fail ho gaya: {order_res['error']}"

    order_id = order_res["order_id"]
    is_mock  = order_res.get("_mock", False)
    payment_log(f"Order created: {order_id} | Mode: {'MOCK' if is_mock else 'RAZORPAY TEST'}")

    pay_res = simulate_payment(order_id)
    if not pay_res["success"]:
        error_log(f"Payment simulation failed: {pay_res['error']}")
        session.flow_state = FlowState.AWAITING_CONFIRM
        return False, f"❌ Payment fail ho gaya: {pay_res['error']}"

    payment_log(f"✅ Payment captured | Payment ID: {pay_res['payment_id']} | Amount: ₹{amount:,.0f}")

    session.booking_ctx.payment_result = {
        "order_id":   order_id,
        "payment_id": pay_res["payment_id"],
        "amount_inr": amount,
        "status":     "captured",
        "_mock":      is_mock,
    }
    session.flow_state = FlowState.PROCESSING_PAYMENT

    mode = "_(mock)_" if is_mock else "_(Razorpay test)_"
    msg = (
        f"💳 **Payment Successful!** {mode}\n\n"
        f"• Order ID  : `{order_id}`\n"
        f"• Payment ID: `{pay_res['payment_id']}`\n"
        f"• Amount    : ₹{amount:,.0f}\n\n"
        f"🎫 Ticket generate ho raha hai..."
    )
    return True, msg