"""Inbox, chat threads (short polling — Vercel has no WebSockets), reports."""
from datetime import timedelta

from flask import Blueprint, abort, current_app, flash, g, jsonify, redirect, render_template, request, url_for
from sqlalchemy import or_

from ..extensions import db
from ..models import REPORT_REASONS, Block, DatePlan, Match, Message, Report, User, utcnow
from ..security import active_member_required, audit, login_required, rate_limited
from ..services.safety import FLAG_TEXT, nudge_for, scan_message

bp = Blueprint("chat", __name__, url_prefix="/chats")

AUTO_FLAGS = {"money", "investment", "otp"}


def get_match_or_404(mid) -> Match:
    m = db.session.get(Match, mid)
    if not m or not m.has_member(g.user.id):   # object-level authorisation
        abort(404)
    return m


def _refresh_expiry(m: Match):
    if m.status == "open" and m.expires_at and m.expires_at < utcnow():
        m.status = "expired"


def turn_of(m: Match, me_id):
    last = Message.query.filter_by(match_id=m.id).order_by(Message.id.desc()).first()
    if m.status in ("closed", "expired", "blocked"):
        return m.status
    if not last:
        if m.starter_id and m.starter_id != me_id:
            return "theirs"
        return "yours"
    return "theirs" if last.sender_id == me_id else "yours"


def inbox_rows(me):
    rows = []
    q = Match.query.filter(or_(Match.a_id == me.id, Match.b_id == me.id), Match.status != "blocked")
    for m in q.all():
        _refresh_expiry(m)
        last = Message.query.filter_by(match_id=m.id).order_by(Message.id.desc()).first()
        unread = Message.query.filter(Message.match_id == m.id, Message.sender_id != me.id, Message.read_at.is_(None)).count()
        rows.append({"m": m, "other": m.other(me.id), "last": last, "unread": unread, "turn": turn_of(m, me.id),
                     "sort": (last.created_at if last else m.created_at)})
    db.session.commit()
    rows.sort(key=lambda r: r["sort"], reverse=True)
    return rows


@bp.get("/")
@login_required
def inbox():
    rows = inbox_rows(g.user)
    flt = request.args.get("f", "all")
    if flt == "yours":
        rows = [r for r in rows if r["turn"] == "yours"]
    return render_template("app/chats.html", rows=rows, flt=flt, likes_count=_likes_count())


def _likes_count():
    from ..models import Like
    me = g.user
    matched = {x for m in Match.query.filter(or_(Match.a_id == me.id, Match.b_id == me.id)) for x in (m.a_id, m.b_id)}
    blocked = {b.blocker_id for b in Block.query.filter_by(blocked_id=me.id)} | {b.blocked_id for b in Block.query.filter_by(blocker_id=me.id)}
    return sum(1 for l in Like.query.filter_by(to_id=me.id) if l.from_id not in matched and l.from_id not in blocked)


def _serialise(msg: Message, me_id):
    from .. import IST
    return {"id": msg.id, "mine": msg.sender_id == me_id, "body": msg.body,
            "time": (msg.created_at + IST).strftime("%I:%M %p").lstrip("0").lower(),
            "nudge": nudge_for(msg.flags or []) if msg.sender_id != me_id else None}


@bp.get("/<mid>")
@login_required
def thread(mid):
    m = get_match_or_404(mid)
    _refresh_expiry(m)
    me = g.user
    msgs = Message.query.filter_by(match_id=m.id).order_by(Message.id).all()
    for x in msgs:
        if x.sender_id != me.id and x.read_at is None:
            x.read_at = utcnow()
    db.session.commit()
    other = m.other(me.id)
    counts = {me.id: 0, other.id: 0}
    for x in msgs:
        counts[x.sender_id] = counts.get(x.sender_id, 0) + 1
    photos_unlocked = min(counts.values()) >= current_app.config["PHOTO_UNLOCK_MESSAGES"]
    plan = DatePlan.query.filter_by(match_id=m.id).order_by(DatePlan.id.desc()).first()
    nudge_msg = next((x for x in reversed(msgs) if x.sender_id != me.id and nudge_for(x.flags or [])), None)
    return render_template("app/chat.html", m=m, other=other, msgs=msgs, turn=turn_of(m, me.id),
                           photos_unlocked=photos_unlocked, plan=plan, nudge_msg=nudge_msg,
                           nudge_text=nudge_for(nudge_msg.flags) if nudge_msg else None,
                           rows=inbox_rows(me), reasons=REPORT_REASONS, open_sheet=request.args.get("sheet"))


@bp.get("/<mid>/messages")
@login_required
def poll(mid):
    m = get_match_or_404(mid)
    after = request.args.get("after", type=int, default=0)
    msgs = Message.query.filter(Message.match_id == m.id, Message.id > after).order_by(Message.id).limit(50).all()
    for x in msgs:
        if x.sender_id != g.user.id and x.read_at is None:
            x.read_at = utcnow()
    db.session.commit()
    return jsonify(messages=[_serialise(x, g.user.id) for x in msgs], turn=turn_of(m, g.user.id), status=m.status)


@bp.post("/<mid>/messages")
@login_required
@active_member_required
def send(mid):
    m = get_match_or_404(mid)
    me = g.user
    wants_json = request.headers.get("Accept", "").startswith("application/json")

    def fail(msg, code=400):
        if wants_json:
            return jsonify(error=msg), code
        flash(msg, "danger")
        return redirect(url_for("chat.thread", mid=mid))

    _refresh_expiry(m)
    if m.status != "open":
        return fail("This chat is closed.")
    if turn_of(m, me.id) == "theirs" and not Message.query.filter_by(match_id=m.id).first():
        return fail(f"{m.other(me.id).name} chose to send the first message.")
    body = (request.form.get("body") or "").strip()
    if not body:
        return fail("Write a message first.")
    if len(body) > 1000:
        return fail("Messages can be up to 1,000 characters.")
    if rate_limited(f"msg:{me.id}", 30, 60):
        return fail("You're sending messages very fast. Wait a moment.", 429)

    flags = scan_message(body)
    msg = Message(match_id=m.id, sender_id=me.id, body=body, flags=flags)
    db.session.add(msg)
    m.last_message_at = utcnow()
    m.expires_at = utcnow() + timedelta(days=current_app.config["MATCH_EXPIRY_DAYS"])  # their turn now
    # Auto-flag risky patterns early in a conversation for Trust & Safety (SF-03).
    if AUTO_FLAGS & set(flags) and Message.query.filter_by(match_id=m.id).count() <= 20:
        if not Report.query.filter_by(match_id=m.id, reported_id=me.id, source="auto").first():
            db.session.add(Report(reporter_id=None, reported_id=me.id, match_id=m.id, reason="scam", severity="High",
                                  source="auto", details=f"Auto-flag: {', '.join(flags)} pattern in early messages."))
    db.session.commit()
    if wants_json:
        return jsonify(message=_serialise(msg, me.id))
    return redirect(url_for("chat.thread", mid=mid) + "#composer")


@bp.post("/<mid>/close")
@login_required
def close(mid):
    m = get_match_or_404(mid)
    text = request.form.get("text") or "Thanks for the chat — I don't think we're a match, but I wish you well!"
    db.session.add(Message(match_id=m.id, sender_id=g.user.id, body=text[:300]))
    m.status = "closed"
    db.session.commit()
    flash("Chat closed kindly. Thank you for not ghosting.", "ok")
    return redirect(url_for("chat.inbox"))


@bp.post("/<mid>/extend")
@login_required
def extend(mid):
    m = get_match_or_404(mid)
    if m.extended and not g.user.is_plus:
        flash("You've used the free extension for this match. Plus gives unlimited extensions.", "warn")
    else:
        m.extended = True
        m.status = "open"
        m.expires_at = utcnow() + timedelta(days=7)
        db.session.commit()
        flash("Match extended by 7 days.", "ok")
    return redirect(url_for("chat.thread", mid=mid))


@bp.post("/report/<uid>")
@login_required
def report(uid):
    other = db.session.get(User, uid)
    if not other or other.id == g.user.id:
        abort(404)
    if rate_limited(f"report:{g.user.id}", 20, 86400):
        abort(429, description="You've sent a lot of reports today. Contact the grievance officer if you need help.")
    reason = request.form.get("reason")
    if reason not in REPORT_REASONS:
        flash("Choose a reason for the report.", "danger")
        return redirect(request.referrer or url_for("chat.inbox"))
    label, severity, _ = REPORT_REASONS[reason]
    mid = request.form.get("match_id")
    if mid:
        get_match_or_404(mid)
    db.session.add(Report(reporter_id=g.user.id, reported_id=uid, match_id=mid or None, reason=reason,
                          severity=severity, details=(request.form.get("details") or "")[:500]))
    if request.form.get("also_block") == "on":
        if not Block.query.filter_by(blocker_id=g.user.id, blocked_id=uid).first():
            db.session.add(Block(blocker_id=g.user.id, blocked_id=uid))
        for mm in Match.query.filter(or_((Match.a_id == g.user.id) & (Match.b_id == uid),
                                         (Match.a_id == uid) & (Match.b_id == g.user.id))):
            mm.status = "blocked"
    audit("report.created", uid, reason)
    db.session.commit()
    flash("Report sent. Our team reviews serious reports within 2 hours. " + ("They're blocked too." if request.form.get("also_block") == "on" else ""), "ok")
    return redirect(url_for("chat.inbox"))
