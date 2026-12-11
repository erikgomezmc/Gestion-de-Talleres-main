import re
import psycopg
from math import ceil

from flask import Blueprint, g, jsonify, request

from src.db import connection, utc_now
from src.serializers import serialize_client, serialize_order, serialize_payment, serialize_vehicle
from src.utils import error_response, request_json, require_auth


clients_bp = Blueprint("clients", __name__)
ADMIN_ROLES = ("propietario", "administrador")
EMAIL_PATTERN = re.compile(r"^[^\s@]+@[^\s@]+\.[^\s@]+$")
PHONE_PATTERN = re.compile(r"^\d+$")
CLIENT_FIELDS = (
    "tipoDocumento",
    "numeroDocumento",
    "nombres",
    "apellidos",
    "telefono",
    "correo",
    "direccion",
)


def _validated_client(payload, require_consent=False):
    values = {}
    for field in CLIENT_FIELDS:
        value = payload.get(field, "")
        if value is None:
            value = ""
        if not isinstance(value, str):
            return None, f"El campo {field} debe ser texto."
        values[field] = value.strip()

    for field, label in (
        ("tipoDocumento", "El tipo de documento"),
        ("numeroDocumento", "El número de documento"),
        ("nombres", "Los nombres"),
        ("apellidos", "Los apellidos"),
        ("telefono", "El teléfono"),
    ):
        if not values[field]:
            return None, f"{label} es obligatorio."
    if not PHONE_PATTERN.fullmatch(values["telefono"]):
        return None, "El teléfono debe contener solo números."
    if values["correo"] and not EMAIL_PATTERN.fullmatch(values["correo"]):
        return None, "Ingresa un correo válido."
    if require_consent and payload.get("aceptaPolitica") is not True:
        return None, "Debes aceptar la política de tratamiento de datos."
    return values, None


def _client_search_where(search, active_filter):
    clauses = []
    params = []
    if active_filter in ("activos", "inactivos"):
        clauses.append("c.activo = %s")
        params.append(active_filter == "activos")
    if search:
        term = f"%{search.strip().lower()}%"
        clauses.append(
            """(
                lower(c.tipo_documento) LIKE %s OR
                lower(c.numero_documento) LIKE %s OR
                lower(c.nombres || ' ' || c.apellidos) LIKE %s OR
                lower(c.telefono) LIKE %s OR
                EXISTS (
                    SELECT 1 FROM vehicles v
                    WHERE v.cliente_id = c.id AND lower(v.placa) LIKE %s
                )
            )"""
        )
        params.extend([term, term, term, term, term])
    return (" WHERE " + " AND ".join(clauses) if clauses else ""), params


@clients_bp.get("/clientes")
@require_auth(*ADMIN_ROLES)
def list_clients():
    try:
        page = int(request.args.get("page", "1"))
        page_size = min(int(request.args.get("page_size", "10")), 100)
    except ValueError:
        return error_response("La página y el tamaño deben ser números enteros.", 400)
    if page < 1 or page_size < 1:
        return error_response("La página y el tamaño deben ser mayores que cero.", 400)
    active_filter = request.args.get("activo", "activos")
    if active_filter not in ("activos", "inactivos", "todos"):
        return error_response("El filtro activo no es válido.", 400)
    where, params = _client_search_where(request.args.get("q", ""), active_filter)
    with connection() as conn:
        total = conn.execute(f"SELECT COUNT(*) AS n FROM clients c{where}", params).fetchone()["n"]
        rows = conn.execute(
            f"""
            SELECT c.* FROM clients c{where}
            ORDER BY lower(c.apellidos), lower(c.nombres), c.id
            LIMIT %s OFFSET %s
            """,
            [*params, page_size, (page - 1) * page_size],
        ).fetchall()
    return jsonify(
        {
            "items": [serialize_client(row) for row in rows],
            "page": page,
            "pageSize": page_size,
            "total": total,
            "pages": max(1, ceil(total / page_size)),
        }
    )


@clients_bp.post("/clientes")
@require_auth(*ADMIN_ROLES)
def create_client():
    try:
        payload = request_json()
    except ValueError as error:
        return error_response(str(error), 400)
    values, error = _validated_client(payload, require_consent=True)
    if error:
        return error_response(error, 400)

    try:
        with connection() as conn:
            cursor = conn.execute(
                """
                INSERT INTO clients
                    (tipo_documento, numero_documento, nombres, apellidos, telefono,
                     correo, direccion, acepta_politica, fecha_aceptacion)
                VALUES (%s, %s, %s, %s, %s, %s, %s, TRUE, %s)
                RETURNING id
                """,
                (
                    values["tipoDocumento"],
                    values["numeroDocumento"],
                    values["nombres"],
                    values["apellidos"],
                    values["telefono"],
                    values["correo"],
                    values["direccion"],
                    utc_now(),
                ),
            )
            new_id = cursor.fetchone()["id"]
            row = conn.execute("SELECT * FROM clients WHERE id = %s", (new_id,)).fetchone()
        return jsonify(serialize_client(row)), 201
    except psycopg.IntegrityError:
        return error_response("Ya existe un cliente con ese número de documento.", 409)


@clients_bp.get("/clientes/<int:client_id>")
@require_auth()
def client_detail(client_id):
    user = g.current_user
    if user["role"] == "cliente" and user["client_id"] != client_id:
        return error_response("No tienes permisos para consultar este cliente.", 403)
    if user["role"] not in (*ADMIN_ROLES, "cliente"):
        return error_response("No tienes permisos para consultar clientes.", 403)

    with connection() as conn:
        client = conn.execute("SELECT * FROM clients WHERE id = %s", (client_id,)).fetchone()
        if not client:
            return error_response("No se encontró el cliente.", 404)
        vehicles = conn.execute(
            "SELECT * FROM vehicles WHERE cliente_id = %s ORDER BY id",
            (client_id,),
        ).fetchall()
        orders = conn.execute(
            """
            SELECT o.*, v.marca, v.modelo, v.anio, c.nombres, c.apellidos, u.name AS mechanic_name
            FROM work_orders o
            JOIN vehicles v ON v.id = o.vehiculo_id
            JOIN clients c ON c.id = v.cliente_id
            LEFT JOIN users u ON u.id = o.mechanic_id
            WHERE c.id = %s
            ORDER BY o.fecha_registro DESC, o.codigo DESC
            """,
            (client_id,),
        ).fetchall()
        payments = conn.execute(
            """
            SELECT p.* FROM payments p
            JOIN work_orders o ON o.codigo = p.order_code
            JOIN vehicles v ON v.id = o.vehiculo_id
            WHERE v.cliente_id = %s
            ORDER BY p.fecha DESC, p.id DESC
            """,
            (client_id,),
        ).fetchall()
    return jsonify(
        {
            "client": serialize_client(client),
            "vehicles": [serialize_vehicle(row) for row in vehicles],
            "orders": [serialize_order(row) for row in orders],
            "payments": [serialize_payment(row) for row in payments],
        }
    )


@clients_bp.patch("/clientes/<int:client_id>")
@require_auth(*ADMIN_ROLES)
def update_client(client_id):
    try:
        payload = request_json()
    except ValueError as error:
        return error_response(str(error), 400)
    values, error = _validated_client(payload)
    if error:
        return error_response(error, 400)
    try:
        with connection() as conn:
            existing = conn.execute("SELECT * FROM clients WHERE id = %s", (client_id,)).fetchone()
            if not existing:
                return error_response("No se encontró el cliente.", 404)
            conn.execute(
                """
                UPDATE clients SET tipo_documento = %s, numero_documento = %s, nombres = %s,
                    apellidos = %s, telefono = %s, correo = %s, direccion = %s,
                    fecha_modificacion = %s
                WHERE id = %s
                """,
                (
                    values["tipoDocumento"],
                    values["numeroDocumento"],
                    values["nombres"],
                    values["apellidos"],
                    values["telefono"],
                    values["correo"],
                    values["direccion"],
                    utc_now(),
                    client_id,
                ),
            )
            updated = conn.execute("SELECT * FROM clients WHERE id = %s", (client_id,)).fetchone()
        return jsonify(serialize_client(updated))
    except psycopg.IntegrityError:
        return error_response("Ya existe un cliente con ese número de documento.", 409)


@clients_bp.patch("/clientes/<int:client_id>/estado")
@require_auth(*ADMIN_ROLES)
def set_client_active(client_id):
    try:
        payload = request_json()
    except ValueError as error:
        return error_response(str(error), 400)
    active = payload.get("activo")
    if not isinstance(active, bool):
        return error_response("El campo activo debe ser verdadero o falso.", 400)
    with connection() as conn:
        cursor = conn.execute(
            "UPDATE clients SET activo = %s, fecha_modificacion = %s WHERE id = %s",
            (active, utc_now(), client_id),
        )
        if cursor.rowcount == 0:
            return error_response("No se encontró el cliente.", 404)
        row = conn.execute("SELECT * FROM clients WHERE id = %s", (client_id,)).fetchone()
    return jsonify(serialize_client(row))
