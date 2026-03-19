"""
Razorpay Test Mode wrapper.
Free test keys at: https://dashboard.razorpay.com → Settings → API Keys
In test mode no real money moves. Use card 4111 1111 1111 1111 for manual testing.
"""

import os
import uuid
from utils.logger import error_log

try:
    import razorpay
    RAZORPAY_AVAILABLE = True
except ImportError:
    RAZORPAY_AVAILABLE = False


def _get_client():
    if not RAZORPAY_AVAILABLE:
        return None
    key_id     = os.getenv("RAZORPAY_KEY_ID", "")
    key_secret = os.getenv("RAZORPAY_KEY_SECRET", "")
    if not key_id or "rzp_test_" not in key_id:
        return None
    return razorpay.Client(auth=(key_id, key_secret))


def create_order(amount_inr: float, receipt_id: str = None) -> dict:
    """
    Create a Razorpay order in test mode.
    amount_inr: amount in Indian Rupees (will be converted to paise).
    Returns:
        {
            "success": bool,
            "order_id": str,
            "amount_inr": float,
            "currency": "INR",
            "receipt": str,
            "error": str | None
        }
    """
    receipt = receipt_id or f"booking_{uuid.uuid4().hex[:8]}"
    amount_paise = int(amount_inr * 100)   # Razorpay expects paise

    client = _get_client()

    if not client:
        # ── Mock order when Razorpay is not configured ─────────────────────
        return {
            "success":    True,
            "order_id":   f"order_test_{uuid.uuid4().hex[:14]}",
            "amount_inr": amount_inr,
            "currency":   "INR",
            "receipt":    receipt,
            "error":      None,
            "_mock":      True,
        }

    try:
        order = client.order.create({
            "amount":          amount_paise,
            "currency":        "INR",
            "receipt":         receipt,
            "payment_capture": 1,
        })
        return {
            "success":    True,
            "order_id":   order["id"],
            "amount_inr": amount_inr,
            "currency":   "INR",
            "receipt":    receipt,
            "error":      None,
        }
    except Exception as e:
        import traceback
        error_log(f"Razorpay create_order failed: {type(e).__name__}: {str(e)}\n{traceback.format_exc()}")
        return {
            "success":  False,
            "order_id": None,
            "error":    f"Razorpay order creation failed: {str(e)}",
        }


def simulate_payment(order_id: str) -> dict:
    """
    Simulate a successful test payment.
    In a real deployment this would be triggered by the Razorpay webhook/callback.
    Returns a fake payment_id in the format Razorpay uses (pay_XXXXXXXXXXXXXXXX).
    """
    payment_id = f"pay_test_{uuid.uuid4().hex[:14]}"
    return {
        "success":    True,
        "payment_id": payment_id,
        "order_id":   order_id,
        "status":     "captured",
        "method":     "card",
        "card_last4": "1111",
        "error":      None,
    }


def verify_payment(order_id: str, payment_id: str, signature: str = "") -> dict:
    """
    Verify Razorpay payment signature.
    In test mode we skip actual HMAC verification.
    """
    client = _get_client()

    if not client or not signature:
        # Auto-approve in prototype / mock mode
        return {"success": True, "verified": True, "error": None}

    try:
        params = {
            "razorpay_order_id":   order_id,
            "razorpay_payment_id": payment_id,
            "razorpay_signature":  signature,
        }
        client.utility.verify_payment_signature(params)
        return {"success": True, "verified": True, "error": None}
    except Exception as e:
        import traceback
        error_log(f"Razorpay verify_payment failed: {type(e).__name__}: {str(e)}\n{traceback.format_exc()}")
        return {"success": False, "verified": False, "error": str(e)}