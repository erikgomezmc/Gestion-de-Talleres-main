from datetime import datetime, timedelta, timezone
from functools import wraps

import jwt
from flask import current_app, g, jsonify, request

from src.db import connection


def error_response(message, status):
    return jsonify({"error": message}), status


def request_json():
    payload = request.get_json(silent=True)
    if payload is None:
        return {}
    if not isinstance(payload, dict):
        raise ValueError("El cuerpo JSON debe ser un objeto.")
    return payload


def create_token(user):
    now = datetime.now(timezone.utc)
    payload = {
        "sub": user["username"],
        "iat": now,
        "exp": now + timedelta(minutes=current_app.config["JWT_TTL_MINUTES"]),
    }
    return jwt.encode(payload, current_app.config["JWT_SECRET"], algorithm="HS256")


def require_auth(*allowed_roles):
    def decorator(function):
        @wraps(function)
        def wrapped(*args, **kwargs):
            authorization = request.headers.get("Authorization", "")
            scheme, separator, token = authorization.partition(" ")
            if not separator or scheme.lower() != "bearer" or not token.strip():
                return error_response("Se requiere un token de acceso.", 401)

            try:
                payload = jwt.decode(
                    token.strip(),
                    current_app.config["JWT_SECRET"],
                    algorithms=["HS256"],
                )
            except jwt.ExpiredSignatureError:
                return error_response("La sesión expiró. Inicia sesión nuevamente.", 401)
            except jwt.InvalidTokenError:
                return error_response("Token inválido.", 401)

            with connection() as conn:
                user = conn.execute(
                    """
                    SELECT id, username, name, email, role, client_id
                    FROM users WHERE lower(username) = lower(%s)
                    """,
                    (payload.get("sub", ""),),
                ).fetchone()
            if not user:
                return error_response("Usuario no encontrado.", 401)
            g.current_user = dict(user)
            if allowed_roles and user["role"] not in allowed_roles:
                return error_response("No tienes permisos para realizar esta acción.", 403)
            return function(*args, **kwargs)

        return wrapped

    return decorator


def record_activity(conn, icon, title, role_scope=None):
    conn.execute(
        "INSERT INTO activities (icon, title, time, role_scope) VALUES (%s, %s, %s, %s)",
        (icon, title, datetime.now(timezone.utc).isoformat(timespec="minutes"), role_scope),
    )
