"""Trust & Safety / Ops console: moderation queue, partners & perks, city launches, audit log."""
from datetime import timedelta

from flask import Blueprint, abort, flash, g, redirect, render_template, request, url_for
from sqlalchemy import func

from ..extensions import db
from ..models import SEVERITY_RANK, AuditLog, City, Match, Message, Perk, PerkCode, Report, User, utcnow
from ..security import audit, staff_required

bp = Blueprint("admin", __name__, url_prefix="/admin")


def _open_reports():
    rows = Report.query.filter(Report.status.in_(["new", "in_review"])).all()
    rows.sort(key=lambda r: (SEVERITY_RANK.get(r.severity, 9), r.created_at))
    return rows


@bp.get("/")
@staff_required
def home():
    return redirect(url_for("admin.moderation"))


@bp.get("/moderation")
@staff_required
def moderation():
    reports = _open_reports()
    now = utcnow()
    case = db.session.get(Report, request.args.get("case", type=int)) if request.args.get("case") else (reports[0] if reports else None)
    ctx = {}
    if case:
        u = case.reported
        ctx["subject"] = u
        ctx["history"] = Report.query.filter(Report.reported_id == u.id, Report.id != case.id).count()
        ctx["matches_48h"] = Match.query.filter(((Match.a_id == u.id) | (Match.b_id == u.id)),
                                                Match.created_at > now - timedelta(hours=48)).count()
        flagged = None
        if case.match_id:
            flagged = Message.query.filter(Message.match_id == case.match_id, Message.sender_id == u.id).order_by(Message.id.desc()).first()
        ctx["flagged"] = flagged
        if case.status == "new":
            case.status = "in_review"
            audit("report.opened", str(case.id))
            db.session.commit()
    closed_24h = Report.query.filter(Report.closed_at > now - timedelta(hours=24)).all()
    times = sorted((r.closed_at - r.created_at).total_seconds() for r in closed_24h if r.severity in ("Critical", "High"))
    median = times[len(times) // 2] if times else None
    overdue_ncii = sum(1 for r in reports if r.reason == "ncii" and (now - r.created_at) > timedelta(hours=24))
    return render_template("admin/moderation.html", reports=reports, case=case, now=now, median=median,
                           overdue_ncii=overdue_ncii, **ctx)


@bp.post("/reports/<int:rid>/action")
@staff_required
def act(rid):
    r = db.session.get(Report, rid)
    if not r:
        abort(404)
    action = request.form.get("action")
    u = r.reported
    if action == "warn":
        msg = f"{u.name} warned."
    elif action == "restrict":
        u.status, u.restricted_until = "restricted", utcnow() + timedelta(days=7)
        msg = f"{u.name} restricted for 7 days."
    elif action == "ban":
        u.status = "banned"
        u.session_version += 1          # signs them out everywhere immediately
        msg = f"{u.name} banned and signed out. Their eLitmus identity is linked, so a new account is refused."
    elif action == "dismiss":
        msg = "Report dismissed."
    else:
        abort(400)
    for same in Report.query.filter(Report.reported_id == u.id, Report.status.in_(["new", "in_review"])):
        if action != "dismiss" or same.id == r.id:
            same.status = "dismissed" if action == "dismiss" else "actioned"
            same.action, same.closed_at = action, utcnow()
    audit(f"moderation.{action}", u.id, f"report {r.id}")
    db.session.commit()
    flash(msg, "ok")
    return redirect(url_for("admin.moderation"))


@bp.get("/partners")
@staff_required
def partners():
    perks = Perk.query.order_by(Perk.id).all()
    stats = {}
    month_start = utcnow().replace(day=1, hour=0, minute=0, second=0, microsecond=0)
    for p in perks:
        issued = PerkCode.query.filter_by(perk_id=p.id).count()
        redeemed = PerkCode.query.filter_by(perk_id=p.id, redeemed=True).count()
        stats[p.id] = {"issued": issued, "redeemed": redeemed, "rate": f"{redeemed * 100 // issued}%" if issued else "—"}
    month_codes = PerkCode.query.filter(PerkCode.created_at >= month_start).count()
    return render_template("admin/partners.html", perks=perks, stats=stats, month_codes=month_codes)


@bp.post("/partners/<int:pid>/status")
@staff_required
def partner_status(pid):
    p = db.session.get(Perk, pid)
    if not p:
        abort(404)
    new = request.form.get("status")
    if new in ("live", "review", "draft"):
        p.status = new
        audit("perk.status", str(pid), new)
        db.session.commit()
        flash(f"{p.partner} is now {new}.", "ok")
    return redirect(url_for("admin.partners"))


@bp.get("/cities")
@staff_required
def cities():
    rows = []
    for c in City.query.order_by(City.id).all():
        total = User.query.filter_by(city=c.name, role="member").count()
        women = User.query.filter_by(city=c.name, role="member", gender="woman").count()
        pct = round(women * 100 / total) if total else 0
        moving = User.query.filter_by(moving_city=c.name).count()
        rows.append({"c": c, "total": total, "women": pct, "moving": moving})
    return render_template("admin/cities.html", rows=rows)


@bp.post("/cities/<int:cid>/wave")
@staff_required
def admit_wave(cid):
    c = db.session.get(City, cid)
    if not c:
        abort(404)
    audit("city.wave", c.name)
    db.session.commit()
    flash(f"Next balanced wave queued for {c.name}. Invites go out at 7 pm.", "ok")
    return redirect(url_for("admin.cities"))


@bp.post("/demo/reset")
@staff_required
def reset_demo():
    """Admin-only: wipe every row and reload the fictional demo data (only when SEED_DEMO=1)."""
    from flask import current_app
    from ..security import logout_user
    from ..seed import seed
    if g.user.role != "admin" or not current_app.config.get("SEED_DEMO"):
        abort(403)
    for table in reversed(db.metadata.sorted_tables):   # delete rows, keep tables (no schema changes)
        db.session.execute(table.delete())
    db.session.commit()
    seed()
    logout_user()
    flash("Demo data reset. Sign in again to start a fresh demo.", "ok")
    return redirect(url_for("auth.welcome"))


@bp.get("/audit")
@staff_required
def audit_log():
    if g.user.role != "admin":
        abort(403)
    rows = AuditLog.query.order_by(AuditLog.id.desc()).limit(200).all()
    return render_template("admin/audit.html", rows=rows)
