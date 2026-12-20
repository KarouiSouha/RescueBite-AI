"""Nom de toutes les clés Redis du projet (un seul endroit = facile à présenter)."""
PRODUCT_SEQ, USER_SEQ, RES_SEQ = "seq:product", "seq:user", "seq:reservation"
PRIORITY = "products:priority"        # Sorted Set : score de priorité
EXPIRY = "products:expiry"            # Sorted Set : score = date limite (epoch)
SHOPS_GEO = "shops:locations"         # GEO : position des commerces
USERS_BY_EMAIL = "users:by_email"     # Hash : email -> id utilisateur
MERCHANTS = "merchants:all"           # Set
EVENTS = "events:stream"              # Stream : journal des événements
STATS = "stats:global"                # Hash de compteurs
STATS_CAT = "stats:reserved_by_category"
STATS_PUB_CAT = "stats:published_by_category"
STATS_DAY = "stats:reserved_by_day"
CHAN_ALL = "notify:all"               # Pub/Sub : diffusion générale

def product(pid): return f"product:{pid}"
def user(uid): return f"user:{uid}"
def reservation(rid): return f"reservation:{rid}"
def merchant_products(mid): return f"merchant:{mid}:products"
def merchant_reservations(mid): return f"merchant:{mid}:reservations"
def user_reservations(uid): return f"user:{uid}:reservations"
def user_notifications(uid): return f"user:{uid}:notifications"
def user_cats(uid): return f"user:{uid}:category_counts"
def chan_user(uid): return f"notify:user:{uid}"
