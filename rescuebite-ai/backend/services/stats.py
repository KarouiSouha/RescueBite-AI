"""Indicateurs calculés à partir des compteurs réellement stockés dans Redis (aucune valeur inventée)."""
from datetime import date, timedelta
from backend.services import products
from backend.services.common import now
from backend.store import keys
from backend.store.client import get_redis


def global_stats():
    products.sweep_expired(); r = get_redis(); t = now()
    s = {k: int(v) for k, v in r.hgetall(keys.STATS).items()}
    pub_units = s.get("published_units", 0)
    avail = products.list_products(limit=1000)
    days = [(date.today() - timedelta(days=i)).isoformat() for i in range(6, -1, -1)]
    by_day = r.hmget(keys.STATS_DAY, days)
    stock_by_cat = {}
    for p in avail: stock_by_cat[p["category"]] = stock_by_cat.get(p["category"], 0) + p["stock"]
    return {
        "published": s.get("published", 0), "available": len(avail),
        "reservations": s.get("reservations", 0) - s.get("cancelled", 0),
        "reserved_units": s.get("reserved_units", 0), "saved_units": s.get("saved_units", 0),
        "active_merchants": len({p["merchant_id"] for p in avail}),
        "reservation_rate": round(100 * s.get("reserved_units", 0) / pub_units, 1) if pub_units else 0,
        "near_expiry": r.zcount(keys.EXPIRY, t, t + 2 * 3600),                 # ZCOUNT : expire dans < 2 h
        "charts": {"reserved_by_category": {k: int(v) for k, v in r.hgetall(keys.STATS_CAT).items() if int(v) > 0},
                   "reserved_by_day": {"labels": days, "values": [int(x or 0) for x in by_day]},
                   "stock_by_category": stock_by_cat},
    }
