from flask import Blueprint, current_app, g, jsonify, request

from src.db import connection, verify_password
from src.limiter import limiter
from src.serializers import serialize_client
from src.utils import create_token, error_response, request_json, require_auth


auth_bp = Blueprint("auth", __name__)


def serialize_user(user):
    return {
        "username": user["username"],
        "name": user["name"],
        "email": user["email"],
        "role": user["role"],
    }


@auth_bp.post("/login")
@limiter.limit("5 per minute")
def login():
    try:
        payload = request_json()
    except ValueError as error:
        return error_response(str(error), 400)
    username = payload.get("username")
    password = payload.get("password")
    if not isinstance(username, str) or not username.strip() or not isinstance(password, str) or not password:
        return error_response("Ingresa tu usuario y contraseña para continuar.", 400)

    with connection() as conn:
        user = conn.execute(
            "SELECT id, username, name, email, role, password_hash FROM users WHERE lower(username) = lower(%s)",
            (username.strip(),),
        ).fetchone()
    if not user or not verify_password(password, user["password_hash"]):
        return error_response("Usuario o contraseña incorrectos.", 401)

    response = serialize_user(user)
    response["token"] = create_token(user)
    return jsonify(response)


@auth_bp.get("/me")
@require_auth()
def me():
    return jsonify(serialize_user(g.current_user))


@auth_bp.post("/logout")
@require_auth()
def logout():
    return jsonify({"message": "Sesión cerrada correctamente."})
