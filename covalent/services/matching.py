"""Daily curated picks: eligibility filters, compatibility score and reasons.

Hard rules (never relaxed): verified adults only, mutual gender interest,
no blocks either way, hidden-from-colleagues respected, snoozed and banned
members excluded, intents at opposite ends never paired.
Soft score: the reasons shown on the card ("Why you and …").
"""
from datetime import date

from sqlalchemy import or_, select

from ..extensions import db
from ..models import INTENT_ORDER, Block, DailyPick, Like, Match, Pass, User
from .location import distance_band


def _intent_gap(a, b):
    if not a.intent or not b.intent:
        return 9
    return abs(INTENT_ORDER.index(a.intent) - INTENT_ORDER.index(b.intent))


def blocked_ids(user_id):
    rows = db.session.execute(select(Block.blocker_id, Block.blocked_id).where(
        or_(Block.blocker_id == user_id, Block.blocked_id == user_id))).all()
    return {b if a == user_id else a for a, b in rows}


def is_colleague(a: User, b: User) -> bool:
    same_employer = bool(a.employer_hash and a.employer_hash == b.employer_hash)
    same_batch = a.college == b.college and a.batch == b.batch
    return same_employer or same_batch


def eligible(me: User, other: User) -> bool:
    if other.id == me.id or other.status == "banned" or other.snoozed or not other.onboarded:
        return False
    if not other.liveness_verified and me.verified_only:
        return False
    if other.gender not in (me.interested_in or []) or me.gender not in (other.interested_in or []):
        return False
    if _intent_gap(me, other) >= 3:          # exploring <-> marriage-minded
        return False
    if (me.hide_colleagues or other.hide_colleagues) and is_colleague(me, other):
        return False
    same_place = other.city == me.city or (me.moving_city and other.city == me.moving_city)
    if not same_place:
        return False
    if "Smoking" in (me.dealbreakers or []) and "Smokes" in (other.lifestyle or []):
        return False
    if "Different intent" in (me.dealbreakers or []) and me.intent != other.intent:
        return False
    return True


def score(me: User, other: User):
    pts, reasons = 0, []
    gap = _intent_gap(me, other)
    if gap == 0:
        pts += 30; reasons.append(f"You're both looking for: {other.intent_label.lower()}")
    elif gap == 1:
        pts += 15
    shared_langs = [l for l in (other.languages or []) if l in (me.languages or [])]
    non_english = [l for l in shared_langs if l != "English"]
    if non_english:
        pts += 10 + 5 * len(non_english); reasons.append(f"You both speak {', '.join(non_english)}")
    shared_time = [t for t in (other.availability or []) if t in (me.availability or [])]
    if shared_time:
        pts += 15; reasons.append(f"Both usually free: {shared_time[0].lower()}")
    if me.relocate and me.relocate == other.relocate and me.relocate != "no":
        pts += 10; reasons.append("Both open to moving cities")
    if me.family and me.family == other.family:
        pts += 5
    shared_life = [x for x in (other.lifestyle or []) if x in (me.lifestyle or [])]
    if shared_life:
        pts += 5 * len(shared_life); reasons.append(f"Shared habits: {', '.join(shared_life[:2]).lower()}")
    if other.open_this_week:
        pts += 8; reasons.append(f"{other.name} is open to meeting this week")
    pts += other.trust_level * 3
    if not reasons:
        reasons.append("You live in the same city")
    return pts, reasons[:3]


def todays_picks(me: User, limit: int):
    """Return today's ordered picks, generating them once per day."""
    today = date.today().isoformat()
    existing = db.session.execute(select(DailyPick).where(
        DailyPick.user_id == me.id, DailyPick.day == today).order_by(DailyPick.position)).scalars().all()
    if not existing:
        acted = {r for (r,) in db.session.execute(select(Like.to_id).where(Like.from_id == me.id))}
        acted |= {r for (r,) in db.session.execute(select(Pass.to_id).where(Pass.from_id == me.id))}
        matched = db.session.execute(select(Match.a_id, Match.b_id).where(
            or_(Match.a_id == me.id, Match.b_id == me.id))).all()
        acted |= {x for pair in matched for x in pair}
        blocked = blocked_ids(me.id)
        liked_me = {r for (r,) in db.session.execute(select(Like.from_id).where(Like.to_id == me.id))}
        pool = db.session.execute(select(User).where(User.id != me.id, User.status != "banned")).scalars().all()
        scored = []
        for o in pool:
            if o.id in acted or o.id in blocked or not eligible(me, o):
                continue
            if o.incognito and o.id not in liked_me:
                continue
            s, why = score(me, o)
            scored.append((s, o.id, why))
        scored.sort(key=lambda t: (-t[0], t[1]))
        for pos, (s, oid, why) in enumerate(scored[:limit]):
            db.session.add(DailyPick(user_id=me.id, candidate_id=oid, day=today, position=pos, score=s, reasons=why))
        db.session.commit()
        existing = db.session.execute(select(DailyPick).where(
            DailyPick.user_id == me.id, DailyPick.day == today).order_by(DailyPick.position)).scalars().all()
    return existing


def pick_view(me, pick):
    other = db.session.get(User, pick.candidate_id)
    return {"user": other, "reasons": pick.reasons, "band": distance_band(me, other), "pick": pick}
