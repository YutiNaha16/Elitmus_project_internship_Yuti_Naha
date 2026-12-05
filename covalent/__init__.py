"""Covalent — verified dating for eLitmus early-career professionals."""
from datetime import timedelta

import click
from flask import Flask, g, render_template, request, url_for
from sqlalchemy import inspect

from .config import BASE_DIR, Config
from .extensions import db
from .security import check_csrf, csrf_token, load_current_user, set_security_headers

IST = timedelta(hours=5, minutes=30)


def create_app(config_class=Config):
    config_class.validate()
    app = Flask(__name__, static_folder=str(BASE_DIR / "public" / "static"), static_url_path="/static",
                template_folder="templates")
    app.config.from_object(config_class)
    db.init_app(app)

    from .views import account, admin, auth, chat, cron, dates, discover, onboarding, perks
    for bp in (auth.bp, onboarding.bp, discover.bp, chat.bp, dates.bp, perks.bp, account.bp, admin.bp, cron.bp):
        app.register_blueprint(bp)

    app.jinja_env.globals["csrf_token"] = csrf_token   # macros are imported without context
    app.before_request(load_current_user)
    app.before_request(check_csrf)
    app.after_request(set_security_headers)

    @app.context_processor
    def inject():
        return {"csrf_token": csrf_token, "asset": lambda p: url_for("static", filename=p),
                "me": g.get("user"), "unread_count": _unread(g.get("user"))}

    @app.template_filter("ist")
    def ist(dt, fmt="%a %d %b · %I:%M %p"):
        if not dt:
            return ""
        return (dt + IST).strftime(fmt).replace(" 0", " ").replace("AM", "am").replace("PM", "pm")

    @app.template_filter("ago")
    def ago(dt):
        from .models import utcnow
        if not dt:
            return ""
        s = (utcnow() - dt).total_seconds()
        if s < 60: return "now"
        if s < 3600: return f"{int(s // 60)}m"
        if s < 86400: return f"{int(s // 3600)}h"
        if s < 172800: return "Yesterday"
        return (dt + IST).strftime("%d %b")

    @app.template_filter("since")
    def since(dt):
        """Long form for sentences: 'just now', '5 min ago', '3 h ago', 'yesterday', 'on 29 Nov'."""
        from .models import utcnow
        if not dt:
            return ""
        s = (utcnow() - dt).total_seconds()
        if s < 60: return "just now"
        if s < 3600: return f"{int(s // 60)} min ago"
        if s < 86400: return f"{int(s // 3600)} h ago"
        if s < 172800: return "yesterday"
        return "on " + (dt + IST).strftime("%d %b")

    @app.errorhandler(400)
    @app.errorhandler(403)
    @app.errorhandler(404)
    @app.errorhandler(429)
    def handle_error(e):
        return render_template("errors/error.html", code=e.code, message=getattr(e, "description", "")), e.code

    @app.cli.command("seed")
    @click.option("--reset", is_flag=True, help="Drop all tables first.")
    def seed_cmd(reset):
        from .seed import seed
        with app.app_context():
            db.create_all()
            print("Seeded." if seed(reset=reset) else "Database already has data (use --reset).")

    with app.app_context():
        _init_db(app)
    return app


def _unread(user):
    if not user or not user.onboarded:
        return 0
    from sqlalchemy import or_
    from .models import Match, Message
    mids = [m.id for m in Match.query.filter(or_(Match.a_id == user.id, Match.b_id == user.id), Match.status != "blocked")]
    if not mids:
        return 0
    return Message.query.filter(Message.match_id.in_(mids), Message.sender_id != user.id, Message.read_at.is_(None)).count()


def _init_db(app):
    """Create tables on cold start (idempotent). Seed demo data when empty."""
    insp = inspect(db.engine)
    if not insp.has_table("users"):
        db.create_all()
    else:
        db.create_all()  # adds any new tables; never drops
    if app.config.get("SEED_DEMO"):
        from .seed import seed
        try:
            seed()
        except Exception:  # two cold starts seeding at once: the loser just rolls back
            db.session.rollback()
