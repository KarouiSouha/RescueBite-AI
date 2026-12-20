"""Règles métier de classement (PAS du Machine Learning, sauf la composante « demande » qui vient du modèle).

Score de priorité (0-100) = risque de gaspillage :
    50 % urgence (règle)  +  20 % quantité (règle)  +  30 % demande non couverte (ML)
Recommandation personnalisée (0-100) = règles pondérées : proximité, catégorie, prix, disponibilité, délai.
"""
from backend.services.common import clamp, now

W_PRIORITY = {"urgency": 0.5, "stock": 0.2, "demand": 0.3}
W_RECO = {"proximity": 0.30, "category": 0.25, "deadline": 0.20, "price": 0.15, "availability": 0.10}


def urgency(expires_at, t=None):
    """1 si <= 0h restant ; 0 si >= 24 h. Règle linéaire."""
    hours = (expires_at - (t or now())) / 3600
    return clamp(1 - hours / 24)


def priority(stock, expires_at, predicted_demand=None, t=None):
    """Retourne (score, détail). predicted_demand=None -> composante neutre (0.5), signalée."""
    u = urgency(expires_at, t)
    s = clamp(stock / 20)
    if predicted_demand is None:
        d, d_src = 0.5, "neutre (prédiction non fiable ou absente)"
    else:
        d, d_src = 1 - clamp(predicted_demand / max(stock, 1)), "Machine Learning"
    score = 100 * (W_PRIORITY["urgency"] * u + W_PRIORITY["stock"] * s + W_PRIORITY["demand"] * d)
    return round(score, 2), {
        "urgency": {"value": round(u, 2), "weight": W_PRIORITY["urgency"], "source": "règle métier"},
        "stock": {"value": round(s, 2), "weight": W_PRIORITY["stock"], "source": "règle métier"},
        "demand": {"value": round(d, 2), "weight": W_PRIORITY["demand"], "source": d_src}}


def recommendation(p, distance_km, radius_km, pref_cats, t=None):
    """pref_cats : dict catégorie -> poids 0..1 (préférence déclarée + historique de réservations)."""
    parts, reasons = {}, []
    if distance_km is not None:
        parts["proximity"] = clamp(1 - distance_km / radius_km)
        reasons.append(f"à {distance_km:.1f} km")
    parts["category"] = pref_cats.get(p["category"], 0)
    if parts["category"] > 0: reasons.append("catégorie qui vous intéresse")
    parts["deadline"] = urgency(p["expires_at"], t)
    if parts["deadline"] > 0.6: reasons.append("à récupérer bientôt")
    parts["price"] = clamp(p["discount_pct"] / 100 / 0.7)
    if p["discount_pct"] >= 40: reasons.append(f"-{p['discount_pct']} %")
    parts["availability"] = clamp(p["stock"] / 5)
    wsum = sum(W_RECO[k] for k in parts)           # renormalise si la distance est inconnue
    score = 100 * sum(W_RECO[k] * v for k, v in parts.items()) / wsum
    return round(score, 1), reasons
