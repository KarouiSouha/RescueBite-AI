"""Module Machine Learning LOCAL (scikit-learn) : prédiction de la demande d'un produit.

Modèle : RandomForestRegressor. Cible : nombre d'unités susceptibles d'être réservées.
ATTENTION : le jeu d'entraînement fourni (data/training_data.csv) est SYNTHÉTIQUE
(généré par scripts/train_model.py). Il n'est pas issu de données réelles.
"""
import joblib
import numpy as np
import pandas as pd
from sklearn.compose import ColumnTransformer
from sklearn.ensemble import RandomForestRegressor
from sklearn.metrics import mean_absolute_error, r2_score
from sklearn.model_selection import train_test_split
from sklearn.pipeline import Pipeline
from sklearn.preprocessing import OneHotEncoder

from config import Config

FEATURES = ["category", "weekday", "hour", "price_ratio", "quantity", "history"]
LABELS = {"category": "catégorie", "weekday": "jour de la semaine", "hour": "heure",
          "price_ratio": "remise (prix proposé / prix initial)", "quantity": "quantité proposée",
          "history": "historique de la catégorie"}
_cache = {"bundle": None}


def train(csv_path=None, model_path=None):
    df = pd.read_csv(csv_path or Config.TRAINING_CSV)
    X, y = df[FEATURES], df["reserved_units"]
    Xtr, Xte, ytr, yte = train_test_split(X, y, test_size=0.2, random_state=42)
    pre = ColumnTransformer([("cat", OneHotEncoder(handle_unknown="ignore"), ["category"])],
                            remainder="passthrough")
    pipe = Pipeline([("pre", pre), ("rf", RandomForestRegressor(
        n_estimators=200, min_samples_leaf=2, random_state=42, n_jobs=-1))])
    pipe.fit(Xtr, ytr)
    pred = pipe.predict(Xte)
    bundle = {
        "pipeline": pipe,
        "metrics": {"mae": float(mean_absolute_error(yte, pred)), "r2": float(r2_score(yte, pred))},
        "n_samples": int(len(df)), "synthetic": True,
        "quantity_range": [int(df.quantity.min()), int(df.quantity.max())],
        "ratio_range": [float(df.price_ratio.min()), float(df.price_ratio.max())],
        "cat_means": df.groupby("category")["reserved_units"].mean().round(2).to_dict(),
    }
    joblib.dump(bundle, model_path or Config.MODEL_PATH)
    _cache["bundle"] = bundle
    return bundle["metrics"]


def load(force=False):
    if _cache["bundle"] is None or force:
        try:
            _cache["bundle"] = joblib.load(Config.MODEL_PATH)
        except FileNotFoundError:
            _cache["bundle"] = None
    return _cache["bundle"]


def model_info():
    b = load()
    if not b:
        return {"available": False, "message": "Modèle non entraîné : lancez scripts/train_model.py"}
    rf = b["pipeline"].named_steps["rf"]
    names = b["pipeline"].named_steps["pre"].get_feature_names_out()
    agg = {}
    for n, imp in zip(names, rf.feature_importances_):
        base = n.split("__", 1)[1]
        key = "category" if base.startswith("category_") else base
        agg[key] = agg.get(key, 0) + float(imp)
    imps = sorted(({"feature": k, "label": LABELS.get(k, k), "importance": round(v, 3)}
                   for k, v in agg.items()), key=lambda d: -d["importance"])
    return {"available": True, "algorithm": "RandomForestRegressor (200 arbres)",
            "n_samples": b["n_samples"], "mae": round(b["metrics"]["mae"], 2),
            "r2": round(b["metrics"]["r2"], 3), "synthetic": b["synthetic"],
            "importances": imps,
            "note": "Entraîné sur un jeu de données SYNTHÉTIQUE (démonstration), pas sur des données réelles."}


def _row(category, weekday, hour, ratio, quantity, history):
    return pd.DataFrame([{"category": category, "weekday": weekday, "hour": hour,
                          "price_ratio": ratio, "quantity": quantity, "history": history}])


def predict_demand(category, weekday, hour, price_ratio, quantity, history=None):
    """Retourne une estimation de demande (unités), un intervalle, une explication et un indicateur de fiabilité."""
    b = load()
    if not b:
        return {"reliable": False, "value": None,
                "message": "Modèle indisponible : aucune prédiction possible (voir scripts/train_model.py)."}
    problems = []
    if category not in b["cat_means"]:
        problems.append(f"catégorie « {category} » absente des données d'entraînement")
    if not b["quantity_range"][0] <= quantity <= b["quantity_range"][1]:
        problems.append(f"quantité {quantity} hors de la plage vue à l'entraînement {b['quantity_range']}")
    if not b["ratio_range"][0] - 0.01 <= price_ratio <= b["ratio_range"][1] + 0.01:
        problems.append(f"remise de {round((1 - price_ratio) * 100)} % hors de la plage vue à l'entraînement "
                        f"({round((1 - b['ratio_range'][1]) * 100)} % à {round((1 - b['ratio_range'][0]) * 100)} %)")
    if not 6 <= hour <= 23:
        problems.append(f"heure {hour} h hors de la plage vue à l'entraînement (6 h à 23 h)")
    if b["metrics"]["r2"] < 0.3:
        problems.append("qualité du modèle insuffisante (R² < 0,3)")
    if problems:
        return {"reliable": False, "value": None,
                "message": "Prédiction non fiable : " + " ; ".join(problems) + ". Un score neutre est utilisé."}
    hist_default = history is None
    if hist_default:
        history = b["cat_means"][category]
    pipe = b["pipeline"]
    X = _row(category, weekday, hour, price_ratio, quantity, history)
    # Dispersion entre arbres = incertitude (percentiles 10 / 90)
    Xt = pipe.named_steps["pre"].transform(X)
    trees = np.array([t.predict(Xt)[0] for t in pipe.named_steps["rf"].estimators_])
    value = float(trees.mean())
    low, high = float(np.percentile(trees, 10)), float(np.percentile(trees, 90))
    # What-if : effet d'une remise plus forte (prédiction réelle du modèle)
    alt_ratio = max(b["ratio_range"][0], price_ratio - 0.2)
    alt = float(pipe.predict(_row(category, weekday, hour, alt_ratio, quantity, history))[0])
    days = ["lundi", "mardi", "mercredi", "jeudi", "vendredi", "samedi", "dimanche"]
    expl = (f"Pour « {category} » le {days[weekday]} vers {hour} h avec une remise de "
            f"{round((1 - price_ratio) * 100)} %, le modèle estime ~{value:.1f} unité(s) demandée(s) "
            f"(intervalle 10–90 % : {low:.1f}–{high:.1f}).")
    if alt_ratio < price_ratio - 0.01:
        expl += f" Avec une remise de {round((1 - alt_ratio) * 100)} %, l'estimation passerait à ~{alt:.1f}."
    if hist_default:
        expl += " (Historique réel insuffisant : moyenne du jeu synthétique utilisée.)"
    return {"reliable": True, "value": round(value, 2), "low": round(low, 2), "high": round(high, 2),
            "message": expl, "mae": round(b["metrics"]["mae"], 2), "source": "Machine Learning (synthétique)"}