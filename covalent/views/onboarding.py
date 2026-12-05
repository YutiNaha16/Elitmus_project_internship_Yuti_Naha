"""Onboarding: consent → selfie check → basics → intent → real-life fit → privacy."""
from flask import Blueprint, abort, flash, g, redirect, render_template, request, url_for

from ..extensions import db
from ..models import INTENTS, Consent, utcnow
from ..security import audit
from ..services.location import CITY_AREAS, LIVE_CITIES, snap
from ..services.safety import contains_contact_info

bp = Blueprint("onboarding", __name__, url_prefix="/start")

STEPS = ["consent", "verify", "basics", "intent", "values", "privacy"]
OPTIONAL_PURPOSES = {
    "personalise": ("Better recommendations", "Learn from who you like and chat with."),
    "perks": ("Perks and event invites", "Offers from partner venues. Partners never see your data."),
    "research": ("Product research", "Anonymous surveys to improve Covalent."),
}
PROMPT_CHOICES = ["A perfect Sunday looks like", "I'm looking for someone who", "My most controversial opinion",
                  "Two truths and a lie", "The way to win me over is", "I geek out on"]
LANGS = ["English", "Hindi", "Telugu", "Kannada", "Tamil", "Malayalam", "Bengali", "Marathi", "Gujarati", "Punjabi"]
AVAIL = ["Weekday evenings", "Weekends", "Late nights", "Rotational shifts"]
LIFE = ["Vegetarian", "Non-vegetarian", "Doesn't smoke", "Smokes", "Drinks socially", "Doesn't drink",
        "Gym regular", "Wants kids someday"]
DEALBREAKERS = ["Smoking", "Different intent"]
JOB_TYPES = ["Product company", "IT services", "Startup", "Consulting", "Bank", "Fintech", "Government", "Other"]


def _require_login():
    if g.user is None:
        return redirect(url_for("auth.welcome"))
    return None


def _ctx(step, **kw):
    return dict(step=STEPS.index(step) + 1, total=len(STEPS), **kw)


def _advance(current):
    i = STEPS.index(current)
    g.user.onboarding_step = STEPS[i + 1] if i + 1 < len(STEPS) else "done"
    db.session.commit()
    if g.user.onboarding_step == "done":
        audit("onboarding.done", g.user.id); db.session.commit()
        flash("You're all set. Here are today's picks.", "ok")
        return redirect(url_for("discover.today"))
    return redirect(url_for(f"onboarding.{g.user.onboarding_step}"))


def _guard(step):
    r = _require_login()
    if r:
        return r
    if g.user.onboarded:
        return None  # members may revisit steps from settings
    if STEPS.index(step) > STEPS.index(g.user.onboarding_step):
        return redirect(url_for(f"onboarding.{g.user.onboarding_step}"))
    return None


@bp.get("/")
def resume():
    r = _require_login()
    if r:
        return r
    if g.user.onboarded:
        return redirect(url_for("discover.today"))
    return redirect(url_for(f"onboarding.{g.user.onboarding_step}"))


@bp.route("/consent", methods=["GET", "POST"])
def consent():
    if (r := _guard("consent")):
        return r
    if request.method == "POST":
        for p in ("profile", "safety"):
            db.session.add(Consent(user_id=g.user.id, purpose=p, granted=True))
        for p in OPTIONAL_PURPOSES:
            db.session.add(Consent(user_id=g.user.id, purpose=p, granted=request.form.get(p) == "on"))
        audit("consent.recorded", g.user.id, ",".join(p for p in OPTIONAL_PURPOSES if request.form.get(p) == "on"))
        return _advance("consent")
    return render_template("onboarding/consent.html", **_ctx("consent", purposes=OPTIONAL_PURPOSES))


@bp.route("/verify", methods=["GET", "POST"])
def verify():
    if (r := _guard("verify")):
        return r
    if request.method == "POST":
        # Simulated liveness: a real vendor returns a signed pass/fail. We store only the result.
        g.user.liveness_verified = True
        audit("verify.liveness_pass", g.user.id)
        return _advance("verify")
    return render_template("onboarding/verify.html", **_ctx("verify"))


@bp.route("/basics", methods=["GET", "POST"])
def basics():
    if (r := _guard("basics")):
        return r
    u = g.user
    errors = {}
    if request.method == "POST":
        f = request.form
        city, area = f.get("city"), f.get("area")
        if city not in CITY_AREAS or area not in CITY_AREAS.get(city, {}):
            errors["area"] = "Choose your city and area."
        interested = [x for x in f.getlist("interested_in") if x in ("woman", "man", "nonbinary")]
        if not interested:
            errors["interested_in"] = "Choose who you'd like to meet."
        prompts = []
        for i in range(2):
            q, a = f.get(f"q{i}"), (f.get(f"a{i}") or "").strip()
            if q in PROMPT_CHOICES and a:
                if contains_contact_info(a):
                    errors[f"a{i}"] = "Remove phone numbers, emails or social handles. Share them in chat when you're ready."
                prompts.append({"q": q, "a": a[:140]})
        if len(prompts) < 2 and not errors.get("a0") and not errors.get("a1"):
            errors["a1"] = "Answer both prompts. They're how people start a conversation with you."
        job = (f.get("job_title") or "").strip()[:80]
        if contains_contact_info(job):
            errors["job_title"] = "Remove contact details from your job title."
        if not errors:
            u.city, u.area = city, area
            u.grid_x, u.grid_y = snap(city, area)
            u.gender = f.get("gender") if f.get("gender") in ("woman", "man", "nonbinary") else u.gender
            u.interested_in = interested
            u.job_title, u.company_type = job or None, f.get("company_type") if f.get("company_type") in JOB_TYPES else None
            u.prompts = prompts
            return _advance("basics")
    return render_template("onboarding/basics.html", **_ctx("basics", areas=CITY_AREAS, live=LIVE_CITIES,
                           prompts=PROMPT_CHOICES, job_types=JOB_TYPES, errors=errors, form=request.form))


@bp.route("/intent", methods=["GET", "POST"])
def intent():
    if (r := _guard("intent")):
        return r
    u = g.user
    if request.method == "POST":
        choice = request.form.get("intent")
        if choice not in INTENTS:
            flash("Choose what you're looking for.", "danger")
        else:
            if u.onboarded and u.intent != choice and u.intent_changed_at and (utcnow() - u.intent_changed_at).days < 14:
                flash("You can change your intent once every 14 days. This keeps labels honest.", "warn")
                return redirect(url_for("account.me"))
            if u.intent != choice:
                u.intent, u.intent_changed_at = choice, utcnow()
            if u.onboarded:
                db.session.commit(); flash("Intent updated.", "ok")
                return redirect(url_for("account.me"))
            return _advance("intent")
    return render_template("onboarding/intent.html", **_ctx("intent", intents=INTENTS))


@bp.route("/values", methods=["GET", "POST"])
def values():
    if (r := _guard("values")):
        return r
    u = g.user
    if request.method == "POST":
        f = request.form
        u.relocate = f.get("relocate") if f.get("relocate") in ("no", "maybe", "yes") else None
        u.family = f.get("family") if f.get("family") in ("not_yet", "later", "early") else None
        u.availability = [x for x in f.getlist("availability") if x in AVAIL]
        u.languages = [x for x in f.getlist("languages") if x in LANGS] or ["English"]
        u.lifestyle = [x for x in f.getlist("lifestyle") if x in LIFE]
        u.dealbreakers = [x for x in f.getlist("dealbreakers") if x in DEALBREAKERS]
        if u.onboarded:
            db.session.commit(); flash("Saved.", "ok")
            return redirect(url_for("account.me"))
        return _advance("values")
    return render_template("onboarding/values.html", **_ctx("values", langs=LANGS, avail=AVAIL, life=LIFE, dealbreakers=DEALBREAKERS))


@bp.route("/privacy", methods=["GET", "POST"])
def privacy():
    if (r := _guard("privacy")):
        return r
    u = g.user
    if request.method == "POST":
        f = request.form
        u.hide_colleagues = f.get("hide_colleagues") == "on"
        u.blur_photos = f.get("blur_photos") == "on"
        u.incognito = f.get("incognito") == "on" and u.is_plus
        u.verified_only = f.get("verified_only") == "on"
        mf = f.get("messages_first")
        u.messages_first = mf if mf in ("me", "either", "them") else u.messages_first
        audit("privacy.updated", u.id)
        if u.onboarded:
            db.session.commit(); flash("Privacy settings saved.", "ok")
            return redirect(url_for("account.me"))
        return _advance("privacy")
    return render_template("onboarding/privacy.html", **_ctx("privacy"))
