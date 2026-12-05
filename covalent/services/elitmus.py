"""Simulated eLitmus identity provider (OIDC-style authorization-code flow).

In production eLitmus would run the real IdP; Covalent would only hold the
client side (`/auth/elitmus/start` and `/auth/callback`). The claims below are
exactly what Covalent asks for: name, verified email, over-18 flag, college,
batch. No pH score, no test history, no recruiter data.
"""
import secrets

from flask import current_app
from itsdangerous import BadSignature, SignatureExpired, URLSafeTimedSerializer

DEMO_PASSWORD = "covalent-demo"
SCOPES = ["name", "email_verified", "age_over_18", "college", "batch"]

# Records that exist only "at eLitmus" (not yet on Covalent) — use them to try sign-up.
CANDIDATES = {
    "E2300555": {"name": "Neha Sharma", "email": "neha.s@example.com", "age": 23, "college": "RV College of Engineering",
                 "batch": 2023, "gender": "woman"},
    "E2000911": {"name": "Rahul Menon", "email": "rahul.m@example.com", "age": 27, "college": "NIT Calicut",
                 "batch": 2020, "gender": "man"},
    "E1900123": {"name": "Vikram Rao", "email": "vikram.r@example.com", "age": 29, "college": "JNTU Hyderabad",
                 "batch": 2019, "gender": "man"},  # outside launch batches -> politely refused
}


def _serializer():
    return URLSafeTimedSerializer(current_app.config["SECRET_KEY"], salt="mock-elitmus-code")


def lookup(elitmus_id: str, password: str):
    """Authenticate at the (mock) IdP. Returns claims or None."""
    from ..models import User
    if password != DEMO_PASSWORD:
        return None
    eid = (elitmus_id or "").strip().upper()
    if eid in CANDIDATES:
        return {"sub": eid, **CANDIDATES[eid]}
    u = User.query.filter_by(elitmus_id=eid, is_demo=True).first()
    if u:
        return {"sub": u.elitmus_id, "name": u.name, "email": u.email, "age": u.age,
                "college": u.college, "batch": u.batch, "gender": u.gender}
    return None


def issue_code(claims: dict) -> str:
    """Short-lived, single-use authorization code (signed; jti checked on redemption)."""
    return _serializer().dumps({"c": claims, "jti": secrets.token_hex(8)})


def redeem_code(code: str, max_age=120):
    try:
        data = _serializer().loads(code, max_age=max_age)
    except (BadSignature, SignatureExpired):
        return None, None
    return data["c"], data["jti"]
