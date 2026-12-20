"""Pages HTML (rendu Jinja). Les données sont chargées côté navigateur via l'API."""
from functools import wraps
from flask import Blueprint, redirect, render_template, session, url_for
from backend.services import auth
from config import CATEGORIES, CITIES

pages = Blueprint("pages", __name__)


def _user(): return auth.get_user(session.get("uid"))


def need(role=None):
    def deco(fn):
        @wraps(fn)
        def w(*a, **kw):
            u = _user()
            if not u: return redirect(url_for("pages.login"))
            if role and u["role"] != role: return redirect(url_for("pages.home_redirect"))
            return fn(*a, **kw)
        return w
    return deco


@pages.app_context_processor
def ctx(): return {"me": _user(), "CATEGORIES": CATEGORIES, "CITIES": CITIES}


def page(name, title): return render_template(name, page=name.split(".")[0], title=title)


@pages.route("/")
def landing(): return page("landing.html", "Accueil")
@pages.route("/about")
def about(): return page("about.html", "À propos")
@pages.route("/login")
def login(): return page("auth.html", "Connexion")
@pages.route("/home")
def home_redirect():
    u = _user()
    if not u: return redirect(url_for("pages.login"))
    return redirect(url_for("pages.merchant") if u["role"] == "merchant" else url_for("pages.dashboard"))
@pages.route("/dashboard")
@need("client")
def dashboard(): return page("dashboard.html", "Tableau de bord")
@pages.route("/explore")
def explore(): return page("explore.html", "Explorer les produits")
@pages.route("/product/<int:pid>")
def product(pid): return page("product.html", "Détail du produit")
@pages.route("/merchant")
@need("merchant")
def merchant(): return page("merchant.html", "Espace commerçant")
@pages.route("/merchant/add")
@need("merchant")
def add_product(): return page("add.html", "Publier un produit")
@pages.route("/reservations")
@need()
def reservations(): return page("reservations.html", "Réservations")
@pages.route("/insights")
def insights(): return page("insights.html", "AI Insights")
