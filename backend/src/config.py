import os
from pathlib import Path


BASE_DIR = Path(__file__).resolve().parent.parent


def load_config():
    db_path = Path(os.getenv("DB_PATH", "data/taller_norte.db"))
    if not db_path.is_absolute():
        db_path = BASE_DIR / db_path

    return {
        "DATABASE": str(db_path),
        "JWT_SECRET": os.getenv("JWT_SECRET", "dev-only-change-this-secret-before-deploying"),
        "JWT_TTL_MINUTES": int(os.getenv("JWT_TTL_MINUTES", "60")),
        "PORT": int(os.getenv("PORT", "5000")),
        "DEBUG": os.getenv("DEBUG", "false").lower() == "true",
        "APP_ENV": os.getenv("APP_ENV", "development").lower(),
        "FRONTEND_ORIGINS": [
            origin.strip()
            for origin in os.getenv(
                "FRONTEND_ORIGINS",
                "http://localhost:8000,http://127.0.0.1:8000",
            ).split(",")
            if origin.strip()
        ],
    }
