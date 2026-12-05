"""Welcome, mock eLitmus IdP, OIDC-style callback, logout."""
import secrets

from flask import Blueprint, abort, current_app, flash, g, make_response, redirect, render_template, request, session, url_for

from ..extensions import db
from ..models import RateLimit, User, utcnow
from ..security import audit, client_key, login_user, logout_user, rate_limited, safe_next
from ..services import elitmus

bp = Blueprint("auth", __name__)


@bp.get("/")
def welcome():
    if g.user:
        return redirect(url_for("discover.today") if g.user.onboarded else url_for("onboarding.resume"))
    show_intro = not request.cookies.get("cv_intro_seen")
    resp = make_response(render_template("auth/welcome.html", show_intro=show_intro))
    if show_intro:   # first visit only: show the "how the demo works" card once
        resp.set_cookie("cv_intro_seen", "1", max_age=60 * 60 * 24 * 365, httponly=True, samesite="Lax",
                        secure=current_app.config.get("SESSION_COOKIE_SECURE", False))
    return resp


@bp.get("/sw.js")
def service_worker():
    # Vercel serves public/sw.js directly; this route covers local runs.
    from flask import send_from_directory
    from ..config import BASE_DIR
    resp = send_from_directory(BASE_DIR / "public", "sw.js", mimetype="application/javascript")
    resp.headers["Cache-Control"] = "no-cache"
    return resp


@bp.get("/auth/elitmus/start")
def start():
    session["oauth_state"] = secrets.token_urlsafe(24)
    session["oauth_next"] = safe_next(request.args.get("next"))
    return redirect(url_for("auth.idp_authorize", client_id="covalent", state=session["oauth_state"],
                            scope=" ".join(elitmus.SCOPES)))


# ---------------- Simulated eLitmus IdP (would live on elitmus.com) ----------------

@bp.route("/mock-elitmus/authorize", methods=["GET", "POST"])
def idp_authorize():
    state = request.values.get("state", "")
    if request.method == "POST":
        if rate_limited(f"idp:{client_key()}", 10, 300):
            abort(429, description="Too many sign-in attempts. Wait five minutes and try again.")
        claims = elitmus.lookup(request.form.get("elitmus_id", ""), request.form.get("password", ""))
        if not claims:
            flash("That eLitmus ID and password don't match. Demo password: covalent-demo", "danger")
            return render_template("auth/idp_login.html", state=state, demo=_demo_accounts()), 401
        session["idp_claims"] = claims
        return render_template("auth/idp_consent.html", state=state, claims=claims, scopes=elitmus.SCOPES)
    return render_template("auth/idp_login.html", state=state, demo=_demo_accounts())


@bp.post("/mock-elitmus/approve")
def idp_approve():
    claims = session.pop("idp_claims", None)
    state = request.form.get("state", "")
    if not claims:
        return redirect(url_for("auth.welcome"))
    if request.form.get("decision") != "allow":
        flash("You cancelled sign-in. Nothing was shared.", "info")
        return redirect(url_for("auth.welcome"))
    return redirect(url_for("auth.callback", code=elitmus.issue_code(claims), state=state))


def _demo_accounts():
    return [
        {"id": "E2200101", "name": "Priya", "note": "Onboarded member · Hyderabad · has matches, a date plan and a scam message"},
        {"id": "E2100417", "name": "Arjun", "note": "Onboarded member · the other side of Priya's match"},
        {"id": "E2300555", "name": "Neha", "note": "New to Covalent · goes through sign-up and onboarding"},
        {"id": "E1900123", "name": "Vikram", "note": "Batch 2019 · shows the launch-batch check"},
        {"id": "STAFF01", "name": "Meera", "note": "Trust & Safety admin · opens the admin console"},
    ]

# ---------------- Covalent's OIDC client side ----------------

@bp.get("/auth/callback")
def callback():
    expected = session.pop("oauth_state", None)
    if not expected or not secrets.compare_digest(expected, request.args.get("state", "")):
        abort(400, description="Sign-in couldn't be verified (state mismatch). Please start again.")
    claims, jti = elitmus.redeem_code(request.args.get("code", ""))
    if not claims:
        abort(400, description="That sign-in link has expired. Please start again.")
    used_key = f"code:{jti}"
    if db.session.get(RateLimit, used_key):
        abort(400, description="That sign-in link was already used.")
    db.session.add(RateLimit(key=used_key, window_start=utcnow(), count=1))

    user = User.query.filter_by(elitmus_id=claims["sub"]).first()
    if user and user.status == "banned":
        db.session.commit()
        abort(403, description="This eLitmus account can't use Covalent. Contact the grievance officer if you think this is a mistake.")
    if not user or not user.is_staff:
        if claims["age"] < 18:
            abort(403, description="Covalent is for adults only.")
        if claims["batch"] not in current_app.config["ALLOWED_BATCHES"]:
            db.session.commit()
            return render_template("auth/not_eligible.html", claims=claims), 403
    if not user:
        user = User(elitmus_id=claims["sub"], name=claims["name"].split()[0], email=claims["email"], age=claims["age"],
                    college=claims["college"], batch=claims["batch"], gender=claims.get("gender", "woman"),
                    interested_in=["man"] if claims.get("gender") == "woman" else ["woman"],
                    messages_first="me" if claims.get("gender") == "woman" else "either")
        db.session.add(user)
        db.session.flush()
        audit("account.created", user.id)
    nxt = session.pop("oauth_next", None)
    login_user(user)
    g.user = user
    audit("auth.login", user.id)
    db.session.commit()
    if user.is_staff:
        return redirect(url_for("admin.moderation"))
    if not user.onboarded:
        return redirect(url_for("onboarding.resume"))
    return redirect(nxt or url_for("discover.today"))


@bp.post("/logout")
def logout():
    logout_user()
    return redirect(url_for("auth.welcome"))
