# RescueBite AI

Plateforme de gestion des surplus alimentaires : **Flask + Redis + scikit-learn**, 100 % locale, gratuite, sans API externe.
TP10 NoSQL (ISET Bizerte). Rapport : `docs/RAPPORT.md` · Démo : `docs/DEMO.md`.

> Le modèle ML est entraîné sur des données **synthétiques** (`data/training_data.csv`). Les commerces, clients et produits créés par `init_redis.py` sont **fictifs** et marqués « démo ».

## 1. Prérequis (Windows)
- Python 3.10+ (`py --version`) — cochez « Add Python to PATH » à l'installation.
- Redis **6.2 ou plus** (GEOSEARCH). Le plus simple : **Docker Desktop**. Alternative : WSL (voir plus bas).

## 2. Installer et démarrer Redis
Avec Docker (PowerShell) :
```powershell
docker run -d --name rescuebite-redis -p 6379:6379 redis:7
docker exec rescuebite-redis redis-cli ping      # doit répondre PONG
```
Redémarrer plus tard : `docker start rescuebite-redis`.

Alternative WSL (Ubuntu) : `wsl --install`, puis dans Ubuntu :
`sudo apt update && sudo apt install -y redis-server && sudo service redis-server start && redis-cli ping`

## 3. Environnement Python et dépendances
```powershell
cd rescuebite-ai
py -m venv venv
venv\Scripts\activate
pip install -r requirements.txt
```
(Si l'activation est bloquée : `Set-ExecutionPolicy -Scope Process Bypass`.)

## 4. Configuration
```powershell
copy .env.example .env
```
Modifiez `SECRET_KEY` et, si besoin, `REDIS_URL` (défaut `redis://localhost:6379/0`).

## 5. Données de démonstration et modèle ML
```powershell
python scripts/train_model.py          # génère le jeu synthétique + entraîne le Random Forest
python scripts/init_redis.py --reset   # 4 commerçants, 1 client, 8 produits fictifs
```
Comptes (mot de passe `demo1234`) : `client@demo.tn`, `boulangerie@demo.tn`, `patisserie@demo.tn`, `traiteur@demo.tn`, `epicerie@demo.tn`.

## 6. Lancer
```powershell
python app.py
```
Ouvrir http://localhost:5000 (ou lancer `run.bat`, qui fait les étapes 5-6 et vérifie Redis).

## 7. Tests
```powershell
python -m pytest tests -q
```
Les tests utilisent la base Redis n°15 (vidée à chaque test) ; votre base 0 n'est pas touchée.

## Structure
```
app.py  config.py  requirements.txt  run.bat
backend/  routes/ (API + pages) · services/ (métier) · store/ (clés Redis, client, scripts Lua) · ml/ (modèle)
frontend/ templates/ · static/{css,js,vendor}   (Bootstrap, Chart.js, Leaflet embarqués)
data/     training_data.csv (synthétique) · model.joblib
scripts/  init_redis.py · train_model.py        tests/  docs/
```

## Limites connues
- Fond de carte OpenStreetMap : nécessite Internet (les marqueurs et résultats fonctionnent sans).
- Le serveur Flask de développement est utilisé (suffisant pour la démonstration).
- Persistance : activez RDB/AOF de Redis pour conserver les données après un redémarrage de Redis.
- La modification manuelle du stock par le commerçant n'est pas verrouillée contre une réservation simultanée (dernier écrit gagne) ; les réservations, elles, sont atomiques.
# RescueBite-AI
