import re

import pytest

from covalent import create_app
from covalent.config import TestConfig
from covalent.extensions import db
from covalent.seed import seed


@pytest.fixture()
def app(tmp_path):
    class Cfg(TestConfig):
        SQLALCHEMY_DATABASE_URI = f"sqlite:///{tmp_path / 'test.db'}"
    app = create_app(Cfg)
    with app.app_context():
        seed()
    yield app


@pytest.fixture()
def client(app):
    return app.test_client()


def csrf_from(html: str) -> str:
    m = re.search(r'name="csrf_token" value="([^"]+)"', html) or re.search(r'name="csrf-token" content="([^"]+)"', html)
    assert m, "no csrf token on page"
    return m.group(1)


def login(client, elitmus_id):
    """Walk the full OIDC-style flow through the mock IdP."""
    r = client.get("/auth/elitmus/start")
    assert r.status_code == 302
    r = client.get(r.headers["Location"])
    state = re.search(r'name="state" value="([^"]*)"', r.text).group(1)
    tok = csrf_from(r.text)
    r = client.post("/mock-elitmus/authorize", data={"csrf_token": tok, "state": state,
                                                     "elitmus_id": elitmus_id, "password": "covalent-demo"})
    assert r.status_code == 200, r.text[:300]
    r = client.post("/mock-elitmus/approve", data={"csrf_token": csrf_from(r.text), "state": state, "decision": "allow"})
    assert r.status_code == 302
    return client.get(r.headers["Location"])


def token(client, path="/you/"):
    return csrf_from(client.get(path).text)
