"""Comptes utilisateurs : Hash user:{id}, index email -> id (HSETNX = unicité atomique)."""
import re
from werkzeug.security import check_password_hash, generate_password_hash
from backend.store import keys
from backend.store.client import get_redis
from backend.services.common import AppError, now
from config import CATEGORIES, CITIES

PUBLIC_FIELDS = ("id", "name", "email", "role", "shop_name", "city", "lat", "lon", "pref_category", "demo")


def public(h):
    if not h: return None
    out = {k: h[k] for k in PUBLIC_FIELDS if k in h}
    for k in ("lat", "lon"):
        if k in out: out[k] = float(out[k])
    out["id"] = int(out["id"])
    return out


def register(d):
    r = get_redis()
    name, email = (d.get("name") or "").strip(), (d.get("email") or "").strip().lower()
    password, role = d.get("password") or "", d.get("role")
    if not name: raise AppError("Le nom est obligatoire.")
    if not re.match(r"^[^@\s]+@[^@\s]+\.[^@\s]+$", email): raise AppError("Adresse e-mail invalide.")
    if len(password) < 8: raise AppError("Le mot de passe doit contenir au moins 8 caractères.")
    if role not in ("client", "merchant"): raise AppError("Rôle invalide.")
    uid = r.incr(keys.USER_SEQ)
    if not r.hsetnx(keys.USERS_BY_EMAIL, email, uid):          # atomique : un seul gagnant
        raise AppError("Cette adresse e-mail est déjà utilisée.", 409)
    user = {"id": uid, "name": name, "email": email, "role": role, "created_at": now(),
            "password_hash": generate_password_hash(password), "demo": 1 if d.get("demo") else 0}
    if role == "merchant":
        city = d.get("city") or ""
        shop = (d.get("shop_name") or "").strip()
        if not shop: raise AppError("Le nom du commerce est obligatoire.")
        try:
            lat, lon = float(d["lat"]), float(d["lon"])
        except (KeyError, TypeError, ValueError):
            if city not in CITIES: raise AppError("Choisissez une ville ou indiquez des coordonnées.")
            lat, lon = CITIES[city]
        if not (-90 <= lat <= 90 and -180 <= lon <= 180): raise AppError("Coordonnées invalides.")
        user.update(shop_name=shop, city=city or "—", lat=lat, lon=lon)
    else:
        pref = d.get("pref_category")
        if pref and pref not in CATEGORIES: raise AppError("Catégorie préférée invalide.")
        user["pref_category"] = pref or ""
    pipe = r.pipeline()
    pipe.hset(keys.user(uid), mapping=user)                      # HSET : profil complet
    if role == "merchant":
        pipe.geoadd(keys.SHOPS_GEO, (user["lon"], user["lat"], f"shop:{uid}"))   # GEOADD
        pipe.sadd(keys.MERCHANTS, uid)
    pipe.execute()
    return public(r.hgetall(keys.user(uid)))


def login(email, password):
    r = get_redis()
    uid = r.hget(keys.USERS_BY_EMAIL, (email or "").strip().lower())     # HGET
    h = r.hgetall(keys.user(uid)) if uid else None
    if not h or not check_password_hash(h["password_hash"], password or ""):
        raise AppError("E-mail ou mot de passe incorrect.", 401)
    return public(h)


def get_user(uid):
    return public(get_redis().hgetall(keys.user(uid))) if uid else None


def set_pref_category(uid, cat):
    get_redis().hset(keys.user(uid), "pref_category", cat)
