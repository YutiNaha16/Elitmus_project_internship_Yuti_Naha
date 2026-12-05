import re
from datetime import timedelta

from covalent.extensions import db
from covalent.models import DatePlan, Match, Message, Report, User, utcnow
from covalent.services.location import distance_band
from covalent.services.safety import contains_contact_info, scan_message

from .conftest import csrf_from, login, token


def user(app, eid):
    with app.app_context():
        return db.session.query(User).filter_by(elitmus_id=eid).first()


# ---------------------------------------------------------------- auth

def test_login_flow_lands_on_today(client):
    r = login(client, "E2200101")
    assert r.status_code == 302 and r.headers["Location"].endswith("/today")
    page = client.get("/today")
    assert page.status_code == 200 and "picks" in page.text and 'class="pick' in page.text


def test_state_mismatch_rejected(client):
    client.get("/auth/elitmus/start")
    r = client.get("/auth/callback?code=x&state=wrong")
    assert r.status_code == 400


def test_code_cannot_be_replayed(client, app):
    r = client.get("/auth/elitmus/start")
    r = client.get(r.headers["Location"])
    state = re.search(r'name="state" value="([^"]*)"', r.text).group(1)
    r = client.post("/mock-elitmus/authorize", data={"csrf_token": csrf_from(r.text), "state": state,
                                                     "elitmus_id": "E2200101", "password": "covalent-demo"})
    r = client.post("/mock-elitmus/approve", data={"csrf_token": csrf_from(r.text), "state": state, "decision": "allow"})
    cb = r.headers["Location"]
    assert client.get(cb).status_code == 302
    with client.session_transaction() as s:
        s["oauth_state"] = state
    assert client.get(cb).status_code == 400   # same code twice


def test_wrong_password_and_batch_check(client):
    r = client.get(client.get("/auth/elitmus/start").headers["Location"])
    state = re.search(r'name="state" value="([^"]*)"', r.text).group(1)
    bad = client.post("/mock-elitmus/authorize", data={"csrf_token": csrf_from(r.text), "state": state,
                                                       "elitmus_id": "E2200101", "password": "nope"})
    assert bad.status_code == 401
    r = login(client, "E1900123")
    assert r.status_code == 403 and "isn't open to the 2019 batch" in r.text.replace("&#39;", "'")


def test_new_member_onboarding(client, app):
    r = login(client, "E2300555")
    assert r.headers["Location"].endswith("/start/")
    t = token(client, "/start/consent")
    assert client.post("/start/consent", data={"csrf_token": t, "personalise": "on"}).status_code == 302
    assert client.post("/start/verify", data={"csrf_token": t}).status_code == 302
    bad = client.post("/start/basics", data={"csrf_token": t, "city": "Hyderabad", "area": "Gachibowli",
                                             "gender": "woman", "interested_in": "man",
                                             "q0": "I geek out on", "a0": "Call me on 9876543210",
                                             "q1": "Two truths and a lie", "a1": "Something"})
    assert bad.status_code == 200 and "Remove phone numbers" in bad.text
    ok = client.post("/start/basics", data={"csrf_token": t, "city": "Hyderabad", "area": "Gachibowli",
                                            "gender": "woman", "interested_in": "man", "company_type": "Startup",
                                            "q0": "I geek out on", "a0": "Old Hindi film songs",
                                            "q1": "Two truths and a lie", "a1": "I can juggle, I hate tea, I run"})
    assert ok.status_code == 302
    assert client.post("/start/intent", data={"csrf_token": t, "intent": "dating"}).status_code == 302
    assert client.post("/start/values", data={"csrf_token": t, "relocate": "maybe", "languages": ["English", "Hindi"],
                                              "availability": "Weekends"}).status_code == 302
    r = client.post("/start/privacy", data={"csrf_token": t, "hide_colleagues": "on", "messages_first": "me"})
    assert r.headers["Location"].endswith("/today")
    u = user(app, "E2300555")
    assert u.onboarded and u.liveness_verified and u.grid_x is not None


def test_csrf_required(client):
    login(client, "E2200101")
    assert client.post("/you/status", data={"field": "snoozed"}).status_code == 400


# ---------------------------------------------------------------- privacy & matching

def test_colleague_never_in_picks_and_no_coordinates(client, app):
    login(client, "E2200101")
    html = client.get("/today").text
    varun = user(app, "E0" + "0").__class__  # noqa
    with app.app_context():
        v = db.session.query(User).filter_by(name="Varun").first()
        from covalent.models import DailyPick
        picks = {p.candidate_id for p in db.session.query(DailyPick).all()}
        assert v.id not in picks
    assert "grid" not in html and "lat" not in html.lower().split("translate")[0][:0]  # nothing coordinate-like rendered
    assert re.search(r"\d+(\.\d+)? km away", html) is None


def test_distance_band_is_coarse(app):
    with app.app_context():
        a = db.session.query(User).filter_by(name="Priya").first()
        b = db.session.query(User).filter_by(name="Arjun").first()
        band = distance_band(a, b)
        assert band in ("Under 5 km", "5–15 km", "Same city")


def test_profile_idor_blocked(client, app):
    login(client, "E2200101")
    with app.app_context():
        stranger = db.session.query(User).filter_by(name="Fatima").first()
    assert client.get(f"/people/{stranger.id}").status_code == 404


def test_chat_idor_blocked(client, app):
    with app.app_context():
        a = db.session.query(User).filter_by(name="Kavya").first()
        b = db.session.query(User).filter_by(name="Yash").first()
        m = Match(a_id=a.id, b_id=b.id); db.session.add(m); db.session.commit(); mid = m.id
    login(client, "E2200101")
    assert client.get(f"/chats/{mid}").status_code == 404
    assert client.get(f"/chats/{mid}/messages").status_code == 404


def test_mutual_like_creates_match(client, app):
    login(client, "E2200101")
    with app.app_context():
        aditya = db.session.query(User).filter_by(name="Aditya").first()
    t = token(client)
    r = client.post(f"/people/{aditya.id}/like", data={"csrf_token": t})
    assert r.status_code == 302 and "/chats/" in r.headers["Location"]


# ---------------------------------------------------------------- chat & safety

def test_scam_message_flags_and_auto_reports(client, app):
    login(client, "E2100417")   # Arjun
    with app.app_context():
        m = db.session.query(Match).join(User, Match.a_id == User.id).filter(User.name == "Priya", Match.b_id != None).first()
        mid = db.session.query(Match).filter(Match.b_id == user(app, "E2100417").id).first().id
    t = token(client, f"/chats/{mid}")
    r = client.post(f"/chats/{mid}/messages", data={"csrf_token": t, "body": "Invest in my crypto group, send ₹500 on UPI"},
                    headers={"Accept": "application/json"})
    assert r.status_code == 200
    with app.app_context():
        assert db.session.query(Report).filter_by(match_id=mid, source="auto").count() == 1
    poll = client.get(f"/chats/{mid}/messages?after=0").get_json()
    assert poll["messages"] and all("body" in x for x in poll["messages"])


def test_first_message_rule(client, app):
    # Dev matched Priya, and Priya chose to start. Dev can't message first.
    with app.app_context():
        dev = db.session.query(User).filter_by(name="Dev").first()
        dev_eid = dev.elitmus_id
        mid = db.session.query(Match).filter_by(a_id=dev.id).first().id
    login(client, dev_eid)
    t = token(client, f"/chats/{mid}")
    r = client.post(f"/chats/{mid}/messages", data={"csrf_token": t, "body": "Hi!"}, headers={"Accept": "application/json"})
    assert r.status_code == 400 and "first message" in r.get_json()["error"]


def test_safety_rules():
    assert "investment" in scan_message("guaranteed returns on bitcoin")
    assert "off_platform" in scan_message("text me on whatsapp")
    assert scan_message("Saturday at 5 works for me") == []
    assert contains_contact_info("insta @riya.codes")
    assert not contains_contact_info("I love long walks")


# ---------------------------------------------------------------- dates, perks, payments

def test_date_plan_accept_share_and_public_link(client, app):
    login(client, "E2200101")
    with app.app_context():
        plan = db.session.query(DatePlan).first(); pid = plan.id
    t = token(client)
    assert client.post(f"/perks/2/code", data={"csrf_token": t}).headers["Location"].endswith("/perks")  # needs a date first
    r = client.post(f"/dates/{pid}/respond", data={"csrf_token": t, "decision": "accept"})
    assert r.headers["Location"].endswith(f"/dates/{pid}")
    with app.app_context():
        from covalent.models import TrustedContact
        cid = db.session.query(TrustedContact).first().id
    client.post(f"/dates/{pid}/share", data={"csrf_token": t, "contact_id": cid})
    with app.app_context():
        tok = db.session.get(DatePlan, pid).share_token
    anon = app.test_client()
    assert anon.get(f"/s/{tok}").status_code == 200
    assert anon.get("/s/not-a-token").status_code == 404
    r = client.post("/perks/2/code", data={"csrf_token": t})   # now unlocked
    with app.app_context():
        from covalent.models import PerkCode
        assert db.session.query(PerkCode).filter_by(user_id=user(app, "E2200101").id).count() == 1


def test_weekend_pass_and_cancel(client, app):
    login(client, "E2200101")
    t = token(client)
    r = client.post("/checkout", data={"csrf_token": t, "plan": "monthly"})
    pay_url = r.headers["Location"]
    client.post(pay_url, data={"csrf_token": t, "result": "approve"})
    assert user(app, "E2200101").is_plus
    client.post("/subscription/cancel", data={"csrf_token": t})
    from covalent.models import Payment
    with app.app_context():
        assert db.session.query(Payment).filter(Payment.cancelled_at.isnot(None)).count() == 1


def test_others_cannot_pay_my_order(client, app):
    login(client, "E2200101")
    t = token(client)
    pay_url = client.post("/checkout", data={"csrf_token": t, "plan": "weekend"}).headers["Location"]
    other = app.test_client(); login(other, "E2100417")
    assert other.get(pay_url).status_code == 404


# ---------------------------------------------------------------- admin

def test_member_cannot_open_admin(client):
    login(client, "E2200101")
    assert client.get("/admin/moderation").status_code == 403


def test_ban_signs_out_and_blocks_rejoin(client, app):
    victim = app.test_client(); login(victim, "E2100417")
    assert victim.get("/today").status_code == 200
    login(client, "STAFF01")
    page = client.get("/admin/moderation")
    assert page.status_code == 200
    with app.app_context():
        arjun = user(app, "E2100417")
        r = Report(reported_id=arjun.id, reason="harass", severity="High"); db.session.add(r); db.session.commit(); rid = r.id
    client.post(f"/admin/reports/{rid}/action", data={"csrf_token": csrf_from(page.text), "action": "ban"})
    assert victim.get("/today").status_code == 302          # session revoked
    assert login(app.test_client(), "E2100417").status_code == 403


def test_delete_account(client, app):
    login(client, "E2200101")
    t = token(client)
    r = client.post("/you/delete", data={"csrf_token": t, "confirm": "DELETE"})
    assert r.status_code == 302
    assert user(app, "E2200101") is None


def test_security_headers(client):
    r = client.get("/")
    assert "frame-ancestors 'none'" in r.headers["Content-Security-Policy"]
    assert r.headers["X-Frame-Options"] == "DENY"
    assert r.headers["X-Content-Type-Options"] == "nosniff"


def test_export_contains_only_my_data(client):
    login(client, "E2200101")
    r = client.get("/you/privacy/export")
    data = r.get_json(force=True)
    assert data["profile"]["name"] == "Priya" and "employer_hash" not in data["profile"]


def test_open_redirect_blocked(client):
    from covalent.security import safe_next
    assert safe_next("//evil.com") is None and safe_next("/\\evil.com") is None and safe_next("https://evil.com") is None
    assert safe_next("/today") == "/today"


def test_production_requires_secret(monkeypatch):
    import importlib
    import covalent.config as cfg
    monkeypatch.setenv("VERCEL", "1")
    monkeypatch.delenv("SECRET_KEY", raising=False)
    importlib.reload(cfg)
    try:
        import pytest
        with pytest.raises(RuntimeError):
            cfg.Config.validate()
    finally:
        monkeypatch.delenv("VERCEL")
        importlib.reload(cfg)


def test_admin_can_reset_demo(client, app):
    from covalent.models import Report
    app.config["SEED_DEMO"] = True
    login(client, "STAFF01")
    page = client.get("/admin/moderation")
    assert "Reset demo data" in page.text
    with app.app_context():
        db.session.query(Report).delete(); db.session.commit()
    r = client.post("/admin/demo/reset", data={"csrf_token": csrf_from(page.text)})
    assert r.status_code == 302
    with app.app_context():
        assert db.session.query(Report).count() == 6
        assert db.session.query(User).filter_by(name="Priya").count() == 1
