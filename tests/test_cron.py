from covalent.extensions import db
from covalent.models import User


def test_cron_reset_hidden_without_secret(client, monkeypatch):
    monkeypatch.delenv("CRON_SECRET", raising=False)
    assert client.get("/cron/reset-demo").status_code == 404


def test_cron_reset_rejects_wrong_secret(app, client, monkeypatch):
    monkeypatch.setenv("CRON_SECRET", "right")
    app.config["SEED_DEMO"] = True
    assert client.get("/cron/reset-demo").status_code == 401
    assert client.get("/cron/reset-demo", headers={"Authorization": "Bearer wrong"}).status_code == 401


def test_cron_reset_off_when_demo_off(app, client, monkeypatch):
    monkeypatch.setenv("CRON_SECRET", "right")
    app.config["SEED_DEMO"] = False
    assert client.get("/cron/reset-demo", headers={"Authorization": "Bearer right"}).status_code == 404


def test_cron_reset_restores_demo(app, client, monkeypatch):
    monkeypatch.setenv("CRON_SECRET", "right")
    app.config["SEED_DEMO"] = True
    with app.app_context():
        rakshit = User.query.filter(User.name == "Rakshit").first()
        rakshit.status = "banned"
        db.session.commit()
        before = User.query.count()
    r = client.get("/cron/reset-demo", headers={"Authorization": "Bearer right"})
    assert r.status_code == 200 and r.json["ok"]
    with app.app_context():
        assert User.query.count() == before
        assert User.query.filter(User.name == "Rakshit").first().status != "banned"


def test_intro_card_shows_once(client):
    first = client.get("/")
    assert 'class="intro"' in first.text and "Open the demo guide" in first.text
    second = client.get("/")
    assert 'class="intro"' not in second.text
    assert "Continue with eLitmus" in second.text
