"""Payments (sandbox). Mirrors a UPI AutoPay / payment-aggregator flow:
create order -> member approves -> webhook-style confirm -> entitlement.

Swap `confirm_sandbox` for a Razorpay order + signature check in production.
RBI e-mandate rules are reflected in the copy: renewal shown up front,
24-hour pre-debit reminder, one-tap cancel.
"""
from datetime import datetime, timedelta

from ..extensions import db
from ..models import Payment, utcnow

PRODUCTS = {
    "weekend": {"label": "Weekend pass", "amount": 49, "autorenew": False,
                "desc": "Plus from Friday 6 pm to Sunday midnight. Doesn't renew."},
    "monthly": {"label": "Plus · monthly", "amount": 249, "autorenew": True, "days": 30,
                "desc": "Renews monthly. Cancel any time."},
    "quarterly": {"label": "Plus · 3 months", "amount": 599, "autorenew": True, "days": 90,
                  "desc": "₹200 a month. Renews every 3 months."},
    "priority_note": {"label": "Priority Note", "amount": 19, "autorenew": False,
                      "desc": "Your like goes to the top of their queue."},
}


def weekend_window(now: datetime):
    """Plus until the coming Sunday 23:59 (or next Sunday if it's already late Sunday)."""
    days_to_sunday = (6 - now.weekday()) % 7
    end = (now + timedelta(days=days_to_sunday)).replace(hour=23, minute=59, second=0, microsecond=0)
    return end if end > now else end + timedelta(days=7)


def create(user, product_key):
    p = PRODUCTS[product_key]
    pay = Payment(user_id=user.id, product=product_key, amount_inr=p["amount"], autorenew=p["autorenew"])
    db.session.add(pay)
    db.session.commit()
    return pay


def confirm_sandbox(pay: Payment, user):
    if pay.status == "paid":
        return pay
    now = utcnow()
    pay.status = "paid"
    p = PRODUCTS[pay.product]
    if pay.product == "weekend":
        until = weekend_window(now)
        user.plus_until = max(user.plus_until or now, until)
    elif "days" in p:
        start = max(user.plus_until or now, now)
        user.plus_until = start + timedelta(days=p["days"])
        pay.renews_at = user.plus_until
    db.session.commit()
    return pay


def active_subscription(user):
    return (Payment.query.filter_by(user_id=user.id, status="paid", autorenew=True, cancelled_at=None)
            .order_by(Payment.created_at.desc()).first())
