import os, sys, time
from pathlib import Path
os.environ["REDIS_URL"] = os.environ.get("TEST_REDIS_URL", "redis://localhost:6379/15")   # base dédiée aux tests
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import pytest
from app import create_app
from backend.store.client import get_redis


@pytest.fixture(autouse=True)
def clean():
    get_redis().flushdb(); yield; get_redis().flushdb()


@pytest.fixture
def client(): return create_app().test_client()


def make(client, role, email, **extra):
    d = {"name": email.split("@")[0], "email": email, "password": "motdepasse1", "role": role, **extra}
    if role == "merchant": d.update(shop_name="Boulangerie Test", city="Bizerte")
    r = client.post("/api/register", json=d); assert r.status_code == 201, r.json
    return r.json["user"]


def publish(client, **kw):
    d = {"name": "Pain", "category": "Boulangerie", "stock": 10, "price_initial": 3, "price_offer": 1.5,
         "expires_at": int(time.time()) + 4 * 3600, **kw}
    r = client.post("/api/products", json=d); assert r.status_code == 201, r.json
    return r.json["product"]
