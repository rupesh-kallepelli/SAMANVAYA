import os
import tempfile
from pathlib import Path

import pytest

_tmp = Path(tempfile.mkdtemp(prefix="samanvaya-test-"))
os.environ["DATABASE_URL"] = f"sqlite:///{(_tmp / 'test.db').as_posix()}"
os.environ["UPLOAD_DIR"] = str(_tmp / "uploads")
os.environ["GEMINI_API_KEY"] = ""
os.environ["AI_PROVIDER"] = "demo"
os.environ["RATE_LIMIT_PER_MINUTE"] = "10000"
os.environ["ASSISTANT_RATE_LIMIT_PER_MINUTE"] = "10000"

from fastapi.testclient import TestClient  # noqa: E402

from app import seed  # noqa: E402
from app.main import app  # noqa: E402

seed.migrate()
seed.seed()


@pytest.fixture(scope="session")
def client():
    return TestClient(app)


def login(client, email: str) -> dict:
    r = client.post("/api/auth/login", json={"email": email, "password": "demo1234"})
    assert r.status_code == 200, r.text
    return {"Authorization": f"Bearer {r.json()['access_token']}"}


@pytest.fixture(scope="session")
def as_user(client):
    cache: dict[str, dict] = {}

    def _get(email: str) -> dict:
        if email not in cache:
            cache[email] = login(client, email)
        return cache[email]

    return _get


PNG = seed.make_png(32, 24, "drain_after")
