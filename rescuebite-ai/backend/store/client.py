"""Connexion Redis unique (redis-py) + scripts Lua atomiques."""
import redis
from config import Config

_client = None


def get_redis() -> redis.Redis:
    global _client
    if _client is None:
        _client = redis.Redis.from_url(Config.REDIS_URL, decode_responses=True)
    return _client


def reset_client():
    global _client
    _client = None


def ping() -> bool:
    try:
        return bool(get_redis().ping())
    except redis.RedisError:
        return False


# --- Scripts Lua : un script s'exécute d'un bloc dans Redis (aucune commande ne s'intercale) ---
# Réservation : vérification du stock + décrément + création de la réservation = UNE opération atomique.
RESERVE_LUA = """
local p = redis.call('HMGET', KEYS[1], 'stock','status','expires_at','name','price_offer','shop_name','category','merchant_id')
if not p[1] then return {-1,0} end                          -- produit introuvable
if p[2] ~= 'available' then return {-2,0} end                -- épuisé ou expiré
if tonumber(p[3]) <= tonumber(ARGV[2]) then return {-3,0} end -- date limite dépassée
local q = tonumber(ARGV[1]); local stock = tonumber(p[1])
if q > stock then return {-4, stock} end                     -- dépassement de stock refusé
local ns = redis.call('HINCRBY', KEYS[1], 'stock', -q)
redis.call('HINCRBY', KEYS[1], 'reserved_total', q)
if ns == 0 then
  redis.call('HSET', KEYS[1], 'status', 'sold_out')
  redis.call('ZREM', KEYS[3], ARGV[5])
end
redis.call('HSET', KEYS[2], 'id', ARGV[3], 'product_id', ARGV[5], 'user_id', ARGV[4], 'qty', q,
  'status', 'reserved', 'created_at', ARGV[2], 'product_name', p[4], 'unit_price', p[5],
  'shop_name', p[6], 'category', p[7], 'merchant_id', p[8])
return {1, ns}
"""

# Annulation : remet le stock et rend le produit disponible s'il était épuisé.
CANCEL_LUA = """
local st = redis.call('HMGET', KEYS[1], 'status','qty')
if not st[1] then return {-1,0} end
if st[1] ~= 'reserved' then return {-2,0} end
redis.call('HSET', KEYS[1], 'status', 'cancelled')
if redis.call('EXISTS', KEYS[2]) == 0 then return {1,0} end
redis.call('HINCRBY', KEYS[2], 'stock', st[2])
redis.call('HINCRBY', KEYS[2], 'reserved_total', -tonumber(st[2]))
local ps = redis.call('HMGET', KEYS[2], 'status','expires_at')
if ps[1] == 'sold_out' and tonumber(ps[2]) > tonumber(ARGV[1]) then
  redis.call('HSET', KEYS[2], 'status', 'available'); return {1,1}
end
return {1,0}
"""

# Transition d'état conditionnelle (ex. reserved -> picked_up), atomique.
TRANSITION_LUA = """
if redis.call('HGET', KEYS[1], 'status') == ARGV[1] then
  redis.call('HSET', KEYS[1], 'status', ARGV[2], ARGV[3], ARGV[4]); return 1
end
return 0
"""


def scripts():
    r = get_redis()
    return r.register_script(RESERVE_LUA), r.register_script(CANCEL_LUA), r.register_script(TRANSITION_LUA)
