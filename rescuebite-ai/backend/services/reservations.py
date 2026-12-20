"""Réservations : opérations atomiques (scripts Lua) + journal Stream + notifications Pub/Sub."""
from datetime import date
from backend.services import events, products
from backend.services.common import AppError, now
from backend.store import keys
from backend.store.client import get_redis, scripts

_ERR = {-1: ("Produit introuvable.", 404), -2: ("Ce produit n'est plus disponible.", 409),
        -3: ("La date limite de récupération est dépassée.", 409)}


def reserve(user, pid, qty):
    if user["role"] != "client": raise AppError("Seuls les clients peuvent réserver.", 403)
    try: qty = int(qty)
    except (TypeError, ValueError): raise AppError("Quantité invalide.")
    if qty < 1: raise AppError("La quantité doit être au moins 1.")
    products.sweep_expired()
    r = get_redis(); reserve_lua, _, _ = scripts()
    rid = r.incr(keys.RES_SEQ)
    code, extra = reserve_lua(keys=[keys.product(pid), keys.reservation(rid), keys.PRIORITY],
                              args=[qty, now(), rid, user["id"], pid])      # ATOMIQUE
    if code == -4: raise AppError(f"Stock insuffisant : il ne reste que {extra} unité(s).", 409)
    if code < 0: raise AppError(*_ERR[code])
    res = r.hgetall(keys.reservation(rid)); mid = res["merchant_id"]
    pipe = r.pipeline()
    pipe.zadd(keys.user_reservations(user["id"]), {rid: now()})
    pipe.zadd(keys.merchant_reservations(mid), {rid: now()})
    pipe.hincrby(keys.STATS, "reservations", 1); pipe.hincrby(keys.STATS, "reserved_units", qty)
    pipe.hincrby(keys.STATS_CAT, res["category"], qty); pipe.hincrby(keys.STATS_DAY, date.today().isoformat(), qty)
    pipe.hincrby(keys.user_cats(user["id"]), res["category"], qty)
    pipe.execute()
    events.log_event("reservation_created", user["id"], pid, reservation=rid, qty=qty, remaining=extra)
    events.notify(int(mid), "reservation", f"{user['name']} a réservé {qty} × {res['product_name']}.", reservation_id=rid, product_id=int(pid))
    events.notify(user["id"], "reservation_ok", f"Votre réservation est confirmée : {qty} × {res['product_name']}.", reservation_id=rid)
    if extra == 0:
        events.log_event("stock_depleted", user["id"], pid, name=res["product_name"])
        events.notify(None, "sold_out", f"« {res['product_name']} » est épuisé.", product_id=int(pid))
    else:
        products.refresh_priority(pid)
    return _view(r.hgetall(keys.reservation(rid))) | {"remaining": extra}


def _view(h):
    h = dict(h)
    for k in ("id", "product_id", "user_id", "qty", "created_at", "merchant_id"): h[k] = int(h[k])
    h["unit_price"] = float(h["unit_price"]); h["total"] = round(h["unit_price"] * h["qty"], 2)
    return h


def _get(rid):
    h = get_redis().hgetall(keys.reservation(rid))
    if not h: raise AppError("Réservation introuvable.", 404)
    return h


def cancel(user, rid):
    h = _get(rid)
    if user["id"] not in (int(h["user_id"]), int(h["merchant_id"])): raise AppError("Accès refusé.", 403)
    r = get_redis(); _, cancel_lua, _ = scripts()
    code, restocked = cancel_lua(keys=[keys.reservation(rid), keys.product(h["product_id"])], args=[now()])
    if code == -2: raise AppError("Cette réservation ne peut plus être annulée.", 409)
    qty = int(h["qty"])
    pipe = r.pipeline()
    pipe.hincrby(keys.STATS, "reserved_units", -qty); pipe.hincrby(keys.STATS, "cancelled", 1)
    pipe.hincrby(keys.STATS_CAT, h["category"], -qty); pipe.hincrby(keys.user_cats(h["user_id"]), h["category"], -qty)
    pipe.execute()
    products.refresh_priority(h["product_id"])
    events.log_event("reservation_cancelled", user["id"], h["product_id"], reservation=int(rid), qty=qty)
    other = int(h["merchant_id"]) if user["id"] == int(h["user_id"]) else int(h["user_id"])
    events.notify(other, "cancelled", f"Réservation annulée : {h['product_name']}.", reservation_id=int(rid))
    return _view(_get(rid))


def confirm_pickup(user, rid):
    h = _get(rid)
    if user["role"] != "merchant" or user["id"] != int(h["merchant_id"]): raise AppError("Accès refusé.", 403)
    _, _, transition = scripts()
    if not transition(keys=[keys.reservation(rid)], args=["reserved", "picked_up", "picked_at", now()]):
        raise AppError("Cette réservation n'est pas en attente de récupération.", 409)
    r = get_redis(); qty = int(h["qty"])
    r.hincrby(keys.STATS, "picked_up", 1); r.hincrby(keys.STATS, "saved_units", qty)
    events.log_event("pickup_confirmed", user["id"], h["product_id"], reservation=int(rid), qty=qty)
    events.notify(int(h["user_id"]), "pickup", f"Récupération confirmée : {qty} × {h['product_name']}. Merci d'avoir sauvé de la nourriture !", reservation_id=int(rid))
    return _view(_get(rid))


def list_for(user):
    r = get_redis()
    k = keys.merchant_reservations(user["id"]) if user["role"] == "merchant" else keys.user_reservations(user["id"])
    pipe = r.pipeline()
    for rid in r.zrevrange(k, 0, 99): pipe.hgetall(keys.reservation(rid))
    out = [_view(h) for h in pipe.execute() if h]
    if user["role"] == "merchant":
        names = {}
        for x in out:
            names.setdefault(x["user_id"], (r.hget(keys.user(x["user_id"]), "name") or "?"))
            x["client_name"] = names[x["user_id"]]
    return out