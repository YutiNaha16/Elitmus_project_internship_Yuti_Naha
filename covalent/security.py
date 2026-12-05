"""Session auth, CSRF, rate limiting, security headers and audit logging."""
import hashlib
import hmac
import secrets
from datetime import timedelta
from functools import wraps

from flask import abort, current_app, flash, g, redirect, request, session, url_for

from .extensions import db
from .models import AuditLog, RateLimit, User, utcnow

# ---------------------------------------------------------------- sessions

def login_user(user: User):
    session.clear()                      # prevent session fixation
    session.permanent = True
    session["uid"] = user.id
    session["sv"] = user.session_version
    session["csrf"] = secrets.token_urlsafe(32)


def logout_user():
    session.clear()


def load_current_user():
    g.user = None
    uid = session.get("uid")
    if not uid:
        return
    user = db.session.get(User, uid)
    # session_version lets us revoke every session (logout everywhere, bans)
    if not user or user.session_version != session.get("sv") or user.status == "banned":
        session.clear()
        return
    g.user = user
    now = utcnow()
    if not user.last_active or now - user.last_active > timedelta(minutes=5):
        user.last_active = now
        db.session.commit()


def login_required(view):
    @wraps(view)
    def wrapped(*args, **kwargs):
        if g.get("user") is None:
            return redirect(url_for("auth.welcome", next=request.path))
        if not g.user.onboarded and not request.endpoint.startswith(("onboarding.", "auth.")):
            return redirect(url_for("onboarding.resume"))
        return view(*args, **kwargs)
    return wrapped


def staff_required(view):
    @wraps(view)
    def wrapped(*args, **kwargs):
        if g.get("user") is None:
            return redirect(url_for("auth.welcome", next=request.path))
        if not g.user.is_staff:
            abort(403)
        return view(*args, **kwargs)
    return wrapped


def active_member_required(view):
    """For actions that restricted members can't take (like, message, plan)."""
    @wraps(view)
    def wrapped(*args, **kwargs):
        u = g.user
        if u and u.status == "restricted" and u.restricted_until and u.restricted_until > utcnow():
            flash("Your account is restricted until "
                  f"{u.restricted_until:%d %b}. You can still read messages and use safety tools.", "warn")
            return redirect(request.referrer or url_for("discover.today"))
        return view(*args, **kwargs)
    return wrapped

def safe_next(target):
    """Only allow same-site relative paths (blocks //evil.com and /\\evil.com open redirects)."""
    if not target or not target.startswith("/") or target.startswith("//") or "\\" in target:
        return None
    return target

# ---------------------------------------------------------------- CSRF

def csrf_token():
    if "csrf" not in session:
        session["csrf"] = secrets.token_urlsafe(32)
    return session["csrf"]


def check_csrf():
    if request.method in ("GET", "HEAD", "OPTIONS"):
        return
    if current_app.config.get("TESTING") and current_app.config.get("CSRF_DISABLED"):
        return
    sent = request.form.get("csrf_token") or request.headers.get("X-CSRF-Token", "")
    expected = session.get("csrf", "")
    if not expected or not hmac.compare_digest(sent, expected):
        abort(400, description="Your session expired. Go back, refresh the page and try again.")

# ---------------------------------------------------------------- rate limits

def rate_limited(key: str, limit: int, window_seconds: int) -> bool:
    """Return True when the caller is over the limit. Counters live in the DB."""
    now = utcnow()
    row = db.session.get(RateLimit, key)
    if row is None or (now - row.window_start).total_seconds() > window_seconds:
        if row is None:
            row = RateLimit(key=key, window_start=now, count=0)
            db.session.add(row)
        else:
            row.window_start, row.count = now, 0
    row.count += 1
    db.session.commit()
    return row.count > limit


def client_key():
    ip = request.headers.get("X-Forwarded-For", request.remote_addr or "").split(",")[0].strip()
    return hashlib.sha256((ip + current_app.config["SECRET_KEY"]).encode()).hexdigest()[:16]

# ---------------------------------------------------------------- audit

def audit(action: str, target: str | None = None, detail: str | None = None):
    actor = g.user.id if g.get("user") else None
    db.session.add(AuditLog(actor_id=actor, action=action, target=target, detail=detail,
                            ip_hash=client_key() if request else None))


def employer_hash(domain: str) -> str:
    key = current_app.config["SECRET_KEY"].encode()
    return hmac.new(key, domain.strip().lower().encode(), hashlib.sha256).hexdigest()

# ---------------------------------------------------------------- headers

CSP = ("default-src 'self'; img-src 'self' data:; style-src 'self' 'unsafe-inline'; "
       "script-src 'self'; connect-src 'self'; frame-ancestors 'none'; base-uri 'self'; form-action 'self'")


def set_security_headers(resp):
    resp.headers.setdefault("Content-Security-Policy", CSP)
    resp.headers["X-Content-Type-Options"] = "nosniff"
    resp.headers["X-Frame-Options"] = "DENY"
    resp.headers["Referrer-Policy"] = "strict-origin-when-cross-origin"
    resp.headers["Permissions-Policy"] = "geolocation=(), camera=(), microphone=(), payment=()"
    resp.headers["Cross-Origin-Opener-Policy"] = "same-origin"
    if current_app.config.get("IS_PRODUCTION"):
        resp.headers["Strict-Transport-Security"] = "max-age=63072000; includeSubDomains"
    if g.get("user") is not None:
        resp.headers["Cache-Control"] = "no-store"
    return resp
