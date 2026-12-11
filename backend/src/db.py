import hashlib
import secrets
from contextlib import contextmanager
from datetime import date, datetime, time, timezone
from pathlib import Path

import psycopg
from flask import current_app


PASSWORD_ITERATIONS = 310_000
ORDER_STATUSES = ("Pendiente", "En reparación", "Terminada", "Entregada")
SCHEMA_FILE = Path(__file__).resolve().parent.parent / "sql" / "schema.sql"
# Clave del bloqueo con el que se serializan las escrituras que antes usaban
# "BEGIN IMMEDIATE" en SQLite (códigos de orden, saldos, stock, facturas).
WRITE_LOCK_KEY = 7_406_201


def utc_now():
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def _plain(value):
    """Devuelve fechas y horas como texto ISO, igual que las entregaba SQLite."""
    if isinstance(value, datetime):
        return value.isoformat(timespec="seconds")
    if isinstance(value, (date, time)):
        return value.isoformat()
    return value


def _dict_row(cursor):
    names = [column.name for column in cursor.description or ()]

    def make_row(values):
        return {name: _plain(value) for name, value in zip(names, values)}

    return make_row


def get_connection():
    url = current_app.config["DATABASE_URL"]
    if not url:
        raise RuntimeError(
            "Define DATABASE_URL con la cadena de conexión de Supabase antes de iniciar la API."
        )
    extra = {}
    schema = current_app.config.get("DB_SCHEMA")
    if schema:
        # Solo lo usan las pruebas, para trabajar en un esquema aislado.
        extra["options"] = f"-c search_path={schema}"
    return psycopg.connect(
        url,
        row_factory=_dict_row,
        # El pooler de Supabase en modo transacción no admite sentencias preparadas.
        prepare_threshold=None,
        connect_timeout=10,
        **extra,
    )


@contextmanager
def connection():
    conn = get_connection()
    try:
        yield conn
        conn.commit()
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()


def lock_writes(conn):
    """Equivalente a BEGIN IMMEDIATE de SQLite: una escritura crítica a la vez.

    El bloqueo se libera solo al terminar la transacción (commit o rollback).
    """
    conn.execute("SELECT pg_advisory_xact_lock(%s)", (WRITE_LOCK_KEY,))


def hash_password(password):
    salt = secrets.token_bytes(16)
    digest = hashlib.pbkdf2_hmac(
        "sha256", password.encode("utf-8"), salt, PASSWORD_ITERATIONS
    )
    return f"pbkdf2_sha256${salt.hex()}${digest.hex()}"


def verify_password(password, encoded):
    try:
        algorithm, salt_hex, digest_hex = encoded.split("$", 2)
        if algorithm != "pbkdf2_sha256":
            return False
        expected = bytes.fromhex(digest_hex)
        actual = hashlib.pbkdf2_hmac(
            "sha256", password.encode("utf-8"), bytes.fromhex(salt_hex), PASSWORD_ITERATIONS
        )
        return secrets.compare_digest(actual, expected)
    except (ValueError, TypeError):
        return False


def init_db():
    """Crea las tablas que falten. Es seguro ejecutarlo en cada arranque."""
    schema = SCHEMA_FILE.read_text(encoding="utf-8")
    with connection() as conn:
        # Evita que dos procesos creen el esquema al mismo tiempo.
        lock_writes(conn)
        conn.execute(schema)


def seed_demo_data():
    with connection() as conn:
        lock_writes(conn)
        has_demo = conn.execute(
            "SELECT 1 FROM users WHERE username = 'admin' LIMIT 1"
        ).fetchone()
        if has_demo:
            demo_client = conn.execute(
                "SELECT id FROM clients WHERE numero_documento = '1001001002'"
            ).fetchone()
            if demo_client:
                conn.execute(
                    """
                    UPDATE users
                    SET name = 'Sofía Hernández', email = 'sofia@tallernorte.demo',
                        client_id = %s
                    WHERE username = 'cliente' AND role = 'cliente'
                    """,
                    (demo_client["id"],),
                )
            return

        demo_clients = [
            ("CC", "1001001001", "Mario", "Sanchez", "3001234567", "mario@tallernorte.demo"),
            ("CC", "1001001002", "Sofía", "Hernández", "3001234568", ""),
            ("CC", "1001001003", "Luis", "Castillo", "3001234569", ""),
            ("CC", "1001001004", "Valeria", "Cruz", "3001234570", ""),
        ]
        for doc_type, doc_number, first, last, phone, email in demo_clients:
            conn.execute(
                """
                INSERT INTO clients
                    (tipo_documento, numero_documento, nombres, apellidos, telefono,
                     correo, acepta_politica, fecha_aceptacion)
                VALUES (%s, %s, %s, %s, %s, %s, TRUE, %s)
                ON CONFLICT DO NOTHING
                """,
                (doc_type, doc_number, first, last, phone, email, utc_now()),
            )

        demo_client_id = conn.execute(
            "SELECT id FROM clients WHERE numero_documento = '1001001002'"
        ).fetchone()["id"]
        users = [
            ("propietario", "Erik Gomez", "erik@tallernorte.demo", "propietario", None),
            ("admin", "Juan Esteban", "mariana@tallernorte.demo", "administrador", None),
            ("mecanico", "Jonathan Rojas", "jonathan@tallernorte.demo", "mecanico", None),
            ("cliente", "Sofía Hernández", "sofia@tallernorte.demo", "cliente", demo_client_id),
            ("proveedor", "Carlos Mendoza", "carlos@refacciones.demo", "proveedor", None),
        ]
        for username, name, email, role, client_id in users:
            conn.execute(
                """
                INSERT INTO users (username, name, email, role, password_hash, client_id)
                VALUES (%s, %s, %s, %s, %s, %s)
                ON CONFLICT DO NOTHING
                """,
                (username, name, email, role, hash_password("demo123"), client_id),
            )

        client_ids = {
            row["numero_documento"]: row["id"]
            for row in conn.execute(
                "SELECT id, numero_documento FROM clients WHERE numero_documento IN (%s, %s, %s, %s)",
                ("1001001001", "1001001002", "1001001003", "1001001004"),
            ).fetchall()
        }
        vehicles = [
            (client_ids["1001001002"], "Nissan", "Versa", "2021", "ABC123", "Automóvil", "Revisión general"),
            (client_ids["1001001003"], "Toyota", "Corolla", "2019", "DEF456", "Automóvil", "Requiere repuesto"),
            (client_ids["1001001004"], "Honda", "Civic", "2022", "GHI789", "Automóvil", "Mantenimiento"),
        ]
        for vehicle in vehicles:
            conn.execute(
                """
                INSERT INTO vehicles
                    (cliente_id, marca, modelo, anio, placa, tipo, falla)
                VALUES (%s, %s, %s, %s, %s, %s, %s)
                ON CONFLICT DO NOTHING
                """,
                vehicle,
            )

        mechanic_id = conn.execute(
            "SELECT id FROM users WHERE username = 'mecanico'"
        ).fetchone()["id"]
        vehicle_ids = {
            row["placa"]: row["id"]
            for row in conn.execute(
                "SELECT id, placa FROM vehicles WHERE placa IN ('ABC123', 'DEF456', 'GHI789')"
            ).fetchall()
        }
        demo_orders = [
            ("OT-1048", vehicle_ids["ABC123"], "Revisión general", "En reparación", mechanic_id),
            ("OT-1047", vehicle_ids["DEF456"], "Requiere repuesto", "Pendiente", mechanic_id),
            ("OT-1046", vehicle_ids["GHI789"], "Mantenimiento", "Terminada", None),
        ]
        for order in demo_orders:
            conn.execute(
                """
                INSERT INTO work_orders
                    (codigo, vehiculo_id, motivo, fecha_ingreso, status, mechanic_id)
                VALUES (%s, %s, %s, CURRENT_DATE, %s, %s)
                ON CONFLICT DO NOTHING
                """,
                order,
            )

        for method in ("Efectivo", "Transferencia"):
            conn.execute(
                "INSERT INTO payment_methods (nombre) VALUES (%s) ON CONFLICT DO NOTHING",
                (method,),
            )
        existing_activity = conn.execute(
            "SELECT COUNT(*) AS n FROM activities"
        ).fetchone()["n"]
        if existing_activity == 0:
            now = utc_now()
            for icon, title in (
                ("✓", "Orden OT-1046 lista para entrega"),
                ("＋", "Nueva orden de servicio OT-1048"),
                ("↗", "Inventario actualizado"),
            ):
                conn.execute(
                    "INSERT INTO activities (icon, title, time) VALUES (%s, %s, %s)",
                    (icon, title, now),
                )
