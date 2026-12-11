import re
import psycopg

from flask import Blueprint, g, jsonify

from src.db import connection, lock_writes
from src.serializers import serialize_part, serialize_stock_movement, serialize_supplier
from src.utils import error_response, record_activity, request_json, require_auth


inventory_bp = Blueprint("inventory", __name__)
ADMIN_ROLES = ("propietario", "administrador")
INVENTORY_ROLES = ("propietario", "administrador", "proveedor")
EMAIL_PATTERN = re.compile(r"^[^\s@]+@[^\s@]+\.[^\s@]+$")
PHONE_PATTERN = re.compile(r"^\d*$")


@inventory_bp.get("/proveedores")
@require_auth(*INVENTORY_ROLES)
def list_suppliers():
    with connection() as conn:
        rows = conn.execute(
            "SELECT * FROM suppliers ORDER BY nombre, id"
        ).fetchall()
    return jsonify([serialize_supplier(row) for row in rows])


@inventory_bp.post("/proveedores")
@require_auth(*INVENTORY_ROLES)
def create_supplier():
    try:
        payload = request_json()
    except ValueError as error:
        return error_response(str(error), 400)
    name = payload.get("nombre")
    phone = payload.get("telefono", "")
    email = payload.get("correo", "")
    if not isinstance(name, str) or not name.strip():
        return error_response("El nombre del proveedor es obligatorio.", 400)
    if not isinstance(phone, str) or not PHONE_PATTERN.fullmatch(phone):
        return error_response("El teléfono del proveedor debe contener solo números.", 400)
    if not isinstance(email, str) or (email and not EMAIL_PATTERN.fullmatch(email)):
        return error_response("Ingresa un correo válido para el proveedor.", 400)
    with connection() as conn:
        cursor = conn.execute(
            "INSERT INTO suppliers (nombre, telefono, correo) VALUES (%s, %s, %s) RETURNING id",
            (name.strip(), phone, email.strip()),
        )
        row = conn.execute(
            "SELECT * FROM suppliers WHERE id = %s", (cursor.fetchone()["id"],)
        ).fetchone()
        record_activity(conn, "＋", f"Proveedor registrado: {name.strip()}", "proveedor")
    return jsonify(serialize_supplier(row)), 201


@inventory_bp.get("/repuestos")
@require_auth(*INVENTORY_ROLES)
def list_parts():
    with connection() as conn:
        rows = conn.execute(
            """
            SELECT p.*, s.nombre AS supplier_name FROM parts p
            LEFT JOIN suppliers s ON s.id = p.supplier_id
            ORDER BY p.nombre, p.id
            """
        ).fetchall()
    result = []
    for row in rows:
        item = serialize_part(row)
        item["supplier"] = row["supplier_name"] or ""
        result.append(item)
    return jsonify(result)


@inventory_bp.post("/repuestos")
@require_auth(*INVENTORY_ROLES)
def create_part():
    try:
        payload = request_json()
    except ValueError as error:
        return error_response(str(error), 400)
    name = payload.get("nombre")
    sku = payload.get("sku", "")
    supplier_id = payload.get("supplierId")
    stock = payload.get("stock", 0)
    minimum = payload.get("minimo", 0)
    if not isinstance(name, str) or not name.strip():
        return error_response("El nombre del repuesto es obligatorio.", 400)
    if not isinstance(sku, str):
        return error_response("El SKU debe ser texto.", 400)
    if not isinstance(stock, int) or isinstance(stock, bool) or stock < 0:
        return error_response("El stock debe ser un entero igual o mayor que cero.", 400)
    if not isinstance(minimum, int) or isinstance(minimum, bool) or minimum < 0:
        return error_response("El mínimo debe ser un entero igual o mayor que cero.", 400)
    if supplier_id is not None and (not isinstance(supplier_id, int) or isinstance(supplier_id, bool)):
        return error_response("El proveedor seleccionado no es válido.", 400)

    try:
        with connection() as conn:
            if supplier_id is not None:
                supplier = conn.execute(
                    "SELECT id, activo FROM suppliers WHERE id = %s", (supplier_id,)
                ).fetchone()
                if not supplier or not supplier["activo"]:
                    return error_response("Selecciona un proveedor activo.", 400)
            cursor = conn.execute(
                """
                INSERT INTO parts (nombre, sku, supplier_id, stock, minimo)
                VALUES (%s, %s, %s, %s, %s)
                RETURNING id
                """,
                (name.strip(), sku.strip() or None, supplier_id, stock, minimum),
            )
            row = conn.execute(
                "SELECT * FROM parts WHERE id = %s", (cursor.fetchone()["id"],)
            ).fetchone()
            if stock:
                conn.execute(
                    """
                    INSERT INTO stock_movements (part_id, kind, cantidad, fecha, user_id)
                    VALUES (%s, 'entry', %s, CURRENT_DATE, %s)
                    """,
                    (row["id"], stock, g.current_user["id"]),
                )
            record_activity(conn, "▦", f"Repuesto registrado: {name.strip()}")
        return jsonify(serialize_part(row)), 201
    except psycopg.IntegrityError:
        return error_response("Ya existe un repuesto con ese SKU.", 409)


@inventory_bp.get("/inventario/movimientos")
@require_auth(*INVENTORY_ROLES)
def list_stock_movements():
    with connection() as conn:
        rows = conn.execute(
            "SELECT * FROM stock_movements ORDER BY id DESC LIMIT 100"
        ).fetchall()
    return jsonify([serialize_stock_movement(row) for row in rows])


@inventory_bp.post("/inventario/movimientos")
@require_auth(*INVENTORY_ROLES)
def change_stock():
    try:
        payload = request_json()
    except ValueError as error:
        return error_response(str(error), 400)
    part_id = payload.get("partId")
    kind = payload.get("kind")
    quantity = payload.get("cantidad")
    order_code = payload.get("orderId")
    if not isinstance(part_id, int) or isinstance(part_id, bool):
        return error_response("Selecciona un repuesto.", 400)
    if kind not in ("entry", "use"):
        return error_response("Selecciona un tipo de movimiento válido.", 400)
    if not isinstance(quantity, int) or isinstance(quantity, bool) or quantity <= 0:
        return error_response("La cantidad debe ser un entero mayor que cero.", 400)
    if kind == "use" and g.current_user["role"] == "proveedor":
        return error_response("El proveedor solo puede registrar entradas de inventario.", 403)
    if kind == "use" and (not isinstance(order_code, str) or not order_code.strip()):
        return error_response("Selecciona una orden para registrar el uso.", 400)

    with connection() as conn:
        lock_writes(conn)
        part = conn.execute("SELECT * FROM parts WHERE id = %s", (part_id,)).fetchone()
        if not part:
            return error_response("No se encontró el repuesto.", 404)
        if kind == "use":
            order = conn.execute(
                "SELECT codigo FROM work_orders WHERE codigo = %s", (order_code.strip(),)
            ).fetchone()
            if not order:
                return error_response("No se encontró la orden indicada.", 404)
            if quantity > part["stock"]:
                return error_response("No hay existencias suficientes.", 409)
        conn.execute(
            "UPDATE parts SET stock = stock + %s WHERE id = %s",
            (quantity if kind == "entry" else -quantity, part_id),
        )
        cursor = conn.execute(
            """
            INSERT INTO stock_movements (part_id, kind, cantidad, order_code, fecha, user_id)
            VALUES (%s, %s, %s, %s, CURRENT_DATE, %s)
            RETURNING id
            """,
            (part_id, kind, quantity, order_code.strip() if kind == "use" else None, g.current_user["id"]),
        )
        movement_id = cursor.fetchone()["id"]
        updated = conn.execute("SELECT * FROM parts WHERE id = %s", (part_id,)).fetchone()
        movement = conn.execute(
            "SELECT * FROM stock_movements WHERE id = %s", (movement_id,)
        ).fetchone()
        record_activity(
            conn,
            "↗" if kind == "entry" else "▦",
            f"Inventario actualizado: {updated['nombre']} ({kind})",
        )
    return jsonify({"part": serialize_part(updated), "movement": serialize_stock_movement(movement)})
