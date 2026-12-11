import re
import psycopg
from datetime import datetime
from math import ceil

from flask import Blueprint, g, jsonify, request

from src.db import connection, lock_writes, utc_now
from src.serializers import (
    serialize_appointment,
    serialize_client,
    serialize_invoice,
    serialize_order,
    serialize_payment,
    serialize_payment_method,
    serialize_supplier,
    serialize_vehicle,
)
from src.utils import error_response, record_activity, request_json, require_auth


workshop_bp = Blueprint("workshop", __name__)
ADMIN_ROLES = ("propietario", "administrador")
WORK_ORDER_STATUSES = ("Pendiente", "En reparación", "Terminada", "Entregada")


def _orders_query(conn, user, order_code=None):
    clauses = []
    params = []
    if user["role"] == "mecanico":
        clauses.append("o.mechanic_id = %s")
        params.append(user["id"])
    elif user["role"] == "cliente":
        clauses.append("c.id = %s")
        params.append(user["client_id"])
    elif user["role"] == "proveedor":
        return []
    if order_code:
        clauses.append("o.codigo = %s")
        params.append(order_code)
    where = f" WHERE {' AND '.join(clauses)}" if clauses else ""
    return conn.execute(
        f"""
        SELECT o.*, v.marca, v.modelo, v.anio, v.placa, c.id AS customer_id,
            c.nombres, c.apellidos, u.name AS mechanic_name
        FROM work_orders o
        JOIN vehicles v ON v.id = o.vehiculo_id
        JOIN clients c ON c.id = v.cliente_id
        LEFT JOIN users u ON u.id = o.mechanic_id
        {where}
        ORDER BY o.fecha_registro DESC, o.codigo DESC
        """,
        params,
    ).fetchall()


def _vehicles_query(conn, user, plate=None):
    clauses = []
    params = []
    if user["role"] == "cliente":
        clauses.append("v.cliente_id = %s")
        params.append(user["client_id"])
    elif user["role"] == "mecanico":
        clauses.append(
            "EXISTS (SELECT 1 FROM work_orders o WHERE o.vehiculo_id = v.id AND o.mechanic_id = %s)"
        )
        params.append(user["id"])
    if plate:
        clauses.append("upper(v.placa) = upper(%s)")
        params.append(plate.strip())
    where = f" WHERE {' AND '.join(clauses)}" if clauses else ""
    return conn.execute(
        f"SELECT v.* FROM vehicles v{where} ORDER BY v.id DESC",
        params,
    ).fetchall()


def _client_filter(search, active_filter):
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
                EXISTS (SELECT 1 FROM vehicles v WHERE v.cliente_id = c.id AND lower(v.placa) LIKE %s)
            )"""
        )
        params.extend([term, term, term, term, term])
    return (" WHERE " + " AND ".join(clauses) if clauses else ""), params


def _client_data(conn, user, page=1, page_size=10, search="", active_filter="activos"):
    if user["role"] in ADMIN_ROLES:
        where, params = _client_filter(search, active_filter)
        total = conn.execute(f"SELECT COUNT(*) AS n FROM clients c{where}", params).fetchone()["n"]
        rows = conn.execute(
            f"""
            SELECT c.* FROM clients c{where}
            ORDER BY lower(c.apellidos), lower(c.nombres), c.id
            LIMIT %s OFFSET %s
            """,
            [*params, page_size, (page - 1) * page_size],
        ).fetchall()
        return [serialize_client(row) for row in rows], {
            "page": page,
            "pageSize": page_size,
            "total": total,
            "pages": max(1, ceil(total / page_size)),
        }

    if user["role"] == "cliente" and user["client_id"]:
        row = conn.execute("SELECT * FROM clients WHERE id = %s", (user["client_id"],)).fetchone()
        return ([serialize_client(row)] if row else []), {
            "page": 1,
            "pageSize": 1,
            "total": 1 if row else 0,
            "pages": 1,
        }

    if user["role"] == "mecanico":
        rows = conn.execute(
            """
            SELECT DISTINCT c.id, c.nombres, c.apellidos, c.activo
            FROM clients c
            JOIN vehicles v ON v.cliente_id = c.id
            JOIN work_orders o ON o.vehiculo_id = v.id
            WHERE o.mechanic_id = %s
            ORDER BY c.id
            """,
            (user["id"],),
        ).fetchall()
        return (
            [
                {
                    "id": row["id"],
                    "nombres": row["nombres"],
                    "apellidos": row["apellidos"],
                    "activo": bool(row["activo"]),
                }
                for row in rows
            ],
            {"page": 1, "pageSize": len(rows), "total": len(rows), "pages": 1},
        )
    return [], {"page": 1, "pageSize": 0, "total": 0, "pages": 1}


def _payments_query(conn, user, order_codes):
    if user["role"] in ADMIN_ROLES:
        return conn.execute(
            "SELECT * FROM payments ORDER BY fecha DESC, id DESC"
        ).fetchall()
    if user["role"] != "cliente" or not order_codes:
        return []
    placeholders = ",".join("%s" for _ in order_codes)
    return conn.execute(
        f"SELECT * FROM payments WHERE order_code IN ({placeholders}) ORDER BY fecha DESC, id DESC",
        order_codes,
    ).fetchall()


def _invoice_rows(conn, client_id=None):
    clauses = []
    params = []
    if client_id is not None:
        clauses.append("c.id = %s")
        params.append(client_id)
    where = f"WHERE {' AND '.join(clauses)}" if clauses else ""
    return conn.execute(
        f"""
        SELECT i.*, c.id AS client_id, c.nombres, c.apellidos, v.placa,
            u.name AS approved_by_name
        FROM invoices i
        JOIN work_orders o ON o.codigo = i.order_code
        JOIN vehicles v ON v.id = o.vehiculo_id
        JOIN clients c ON c.id = v.cliente_id
        LEFT JOIN users u ON u.id = i.approved_by
        {where}
        ORDER BY i.id DESC
        """,
        params,
    ).fetchall()


def _appointment_rows(conn, user):
    if user["role"] in ADMIN_ROLES:
        return conn.execute(
            "SELECT * FROM appointments ORDER BY fecha, hora, id"
        ).fetchall()
    if user["role"] == "cliente" and user["client_id"]:
        return conn.execute(
            """
            SELECT a.* FROM appointments a
            JOIN vehicles v ON v.id = a.vehiculo_id
            WHERE v.cliente_id = %s
            ORDER BY a.fecha, a.hora
            """,
            (user["client_id"],),
        ).fetchall()
    return []


def _load_workshop_data(conn, user, page=1, page_size=10, search="", active_filter="activos"):
    role = user["role"]
    clients, pagination = _client_data(conn, user, page, page_size, search, active_filter)
    vehicles = _vehicles_query(conn, user)
    orders = _orders_query(conn, user)
    order_codes = [row["codigo"] for row in orders]
    client_ids = {row["id"] for row in vehicles}

    if role in ADMIN_ROLES:
        all_vehicles = conn.execute("SELECT * FROM vehicles ORDER BY id DESC").fetchall()
        appointments = _appointment_rows(conn, user)
        methods = conn.execute("SELECT * FROM payment_methods ORDER BY id").fetchall()
        suppliers = conn.execute("SELECT * FROM suppliers ORDER BY nombre").fetchall()
        parts = conn.execute("SELECT * FROM parts ORDER BY nombre").fetchall()
        movements = conn.execute("SELECT * FROM stock_movements ORDER BY id DESC LIMIT 100").fetchall()
    elif role == "cliente":
        all_vehicles = vehicles
        appointments = _appointment_rows(conn, user)
        methods = []
        suppliers = []
        parts = []
        movements = []
    elif role == "mecanico":
        all_vehicles = vehicles
        appointments = []
        methods = []
        suppliers = []
        parts = []
        movements = []
    else:
        all_vehicles = []
        appointments = []
        methods = []
        suppliers = conn.execute("SELECT * FROM suppliers ORDER BY nombre").fetchall()
        parts = conn.execute("SELECT * FROM parts ORDER BY nombre").fetchall()
        movements = conn.execute("SELECT * FROM stock_movements ORDER BY id DESC LIMIT 100").fetchall()

    if role == "proveedor":
        safe_orders = []
        payments = []
        all_vehicles = []
    else:
        safe_orders = [serialize_order(row) for row in orders]
        payments = _payments_query(conn, user, order_codes)

    serialized_vehicles = [serialize_vehicle(row) for row in all_vehicles]
    if role == "mecanico":
        related_client_ids = {vehicle["clienteId"] for vehicle in serialized_vehicles}
        clients = [client for client in clients if client["id"] in related_client_ids]
    if role == "propietario" or role == "administrador":
        pass
    elif role == "proveedor":
        clients = []

    return {
        "clients": clients,
        "clientPagination": pagination,
        "vehicles": serialized_vehicles,
        "appointments": [serialize_appointment(row) for row in appointments],
        "orders": safe_orders,
        "paymentMethods": [
            serialize_payment_method(row)
            for row in methods
            if role in ADMIN_ROLES or row["activo"]
        ],
        "payments": [serialize_payment(row) for row in payments],
        "suppliers": [serialize_supplier(row) for row in suppliers],
        "parts": [
            {
                "id": row["id"],
                "nombre": row["nombre"],
                "sku": row["sku"] or "",
                "supplierId": row["supplier_id"],
                "stock": row["stock"],
                "minimo": row["minimo"],
            }
            for row in parts
        ],
        "stockMovements": [
            {
                "id": row["id"],
                "partId": row["part_id"],
                "kind": row["kind"],
                "cantidad": row["cantidad"],
                "orderId": row["order_code"],
                "fecha": row["fecha"],
            }
            for row in movements
        ],
    }


def _valid_date(value):
    if not isinstance(value, str):
        return False
    try:
        return datetime.strptime(value, "%Y-%m-%d").date().isoformat() == value
    except ValueError:
        return False


def _valid_total(value):
    return isinstance(value, int) and not isinstance(value, bool) and value >= 0


def _create_order(conn, vehicle_id, reason, entry_date, total, mechanic_name=None, appointment_id=None):
    vehicle = conn.execute(
        """
        SELECT v.id, v.cliente_id, c.activo FROM vehicles v
        JOIN clients c ON c.id = v.cliente_id WHERE v.id = %s
        """,
        (vehicle_id,),
    ).fetchone()
    if not vehicle:
        return None, ("No se encontró el vehículo.", 404)
    if not vehicle["activo"]:
        return None, ("No se pueden crear órdenes para clientes inactivos.", 409)

    mechanic_id = None
    if mechanic_name:
        mechanic = conn.execute(
            "SELECT id FROM users WHERE name = %s AND role = 'mecanico'",
            (mechanic_name,),
        ).fetchone()
        if not mechanic:
            return None, ("El mecánico asignado no existe.", 400)
        mechanic_id = mechanic["id"]
    max_code = conn.execute(
        "SELECT MAX(CAST(substr(codigo, 4) AS INTEGER)) AS number FROM work_orders"
    ).fetchone()["number"]
    order_code = f"OT-{(max_code or 0) + 1:04d}"
    conn.execute(
        """
        INSERT INTO work_orders
            (codigo, vehiculo_id, motivo, fecha_ingreso, status, mechanic_id, total, cita_id)
        VALUES (%s, %s, %s, %s, 'Pendiente', %s, %s, %s)
        """,
        (order_code, vehicle_id, reason, entry_date, mechanic_id, total, appointment_id),
    )
    conn.execute("UPDATE vehicles SET falla = %s WHERE id = %s", (reason, vehicle_id))
    record_activity(conn, "＋", f"Nueva orden de servicio {order_code}")
    return order_code, None


@workshop_bp.get("/datos")
@require_auth()
def workshop_data():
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
    with connection() as conn:
        data = _load_workshop_data(
            conn,
            g.current_user,
            page,
            page_size,
            request.args.get("q", ""),
            active_filter,
        )
    return jsonify(data)


@workshop_bp.get("/ordenes")
@require_auth()
def list_orders():
    with connection() as conn:
        rows = _orders_query(conn, g.current_user)
    return jsonify([serialize_order(row) for row in rows])


@workshop_bp.post("/ordenes")
@require_auth(*ADMIN_ROLES)
def create_order():
    try:
        payload = request_json()
    except ValueError as error:
        return error_response(str(error), 400)
    vehicle_id = payload.get("vehiculoId")
    reason = payload.get("motivo")
    entry_date = payload.get("fechaIngreso")
    total = payload.get("total", 0)
    if not isinstance(vehicle_id, int) or isinstance(vehicle_id, bool):
        return error_response("Selecciona un vehículo registrado.", 400)
    if not isinstance(reason, str) or not reason.strip():
        return error_response("El motivo de ingreso es obligatorio.", 400)
    if entry_date is None:
        entry_date = datetime.now().date().isoformat()
    if not _valid_date(entry_date):
        return error_response("La fecha de ingreso no es válida.", 400)
    if not _valid_total(total):
        return error_response("El valor estimado debe ser un entero igual o mayor que cero.", 400)

    with connection() as conn:
        lock_writes(conn)
        order_code, failure = _create_order(
            conn,
            vehicle_id,
            reason.strip(),
            entry_date,
            total,
            payload.get("mechanic"),
        )
        if failure:
            return error_response(*failure)
        row = _orders_query(conn, g.current_user, order_code)[0]
    return jsonify(serialize_order(row)), 201


@workshop_bp.patch("/ordenes/<path:order_code>")
@require_auth("propietario", "administrador", "mecanico")
def update_order(order_code):
    try:
        payload = request_json()
    except ValueError as error:
        return error_response(str(error), 400)
    status = payload.get("status")
    observations = payload.get("observaciones")
    if status not in WORK_ORDER_STATUSES:
        return error_response("El estado seleccionado no es válido.", 400)
    if observations is not None and not isinstance(observations, str):
        return error_response("Las observaciones deben ser texto.", 400)
    total = payload.get("total")
    if total is not None and (g.current_user["role"] not in ADMIN_ROLES or not _valid_total(total)):
        return error_response("El valor total no es válido o no tienes permisos para cambiarlo.", 400)

    with connection() as conn:
        lock_writes(conn)
        order = conn.execute(
            "SELECT * FROM work_orders WHERE codigo = %s", (order_code,)
        ).fetchone()
        if not order:
            return error_response("No se encontró la orden de trabajo.", 404)
        if g.current_user["role"] == "mecanico" and order["mechanic_id"] != g.current_user["id"]:
            return error_response("Solo puedes actualizar tus órdenes asignadas.", 403)
        if total is not None:
            paid = conn.execute(
                "SELECT COALESCE(SUM(valor), 0) AS total FROM payments WHERE order_code = %s",
                (order_code,),
            ).fetchone()["total"]
            if total < paid:
                return error_response("El total no puede quedar por debajo de los pagos registrados.", 409)
        conn.execute(
            """
            UPDATE work_orders
            SET status = %s, observaciones = COALESCE(%s, observaciones),
                total = COALESCE(%s, total)
            WHERE codigo = %s
            """,
            (status, observations.strip() if observations is not None else None, total, order_code),
        )
        if observations is not None:
            conn.execute(
                """
                UPDATE vehicles SET observaciones = %s
                WHERE id = (SELECT vehiculo_id FROM work_orders WHERE codigo = %s)
                """,
                (observations.strip(), order_code),
            )
        record_activity(conn, "✓" if status in ("Terminada", "Entregada") else "↗", f"Orden {order_code}: {status.lower()}")
        row = _orders_query(conn, g.current_user, order_code)[0]
    return jsonify(serialize_order(row))


@workshop_bp.get("/vehiculos")
@require_auth("propietario", "administrador", "mecanico", "cliente")
def list_vehicles():
    plate = request.args.get("placa")
    with connection() as conn:
        rows = _vehicles_query(conn, g.current_user, plate)
    return jsonify([serialize_vehicle(row) for row in rows])


@workshop_bp.post("/vehiculos")
@require_auth(*ADMIN_ROLES)
def create_vehicle():
    try:
        payload = request_json()
    except ValueError as error:
        return error_response(str(error), 400)
    cliente_id = payload.get("clienteId")
    if not isinstance(cliente_id, int) or isinstance(cliente_id, bool):
        return error_response("Selecciona un cliente activo para registrar el vehículo.", 400)
    required = ("marca", "modelo", "placa")
    if any(not isinstance(payload.get(key), str) or not payload[key].strip() for key in required):
        return error_response("La marca, el modelo y la placa son obligatorios.", 400)
    fields = {
        "anio": payload.get("anio", ""),
        "tipo": payload.get("tipo", "Automóvil"),
        "falla": payload.get("falla", ""),
        "observaciones": payload.get("observaciones", ""),
    }
    if any(not isinstance(value, str) for value in fields.values()):
        return error_response("Los datos del vehículo deben ser texto.", 400)
    try:
        with connection() as conn:
            client = conn.execute(
                "SELECT id, activo FROM clients WHERE id = %s", (cliente_id,)
            ).fetchone()
            if not client or not client["activo"]:
                return error_response("No se pueden registrar vehículos para clientes inactivos.", 409)
            cursor = conn.execute(
                """
                INSERT INTO vehicles
                    (cliente_id, marca, modelo, anio, placa, tipo, falla, observaciones)
                VALUES (%s, %s, %s, %s, %s, %s, %s, %s)
                RETURNING id
                """,
                (
                    cliente_id,
                    payload["marca"].strip(),
                    payload["modelo"].strip(),
                    fields["anio"].strip(),
                    payload["placa"].strip().upper(),
                    fields["tipo"].strip() or "Automóvil",
                    fields["falla"].strip(),
                    fields["observaciones"].strip(),
                ),
            )
            row = conn.execute(
                "SELECT * FROM vehicles WHERE id = %s", (cursor.fetchone()["id"],)
            ).fetchone()
        return jsonify(serialize_vehicle(row)), 201
    except psycopg.IntegrityError:
        return error_response("Ya existe un vehículo con esa placa.", 409)


@workshop_bp.get("/vehiculos/<int:vehicle_id>/historial")
@require_auth("propietario", "administrador", "mecanico", "cliente")
def vehicle_history(vehicle_id):
    with connection() as conn:
        vehicle = conn.execute("SELECT * FROM vehicles WHERE id = %s", (vehicle_id,)).fetchone()
        if not vehicle:
            return error_response("No se encontró el vehículo.", 404)
        user = g.current_user
        if user["role"] == "cliente" and vehicle["cliente_id"] != user["client_id"]:
            return error_response("No tienes permisos para consultar este vehículo.", 403)
        if user["role"] == "mecanico":
            assigned = conn.execute(
                "SELECT 1 FROM work_orders WHERE vehiculo_id = %s AND mechanic_id = %s",
                (vehicle_id, user["id"]),
            ).fetchone()
            if not assigned:
                return error_response("No tienes órdenes asignadas para este vehículo.", 403)
        rows = conn.execute(
            """
            SELECT o.*, v.marca, v.modelo, v.anio, c.nombres, c.apellidos, u.name AS mechanic_name
            FROM work_orders o
            JOIN vehicles v ON v.id = o.vehiculo_id
            JOIN clients c ON c.id = v.cliente_id
            LEFT JOIN users u ON u.id = o.mechanic_id
            WHERE o.vehiculo_id = %s
            ORDER BY o.fecha_ingreso DESC, o.codigo DESC
            """,
            (vehicle_id,),
        ).fetchall()
        from src.serializers import serialize_order

        return jsonify([serialize_order(row) for row in rows])


@workshop_bp.get("/citas")
@require_auth("propietario", "administrador", "cliente")
def list_appointments():
    with connection() as conn:
        rows = _appointment_rows(conn, g.current_user)
    return jsonify([serialize_appointment(row) for row in rows])


@workshop_bp.post("/citas")
@require_auth(*ADMIN_ROLES)
def create_appointment():
    try:
        payload = request_json()
    except ValueError as error:
        return error_response(str(error), 400)
    vehicle_id = payload.get("vehiculoId")
    date_value = payload.get("fecha")
    time_value = payload.get("hora")
    reason = payload.get("motivo")
    if not isinstance(vehicle_id, int) or isinstance(vehicle_id, bool):
        return error_response("Selecciona un vehículo.", 400)
    if not _valid_date(date_value) or not isinstance(time_value, str):
        return error_response("Ingresa una fecha y hora válidas.", 400)
    try:
        slot = datetime.strptime(f"{date_value} {time_value}", "%Y-%m-%d %H:%M")
    except ValueError:
        return error_response("Ingresa una fecha y hora válidas.", 400)
    if slot <= datetime.now():
        return error_response("La fecha y hora de la cita deben ser futuras.", 400)
    if not isinstance(reason, str) or not reason.strip():
        return error_response("El motivo de la cita es obligatorio.", 400)

    try:
        with connection() as conn:
            lock_writes(conn)
            client = conn.execute(
                """
                SELECT c.activo FROM vehicles v JOIN clients c ON c.id = v.cliente_id
                WHERE v.id = %s
                """,
                (vehicle_id,),
            ).fetchone()
            if not client:
                return error_response("No se encontró el vehículo.", 404)
            if not client["activo"]:
                return error_response("No se pueden agendar citas para clientes inactivos.", 409)
            cursor = conn.execute(
                """
                INSERT INTO appointments (vehiculo_id, fecha, hora, motivo)
                VALUES (%s, %s, %s, %s)
                RETURNING id
                """,
                (vehicle_id, date_value, time_value, reason.strip()),
            )
            row = conn.execute(
                "SELECT * FROM appointments WHERE id = %s", (cursor.fetchone()["id"],)
            ).fetchone()
            record_activity(conn, "◷", f"Nueva cita para {date_value} {time_value}")
        return jsonify(serialize_appointment(row)), 201
    except psycopg.IntegrityError:
        return error_response("Ese horario ya está ocupado. Selecciona otra fecha u hora.", 409)


@workshop_bp.post("/citas/<int:appointment_id>/convertir")
@require_auth(*ADMIN_ROLES)
def convert_appointment(appointment_id):
    try:
        payload = request_json()
    except ValueError as error:
        return error_response(str(error), 400)
    total = payload.get("total", 0)
    if not _valid_total(total):
        return error_response("El valor estimado debe ser un entero igual o mayor que cero.", 400)
    with connection() as conn:
        lock_writes(conn)
        appointment = conn.execute(
            "SELECT * FROM appointments WHERE id = %s", (appointment_id,)
        ).fetchone()
        if not appointment:
            return error_response("No se encontró la cita.", 404)
        if appointment["status"] != "Programada":
            return error_response("La cita ya fue convertida o no está disponible.", 409)
        order_code, failure = _create_order(
            conn,
            appointment["vehiculo_id"],
            appointment["motivo"],
            datetime.now().date().isoformat(),
            total,
            appointment_id=appointment_id,
        )
        if failure:
            return error_response(*failure)
        conn.execute(
            "UPDATE appointments SET status = 'Convertida', order_code = %s WHERE id = %s",
            (order_code, appointment_id),
        )
        row = _orders_query(conn, g.current_user, order_code)[0]
    return jsonify(serialize_order(row)), 201


@workshop_bp.get("/metodos-pago")
@require_auth("propietario", "administrador")
def list_payment_methods():
    with connection() as conn:
        rows = conn.execute("SELECT * FROM payment_methods ORDER BY id").fetchall()
    return jsonify([serialize_payment_method(row) for row in rows])


@workshop_bp.post("/metodos-pago")
@require_auth(*ADMIN_ROLES)
def create_payment_method():
    try:
        payload = request_json()
    except ValueError as error:
        return error_response(str(error), 400)
    name = payload.get("nombre")
    if not isinstance(name, str) or not name.strip():
        return error_response("El nombre del método de pago es obligatorio.", 400)
    try:
        with connection() as conn:
            cursor = conn.execute(
                "INSERT INTO payment_methods (nombre) VALUES (%s) RETURNING id", (name.strip(),)
            )
            row = conn.execute(
                "SELECT * FROM payment_methods WHERE id = %s", (cursor.fetchone()["id"],)
            ).fetchone()
        return jsonify(serialize_payment_method(row)), 201
    except psycopg.IntegrityError:
        return error_response("Ese método de pago ya existe.", 409)


@workshop_bp.patch("/metodos-pago/<int:method_id>")
@require_auth(*ADMIN_ROLES)
def update_payment_method(method_id):
    try:
        payload = request_json()
    except ValueError as error:
        return error_response(str(error), 400)
    name = payload.get("nombre")
    active = payload.get("activo")
    if name is not None and (not isinstance(name, str) or not name.strip()):
        return error_response("El nombre del método de pago no es válido.", 400)
    if active is not None and not isinstance(active, bool):
        return error_response("El estado activo debe ser verdadero o falso.", 400)
    if name is None and active is None:
        return error_response("Indica el nombre o el estado que deseas actualizar.", 400)
    try:
        with connection() as conn:
            row = conn.execute(
                "SELECT * FROM payment_methods WHERE id = %s", (method_id,)
            ).fetchone()
            if not row:
                return error_response("No se encontró el método de pago.", 404)
            conn.execute(
                "UPDATE payment_methods SET nombre = %s, activo = %s WHERE id = %s",
                (
                    name.strip() if name is not None else row["nombre"],
                    active if active is not None else row["activo"],
                    method_id,
                ),
            )
            updated = conn.execute(
                "SELECT * FROM payment_methods WHERE id = %s", (method_id,)
            ).fetchone()
        return jsonify(serialize_payment_method(updated))
    except psycopg.IntegrityError:
        return error_response("Ese método de pago ya existe.", 409)


@workshop_bp.get("/pagos")
@require_auth("propietario", "administrador", "cliente")
def list_payments():
    with connection() as conn:
        orders = _orders_query(conn, g.current_user)
        rows = _payments_query(conn, g.current_user, [row["codigo"] for row in orders])
    return jsonify([serialize_payment(row) for row in rows])


@workshop_bp.post("/pagos")
@require_auth(*ADMIN_ROLES)
def register_payment():
    try:
        payload = request_json()
    except ValueError as error:
        return error_response(str(error), 400)
    order_code = payload.get("orderId")
    method_id = payload.get("paymentMethodId")
    amount = payload.get("valor")
    payment_date = payload.get("fecha")
    if not isinstance(order_code, str) or not order_code.strip():
        return error_response("Selecciona una orden de trabajo.", 400)
    if not isinstance(method_id, int) or isinstance(method_id, bool):
        return error_response("Selecciona un método de pago activo.", 400)
    if not isinstance(amount, int) or isinstance(amount, bool) or amount <= 0:
        return error_response("El valor del pago debe ser un entero mayor que cero.", 400)
    if not _valid_date(payment_date):
        return error_response("La fecha del pago no es válida.", 400)
    with connection() as conn:
        lock_writes(conn)
        order = conn.execute(
            "SELECT total FROM work_orders WHERE codigo = %s", (order_code.strip(),)
        ).fetchone()
        method = conn.execute(
            "SELECT id FROM payment_methods WHERE id = %s AND activo", (method_id,)
        ).fetchone()
        if not order:
            return error_response("No se encontró la orden de trabajo.", 404)
        if not method:
            return error_response("El método de pago no está activo.", 409)
        paid = conn.execute(
            "SELECT COALESCE(SUM(valor), 0) AS total FROM payments WHERE order_code = %s",
            (order_code.strip(),),
        ).fetchone()["total"]
        if amount > order["total"] - paid:
            return error_response("El pago no puede superar el saldo pendiente de la orden.", 409)
        cursor = conn.execute(
            """
            INSERT INTO payments (order_code, valor, fecha, payment_method_id)
            VALUES (%s, %s, %s, %s)
            RETURNING id
            """,
            (order_code.strip(), amount, payment_date, method_id),
        )
        row = conn.execute(
            "SELECT * FROM payments WHERE id = %s", (cursor.fetchone()["id"],)
        ).fetchone()
        record_activity(conn, "$", f"Pago registrado para la orden {order_code.strip()}")
    return jsonify(serialize_payment(row)), 201


@workshop_bp.get("/facturas")
@require_auth("propietario", "administrador", "cliente")
def list_invoices():
    user = g.current_user
    if user["role"] == "cliente" and not user["client_id"]:
        return error_response("La cuenta de cliente no está asociada a un cliente.", 403)
    with connection() as conn:
        rows = _invoice_rows(
            conn,
            user["client_id"] if user["role"] == "cliente" else None,
        )
    return jsonify([serialize_invoice(row) for row in rows])


@workshop_bp.post("/facturas")
@require_auth(*ADMIN_ROLES)
def create_invoice():
    try:
        payload = request_json()
    except ValueError as error:
        return error_response(str(error), 400)
    order_code = payload.get("orderId")
    description = payload.get("description")
    total = payload.get("total")
    invoice_date = payload.get("fecha", datetime.now().date().isoformat())
    if not isinstance(order_code, str) or not order_code.strip():
        return error_response("Selecciona una orden de trabajo.", 400)
    if description is not None and (not isinstance(description, str) or not description.strip()):
        return error_response("La descripción de la factura es obligatoria.", 400)
    if total is not None and not _valid_total(total):
        return error_response("El total debe ser un entero igual o mayor que cero.", 400)
    if not _valid_date(invoice_date):
        return error_response("La fecha de la factura no es válida.", 400)

    try:
        with connection() as conn:
            lock_writes(conn)
            order = conn.execute(
                """
                SELECT o.total, o.motivo, c.id AS client_id
                FROM work_orders o
                JOIN vehicles v ON v.id = o.vehiculo_id
                JOIN clients c ON c.id = v.cliente_id
                WHERE o.codigo = %s
                """,
                (order_code.strip(),),
            ).fetchone()
            if not order:
                return error_response("No se encontró la orden de trabajo.", 404)
            invoice_total = total if total is not None else order["total"]
            paid = conn.execute(
                "SELECT COALESCE(SUM(valor), 0) AS total FROM payments WHERE order_code = %s",
                (order_code.strip(),),
            ).fetchone()["total"]
            if invoice_total < paid:
                return error_response(
                    "El total de la factura no puede ser menor que los pagos registrados.",
                    409,
                )
            cursor = conn.execute(
                """
                INSERT INTO invoices (numero, order_code, descripcion, total, fecha)
                VALUES ('', %s, %s, %s, %s)
                RETURNING id
                """,
                (
                    order_code.strip(),
                    description.strip() if description is not None else order["motivo"],
                    invoice_total,
                    invoice_date,
                ),
            )
            invoice_id = cursor.fetchone()["id"]
            invoice_number = f"FAC-{invoice_id:05d}"
            conn.execute(
                "UPDATE invoices SET numero = %s WHERE id = %s",
                (invoice_number, invoice_id),
            )
            conn.execute(
                "UPDATE work_orders SET total = %s WHERE codigo = %s",
                (invoice_total, order_code.strip()),
            )
            record_activity(conn, "＄", f"Factura {invoice_number} registrada")
            row = _invoice_rows(conn)[0]
        return jsonify(serialize_invoice(row)), 201
    except psycopg.IntegrityError:
        return error_response("Esa orden ya tiene una factura registrada.", 409)


@workshop_bp.patch("/facturas/<int:invoice_id>")
@require_auth(*ADMIN_ROLES)
def update_invoice(invoice_id):
    try:
        payload = request_json()
    except ValueError as error:
        return error_response(str(error), 400)
    allowed_fields = {"description", "total", "fecha"}
    if not payload or any(field not in allowed_fields for field in payload):
        return error_response("Indica una descripción, total o fecha válidos para editar.", 400)
    description = payload.get("description")
    total = payload.get("total")
    invoice_date = payload.get("fecha")
    if "description" in payload and (
        not isinstance(description, str) or not description.strip()
    ):
        return error_response("La descripción de la factura es obligatoria.", 400)
    if "total" in payload and not _valid_total(total):
        return error_response("El total debe ser un entero igual o mayor que cero.", 400)
    if "fecha" in payload and not _valid_date(invoice_date):
        return error_response("La fecha de la factura no es válida.", 400)

    with connection() as conn:
        lock_writes(conn)
        invoice = conn.execute(
            "SELECT * FROM invoices WHERE id = %s", (invoice_id,)
        ).fetchone()
        if not invoice:
            return error_response("No se encontró la factura.", 404)
        if invoice["status"] != "Pendiente de aprobación":
            return error_response("Solo se pueden editar facturas pendientes de aprobación.", 409)
        updated_total = total if "total" in payload else invoice["total"]
        paid = conn.execute(
            "SELECT COALESCE(SUM(valor), 0) AS total FROM payments WHERE order_code = %s",
            (invoice["order_code"],),
        ).fetchone()["total"]
        if updated_total < paid:
            return error_response(
                "El total de la factura no puede ser menor que los pagos registrados.",
                409,
            )
        conn.execute(
            """
            UPDATE invoices
            SET descripcion = %s, total = %s, fecha = %s, fecha_modificacion = %s
            WHERE id = %s
            """,
            (
                description.strip() if "description" in payload else invoice["descripcion"],
                updated_total,
                invoice_date if "fecha" in payload else invoice["fecha"],
                utc_now(),
                invoice_id,
            ),
        )
        conn.execute(
            "UPDATE work_orders SET total = %s WHERE codigo = %s",
            (updated_total, invoice["order_code"]),
        )
        record_activity(conn, "✎", f"Factura {invoice['numero']} editada")
        row = next(item for item in _invoice_rows(conn) if item["id"] == invoice_id)
    return jsonify(serialize_invoice(row))


@workshop_bp.post("/facturas/<int:invoice_id>/aprobar")
@require_auth(*ADMIN_ROLES)
def approve_invoice(invoice_id):
    with connection() as conn:
        lock_writes(conn)
        invoice = conn.execute(
            """
            SELECT i.*, c.id AS client_id
            FROM invoices i
            JOIN work_orders o ON o.codigo = i.order_code
            JOIN vehicles v ON v.id = o.vehiculo_id
            JOIN clients c ON c.id = v.cliente_id
            WHERE i.id = %s
            """,
            (invoice_id,),
        ).fetchone()
        if not invoice:
            return error_response("No se encontró la factura.", 404)
        if invoice["status"] != "Pendiente de aprobación":
            return error_response("La factura ya fue aprobada.", 409)

        approved_at = utc_now()
        conn.execute(
            """
            UPDATE invoices SET status = 'Aprobada', approved_at = %s, approved_by = %s
            WHERE id = %s
            """,
            (approved_at, g.current_user["id"], invoice_id),
        )
        conn.execute(
            """
            INSERT INTO invoice_notifications (invoice_id, client_id, message)
            VALUES (%s, %s, %s)
            """,
            (
                invoice_id,
                invoice["client_id"],
                f"Tu factura {invoice['numero']} fue aprobada.",
            ),
        )
        record_activity(conn, "✓", f"Factura {invoice['numero']} aprobada")
        row = next(item for item in _invoice_rows(conn) if item["id"] == invoice_id)
    return jsonify({"invoice": serialize_invoice(row), "notified": True})


@workshop_bp.get("/notificaciones")
@require_auth("cliente")
def list_notifications():
    client_id = g.current_user["client_id"]
    if not client_id:
        return error_response("La cuenta de cliente no está asociada a un cliente.", 403)
    with connection() as conn:
        rows = conn.execute(
            """
            SELECT n.id, n.invoice_id, i.numero AS invoice_number, n.message,
                n.created_at, n.read_at
            FROM invoice_notifications n
            JOIN invoices i ON i.id = n.invoice_id
            WHERE n.client_id = %s
            ORDER BY n.id DESC
            """,
            (client_id,),
        ).fetchall()
    return jsonify(
        [
            {
                "id": row["id"],
                "invoiceId": row["invoice_id"],
                "invoiceNumber": row["invoice_number"],
                "message": row["message"],
                "createdAt": row["created_at"],
                "readAt": row["read_at"],
            }
            for row in rows
        ]
    )


@workshop_bp.post("/notificaciones/<int:notification_id>/leida")
@require_auth("cliente")
def mark_notification_read(notification_id):
    client_id = g.current_user["client_id"]
    if not client_id:
        return error_response("La cuenta de cliente no está asociada a un cliente.", 403)
    with connection() as conn:
        cursor = conn.execute(
            """
            UPDATE invoice_notifications SET read_at = %s
            WHERE id = %s AND client_id = %s AND read_at IS NULL
            """,
            (utc_now(), notification_id, client_id),
        )
        if cursor.rowcount == 0:
            exists = conn.execute(
                "SELECT 1 FROM invoice_notifications WHERE id = %s AND client_id = %s",
                (notification_id, client_id),
            ).fetchone()
            if not exists:
                return error_response("No se encontró la notificación.", 404)
        row = conn.execute(
            "SELECT id, read_at FROM invoice_notifications WHERE id = %s",
            (notification_id,),
        ).fetchone()
    return jsonify({"id": row["id"], "readAt": row["read_at"]})


@workshop_bp.get("/actividad")
@require_auth()
def list_activity():
    user = g.current_user
    with connection() as conn:
        rows = conn.execute(
            """
            SELECT icon, title, time FROM activities
            WHERE role_scope IS NULL OR role_scope = %s
            ORDER BY id DESC LIMIT 10
            """,
            (user["role"],),
        ).fetchall()
    return jsonify([dict(row) for row in rows])
