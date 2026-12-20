"""Génère (si absent ou avec --regenerate) un jeu de données SYNTHÉTIQUE puis entraîne le modèle.
Usage :  python scripts/train_model.py [--regenerate]
"""
import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import numpy as np
import pandas as pd
from config import Config, CATEGORIES
from backend.ml import model

BASE = {"Boulangerie": 6, "Pâtisserie": 4, "Plats préparés": 5, "Fruits & légumes": 7,
        "Produits laitiers": 4, "Boissons": 3, "Autre": 2.5}


def generate(n=3000, seed=42):
    rng = np.random.default_rng(seed)
    rows = []
    for _ in range(n):
        cat = rng.choice(list(BASE)); wd = int(rng.integers(0, 7)); hour = int(rng.integers(6, 24))
        ratio = float(np.round(rng.uniform(0.10, 0.95), 2)); qty = int(rng.integers(1, 121))
        weekend = 1.25 if wd >= 5 else 1.0
        peak = 1 + 0.5 * np.exp(-((hour - 13) ** 2) / 8) + 0.6 * np.exp(-((hour - 19) ** 2) / 6)
        elastic = 1 + 1.6 * (0.9 - ratio)           # plus la remise est forte, plus la demande monte
        sat = qty ** 0.6                              # la demande croît moins vite que le stock
        hist = BASE[cat] * rng.uniform(0.8, 1.2)
        demand = BASE[cat] * 0.45 * weekend * peak * elastic * sat * 0.6 + 0.15 * hist + rng.normal(0, 0.8)
        rows.append([cat, wd, hour, ratio, qty, round(hist, 2), max(0, round(min(demand, qty * 1.3), 1))])
    df = pd.DataFrame(rows, columns=model.FEATURES + ["reserved_units"])
    df["source"] = "synthetic"
    return df


if __name__ == "__main__":
    if "--regenerate" in sys.argv or not Config.TRAINING_CSV.exists():
        generate().to_csv(Config.TRAINING_CSV, index=False)
        print("Jeu SYNTHÉTIQUE généré :", Config.TRAINING_CSV)
    m = model.train()
    print(f"Modèle entraîné et sauvegardé : MAE={m['mae']:.2f} unités, R²={m['r2']:.3f} (jeu synthétique)")