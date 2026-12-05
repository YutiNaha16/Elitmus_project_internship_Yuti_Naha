"""You tab: status, verification, safety settings, privacy dashboard, export, delete."""
import json
import secrets

from flask import Blueprint, Response, abort, flash, g, redirect, render_template, request, session, url_for

from ..extensions import db
from ..models import AuditLog, Consent, Like, Match, Message, Report, TrustedContact, User
from ..security import audit, employer_hash, login_required, logout_user, rate_limited
from ..services import payments
from ..services.location import CITY_AREAS
from .onboarding import OPTIONAL_PURPOSES

bp = Blueprint("account", __name__, url_prefix="/you")

FREE_EMAIL = {"gmail.com", "yahoo.com", "outlook.com", "hotmail.com", "icloud.com", "proton.me", "rediffmail.com", "example.com"}


@bp.get("/")
@login_required
def me():
    return render_template("app/me.html", sub=payments.active_subscription(g.user),
                           contacts=TrustedContact.query.filter_by(user_id=g.user.id).all(),
                           cities=[c for c in CITY_AREAS if c != g.user.city])


@bp.post("/status")
@login_required
def status():
    u = g.user
    field = request.form.get("field")
    if field == "open_this_week":
        u.open_this_week = not u.open_this_week
    elif field == "snoozed":
        u.snoozed = not u.snoozed
        flash("Profile snoozed. You keep your matches and chats." if u.snoozed else "You're visible again.", "ok")
    elif field == "moving_city":
        if not u.is_plus:
            flash("Moving soon is a Plus feature.", "warn"); return redirect(url_for("perks.plus"))
        city = request.form.get("city")
        u.moving_city = city if city in CITY_AREAS and city != u.city else None
        flash(f"You'll also see people in {u.moving_city}." if u.moving_city else "Moving soon turned off.", "ok")
    db.session.commit()
    return redirect(url_for("account.me"))


@bp.route("/work-email", methods=["GET", "POST"])
@login_required
def work_email():
    u = g.user
    demo_code = None
    if request.method == "POST":
        if request.form.get("code"):
            if secrets.compare_digest(request.form["code"].strip(), session.get("work_code", "#")):
                u.work_verified = True
                u.employer_hash = session.pop("work_domain_hash")
                session.pop("work_code", None)
                audit("verify.work_email", u.id)
                db.session.commit()
                flash("Work email verified. People from your company won't see you while 'Hide me from colleagues' is on.", "ok")
                return redirect(url_for("account.me"))
            flash("That code doesn't match. Check it and try again.", "danger")
        else:
            email = (request.form.get("email") or "").strip().lower()
            domain = email.split("@")[-1] if "@" in email else ""
            if not domain or domain in FREE_EMAIL:
                flash("Use your company email, not a personal one.", "danger")
            elif rate_limited(f"workcode:{u.id}", 5, 3600):
                abort(429, description="Too many codes requested. Try again in an hour.")
            else:
                session["work_code"] = f"{secrets.randbelow(10**6):06d}"
                session["work_domain_hash"] = employer_hash(domain)   # we keep only a keyed hash of the domain
                demo_code = session["work_code"]
                flash("We sent a 6-digit code to that address.", "info")
    return render_template("app/work_email.html", demo_code=demo_code, awaiting="work_code" in session)


@bp.post("/contacts")
@login_required
def contacts():
    if request.form.get("remove"):
        TrustedContact.query.filter_by(id=request.form.get("remove", type=int), user_id=g.user.id).delete()
    else:
        name = (request.form.get("name") or "").strip()[:60]
        if name:
            db.session.add(TrustedContact(user_id=g.user.id, name=name, relation=(request.form.get("relation") or "")[:30]))
    db.session.commit()
    return redirect(request.referrer or url_for("account.me"))


@bp.get("/privacy")
@login_required
def privacy():
    latest = {}
    for c in Consent.query.filter_by(user_id=g.user.id).order_by(Consent.id):
        latest[c.purpose] = c.granted
    return render_template("app/privacy_dashboard.html", purposes=OPTIONAL_PURPOSES, latest=latest)


@bp.post("/privacy/consent")
@login_required
def update_consent():
    for p in OPTIONAL_PURPOSES:
        db.session.add(Consent(user_id=g.user.id, purpose=p, granted=request.form.get(p) == "on"))
    audit("consent.updated", g.user.id)
    db.session.commit()
    flash("Your choices are saved.", "ok")
    return redirect(url_for("account.privacy"))


@bp.get("/privacy/export")
@login_required
def export():
    u = g.user
    if rate_limited(f"export:{u.id}", 5, 3600):
        abort(429)
    fields = ["id", "name", "email", "age", "college", "batch", "gender", "interested_in", "city", "area", "job_title",
              "company_type", "intent", "prompts", "languages", "availability", "relocate", "family", "lifestyle",
              "dealbreakers", "liveness_verified", "work_verified", "hide_colleagues", "blur_photos", "incognito",
              "messages_first", "open_this_week", "snoozed", "moving_city", "created_at"]
    data = {"profile": {f: (str(getattr(u, f)) if f == "created_at" else getattr(u, f)) for f in fields}}
    data["consents"] = [{"purpose": c.purpose, "granted": c.granted, "at": str(c.created_at)}
                        for c in Consent.query.filter_by(user_id=u.id)]
    data["likes_sent"] = [{"to": l.to_id, "note": l.note, "at": str(l.created_at)} for l in Like.query.filter_by(from_id=u.id)]
    data["messages_sent"] = [{"match": m.match_id, "body": m.body, "at": str(m.created_at)} for m in Message.query.filter_by(sender_id=u.id)]
    data["reports_made"] = [{"reason": r.reason, "at": str(r.created_at)} for r in Report.query.filter_by(reporter_id=u.id)]
    audit("privacy.export", u.id); db.session.commit()
    return Response(json.dumps(data, indent=2, ensure_ascii=False), mimetype="application/json",
                    headers={"Content-Disposition": "attachment; filename=covalent-my-data.json"})


@bp.route("/delete", methods=["GET", "POST"])
@login_required
def delete():
    u = g.user
    if request.method == "POST":
        if request.form.get("confirm") != "DELETE":
            flash("Type DELETE to confirm.", "danger")
            return redirect(url_for("account.delete"))
        uid = u.id
        # Keep safety reports about this person (legal hold) but drop everything they own.
        Message.query.filter_by(sender_id=uid).delete()
        for m in Match.query.filter((Match.a_id == uid) | (Match.b_id == uid)):
            Message.query.filter_by(match_id=m.id).delete()
            db.session.delete(m)
        db.session.add(AuditLog(actor_id=None, action="account.deleted", target=uid[:6] + "…"))
        db.session.delete(u)
        db.session.commit()
        logout_user()
        flash("Your account and data are deleted. We've kept only what the law requires.", "ok")
        return redirect(url_for("auth.welcome"))
    return render_template("app/delete.html")


@bp.post("/logout-everywhere")
@login_required
def logout_everywhere():
    g.user.session_version += 1
    audit("auth.logout_all", g.user.id)
    db.session.commit()
    logout_user()
    flash("Signed out on every device.", "ok")
    return redirect(url_for("auth.welcome"))
