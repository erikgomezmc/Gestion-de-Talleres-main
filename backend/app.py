from pathlib import Path

from dotenv import load_dotenv
from flask import Flask, jsonify
from flask_cors import CORS

# Lee backend/.env si existe (allí va DATABASE_URL). No sobrescribe variables
# que ya estén definidas en la terminal.
load_dotenv(Path(__file__).resolve().parent / ".env")

from src.config import load_config
from src.db import init_db, seed_demo_data
from src.limiter import limiter
from src.routes.auth import auth_bp
from src.routes.clients import clients_bp
from src.routes.health import health_bp
from src.routes.inventory import inventory_bp
from src.routes.workshop import workshop_bp


def create_app(test_config=None, initialize=True):
    app = Flask(__name__)
    app.config.update(load_config())
    if test_config:
        app.config.update(test_config)
    if app.config["APP_ENV"] == "production" and app.config["JWT_SECRET"].startswith("dev-only-"):
        raise RuntimeError("Define un JWT_SECRET seguro antes de iniciar en producción.")

    CORS(
        app,
        resources={
            r"/api/*": {"origins": app.config["FRONTEND_ORIGINS"]},
        },
        methods=["GET", "POST", "PATCH", "OPTIONS"],
        allow_headers=["Content-Type", "Authorization"],
    )
    limiter.init_app(app)

    @app.errorhandler(404)
    def not_found(_error):
        return jsonify({"error": "Ruta no encontrada."}), 404

    @app.errorhandler(405)
    def method_not_allowed(_error):
        return jsonify({"error": "Método no permitido."}), 405

    app.register_blueprint(health_bp, url_prefix="/api")
    app.register_blueprint(auth_bp, url_prefix="/api/auth")
    app.register_blueprint(clients_bp, url_prefix="/api")
    app.register_blueprint(workshop_bp, url_prefix="/api")
    app.register_blueprint(inventory_bp, url_prefix="/api")

    if initialize:
        with app.app_context():
            init_db()
            if app.config["SEED_DEMO_DATA"]:
                seed_demo_data()
    return app


if __name__ == "__main__":
    app = create_app()
    app.run(host="127.0.0.1", port=app.config["PORT"], debug=app.config["DEBUG"])
