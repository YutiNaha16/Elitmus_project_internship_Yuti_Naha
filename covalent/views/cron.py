"""Scheduled jobs called by Vercel Cron (see "crons" in vercel.json).

Vercel sends `Authorization: Bearer <CRON_SECRET>` when the CRON_SECRET
environment variable is set, so nobody else can trigger these.
"""
import hmac
import os

from flask import Blueprint, abort, current_app, jsonify, request

from ..extensions import db

bp = Blueprint("cron", __name__)


@bp.get("/cron/reset-demo")
def reset_demo():
    """Daily: put the shared demo back to its starting point (same steps as the admin button)."""
    secret = os.environ.get("CRON_SECRET", "")
    if not secret or not current_app.config.get("SEED_DEMO"):
        abort(404)
    if not hmac.compare_digest(request.headers.get("Authorization", ""), f"Bearer {secret}"):
        abort(401)
    from ..seed import seed
    for table in reversed(db.metadata.sorted_tables):   # delete rows, keep tables (no schema changes)
        db.session.execute(table.delete())
    db.session.commit()
    seed()
    return jsonify(ok=True, reset="demo data restored")
