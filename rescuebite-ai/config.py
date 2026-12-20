"""Configuration centrale. Les variables peuvent venir de l'environnement ou d'un fichier .env."""
import os
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent

# Mini-lecteur de .env (évite une dépendance supplémentaire)
_env = BASE_DIR / ".env"
if _env.exists():
    for line in _env.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if line and not line.startswith("#") and "=" in line:
            k, v = line.split("=", 1)
            os.environ.setdefault(k.strip(), v.strip())


class Config:
    REDIS_URL = os.getenv("REDIS_URL", "redis://localhost:6379/0")
    SECRET_KEY = os.getenv("SECRET_KEY", "dev-secret-change-me")
    MODEL_PATH = BASE_DIR / "data" / "model.joblib"
    TRAINING_CSV = BASE_DIR / "data" / "training_data.csv"
    DEFAULT_RADIUS_KM = 15


CATEGORIES = ["Boulangerie", "Pâtisserie", "Plats préparés", "Fruits & légumes",
              "Produits laitiers", "Boissons", "Autre"]

# Centres de villes (lat, lon) : sert à la recherche par ville si la géolocalisation est refusée
CITIES = {
    "Tunis": (36.8065, 10.1815), "Ariana": (36.8665, 10.1647), "Bizerte": (37.2744, 9.8739),
    "Nabeul": (36.4513, 10.7357), "Sousse": (35.8256, 10.6369), "Sfax": (34.7406, 10.7603),
}
