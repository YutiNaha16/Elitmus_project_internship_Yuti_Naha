"""Today's picks, profiles, likes (with notes), passes and the likes-you queue."""
from datetime import timedelta

from flask import Blueprint, abort, current_app, flash, g, redirect, render_template, request, url_for
from sqlalchemy import or_

from ..extensions import db
from ..models import Block, DailyPick, Like, Match, Pass, User, utcnow
from ..security import active_member_required, audit, login_required, rate_limited, safe_next
from ..services.location import distance_band
from ..services.matching import blocked_ids, eligible, pick_view, score, todays_picks

bp = Blueprint("discover", __name__)


def daily_limit(u):
    return current_app.config["DAILY_PICKS_PLUS" if u.is_plus else "DAILY_PICKS_FREE"]


def can_view(viewer: User, other: User) -> bool:
    """Object-level authorisation for profiles: only picks, likers and matches."""
    if other.id == viewer.id:
        return True
    if other.id in blocked_ids(viewer.id) or other.status == "banned":
        return False
    if Match.query.filter(or_((Match.a_id == viewer.id) & (Match.b_id == other.id),
                              (Match.a_id == other.id) & (Match.b_id == viewer.id))).first():
        return True
    if Like.query.filter_by(from_id=other.id, to_id=viewer.id).first():
        return True
    return DailyPick.query.filter_by(user_id=viewer.id, candidate_id=other.id).first() is not None


@bp.get("/today")
@login_required
def today():
    me = g.user
    picks = todays_picks(me, daily_limit(me))
    acted = {r.to_id for r in Like.query.filter_by(from_id=me.id)} | {r.to_id for r in Pass.query.filter_by(from_id=me.id)}
    remaining = [p for p in picks if p.candidate_id not in acted]
    current = pick_view(me, remaining[0]) if remaining else None
    seen = len(picks) - len(remaining)
    return render_template("app/today.html", current=current, total=len(picks), seen=seen,
                           open_sheet=request.args.get("sheet"))


@bp.get("/people/<uid>")
@login_required
def profile(uid):
    other = db.session.get(User, uid)
    if not other or not can_view(g.user, other):
        abort(404)
    _, reasons = score(g.user, other)
    matched = Match.query.filter(or_((Match.a_id == g.user.id) & (Match.b_id == uid),
                                     (Match.a_id == uid) & (Match.b_id == g.user.id))).first()
    blurred = other.blur_photos and not matched and other.id != g.user.id
    return render_template("app/profile.html", p=other, reasons=reasons, band=distance_band(g.user, other),
                           matched=matched, blurred=blurred)


def _make_match(me, other):
    # Who may start: honour both people's "who messages first" settings.
    starter = None
    if me.messages_first == "me" and other.messages_first != "me":
        starter = me.id
    elif other.messages_first == "me" and me.messages_first != "me":
        starter = other.id
    elif me.messages_first == "them" and other.messages_first != "them":
        starter = other.id
    elif other.messages_first == "them" and me.messages_first != "them":
        starter = me.id
    m = Match(a_id=me.id, b_id=other.id, starter_id=starter,
              expires_at=utcnow() + timedelta(days=current_app.config["MATCH_EXPIRY_DAYS"]))
    db.session.add(m)
    return m


@bp.post("/people/<uid>/like")
@login_required
@active_member_required
def like(uid):
    me = g.user
    other = db.session.get(User, uid)
    liked_me = other is not None and Like.query.filter_by(from_id=other.id, to_id=me.id).first() is not None
    if not other or not can_view(me, other) or not (eligible(me, other) or liked_me):
        abort(404)
    if rate_limited(f"like:{me.id}", 60, 3600):
        abort(429, description="You're liking very fast. Take a breather and try again in a bit.")
    note = (request.form.get("note") or "").strip()[:140] or None
    priority = request.form.get("priority") == "1"
    if priority:
        flash("Priority Notes are paid. In this demo it was sent as a normal like.", "info")
        priority = False
    if not Like.query.filter_by(from_id=me.id, to_id=uid).first():
        db.session.add(Like(from_id=me.id, to_id=uid, note=note, priority=priority,
                            prompt_index=int(request.form.get("prompt_index", 0) or 0)))
    mutual = Like.query.filter_by(from_id=uid, to_id=me.id).first()
    if mutual and not Match.query.filter(or_((Match.a_id == me.id) & (Match.b_id == uid),
                                             (Match.a_id == uid) & (Match.b_id == me.id))).first():
        m = _make_match(me, other)
        audit("match.created", m.id)
        db.session.commit()
        flash(f"It's a match with {other.name}!", "ok")
        return redirect(url_for("chat.thread", mid=m.id))
    db.session.commit()
    flash(f"Like sent to {other.name}.", "ok")
    return redirect(safe_next(request.form.get("next")) or url_for("discover.today"))


@bp.post("/people/<uid>/pass")
@login_required
def pass_(uid):
    if not db.session.get(User, uid):
        abort(404)
    if not Pass.query.filter_by(from_id=g.user.id, to_id=uid).first():
        db.session.add(Pass(from_id=g.user.id, to_id=uid))
        db.session.commit()
    return redirect(url_for("discover.today"))


@bp.post("/people/<uid>/block")
@login_required
def block(uid):
    other = db.session.get(User, uid)
    if not other or other.id == g.user.id:
        abort(404)
    if not Block.query.filter_by(blocker_id=g.user.id, blocked_id=uid).first():
        db.session.add(Block(blocker_id=g.user.id, blocked_id=uid))
    for m in Match.query.filter(or_((Match.a_id == g.user.id) & (Match.b_id == uid),
                                    (Match.a_id == uid) & (Match.b_id == g.user.id))):
        m.status = "blocked"
    audit("member.blocked", uid)
    db.session.commit()
    flash(f"{other.name} is blocked. They can't see you or contact you.", "ok")
    return redirect(url_for("chat.inbox"))


@bp.get("/likes")
@login_required
def likes_you():
    me = g.user
    blocked = blocked_ids(me.id)
    matched = {x for m in Match.query.filter(or_(Match.a_id == me.id, Match.b_id == me.id)) for x in (m.a_id, m.b_id)}
    rows = [l for l in Like.query.filter_by(to_id=me.id).order_by(Like.created_at.desc())
            if l.from_id not in blocked and l.from_id not in matched]
    people = [(l, db.session.get(User, l.from_id)) for l in rows]
    free_visible = 2
    return render_template("app/likes.html", people=people, free_visible=free_visible)
