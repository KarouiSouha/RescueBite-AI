"""Initialise Redis avec des données de DÉMONSTRATION (fictives : commerces et clients inventés).
Usage :  python scripts/init_redis.py [--reset]     (--reset vide la base Redis courante avant)
Comptes démo (mot de passe : demo1234) :
  commerçants : boulangerie@demo.tn, patisserie@demo.tn, traiteur@demo.tn
  client      : client@demo.tn
"""
import sys, time
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from backend.services import auth, products
from backend.store import keys
from backend.store.client import get_redis, ping

if not ping(): raise SystemExit("Redis inaccessible : démarrez-le d'abord (voir README).")
r = get_redis()
if "--reset" in sys.argv: r.flushdb(); print("Base Redis vidée.")
if r.hget(keys.USERS_BY_EMAIL, "boulangerie@demo.tn"):
    raise SystemExit("Les données de démo existent déjà (utilisez --reset pour repartir de zéro).")

H = 3600
MERCHANTS = [
    ("boulangerie@demo.tn", "Boulangerie El Medina (démo)", "Bizerte", 37.2744, 9.8739),
    ("patisserie@demo.tn", "Pâtisserie Les Délices (démo)", "Tunis", 36.8065, 10.1815),
    ("traiteur@demo.tn", "Traiteur Dar Sousse (démo)", "Sousse", 35.8256, 10.6369),
    ("epicerie@demo.tn", "Épicerie Corniche (démo)", "Bizerte", 37.2810, 9.8600),
]
PRODUCTS = {  # email -> [(nom, catégorie, stock, prix initial, prix proposé, heures restantes)]
    "boulangerie@demo.tn": [("Baguettes du soir", "Boulangerie", 15, 0.4, 0.2, 1.5), ("Croissants", "Boulangerie", 10, 1.2, 0.6, 3)],
    "patisserie@demo.tn": [("Assortiment de gâteaux", "Pâtisserie", 8, 12, 5, 2.5), ("Millefeuilles", "Pâtisserie", 6, 4.5, 2, 6)],
    "traiteur@demo.tn": [("Couscous aux légumes", "Plats préparés", 12, 9, 4, 4), ("Salades composées", "Plats préparés", 9, 6, 3, 8)],
    "epicerie@demo.tn": [("Lot de légumes frais", "Fruits & légumes", 20, 5, 2, 10), ("Yaourts (DLC proche)", "Produits laitiers", 24, 1.2, 0.5, 20)],
}
profiles = {}
for email, shop, city, lat, lon in MERCHANTS:
    profiles[email] = auth.register({"name": shop.split(" (")[0], "email": email, "password": "demo1234", "role": "merchant",
                                     "shop_name": shop, "city": city, "lat": lat, "lon": lon, "demo": 1})
auth.register({"name": "Client Démo", "email": "client@demo.tn", "password": "demo1234", "role": "client",
               "pref_category": "Pâtisserie", "demo": 1})
for email, items in PRODUCTS.items():
    for name, cat, stock, pi, po, hrs in items:
        products.create(profiles[email], {"name": name, "category": cat, "stock": stock, "price_initial": pi,
                                          "price_offer": po, "expires_at": time.time() + hrs * H,
                                          "description": "Produit de démonstration.", "demo": 1})
print("Données de démo créées : 4 commerçants, 1 client, 8 produits.")
print("Connexion : client@demo.tn / boulangerie@demo.tn  (mot de passe : demo1234)")
