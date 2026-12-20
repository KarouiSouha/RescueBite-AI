"""Produits : Hash product:{id}, Sorted Sets (priorité, expiration), GEO (commerces), Sets (produits par commerçant)."""
from datetime import datetime
from backend.ml import model
from backend.services import events, ranking
from backend.services.common import AppError, now
from backend.store import keys
from backend.store.client import get_redis
from config import CATEGORIES, CITIES, Config

INT = ("id", "stock", "initial_stock", "published_at", "expires_at", "reserved_total", "merchant_id", "demo")
FLT = ("price_initial", "price_offer", "lat", "lon", "priority")


def view(h, t=None):
    """Convertit un Hash Redis (tout en texte) en dictionnaire typé + champs calculés."""
    t = t or now()
    p = dict(h)
    for k in INT: p[k] = int(float(p.get(k) or 0))
    for k in FLT: p[k] = float(p.get(k) or 0)
    p["predicted_demand"] = float(h["predicted_demand"]) if h.get("predicted_demand") not in (None, "") else None
    p["discount_pct"] = round((1 - p["price_offer"] / p["price_initial"]) * 100) if p["price_initial"] else 0
    p["seconds_left"] = max(0, p["expires_at"] - t)
    ds = p["status"]
    if ds == "available" and p["expires_at"] <= t: ds = "expired"        # jamais « disponible » si expiré
    elif ds == "available" and p["reserved_total"] > 0: ds = "reserved"    # partiellement réservé, reste du stock
    p["display_status"] = ds
    return p


def _history(category):
    """Moyenne réelle d'unités réservées par produit publié dans la catégorie (None si < 5 publications)."""
    r = get_redis()
    pub = int(r.hget(keys.STATS_PUB_CAT, category) or 0)
    if pub < 5: return None
    return int(r.hget(keys.STATS_CAT, category) or 0) / pub


def _validate(d, creating=True):
    out = {}
    if "name" in d or creating:
        if not (d.get("name") or "").strip(): raise AppError("Le nom du produit est obligatoire.")
        out["name"] = d["name"].strip()[:80]
    if "category" in d or creating:
        if d.get("category") not in CATEGORIES: raise AppError("Catégorie invalide.")
        out["category"] = d["category"]
    if "description" in d: out["description"] = (d.get("description") or "").strip()[:300]
    try:
        if "stock" in d or creating:
            out["stock"] = int(d["stock"])
            if out["stock"] < 0 or (creating and out["stock"] < 1): raise ValueError
        for k in ("price_initial", "price_offer"):
            if k in d or creating: out[k] = round(float(d[k]), 2)
        if "expires_at" in d or creating: out["expires_at"] = int(float(d["expires_at"]))
    except (KeyError, TypeError, ValueError):
        raise AppError("Quantité, prix ou date limite invalide.")
    if "price_initial" in out and out["price_initial"] <= 0: raise AppError("Le prix initial doit être positif.")
    if "price_offer" in out and out["price_offer"] < 0: raise AppError("Le prix proposé est invalide.")
    return out


def predict_for(category, price_offer, price_initial, quantity, when=None):
    when = when or datetime.now()
    ratio = price_offer / price_initial if price_initial else 1
    return model.predict_demand(category, when.weekday(), when.hour, round(ratio, 2), quantity, _history(category))


def create(merchant, d):
    r = get_redis()
    f = _validate(d, True)
    if f["price_offer"] > f["price_initial"]: raise AppError("Le prix proposé ne peut pas dépasser le prix initial.")
    if f["expires_at"] <= now() + 60: raise AppError("La date limite doit être dans le futur.")
    pred = predict_for(f["category"], f["price_offer"], f["price_initial"], f["stock"])
    pid = r.incr(keys.PRODUCT_SEQ) + 100                      # ids lisibles : 101, 102, ...
    f.update(id=pid, description=f.get("description", ""), initial_stock=f["stock"], published_at=now(),
             lat=merchant["lat"], lon=merchant["lon"], merchant_id=merchant["id"], shop_name=merchant["shop_name"],
             city=merchant["city"], status="available", reserved_total=0, demo=1 if d.get("demo") else 0,
             predicted_demand=pred["value"] if pred["reliable"] else "", prediction_msg=pred["message"])
    pipe = r.pipeline()
    pipe.hset(keys.product(pid), mapping=f)                                   # HSET
    pipe.zadd(keys.EXPIRY, {pid: f["expires_at"]})
    pipe.sadd(keys.merchant_products(merchant["id"]), pid)
    pipe.hincrby(keys.STATS, "published", 1); pipe.hincrby(keys.STATS, "published_units", f["stock"])
    pipe.hincrby(keys.STATS_PUB_CAT, f["category"], 1)
    pipe.execute()
    refresh_priority(pid)
    events.log_event("product_published", merchant["id"], pid, name=f["name"], stock=f["stock"])
    events.notify(None, "new_product", f"Nouveau surplus : {f['name']} chez {merchant['shop_name']}", product_id=pid)
    return get(pid)


def refresh_priority(pid, h=None):
    """Recalcule le score et met à jour le Sorted Set products:priority (ZADD / ZREM)."""
    r = get_redis()
    h = h or r.hgetall(keys.product(pid))
    if not h: r.zrem(keys.PRIORITY, pid); return None
    t = now()
    if h["status"] != "available" or int(h["expires_at"]) <= t:
        r.zrem(keys.PRIORITY, pid); return None                              # ZREM
    pd = float(h["predicted_demand"]) if h.get("predicted_demand") else None
    score, _ = ranking.priority(int(h["stock"]), int(h["expires_at"]), pd, t)
    r.zadd(keys.PRIORITY, {pid: score}); r.hset(keys.product(pid), "priority", score)
    return score


def sweep_expired():
    """Marque comme expirés les produits dont la date limite est passée (ZRANGEBYSCORE sur products:expiry)."""
    r = get_redis(); t = now()
    for pid in r.zrangebyscore(keys.EXPIRY, "-inf", t):
        h = r.hgetall(keys.product(pid))
        if not r.zrem(keys.EXPIRY, pid):          # ZREM renvoie 1 pour UN seul appelant : évite les doublons
            continue
        r.zrem(keys.PRIORITY, pid)
        if h and h.get("status") != "expired":
            was_stock = int(h["stock"])
            r.hset(keys.product(pid), "status", "expired")
            events.log_event("product_expired", "", pid, name=h["name"], wasted=was_stock)
            if was_stock > 0:
                events.notify(None, "expired", f"« {h['name']} » n'est plus disponible (délai dépassé).", product_id=int(pid))
    # Le score dépend du temps : on le recalcule pour les produits encore en vente (ZRANGE + ZADD)
    for pid in r.zrange(keys.PRIORITY, 0, -1):
        refresh_priority(pid)


def get(pid):
    sweep_expired()
    h = get_redis().hgetall(keys.product(pid))
    if not h: raise AppError("Produit introuvable.", 404)
    p = view(h)
    p["prediction_message"] = h.get("prediction_msg", "")
    _, p["priority_breakdown"] = ranking.priority(p["stock"], p["expires_at"], p["predicted_demand"])
    return p


def _own(merchant, pid):
    h = get_redis().hgetall(keys.product(pid))
    if not h: raise AppError("Produit introuvable.", 404)
    if int(h["merchant_id"]) != int(merchant["id"]): raise AppError("Ce produit ne vous appartient pas.", 403)
    return h


def update(merchant, pid, d):
    r = get_redis(); h = _own(merchant, pid)
    f = _validate({k: v for k, v in d.items() if k in ("name", "category", "description", "stock", "price_initial", "price_offer", "expires_at")}, False)
    pi, po = f.get("price_initial", float(h["price_initial"])), f.get("price_offer", float(h["price_offer"]))
    if po > pi: raise AppError("Le prix proposé ne peut pas dépasser le prix initial.")
    if "expires_at" in f and f["expires_at"] <= now(): raise AppError("La date limite doit être dans le futur.")
    desc_empty = "description" in f and not f["description"]
    if desc_empty: f.pop("description")
    if "stock" in f:
        if f["stock"] > int(h["initial_stock"]):
            f["initial_stock"] = f["stock"]
        exp = f.get("expires_at", int(h["expires_at"]))
        f["status"] = "sold_out" if f["stock"] == 0 else ("available" if exp > now() else "expired")
    elif f.get("expires_at", 0) > now() and h["status"] == "expired":
        f["status"] = "available" if int(h["stock"]) > 0 else "sold_out"
    pipe = r.pipeline()
    if f: pipe.hset(keys.product(pid), mapping=f)
    if desc_empty: pipe.hdel(keys.product(pid), "description")                  # HDEL
    if "expires_at" in f: pipe.zadd(keys.EXPIRY, {pid: f["expires_at"]})
    pipe.execute()
    refresh_priority(pid)
    events.log_event("product_updated", merchant["id"], pid, fields=list(f))
    if f.get("status") == "sold_out":
        events.log_event("stock_depleted", merchant["id"], pid)
    return get(pid)


def delete(merchant, pid):
    r = get_redis(); h = _own(merchant, pid)
    pipe = r.pipeline()
    pipe.delete(keys.product(pid)); pipe.zrem(keys.PRIORITY, pid); pipe.zrem(keys.EXPIRY, pid)
    pipe.srem(keys.merchant_products(merchant["id"]), pid); pipe.execute()
    events.log_event("product_deleted", merchant["id"], pid, name=h["name"])


def merchant_products(mid):
    sweep_expired(); r = get_redis()
    pipe = r.pipeline()
    for pid in sorted(r.smembers(keys.merchant_products(mid)), key=int, reverse=True): pipe.hgetall(keys.product(pid))
    return [view(h) for h in pipe.execute() if h]


def list_products(lat=None, lon=None, radius=None, city=None, category=None, q=None, sort="priority",
                  limit=60, prefs=None):
    """Produits DISPONIBLES. Avec une position : GEOSEARCH (commerces proches) puis produits de ces commerces."""
    sweep_expired(); r = get_redis(); t = now()
    radius = float(radius or Config.DEFAULT_RADIUS_KM)
    if lat is None and city in CITIES: lat, lon = CITIES[city]
    dist, pids = {}, []
    if lat is not None and lon is not None:
        shops = r.geosearch(keys.SHOPS_GEO, longitude=lon, latitude=lat, radius=radius, unit="km",
                            withdist=True, sort="ASC")                           # GEOSEARCH
        for member, d in shops:
            dist[member.split(":")[1]] = float(d)
        for mid in dist: pids += list(r.smembers(keys.merchant_products(mid)))
    else:
        pids = r.zrevrange(keys.PRIORITY, 0, -1)                                 # ZREVRANGE
    pipe = r.pipeline()
    for pid in pids: pipe.hgetall(keys.product(pid))
    out = []
    for h in pipe.execute():
        if not h or h["status"] != "available" or int(h["expires_at"]) <= t: continue
        p = view(h, t)
        if category and p["category"] != category: continue
        if q and q.lower() not in (p["name"] + " " + p.get("description", "") + " " + p["shop_name"]).lower(): continue
        p["distance_km"] = round(dist[str(p["merchant_id"])], 2) if dist else None
        if prefs is not None:
            p["reco_score"], p["reco_reasons"] = ranking.recommendation(p, p["distance_km"], radius, prefs, t)
        out.append(p)
    keyf = {"distance": lambda p: (p["distance_km"] is None, p["distance_km"] or 0),
            "price": lambda p: p["price_offer"],
            "recommended": lambda p: -p.get("reco_score", 0)}.get(sort, lambda p: -p["priority"])
    out.sort(key=keyf)
    return out[:limit]


def preferences(user):
    """Poids de catégories : préférence déclarée (1.0) + historique de réservations (HGETALL, normalisé)."""
    prefs = {}
    counts = {k: int(v) for k, v in get_redis().hgetall(keys.user_cats(user["id"])).items() if int(v) > 0}
    if counts:
        m = max(counts.values())
        prefs = {k: 0.8 * v / m for k, v in counts.items()}
    if user.get("pref_category"): prefs[user["pref_category"]] = 1.0
    return prefs


def recommend(user, lat=None, lon=None, radius=None, limit=6):
    return list_products(lat, lon, radius, sort="recommended", limit=limit, prefs=preferences(user))