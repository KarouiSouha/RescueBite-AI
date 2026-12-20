# RescueBite AI : gestion intelligente des surplus alimentaires avec Redis

TP10 – Atelier NoSQL – ISET Bizerte – Enseignante : Safa Mahouachi

## 1. Problématique

Chaque jour, boulangeries, restaurants et commerces alimentaires jettent des produits encore consommables. Le problème est double : le gaspillage, et la difficulté de relier rapidement un surplus qui expire dans quelques heures à des personnes intéressées et proches. La valeur d'un surplus décroît avec le temps : la donnée est donc éphémère, concurrente (plusieurs clients visent le même stock) et géographique.

## 2. Solution

RescueBite AI est une application web locale (Flask + Redis). Les commerçants publient un surplus (quantité, prix réduit, heure limite) ; les clients le recherchent près de chez eux, le réservent et le récupèrent. Le commerçant confirme la remise. Des notifications arrivent en direct, un classement met en avant les produits les plus menacés, et un module d'apprentissage automatique estime la demande. Tout fonctionne en local, sans service payant ni API externe.

## 3. Pourquoi Redis, et pas une base relationnelle ?

- **Vitesse et temps réel** : les données vivent en mémoire (latence de l'ordre de la milliseconde) ; or un surplus ne vit que quelques heures et l'écran doit refléter le stock instantanément.
- **Atomicité sans verrou lourd** : la réservation (vérifier le stock, décrémenter, enregistrer) est un script Lua exécuté d'un seul bloc. Deux clients ne peuvent pas obtenir la même dernière unité. En SQL, cela demande une transaction avec verrouillage de ligne.
- **Structures natives adaptées** : classement (Sorted Set), recherche par distance (GEO), journal d'événements (Stream), diffusion (Pub/Sub). Une base relationnelle exige jointures, index spatiaux, tables d'événements et interrogation périodique (polling) pour les obtenir.
- **Limites assumées** : Redis est moins adapté aux requêtes analytiques complexes et à la durabilité stricte ; pour un historique long, on ajouterait une base relationnelle ou documentaire en complément.

## 4. Structures Redis utilisées

| Structure | Clé | Rôle | Commandes |
|---|---|---|---|
| Hash | `product:101`, `user:1`, `reservation:3` | Fiches détaillées ; compteurs de stock | HSET, HGET, HGETALL, HDEL, HINCRBY |
| Sorted Set | `products:priority` | Classement par score de priorité | ZADD, ZREVRANGE, ZREM |
| Sorted Set | `products:expiry` | Détection des produits expirés (score = date limite) | ZRANGEBYSCORE, ZCOUNT |
| GEO | `shops:locations` | Commerces proches d'un point | GEOADD, GEOSEARCH |
| Stream | `events:stream` | Journal : publication, réservation, annulation, remise, épuisement | XADD, XRANGE, XREAD |
| Pub/Sub | `notify:user:<id>`, `notify:all` | Notifications en direct (relayées au navigateur en SSE) | PUBLISH, SUBSCRIBE |
| Set / List | `merchant:1:products`, `user:1:notifications` | Index et historique court | SADD, SMEMBERS, LPUSH, LTRIM |

Exemple : lorsqu'un client réserve 2 unités, le script Lua décrémente `stock` dans le Hash du produit, crée le Hash de réservation, et retire le produit du Sorted Set s'il est épuisé. Un XADD journalise l'événement et un PUBLISH prévient le commerçant.

## 5. Module Machine Learning (local, scikit-learn)

- **Prédiction de la demande** : Random Forest (200 arbres) à partir de la catégorie, du jour, de l'heure, de la remise, de la quantité et de l'historique de la catégorie. L'application affiche l'estimation, un intervalle et une explication ; si la prédiction n'est pas fiable (catégorie ou quantité hors de la plage d'entraînement), elle le dit et un score neutre est utilisé.
- **Honnêteté sur les données** : le jeu d'entraînement est **synthétique** (généré par `scripts/train_model.py`). Les scores obtenus (MAE ≈ 1,3 unité, R² ≈ 0,96 sur le jeu de test) valent pour ce jeu et ne prouvent rien sur le monde réel.
- **Ce qui n'est pas du ML** : le score de priorité (50 % urgence, 20 % quantité, 30 % demande non couverte) et la recommandation (proximité, catégorie préférée, prix, disponibilité, délai) sont des règles pondérées, explicables. Seule la composante « demande » du score provient du modèle.

## 6. Architecture

Navigateur (HTML/Bootstrap/JS, Chart.js, Leaflet) → API Flask (routes) → services métier (produits, réservations, auth, classement, stats) → Redis (toutes les données) et modèle ML (fichier joblib local). Les bibliothèques front sont embarquées : l'application fonctionne hors ligne, sauf le fond de carte OpenStreetMap.

## 7. Résultats et conclusion

La suite de 11 tests automatisés (exécutée sur un Redis 7.0 local) vérifie : connexion, inscription/authentification, CRUD produits, recherche géographique, classement et expiration, réservation, notifications Pub/Sub, journal Stream, annulation, confirmation, modèle ML et absence de survente sous concurrence (30 clients simultanés pour 10 unités : exactement 10 réservations). Limites : pas de test automatisé du navigateur ; le modèle repose sur des données synthétiques ; Redis étant en mémoire, une persistance (RDB/AOF) doit être activée pour un usage réel. Redis joue ici un rôle central : chaque fonctionnalité repose sur une structure choisie pour son besoin.
