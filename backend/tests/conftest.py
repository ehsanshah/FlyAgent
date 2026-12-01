import os

os.environ["DATABASE_URL"] = "sqlite:///./test_flyagent.db"
os.environ["ANTHROPIC_API_KEY"] = ""
os.environ["SPEECH_TO_TEXT_PROVIDER"] = "faster_whisper"
os.environ["OPENAI_API_KEY"] = ""

import pytest
from fastapi.testclient import TestClient

from app.config import get_settings

get_settings.cache_clear()

from app.database import Base, engine
from app.main import app


@pytest.fixture(autouse=True)
def clean_database():
    Base.metadata.drop_all(bind=engine)
    Base.metadata.create_all(bind=engine)
    yield
    Base.metadata.drop_all(bind=engine)


@pytest.fixture
def client():
    with TestClient(app) as test_client:
        yield test_client


@pytest.fixture
def auth_headers(client):
    response = client.post("/api/v1/auth/verify-otp", json={"phone": "09120000000", "code": "123456"})
    token = response.json()["token"]
    return {"Authorization": f"Bearer {token}"}
