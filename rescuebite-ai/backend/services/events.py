"""Journal d'événements (Redis Stream) + notifications temps réel (Redis Pub/Sub)."""
import json
from backend.store import keys
from backend.store.client import get_redis
from backend.services.common import now


def log_event(etype, user_id="", product_id="", **details):
    """XADD : ajoute un événement immuable au journal (plafonné à ~2000 entrées)."""
    return get_redis().xadd(keys.EVENTS, {"type": etype, "ts": now(), "user_id": str(user_id),
                                          "product_id": str(product_id), "details": json.dumps(details, ensure_ascii=False)},
                            maxlen=2000, approximate=True)


def _fmt(entry):
    eid, f = entry
    try: d = json.loads(f.get("details", "{}"))
    except ValueError: d = {}
    return {"id": eid, "type": f.get("type"), "ts": int(f.get("ts", 0)), "user_id": f.get("user_id"),
            "product_id": f.get("product_id"), "details": d}


def recent_events(count=20):
    """XREVRANGE : les derniers événements (du plus récent au plus ancien)."""
    return [_fmt(e) for e in get_redis().xrevrange(keys.EVENTS, count=count)]


def events_after(last_id="0-0", count=50):
    """XREAD : lit les nouveaux événements publiés après last_id (sans bloquer)."""
    res = get_redis().xread({keys.EVENTS: last_id}, count=count)
    return [_fmt(e) for _, entries in res for e in entries]


def history(start="-", end="+", count=50):
    """XRANGE : relecture chronologique du journal."""
    return [_fmt(e) for e in get_redis().xrange(keys.EVENTS, start, end, count=count)]


def notify(user_id, ntype, message, **data):
    """PUBLISH : diffuse en direct (user_id=None -> tous). L'historique par utilisateur est gardé dans une List."""
    r = get_redis()
    payload = json.dumps({"type": ntype, "message": message, "ts": now(), **data}, ensure_ascii=False)
    if user_id is None:
        return r.publish(keys.CHAN_ALL, payload)
    k = keys.user_notifications(user_id)
    pipe = r.pipeline()
    pipe.lpush(k, payload); pipe.ltrim(k, 0, 19)
    pipe.publish(keys.chan_user(user_id), payload)
    return pipe.execute()[-1]


def user_notifications(user_id, count=20):
    return [json.loads(x) for x in get_redis().lrange(keys.user_notifications(user_id), 0, count - 1)]
