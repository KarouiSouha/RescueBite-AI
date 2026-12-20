"""API JSON (Flask Blueprint). Toute la logique est dans backend/services."""
import json
from functools import wraps
from flask import Blueprint, Response, jsonify, request, session
from backend.ml import model
from backend.services import auth, events, products, reservations, stats
from backend.services.common import AppError, now
from backend.store import keys
from backend.store.client import get_redis, ping
from config import CATEGORIES, CITIES

api = Blueprint("api", __name__, url_prefix="/api")


@api.errorhandler(AppError)
def _app_error(e):
    return jsonify(error=e.message), e.status


def current_user():
    return auth.get_user(session.get("uid"))


def login_required(role=None):
    def deco(fn):
        @wraps(fn)
        def wrapper(*a, **kw):
            u = current_user()
            if not u: raise AppError("Connexion requise.", 401)
            if role and u["role"] != role: raise AppError("Action réservée au rôle « %s »." % role, 403)
            return fn(u, *a, **kw)
        return wrapper
    return deco


def _loc():
    f = lambda k: float(request.args[k]) if request.args.get(k) not in (None, "") else None
    try: return f("lat"), f("lon")
    except ValueError: raise AppError("Coordonnées invalides.")


# ---------- Authentification ----------
@api.post("/register")
def register():
    u = auth.register(request.get_json(force=True, silent=True) or {})
    session.clear(); session["uid"] = u["id"]; session.permanent = True
    return jsonify(user=u), 201


@api.post("/login")
def login():
    d = request.get_json(force=True, silent=True) or {}
    u = auth.login(d.get("email"), d.get("password"))
    session.clear(); session["uid"] = u["id"]; session.permanent = True
    return jsonify(user=u)


@api.post("/logout")
def logout():
    session.clear(); return jsonify(ok=True)


@api.get("/me")
def me():
    return jsonify(user=current_user(), categories=CATEGORIES, cities={k: list(v) for k, v in CITIES.items()})


@api.put("/me/preferences")
@login_required("client")
def prefs(u):
    c = (request.get_json(silent=True) or {}).get("pref_category", "")
    if c and c not in CATEGORIES: raise AppError("Catégorie invalide.")
    auth.set_pref_category(u["id"], c); return jsonify(ok=True)


# ---------- Produits ----------
@api.get("/products")
def list_products():
    lat, lon = _loc(); u = current_user()
    sort = request.args.get("sort", "priority")
    prefs = products.preferences(u) if (u and u["role"] == "client") else None
    if sort == "recommended" and prefs is None: sort = "priority"
    items = products.list_products(lat, lon, request.args.get("radius"), request.args.get("city"),
                                   request.args.get("category"), request.args.get("q"), sort,
                                   int(request.args.get("limit", 60)), prefs)
    return jsonify(products=items, count=len(items))


@api.get("/products/<int:pid>")
def get_product(pid): return jsonify(product=products.get(pid))


@api.post("/products")
@login_required("merchant")
def create_product(u): return jsonify(product=products.create(u, request.get_json(force=True, silent=True) or {})), 201


@api.put("/products/<int:pid>")
@login_required("merchant")
def update_product(u, pid): return jsonify(product=products.update(u, pid, request.get_json(force=True, silent=True) or {}))


@api.delete("/products/<int:pid>")
@login_required("merchant")
def delete_product(u, pid): products.delete(u, pid); return jsonify(ok=True)


@api.get("/my/products")
@login_required("merchant")
def my_products(u): return jsonify(products=products.merchant_products(u["id"]))


# ---------- Réservations ----------
@api.post("/reserve")
@login_required("client")
def reserve(u):
    d = request.get_json(force=True, silent=True) or {}
    return jsonify(reservation=reservations.reserve(u, d.get("product_id"), d.get("qty"))), 201


@api.get("/reservations")
@login_required()
def my_reservations(u): return jsonify(reservations=reservations.list_for(u))


@api.post("/reservations/<int:rid>/cancel")
@login_required()
def cancel(u, rid): return jsonify(reservation=reservations.cancel(u, rid))


@api.post("/reservations/<int:rid>/confirm")
@login_required("merchant")
def confirm(u, rid): return jsonify(reservation=reservations.confirm_pickup(u, rid))


# ---------- Stats, événements, notifications ----------
@api.get("/stats")
def get_stats(): return jsonify(stats.global_stats())


@api.get("/events")
@login_required("merchant")          # journal technique : réservé au commerçant (rôle démo/admin)
def get_events(u):
    """?after=<id> -> XREAD (nouveaux événements) ; sinon XREVRANGE (derniers événements)."""
    after = request.args.get("after")
    return jsonify(events=events.events_after(after) if after else events.recent_events(int(request.args.get("count", 20))))


@api.get("/notifications")
@login_required()
def notifications(u): return jsonify(notifications=events.user_notifications(u["id"]))


@api.get("/notifications/stream")
@login_required()
def stream(u):
    """Server-Sent Events : relais Redis Pub/Sub (SUBSCRIBE) vers le navigateur."""
    def gen():
        ps = get_redis().pubsub(ignore_subscribe_messages=True)
        ps.subscribe(keys.chan_user(u["id"]), keys.CHAN_ALL)
        try:
            yield "retry: 3000\n\n"
            while True:
                m = ps.get_message(timeout=15)
                yield f"data: {m['data']}\n\n" if m else ": ping\n\n"
        finally:
            ps.close()
    return Response(gen(), mimetype="text/event-stream", headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"})


# ---------- IA ----------
@api.get("/recommendations")
@login_required("client")
def recommendations(u):
    lat, lon = _loc()
    return jsonify(products=products.recommend(u, lat, lon, request.args.get("radius")),
                   source="Règles métier pondérées (proximité, catégorie, prix, disponibilité, délai) - pas du ML")


@api.post("/ai/predict")
def predict():
    d = request.get_json(force=True, silent=True) or {}
    try:
        from datetime import datetime
        when = datetime.now()
        wd = int(d.get("weekday", when.weekday())); hr = int(d.get("hour", when.hour))
        pi, po, q = float(d["price_initial"]), float(d["price_offer"]), int(d["quantity"])
        if pi <= 0 or po < 0 or q < 1 or not (0 <= wd <= 6 and 0 <= hr <= 23): raise ValueError
    except (KeyError, TypeError, ValueError):
        raise AppError("Paramètres de prédiction invalides.")
    if po > pi:
        raise AppError("Le prix proposé ne peut pas dépasser le prix initial.")
    ratio = round(po / pi, 2)
    return jsonify(prediction=model.predict_demand(d.get("category"), wd, hr, ratio, q, products._history(d.get("category"))))


@api.get("/ai/insights")
def insights():
    top = products.list_products(sort="priority", limit=10)
    return jsonify(model=model.model_info(), top_priority=[{
        "id": p["id"], "name": p["name"], "shop_name": p["shop_name"], "priority": p["priority"], "stock": p["stock"],
        "hours_left": round(p["seconds_left"] / 3600, 1), "predicted_demand": p["predicted_demand"],
        "breakdown": products.ranking.priority(p["stock"], p["expires_at"], p["predicted_demand"])[1]} for p in top],
        legend="Prédictions = Machine Learning (composante « demande »). Classement = règles métier pondérées.")


@api.get("/redis/overview")
@login_required("merchant")          # commandes Redis en direct : réservé au commerçant (rôle démo/admin)
def redis_overview(u):
    """Exécute en direct quelques commandes Redis en lecture seule (pour la démonstration)."""
    r = get_redis(); now_ = now()
    top = r.zrevrange(keys.PRIORITY, 0, 2, withscores=True)
    first = r.zrevrange(keys.PRIORITY, 0, 0)
    last_id = int(r.get(keys.PRODUCT_SEQ) or 0) + 100                 # dernier produit publié (même s'il a expiré)
    pid = first[0] if first else (str(last_id) if last_id > 100 else None)
    members = r.zrange(keys.SHOPS_GEO, 0, 1)
    geo = dict(zip(members, r.geopos(keys.SHOPS_GEO, *members))) if members else {}   # {commerce: [lon, lat]}
    return jsonify(info={"redis_version": r.info("server")["redis_version"], "keys": r.dbsize()}, commands=[
        {"cmd": "ZREVRANGE products:priority 0 2 WITHSCORES", "structure": "Sorted Set", "result": top},
        {"cmd": f"HGETALL product:{pid}" if pid else "HGETALL product:<id>", "structure": "Hash",
         "result": {k: v for k, v in r.hgetall(keys.product(pid)).items() if k != "prediction_msg"} if pid else {}},
        {"cmd": "ZCARD shops:locations", "structure": "GEO", "result": r.zcard(keys.SHOPS_GEO)},
        {"cmd": "GEOPOS shops:locations " + " ".join(members), "structure": "GEO", "result": geo},
        {"cmd": "XLEN events:stream", "structure": "Stream", "result": r.xlen(keys.EVENTS)},
        {"cmd": f"ZCOUNT products:expiry {now_} {now_ + 7200}", "structure": "Sorted Set", "result": r.zcount(keys.EXPIRY, now_, now_ + 7200)},
        {"cmd": "PUBSUB NUMSUB notify:all", "structure": "Pub/Sub", "result": r.pubsub_numsub(keys.CHAN_ALL)}])


@api.get("/health")
def health(): return jsonify(redis=ping(), model=model.load() is not None)