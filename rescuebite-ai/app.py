"""Point d'entrée : python app.py  ->  http://localhost:5000"""
from datetime import timedelta
from flask import Flask
from backend.routes.api import api
from backend.routes.pages import pages
from backend.store.client import ping
from config import BASE_DIR, Config


def create_app():
    app = Flask(__name__, template_folder=str(BASE_DIR / "frontend" / "templates"),
                static_folder=str(BASE_DIR / "frontend" / "static"))
    app.config.update(SECRET_KEY=Config.SECRET_KEY, PERMANENT_SESSION_LIFETIME=timedelta(days=7),
                      SESSION_COOKIE_HTTPONLY=True, SESSION_COOKIE_SAMESITE="Lax")
    app.register_blueprint(api); app.register_blueprint(pages)
    return app


if __name__ == "__main__":
    if not ping():
        raise SystemExit("Redis est inaccessible (%s). Démarrez Redis puis relancez (voir README)." % Config.REDIS_URL)
    create_app().run(host="127.0.0.1", port=5000, threaded=True, debug=False)
