# Scénario de démonstration (5 à 8 minutes)

Préparation : Redis démarré, `python scripts/train_model.py`, `python scripts/init_redis.py --reset`, `python app.py`.
Ouvrir **deux fenêtres de navigateur** (une normale = client, une privée = commerçant) et un terminal `redis-cli`
(`docker exec -it rescuebite-redis redis-cli`).

| # | Minutes | Action | Ce qu'on montre / dit |
|---|---|---|---|
| 1 | 0:00 | Page d'accueil, puis « À propos » | Problème du gaspillage ; pourquoi Redis (temps réel, atomicité, structures natives) |
| 2 | 1:00 | Fenêtre privée : connexion `boulangerie@demo.tn` / `demo1234` | Espace commerçant, stock et réservations |
| 3 | 1:30 | « Publier » : ex. « Pain complet », Boulangerie, 12 unités, 1,2 → 0,6 DT, limite dans 3 h ; cliquer « Estimer la demande (ML) » avant de publier | Prédiction ML + explication (what-if remise). Publier |
| 4 | 2:30 | Fenêtre normale : connexion `client@demo.tn` | Tableau de bord, recommandations (règles) |
| 5 | 3:00 | « Explorer » → « Autour de ma position » (ou ville = Bizerte, rayon 10 km) | Recherche GEO ; carte ; tri par priorité |
| 6 | 3:45 | Ouvrir « Pain complet » | Score de priorité détaillé : badges ML / règle |
| 7 | 4:15 | Réserver 4 unités | Toast de confirmation ; la fenêtre commerçant reçoit une notification en direct (Pub/Sub) |
| 8 | 4:45 | Rafraîchir la fiche | Stock 12 → 8 ; essayer de réserver 20 → refus « stock insuffisant » |
| 9 | 5:15 | Page « AI Insights » | Journal d'événements (Stream), modèle (synthétique, MAE), classement, graphiques ; encart « Redis en direct » |
| 10 | 6:15 | Côté commerçant : « Remis » sur la réservation | Notification au client ; compteur « unités sauvées » |
| 11 | 6:45 | Terminal redis-cli (commandes ci-dessous) | Données réellement stockées |

## Commandes redis-cli à montrer
```
HGETALL product:101                       # Hash : fiche produit (stock, prix, statut, priority…)
HGET product:101 stock                    # lecture d'un champ
ZREVRANGE products:priority 0 4 WITHSCORES   # Sorted Set : classement par priorité
ZRANGEBYSCORE products:expiry -inf +inf WITHSCORES LIMIT 0 3   # dates limites (epoch)
GEOSEARCH shops:locations FROMLONLAT 9.8739 37.2744 BYRADIUS 20 km ASC WITHDIST   # commerces proches de Bizerte
XRANGE events:stream - + COUNT 5          # Stream : journal des événements
XLEN events:stream
SMEMBERS merchant:1:products              # Set : produits d'un commerçant
LRANGE user:5:notifications 0 2           # List : historique des notifications
HGETALL reservation:1
```
Pub/Sub en direct : dans redis-cli, `SUBSCRIBE notify:all`, puis publier un produit depuis le navigateur.
(`PSUBSCRIBE notify:*` pour tout écouter.)

## Questions probables de l'enseignante
- *Pourquoi pas SQL ?* Voir rapport §3 : atomicité Lua, structures natives, latence ; mais Redis est moins adapté aux requêtes analytiques et à la durabilité stricte.
- *Comment évitez-vous la survente ?* Script Lua `RESERVE_LUA` (backend/store/client.py) : lecture du stock, test, décrément et création de la réservation en un bloc atomique ; test de concurrence : 30 clients, 10 unités → 10 réservations.
- *Le ML est-il réel ?* Oui, un Random Forest entraîné localement, mais sur données synthétiques ; l'application l'indique partout.
