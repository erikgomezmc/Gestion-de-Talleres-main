import os


def _env_flag(name, default):
    return os.getenv(name, default).strip().lower() in ("1", "true", "yes", "si", "sí")


def load_config():
    app_env = os.getenv("APP_ENV", "development").lower()
    return {
        # Cadena de conexión de PostgreSQL (Supabase → Connect → Session pooler).
        "DATABASE_URL": os.getenv("DATABASE_URL", "").strip(),
        # Crea las cuentas y datos de demostración (contraseña demo123).
        # Por defecto se desactiva cuando APP_ENV=production.
        "SEED_DEMO_DATA": _env_flag(
            "SEED_DEMO_DATA", "false" if app_env == "production" else "true"
        ),
        "JWT_SECRET": os.getenv("JWT_SECRET", "dev-only-change-this-secret-before-deploying"),
        "JWT_TTL_MINUTES": int(os.getenv("JWT_TTL_MINUTES", "60")),
        "PORT": int(os.getenv("PORT", "5000")),
        "DEBUG": os.getenv("DEBUG", "false").lower() == "true",
        "APP_ENV": app_env,
        "FRONTEND_ORIGINS": [
            origin.strip()
            for origin in os.getenv(
                "FRONTEND_ORIGINS",
                "http://localhost:8000,http://127.0.0.1:8000",
            ).split(",")
            if origin.strip()
        ],
    }
