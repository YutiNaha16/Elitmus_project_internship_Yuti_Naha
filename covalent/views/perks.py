"""Perks wallet, events and clubs, Covalent Plus checkout (sandbox)."""
from datetime import timedelta

from flask import Blueprint, abort, flash, g, redirect, render_template, request, url_for
from sqlalchemy import or_

from ..extensions import db
from ..models import Booking, DatePlan, Event, Match, Payment, Perk, PerkCode, utcnow
from ..security import audit, login_required, rate_limited
from ..services import payments

bp = Blueprint("perks", __name__)


def has_confirmed_date(user):
    now = utcnow()
    mids = [m.id for m in Match.query.filter(or_(Match.a_id == user.id, Match.b_id == user.id))]
    if not mids:
        return False
    return DatePlan.query.filter(DatePlan.match_id.in_(mids), DatePlan.status == "accepted",
                                 DatePlan.when > now - timedelta(days=1), DatePlan.when < now + timedelta(days=7)).first() is not None


def perk_state(perk, user, dated):
    if perk.status != "live":
        return "soon"
    if perk.plus_only and not user.is_plus:
        return "plus"
    if perk.requires_date and not dated:
        return "needs_date"
    return "open"


@bp.get("/perks")
@login_required
def wallet():
    me = g.user
    cat = request.args.get("c", "all")
    q = Perk.query.filter(Perk.status != "draft")
    if cat in ("dates", "events", "safety"):
        q = q.filter_by(category=cat)
    dated = has_confirmed_date(me)
    month_start = utcnow().replace(day=1, hour=0, minute=0, second=0, microsecond=0)
    mine = PerkCode.query.filter(PerkCode.user_id == me.id, PerkCode.created_at >= month_start).all()
    codes = {c.perk_id: c for c in mine}
    saved = sum(c.perk.value_inr for c in mine)
    rows = [{"perk": p, "state": perk_state(p, me, dated), "code": codes.get(p.id)} for p in q.all()]
    event = Event.query.filter(Event.city == me.city, Event.starts_at > utcnow()).order_by(Event.starts_at).first()
    return render_template("app/perks.html", rows=rows, cat=cat, saved=saved, event=event, dated=dated)


@bp.post("/perks/<int:perk_id>/code")
@login_required
def get_code(perk_id):
    me = g.user
    perk = db.session.get(Perk, perk_id)
    if not perk or perk.status != "live":
        abort(404)
    state = perk_state(perk, me, has_confirmed_date(me))
    if state == "plus":
        flash("This perk is for Plus members.", "warn"); return redirect(url_for("perks.plus"))
    if state == "needs_date":
        flash("This perk unlocks when you and a match both accept a date plan.", "info")
        return redirect(url_for("perks.wallet"))
    if rate_limited(f"perk:{me.id}", 10, 3600):
        abort(429, description="Too many code requests. Try again later.")
    month_start = utcnow().replace(day=1, hour=0, minute=0, second=0, microsecond=0)
    used = PerkCode.query.filter(PerkCode.user_id == me.id, PerkCode.perk_id == perk.id, PerkCode.created_at >= month_start).count()
    if used >= perk.monthly_cap:
        flash(f"You've used this perk {perk.monthly_cap} times this month. It resets on the 1st.", "warn")
        return redirect(url_for("perks.wallet"))
    code = PerkCode(perk_id=perk.id, user_id=me.id)   # random, single-use, no personal data
    db.session.add(code)
    audit("perk.code", str(perk.id))
    db.session.commit()
    flash(f"Your code: {code.code}. Show it at the venue. The partner sees only the code.", "ok")
    return redirect(url_for("perks.wallet"))


@bp.get("/events")
@login_required
def events():
    me = g.user
    kind = request.args.get("k", "all")
    q = Event.query.filter(Event.city == me.city, Event.starts_at > utcnow())
    if kind in ("premiere", "mixer", "club", "double"):
        q = q.filter_by(kind=kind)
    evs = q.order_by(Event.starts_at).all()
    booked = {b.event_id for b in Booking.query.filter_by(user_id=me.id)}
    counts = {e.id: Booking.query.filter_by(event_id=e.id).count() for e in evs}
    return render_template("app/events.html", events=evs, booked=booked, counts=counts, kind=kind)


@bp.post("/events/<int:eid>/book")
@login_required
def book(eid):
    e = db.session.get(Event, eid)
    if not e or e.city != g.user.city:
        abort(404)
    if Booking.query.filter_by(event_id=eid).count() >= e.capacity:
        flash("This event is full. We'll tell you if a spot opens up.", "warn")
    elif not Booking.query.filter_by(event_id=eid, user_id=g.user.id).first():
        db.session.add(Booking(event_id=eid, user_id=g.user.id))
        db.session.commit()
        flash(f"You're in for {e.title}." + (f" Pay ₹{e.price_inr} at entry (demo)." if e.price_inr else ""), "ok")
    return redirect(url_for("perks.events"))


# ------------------------------------------------------------------ Plus

@bp.get("/plus")
@login_required
def plus():
    return render_template("app/plus.html", products=payments.PRODUCTS, sub=payments.active_subscription(g.user))


@bp.post("/checkout")
@login_required
def checkout():
    key = request.form.get("plan")
    if key not in ("weekend", "monthly", "quarterly"):
        flash("Choose a plan.", "danger"); return redirect(url_for("perks.plus"))
    pay = payments.create(g.user, key)
    return redirect(url_for("perks.pay", pid=pay.id))


@bp.route("/checkout/<pid>", methods=["GET", "POST"])
@login_required
def pay(pid):
    p = db.session.get(Payment, pid)
    if not p or p.user_id != g.user.id:
        abort(404)
    prod = payments.PRODUCTS[p.product]
    if request.method == "POST":
        if request.form.get("result") == "approve":
            payments.confirm_sandbox(p, g.user)
            audit("payment.paid", p.id, p.product)
            db.session.commit()
            flash(f"Payment received. Covalent Plus is active until {g.user.plus_until + timedelta(hours=5, minutes=30):%d %b}.", "ok")
            return redirect(url_for("account.me"))
        p.status = "failed"; db.session.commit()
        flash("Payment cancelled. You weren't charged.", "info")
        return redirect(url_for("perks.plus"))
    renews = utcnow() + timedelta(days=prod.get("days", 0)) if prod["autorenew"] else None
    return render_template("app/checkout.html", p=p, prod=prod, renews=renews)


@bp.post("/subscription/cancel")
@login_required
def cancel():
    sub = payments.active_subscription(g.user)
    if sub:
        sub.cancelled_at = utcnow()
        sub.autorenew = False
        audit("payment.cancelled", sub.id)
        db.session.commit()
        flash("Auto-renew is off. You keep Plus until the end of the period you paid for.", "ok")
    return redirect(url_for("account.me"))
