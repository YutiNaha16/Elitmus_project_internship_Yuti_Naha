"""Plan a date, accept it, Share My Date, check-in timer and SOS."""
import secrets
from datetime import datetime, timedelta

from flask import Blueprint, abort, flash, g, redirect, render_template, request, url_for

from .. import IST
from ..extensions import db
from ..models import DatePlan, Match, TrustedContact, Venue, utcnow
from ..security import active_member_required, audit, login_required
from ..services.safety import contains_contact_info
from .chat import get_match_or_404

bp = Blueprint("dates", __name__)

SLOTS = {"11:00": "11:00 am", "13:00": "1:00 pm", "17:00": "5:00 pm", "19:30": "7:30 pm"}


def _days():
    today_ist = (utcnow() + IST).date()
    return [(today_ist + timedelta(days=i)) for i in range(1, 8)]


@bp.route("/chats/<mid>/plan", methods=["GET", "POST"])
@login_required
@active_member_required
def plan(mid):
    m = get_match_or_404(mid)
    if m.status != "open":
        abort(404)
    me, other = g.user, m.other(g.user.id)
    venues = Venue.query.filter_by(city=me.city, safety_ok=True).all()
    if request.method == "POST":
        f = request.form
        try:
            day = datetime.strptime(f.get("day", ""), "%Y-%m-%d")
            hh, mm = map(int, f.get("slot", "").split(":"))
            when_ist = day.replace(hour=hh, minute=mm)
        except ValueError:
            flash("Choose a day and a time.", "danger")
            return redirect(url_for("dates.plan", mid=mid))
        when = when_ist - IST
        if when <= utcnow():
            flash("Pick a time in the future.", "danger")
            return redirect(url_for("dates.plan", mid=mid))
        venue_id = f.get("venue")
        venue_text = None
        if venue_id == "other":
            venue_text = (f.get("venue_text") or "").strip()[:120]
            if not venue_text or contains_contact_info(venue_text):
                flash("Type the name of a public place (no phone numbers or handles).", "danger")
                return redirect(url_for("dates.plan", mid=mid))
            venue_id = None
        else:
            v = db.session.get(Venue, int(venue_id or 0))
            if not v or v.city != me.city:
                flash("Choose a place from the list or type another public place.", "danger")
                return redirect(url_for("dates.plan", mid=mid))
            venue_id = v.id
        for old in DatePlan.query.filter_by(match_id=m.id, status="proposed"):
            old.status = "declined"
        p = DatePlan(match_id=m.id, proposer_id=me.id, when=when, venue_id=venue_id, venue_text=venue_text)
        db.session.add(p)
        audit("date.proposed", m.id)
        db.session.commit()
        flash(f"Date plan sent. {other.name} can accept or suggest a change.", "ok")
        return redirect(url_for("chat.thread", mid=mid))
    return render_template("app/plan_date.html", m=m, other=other, venues=venues, days=_days(), slots=SLOTS)


def _get_plan(pid) -> DatePlan:
    p = db.session.get(DatePlan, pid)
    if not p:
        abort(404)
    get_match_or_404(p.match_id)
    return p


@bp.post("/dates/<int:pid>/respond")
@login_required
def respond(pid):
    p = _get_plan(pid)
    if p.proposer_id == g.user.id or p.status != "proposed":
        abort(400, description="Only the other person can answer this plan.")
    if request.form.get("decision") == "accept":
        p.status = "accepted"
        audit("date.accepted", p.match_id)
        db.session.commit()
        flash("Date confirmed. Share it with someone you trust.", "ok")
        return redirect(url_for("dates.date_mode", pid=pid))
    p.status = "declined"
    db.session.commit()
    flash("Plan declined. Suggest another time whenever you like.", "info")
    return redirect(url_for("dates.plan", mid=p.match_id))


@bp.get("/dates/<int:pid>")
@login_required
def date_mode(pid):
    p = _get_plan(pid)
    m = db.session.get(Match, p.match_id)
    other = m.other(g.user.id)
    contacts = TrustedContact.query.filter_by(user_id=g.user.id).all()
    seconds_left = int((p.checkin_until - utcnow()).total_seconds()) if p.checkin_until and p.checkin_until > utcnow() else 0
    return render_template("app/date_mode.html", p=p, m=m, other=other, contacts=contacts, seconds_left=seconds_left,
                           share_url=url_for("dates.shared", token=p.share_token, _external=True) if p.share_token else None)


@bp.post("/dates/<int:pid>/share")
@login_required
def share(pid):
    p = _get_plan(pid)
    if p.status != "accepted":
        abort(400, description="You can share a date once it's confirmed.")
    contact = TrustedContact.query.filter_by(id=request.form.get("contact_id", type=int), user_id=g.user.id).first()
    if not contact:
        name = (request.form.get("name") or "").strip()[:60]
        if not name:
            flash("Choose or add a trusted contact.", "danger")
            return redirect(url_for("dates.date_mode", pid=pid))
        contact = TrustedContact(user_id=g.user.id, name=name, relation=(request.form.get("relation") or "")[:30])
        db.session.add(contact)
    p.share_token = p.share_token or secrets.token_urlsafe(24)
    p.shared_with = contact.name
    audit("date.shared", p.match_id)
    db.session.commit()
    flash(f"Link ready for {contact.name}. Send it on any app; it stops working 6 hours after the date.", "ok")
    return redirect(url_for("dates.date_mode", pid=pid))


@bp.post("/dates/<int:pid>/checkin")
@login_required
def checkin(pid):
    p = _get_plan(pid)
    action = request.form.get("action")
    if action == "start":
        p.checkin_until = utcnow() + timedelta(minutes=60)
        flash("Check-in timer started for 60 minutes.", "ok")
    elif action == "extend" and p.checkin_until:
        p.checkin_until = max(p.checkin_until, utcnow()) + timedelta(minutes=30)
        flash("Added 30 minutes.", "ok")
    elif action == "ok":
        p.checkin_until = None
        flash("Glad you're okay. Timer stopped.", "ok")
    db.session.commit()
    return redirect(url_for("dates.date_mode", pid=pid))


@bp.post("/dates/<int:pid>/sos")
@login_required
def sos(pid):
    p = _get_plan(pid)
    audit("safety.sos", p.match_id)
    db.session.commit()
    return render_template("app/sos.html", p=p)


@bp.get("/s/<token>")
def shared(token):
    """Public, read-only page for a trusted contact. No login, minimal data, expires."""
    p = DatePlan.query.filter_by(share_token=token).first()
    if not p or p.status != "accepted" or utcnow() > p.when + timedelta(hours=6):
        return render_template("public/shared_expired.html"), 404
    m = db.session.get(Match, p.match_id)
    return render_template("public/shared_date.html", p=p, a=m.a, b=m.b)
