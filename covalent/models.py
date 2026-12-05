"""Database models. Portable across SQLite (local/tests) and Postgres (Neon)."""
import secrets
import uuid
from datetime import datetime, timezone

from sqlalchemy import JSON, Boolean, DateTime, ForeignKey, Integer, String, Text, UniqueConstraint, Index
from sqlalchemy.orm import Mapped, mapped_column, relationship

from .extensions import db


def utcnow():
    return datetime.now(timezone.utc).replace(tzinfo=None)  # store naive UTC everywhere


def new_id(prefix=""):
    return prefix + uuid.uuid4().hex[:12]


INTENTS = {
    "exploring": "Exploring",
    "dating": "Dating",
    "long_term": "Long-term",
    "marriage": "Marriage-minded",
}
INTENT_ORDER = ["exploring", "dating", "long_term", "marriage"]


class User(db.Model):
    __tablename__ = "users"
    id: Mapped[str] = mapped_column(String(16), primary_key=True, default=lambda: new_id("u_"))
    elitmus_id: Mapped[str] = mapped_column(String(16), unique=True, index=True)
    name: Mapped[str] = mapped_column(String(60))
    email: Mapped[str] = mapped_column(String(120))
    age: Mapped[int] = mapped_column(Integer)
    is_adult: Mapped[bool] = mapped_column(Boolean, default=True)
    college: Mapped[str] = mapped_column(String(120))
    batch: Mapped[int] = mapped_column(Integer)
    gender: Mapped[str] = mapped_column(String(16))               # woman / man / nonbinary
    interested_in: Mapped[list] = mapped_column(JSON, default=list)  # list of genders
    role: Mapped[str] = mapped_column(String(16), default="member")  # member / moderator / admin

    # Profile
    city: Mapped[str | None] = mapped_column(String(40))
    area: Mapped[str | None] = mapped_column(String(60))
    grid_x: Mapped[int | None] = mapped_column(Integer)   # ~1 km grid cell, never raw coordinates
    grid_y: Mapped[int | None] = mapped_column(Integer)
    job_title: Mapped[str | None] = mapped_column(String(80))
    company_type: Mapped[str | None] = mapped_column(String(60))
    intent: Mapped[str | None] = mapped_column(String(16))
    intent_changed_at: Mapped[datetime | None] = mapped_column(DateTime)
    prompts: Mapped[list] = mapped_column(JSON, default=list)       # [{"q":..., "a":...}]
    languages: Mapped[list] = mapped_column(JSON, default=list)
    availability: Mapped[list] = mapped_column(JSON, default=list)
    relocate: Mapped[str | None] = mapped_column(String(8))         # no / maybe / yes
    family: Mapped[str | None] = mapped_column(String(12))          # not_yet / later / early
    lifestyle: Mapped[list] = mapped_column(JSON, default=list)
    dealbreakers: Mapped[list] = mapped_column(JSON, default=list)
    photo_color: Mapped[str] = mapped_column(String(80), default="linear-gradient(160deg,#9CC9BE,#2E6A5F)")
    avatar_color: Mapped[str] = mapped_column(String(16), default="#2F7D6D")

    # Trust
    liveness_verified: Mapped[bool] = mapped_column(Boolean, default=False)
    work_verified: Mapped[bool] = mapped_column(Boolean, default=False)
    employer_hash: Mapped[str | None] = mapped_column(String(64))   # salted hash of work-email domain

    # Privacy & safety settings (safest defaults)
    hide_colleagues: Mapped[bool] = mapped_column(Boolean, default=True)
    blur_photos: Mapped[bool] = mapped_column(Boolean, default=False)
    incognito: Mapped[bool] = mapped_column(Boolean, default=False)
    messages_first: Mapped[str] = mapped_column(String(8), default="either")  # me / either / them
    verified_only: Mapped[bool] = mapped_column(Boolean, default=False)

    # Status
    open_this_week: Mapped[bool] = mapped_column(Boolean, default=False)
    snoozed: Mapped[bool] = mapped_column(Boolean, default=False)
    moving_city: Mapped[str | None] = mapped_column(String(40))
    onboarding_step: Mapped[str] = mapped_column(String(16), default="consent")
    plus_until: Mapped[datetime | None] = mapped_column(DateTime)
    status: Mapped[str] = mapped_column(String(12), default="active")  # active / restricted / banned
    restricted_until: Mapped[datetime | None] = mapped_column(DateTime)
    session_version: Mapped[int] = mapped_column(Integer, default=1)
    is_demo: Mapped[bool] = mapped_column(Boolean, default=False)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)
    last_active: Mapped[datetime] = mapped_column(DateTime, default=utcnow)

    @property
    def first_initial(self):
        return (self.name or "?")[0]

    @property
    def is_plus(self):
        return bool(self.plus_until and self.plus_until > utcnow())

    @property
    def intent_label(self):
        return INTENTS.get(self.intent or "", "Not set")

    @property
    def is_staff(self):
        return self.role in ("moderator", "admin")

    @property
    def verification_steps(self):
        return [
            {"label": "eLitmus ID", "on": True},
            {"label": "18+", "on": self.is_adult},
            {"label": "Liveness", "on": self.liveness_verified},
            {"label": "Work email", "on": self.work_verified},
        ]

    @property
    def trust_level(self):
        return sum(1 for s in self.verification_steps if s["on"])

    @property
    def onboarded(self):
        return self.onboarding_step == "done"


class Consent(db.Model):
    __tablename__ = "consents"
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    user_id: Mapped[str] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    purpose: Mapped[str] = mapped_column(String(32))
    granted: Mapped[bool] = mapped_column(Boolean)
    notice_version: Mapped[str] = mapped_column(String(16), default="2026-11")
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)


class Like(db.Model):
    __tablename__ = "likes"
    __table_args__ = (UniqueConstraint("from_id", "to_id"),)
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    from_id: Mapped[str] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    to_id: Mapped[str] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    note: Mapped[str | None] = mapped_column(String(140))
    prompt_index: Mapped[int | None] = mapped_column(Integer)
    priority: Mapped[bool] = mapped_column(Boolean, default=False)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)


class Pass(db.Model):
    __tablename__ = "passes"
    __table_args__ = (UniqueConstraint("from_id", "to_id"),)
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    from_id: Mapped[str] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    to_id: Mapped[str] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"))
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)


class DailyPick(db.Model):
    """Today's curated set is fixed for the day so it doesn't reshuffle on refresh."""
    __tablename__ = "daily_picks"
    __table_args__ = (UniqueConstraint("user_id", "day", "candidate_id"),)
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    user_id: Mapped[str] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    candidate_id: Mapped[str] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"))
    day: Mapped[str] = mapped_column(String(10))
    position: Mapped[int] = mapped_column(Integer)
    score: Mapped[int] = mapped_column(Integer, default=0)
    reasons: Mapped[list] = mapped_column(JSON, default=list)


class Match(db.Model):
    __tablename__ = "matches"
    id: Mapped[str] = mapped_column(String(16), primary_key=True, default=lambda: new_id("m_"))
    a_id: Mapped[str] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    b_id: Mapped[str] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    starter_id: Mapped[str | None] = mapped_column(String(16))  # who may send the first message (None = either)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)
    last_message_at: Mapped[datetime | None] = mapped_column(DateTime)
    expires_at: Mapped[datetime | None] = mapped_column(DateTime)
    extended: Mapped[bool] = mapped_column(Boolean, default=False)
    status: Mapped[str] = mapped_column(String(12), default="open")  # open / closed / expired / blocked

    a = relationship("User", foreign_keys=[a_id])
    b = relationship("User", foreign_keys=[b_id])

    def other(self, user_id):
        return self.b if self.a_id == user_id else self.a

    def has_member(self, user_id):
        return user_id in (self.a_id, self.b_id)


class Message(db.Model):
    __tablename__ = "messages"
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    match_id: Mapped[str] = mapped_column(ForeignKey("matches.id", ondelete="CASCADE"), index=True)
    sender_id: Mapped[str] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"))
    body: Mapped[str] = mapped_column(Text)
    flags: Mapped[list] = mapped_column(JSON, default=list)   # e.g. ["money"]
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)
    read_at: Mapped[datetime | None] = mapped_column(DateTime)


class DatePlan(db.Model):
    __tablename__ = "date_plans"
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    match_id: Mapped[str] = mapped_column(ForeignKey("matches.id", ondelete="CASCADE"), index=True)
    proposer_id: Mapped[str] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"))
    when: Mapped[datetime] = mapped_column(DateTime)
    venue_id: Mapped[int | None] = mapped_column(ForeignKey("venues.id"))
    venue_text: Mapped[str | None] = mapped_column(String(120))
    status: Mapped[str] = mapped_column(String(12), default="proposed")  # proposed / accepted / declined / done
    share_token: Mapped[str | None] = mapped_column(String(48), unique=True)
    shared_with: Mapped[str | None] = mapped_column(String(60))
    checkin_until: Mapped[datetime | None] = mapped_column(DateTime)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)

    venue = relationship("Venue")

    @property
    def venue_name(self):
        return self.venue.name if self.venue else (self.venue_text or "To be decided")


class Venue(db.Model):
    __tablename__ = "venues"
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    city: Mapped[str] = mapped_column(String(40), index=True)
    name: Mapped[str] = mapped_column(String(80))
    area: Mapped[str] = mapped_column(String(60))
    notes: Mapped[str] = mapped_column(String(120))
    perk_id: Mapped[int | None] = mapped_column(ForeignKey("perks.id"))
    safety_ok: Mapped[bool] = mapped_column(Boolean, default=True)
    perk = relationship("Perk")


class TrustedContact(db.Model):
    __tablename__ = "trusted_contacts"
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    user_id: Mapped[str] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    name: Mapped[str] = mapped_column(String(60))
    relation: Mapped[str | None] = mapped_column(String(30))


class Block(db.Model):
    __tablename__ = "blocks"
    __table_args__ = (UniqueConstraint("blocker_id", "blocked_id"),)
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    blocker_id: Mapped[str] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    blocked_id: Mapped[str] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)


REPORT_REASONS = {
    "ncii": ("Shared intimate images", "Critical", 24),
    "scam": ("Scam or money request", "High", 24),
    "harass": ("Harassment or threats", "High", 24),
    "minor": ("May be under 18", "Critical", 24),
    "fake": ("Fake profile or photos", "Medium", 72),
    "other": ("Something else", "Low", 72),
}
SEVERITY_RANK = {"Critical": 0, "High": 1, "Medium": 2, "Low": 3}


class Report(db.Model):
    __tablename__ = "reports"
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    reporter_id: Mapped[str | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"))
    reported_id: Mapped[str] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    match_id: Mapped[str | None] = mapped_column(String(16))
    reason: Mapped[str] = mapped_column(String(16))
    details: Mapped[str | None] = mapped_column(String(500))
    severity: Mapped[str] = mapped_column(String(10))
    source: Mapped[str] = mapped_column(String(10), default="member")  # member / auto
    status: Mapped[str] = mapped_column(String(12), default="new")  # new / in_review / actioned / dismissed
    action: Mapped[str | None] = mapped_column(String(20))
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)
    closed_at: Mapped[datetime | None] = mapped_column(DateTime)

    reported = relationship("User", foreign_keys=[reported_id])

    @property
    def reason_label(self):
        return REPORT_REASONS.get(self.reason, ("Other",))[0]

    @property
    def sla_hours(self):
        return REPORT_REASONS.get(self.reason, (None, None, 72))[2]


class Perk(db.Model):
    __tablename__ = "perks"
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    partner: Mapped[str] = mapped_column(String(60))
    category: Mapped[str] = mapped_column(String(20))  # dates / events / safety
    icon: Mapped[str] = mapped_column(String(16))
    title: Mapped[str] = mapped_column(String(60))
    description: Mapped[str] = mapped_column(String(140))
    plus_only: Mapped[bool] = mapped_column(Boolean, default=False)
    requires_date: Mapped[bool] = mapped_column(Boolean, default=False)
    monthly_cap: Mapped[int] = mapped_column(Integer, default=2)
    value_inr: Mapped[int] = mapped_column(Integer, default=0)
    status: Mapped[str] = mapped_column(String(10), default="live")  # live / review / draft
    codes_issued_budget: Mapped[int] = mapped_column(Integer, default=1000)


class PerkCode(db.Model):
    __tablename__ = "perk_codes"
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    perk_id: Mapped[int] = mapped_column(ForeignKey("perks.id", ondelete="CASCADE"), index=True)
    user_id: Mapped[str | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"), index=True)
    code: Mapped[str] = mapped_column(String(16), unique=True, default=lambda: "CV-" + secrets.token_hex(4).upper())
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)
    redeemed: Mapped[bool] = mapped_column(Boolean, default=False)
    perk = relationship("Perk")


class Event(db.Model):
    __tablename__ = "events"
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    city: Mapped[str] = mapped_column(String(40), index=True)
    title: Mapped[str] = mapped_column(String(80))
    kind: Mapped[str] = mapped_column(String(20))   # premiere / mixer / club / double
    starts_at: Mapped[datetime] = mapped_column(DateTime)
    place: Mapped[str] = mapped_column(String(80))
    price_inr: Mapped[int] = mapped_column(Integer, default=0)
    capacity: Mapped[int] = mapped_column(Integer, default=100)
    balanced: Mapped[bool] = mapped_column(Boolean, default=True)


class Booking(db.Model):
    __tablename__ = "bookings"
    __table_args__ = (UniqueConstraint("event_id", "user_id"),)
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    event_id: Mapped[int] = mapped_column(ForeignKey("events.id", ondelete="CASCADE"), index=True)
    user_id: Mapped[str] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)


class Payment(db.Model):
    __tablename__ = "payments"
    id: Mapped[str] = mapped_column(String(16), primary_key=True, default=lambda: new_id("pay_"))
    user_id: Mapped[str | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"), index=True)
    product: Mapped[str] = mapped_column(String(20))   # weekend / monthly / quarterly / priority_note / event
    amount_inr: Mapped[int] = mapped_column(Integer)
    status: Mapped[str] = mapped_column(String(12), default="created")  # created / paid / failed / refunded
    autorenew: Mapped[bool] = mapped_column(Boolean, default=False)
    renews_at: Mapped[datetime | None] = mapped_column(DateTime)
    cancelled_at: Mapped[datetime | None] = mapped_column(DateTime)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)


class City(db.Model):
    __tablename__ = "cities"
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    name: Mapped[str] = mapped_column(String(40), unique=True)
    phase: Mapped[str] = mapped_column(String(20))   # live / opening / waitlist
    opens_on: Mapped[str | None] = mapped_column(String(20))
    target_women_pct: Mapped[int] = mapped_column(Integer, default=40)


class AuditLog(db.Model):
    __tablename__ = "audit_log"
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    actor_id: Mapped[str | None] = mapped_column(String(16))
    action: Mapped[str] = mapped_column(String(40))
    target: Mapped[str | None] = mapped_column(String(40))
    detail: Mapped[str | None] = mapped_column(String(200))
    ip_hash: Mapped[str | None] = mapped_column(String(16))
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow, index=True)


class RateLimit(db.Model):
    """Fixed-window counters in the DB, because serverless instances share no memory."""
    __tablename__ = "rate_limits"
    key: Mapped[str] = mapped_column(String(120), primary_key=True)
    window_start: Mapped[datetime] = mapped_column(DateTime)
    count: Mapped[int] = mapped_column(Integer, default=0)


Index("ix_messages_match_created", Message.match_id, Message.id)
