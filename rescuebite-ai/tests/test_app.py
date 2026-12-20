import threading, time
from backend.ml import model
from backend.services import events, products, reservations
from backend.store import keys
from backend.store.client import get_redis, ping
from app import create_app
from tests.conftest import make, publish


def test_redis_connection(): assert ping()


def test_register_login_logout(client):
    make(client, "client", "a@test.tn")
    assert client.post("/api/register", json={"name": "x", "email": "a@test.tn", "password": "motdepasse1", "role": "client"}).status_code == 409
    assert client.post("/api/register", json={"name": "x", "email": "b@test.tn", "password": "court", "role": "client"}).status_code == 400
    client.post("/api/logout"); assert client.get("/api/me").json["user"] is None
    assert client.post("/api/login", json={"email": "a@test.tn", "password": "mauvais"}).status_code == 401
    assert client.post("/api/login", json={"email": "A@test.tn", "password": "motdepasse1"}).status_code == 200
    assert "password_hash" not in str(client.get("/api/me").json)
    assert get_redis().hget(keys.user(1), "password_hash").startswith(("scrypt", "pbkdf2"))   # mot de passe haché


def test_role_protection(client):
    make(client, "client", "c@test.tn")
    assert client.post("/api/products", json={}).status_code == 403


def test_product_crud(client):
    make(client, "merchant", "m@test.tn")
    p = publish(client)
    assert p["id"] == 101 and p["status"] == "available"
    assert client.put(f"/api/products/{p['id']}", json={"stock": 4, "price_offer": 1.0}).json["product"]["stock"] == 4
    assert client.put(f"/api/products/{p['id']}", json={"price_offer": 9}).status_code == 400
    assert client.post("/api/products", json={"name": "x", "category": "Boulangerie", "stock": 1, "price_initial": 2, "price_offer": 1, "expires_at": 5}).status_code == 400
    assert client.delete(f"/api/products/{p['id']}").status_code == 200
    assert client.get(f"/api/products/{p['id']}").status_code == 404


def test_cannot_edit_other_merchant_product(client):
    make(client, "merchant", "m1@test.tn"); p = publish(client); client.post("/api/logout")
    make(client, "merchant", "m2@test.tn")
    assert client.put(f"/api/products/{p['id']}", json={"stock": 1}).status_code == 403


def test_geo_search(client):
    make(client, "merchant", "bz@test.tn"); publish(client, name="Bizerte pain")
    client.post("/api/logout")
    d = {"name": "t", "email": "tn@test.tn", "password": "motdepasse1", "role": "merchant", "shop_name": "Tunis shop", "city": "Tunis"}
    client.post("/api/register", json=d); publish(client, name="Tunis pain")
    near = client.get("/api/products?lat=37.2744&lon=9.8739&radius=20").json["products"]
    assert [p["name"] for p in near] == ["Bizerte pain"] and near[0]["distance_km"] < 1
    assert len(client.get("/api/products?city=Tunis&radius=20").json["products"]) == 1      # recherche par ville
    assert len(client.get("/api/products").json["products"]) == 2


def test_priority_ranking_and_expiry(client):
    make(client, "merchant", "m@test.tn")
    soon = publish(client, name="Urgent", expires_at=int(time.time()) + 1800)
    late = publish(client, name="Tard", expires_at=int(time.time()) + 20 * 3600)
    order = [p["name"] for p in client.get("/api/products?sort=priority").json["products"]]
    assert order == ["Urgent", "Tard"]
    r = get_redis(); assert r.zrevrange(keys.PRIORITY, 0, 0) == [str(soon["id"])]
    r.hset(keys.product(soon["id"]), "expires_at", int(time.time()) - 5); r.zadd(keys.EXPIRY, {soon["id"]: int(time.time()) - 5})
    names = [p["name"] for p in client.get("/api/products").json["products"]]
    assert names == ["Tard"]                                                             # un produit expiré n'est jamais affiché
    assert client.get(f"/api/products/{soon['id']}").json["product"]["display_status"] == "expired"


def test_reservation_flow_and_notifications(client):
    m = make(client, "merchant", "m@test.tn"); p = publish(client, stock=5); client.post("/api/logout")
    c = make(client, "client", "c@test.tn")
    ps = get_redis().pubsub(ignore_subscribe_messages=True); ps.subscribe(keys.chan_user(m["id"])); ps.get_message(timeout=1)
    res = client.post("/api/reserve", json={"product_id": p["id"], "qty": 2})
    assert res.status_code == 201 and res.json["reservation"]["remaining"] == 3
    assert client.get(f"/api/products/{p['id']}").json["product"]["stock"] == 3
    msg = ps.get_message(timeout=2); assert msg and "réservé" in msg["data"]            # Pub/Sub reçu par le commerçant
    assert client.post("/api/reserve", json={"product_id": p["id"], "qty": 4}).status_code == 409   # dépassement refusé
    assert client.post("/api/reserve", json={"product_id": p["id"], "qty": 0}).status_code == 400
    types = [e["type"] for e in events.recent_events()]
    assert "reservation_created" in types and "product_published" in types              # Stream
    assert len(client.get("/api/reservations").json["reservations"]) == 1
    client.post("/api/reserve", json={"product_id": p["id"], "qty": 3})
    assert client.get(f"/api/products/{p['id']}").json["product"]["status"] == "sold_out"
    assert get_redis().zscore(keys.PRIORITY, p["id"]) is None                            # retiré du classement
    assert "stock_depleted" in [e["type"] for e in events.recent_events()]
    # annulation -> le stock revient
    rid = client.get("/api/reservations").json["reservations"][0]["id"]
    assert client.post(f"/api/reservations/{rid}/cancel").status_code == 200
    q = client.get(f"/api/products/{p['id']}").json["product"]; assert q["status"] == "available" and q["stock"] == 3
    # confirmation par le commerçant
    client.post("/api/logout"); client.post("/api/login", json={"email": "m@test.tn", "password": "motdepasse1"})
    rid2 = [x for x in client.get("/api/reservations").json["reservations"] if x["status"] == "reserved"][0]["id"]
    assert client.post(f"/api/reservations/{rid2}/confirm").json["reservation"]["status"] == "picked_up"
    assert client.post(f"/api/reservations/{rid2}/confirm").status_code == 409
    assert client.get("/api/stats").json["saved_units"] == 2


def test_no_overselling_under_concurrency(client):
    make(client, "merchant", "m@test.tn"); p = publish(client, stock=10); client.post("/api/logout")
    users = [make(create_app().test_client(), "client", f"u{i}@test.tn") for i in range(30)]
    results = []
    def go(u):
        try: reservations.reserve(u, p["id"], 1); results.append(True)
        except Exception: results.append(False)
    ts = [threading.Thread(target=go, args=(u,)) for u in users]
    [t.start() for t in ts]; [t.join() for t in ts]
    assert sum(results) == 10                                                            # exactement 10 réussites
    h = get_redis().hgetall(keys.product(p["id"])); assert h["stock"] == "0" and h["status"] == "sold_out"


def test_ml_model():
    m = model.train()
    assert m["r2"] > 0.8
    ok = model.predict_demand("Boulangerie", 5, 13, 0.5, 15, None)
    assert ok["reliable"] and ok["low"] <= ok["value"] <= ok["high"]
    assert model.predict_demand("Sushi", 5, 13, 0.5, 15)["reliable"] is False           # catégorie inconnue -> message explicatif
    assert "non fiable" in model.predict_demand("Boulangerie", 5, 13, 0.5, 500)["message"]
    more = model.predict_demand("Boulangerie", 5, 13, 0.3, 15)["value"]; less = model.predict_demand("Boulangerie", 5, 13, 0.9, 15)["value"]
    assert more > less                                                                   # plus de remise => plus de demande


def test_ai_endpoints_and_recommendations(client):
    make(client, "merchant", "m@test.tn"); publish(client, name="Baguettes"); publish(client, name="Gâteau", category="Pâtisserie")
    client.post("/api/logout")
    make(client, "client", "c@test.tn", pref_category="Pâtisserie")
    rec = client.get("/api/recommendations?lat=37.27&lon=9.87").json["products"]
    assert rec[0]["name"] == "Gâteau" and rec[0]["reco_reasons"]                         # catégorie préférée remontée
    pr = client.post("/api/ai/predict", json={"category": "Boulangerie", "price_initial": 3, "price_offer": 1.5, "quantity": 10}).json["prediction"]
    assert pr["reliable"]
    ins = client.get("/api/ai/insights").json; assert ins["model"]["synthetic"] and ins["top_priority"]
    assert client.get("/api/redis/overview").status_code == 403 and client.get("/api/events").status_code == 403   # réservé au commerçant


def test_recommendations_after_cancel_no_crash(client):
    """Régression : après annulation, l'historique de catégorie vaut 0 -> division par zéro corrigée."""
    make(client, "merchant", "m@test.tn"); p = publish(client); client.post("/api/logout")
    make(client, "client", "c@test.tn")
    rid = client.post("/api/reserve", json={"product_id": p["id"], "qty": 2}).json["reservation"]["id"]
    client.post(f"/api/reservations/{rid}/cancel")
    assert client.get("/api/products").status_code == 200
    assert client.get("/api/recommendations").status_code == 200
    assert client.post("/api/ai/predict", json={"category": "Boulangerie", "price_initial": 1, "price_offer": 5, "quantity": 5}).status_code == 400


def test_priority_score_follows_time(client):
    """Le score stocké dans le Sorted Set se met à jour quand l'échéance se rapproche."""
    make(client, "merchant", "m@test.tn"); p = publish(client, expires_at=int(time.time()) + 20 * 3600)
    r = get_redis(); before = r.zscore(keys.PRIORITY, p["id"])
    r.hset(keys.product(p["id"]), "expires_at", int(time.time()) + 1800)
    client.get("/api/products")
    assert r.zscore(keys.PRIORITY, p["id"]) > before


def test_expiry_event_logged_once_under_concurrency(client):
    """Régression : plusieurs requêtes simultanées ne doivent produire qu'UN événement « expiré »."""
    make(client, "merchant", "m@test.tn"); p = publish(client)
    r = get_redis(); past = int(time.time()) - 5
    r.hset(keys.product(p["id"]), "expires_at", past); r.zadd(keys.EXPIRY, {p["id"]: past})
    ts = [threading.Thread(target=products.sweep_expired) for _ in range(8)]
    [t.start() for t in ts]; [t.join() for t in ts]
    assert [e["type"] for e in events.recent_events(50)].count("product_expired") == 1
    ov = client.get("/api/redis/overview").json            # produit expiré : le panneau montre quand même une fiche
    assert ov["commands"][1]["cmd"] == f"HGETALL product:{p['id']}" and ov["commands"][1]["result"]["status"] == "expired"
    assert isinstance(ov["commands"][3]["result"], dict) and "shop:1" in ov["commands"][3]["result"]