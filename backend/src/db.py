import hashlib
import os
import secrets
import sqlite3
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path

from flask import current_app


PASSWORD_ITERATIONS = 310_000
ORDER_STATUSES = ("Pendiente", "En reparación", "Terminada", "Entregada")


def utc_now():
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def get_connection():
    path = Path(current_app.config["DATABASE"])
    path.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(path, timeout=10)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    conn.execute("PRAGMA busy_timeout = 10000")
    return conn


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
    schema = """
    CREATE TABLE IF NOT EXISTS clients (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        tipo_documento TEXT NOT NULL,
        numero_documento TEXT NOT NULL UNIQUE,
        nombres TEXT NOT NULL,
        apellidos TEXT NOT NULL,
        telefono TEXT NOT NULL CHECK (telefono <> ''),
        correo TEXT,
        direccion TEXT,
        acepta_politica INTEGER NOT NULL CHECK (acepta_politica = 1),
        fecha_aceptacion TEXT NOT NULL,
        fecha_registro TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
        fecha_modificacion TEXT,
        activo INTEGER NOT NULL DEFAULT 1 CHECK (activo IN (0, 1))
    );

    CREATE TABLE IF NOT EXISTS users (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        username TEXT NOT NULL UNIQUE COLLATE NOCASE,
        name TEXT NOT NULL,
        email TEXT NOT NULL,
        role TEXT NOT NULL CHECK (role IN ('propietario', 'administrador', 'mecanico', 'cliente', 'proveedor')),
        password_hash TEXT NOT NULL,
        client_id INTEGER UNIQUE REFERENCES clients(id)
    );

    CREATE TABLE IF NOT EXISTS suppliers (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        nombre TEXT NOT NULL,
        telefono TEXT,
        correo TEXT,
        activo INTEGER NOT NULL DEFAULT 1 CHECK (activo IN (0, 1)),
        fecha_registro TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
    );

    CREATE TABLE IF NOT EXISTS vehicles (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        cliente_id INTEGER NOT NULL REFERENCES clients(id),
        marca TEXT NOT NULL,
        modelo TEXT NOT NULL,
        anio TEXT,
        placa TEXT NOT NULL UNIQUE COLLATE NOCASE,
        tipo TEXT NOT NULL,
        falla TEXT,
        observaciones TEXT,
        fecha_registro TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
    );

    CREATE TABLE IF NOT EXISTS appointments (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        vehiculo_id INTEGER NOT NULL REFERENCES vehicles(id),
        fecha TEXT NOT NULL,
        hora TEXT NOT NULL,
        motivo TEXT NOT NULL,
        status TEXT NOT NULL DEFAULT 'Programada'
            CHECK (status IN ('Programada', 'Convertida', 'Cancelada')),
        order_code TEXT UNIQUE REFERENCES work_orders(codigo),
        fecha_registro TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
    );

    CREATE TABLE IF NOT EXISTS work_orders (
        codigo TEXT PRIMARY KEY,
        vehiculo_id INTEGER NOT NULL REFERENCES vehicles(id),
        motivo TEXT NOT NULL,
        fecha_ingreso TEXT NOT NULL,
        status TEXT NOT NULL DEFAULT 'Pendiente'
            CHECK (status IN ('Pendiente', 'En reparación', 'Terminada', 'Entregada')),
        mechanic_id INTEGER REFERENCES users(id),
        total INTEGER NOT NULL DEFAULT 0 CHECK (total >= 0),
        observaciones TEXT,
        cita_id INTEGER UNIQUE REFERENCES appointments(id),
        fecha_registro TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
    );

    CREATE TABLE IF NOT EXISTS payment_methods (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        nombre TEXT NOT NULL UNIQUE COLLATE NOCASE,
        activo INTEGER NOT NULL DEFAULT 1 CHECK (activo IN (0, 1))
    );

    CREATE TABLE IF NOT EXISTS payments (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        order_code TEXT NOT NULL REFERENCES work_orders(codigo),
        valor INTEGER NOT NULL CHECK (valor > 0),
        fecha TEXT NOT NULL,
        payment_method_id INTEGER NOT NULL REFERENCES payment_methods(id),
        fecha_registro TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
    );

    CREATE TABLE IF NOT EXISTS invoices (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        numero TEXT NOT NULL UNIQUE,
        order_code TEXT NOT NULL UNIQUE REFERENCES work_orders(codigo),
        descripcion TEXT NOT NULL,
        total INTEGER NOT NULL CHECK (total >= 0),
        fecha TEXT NOT NULL,
        status TEXT NOT NULL DEFAULT 'Pendiente de aprobación'
            CHECK (status IN ('Pendiente de aprobación', 'Aprobada')),
        approved_at TEXT,
        approved_by INTEGER REFERENCES users(id),
        fecha_modificacion TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
    );

    CREATE TABLE IF NOT EXISTS invoice_notifications (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        invoice_id INTEGER NOT NULL REFERENCES invoices(id),
        client_id INTEGER NOT NULL REFERENCES clients(id),
        message TEXT NOT NULL,
        created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
        read_at TEXT,
        UNIQUE (invoice_id, client_id)
    );

    CREATE TABLE IF NOT EXISTS parts (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        nombre TEXT NOT NULL,
        sku TEXT UNIQUE,
        supplier_id INTEGER REFERENCES suppliers(id),
        stock INTEGER NOT NULL DEFAULT 0 CHECK (stock >= 0),
        minimo INTEGER NOT NULL DEFAULT 0 CHECK (minimo >= 0),
        fecha_registro TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
    );

    CREATE TABLE IF NOT EXISTS stock_movements (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        part_id INTEGER NOT NULL REFERENCES parts(id),
        kind TEXT NOT NULL CHECK (kind IN ('entry', 'use')),
        cantidad INTEGER NOT NULL CHECK (cantidad > 0),
        order_code TEXT REFERENCES work_orders(codigo),
        fecha TEXT NOT NULL,
        user_id INTEGER REFERENCES users(id),
        fecha_registro TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
    );

    CREATE TABLE IF NOT EXISTS activities (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        icon TEXT NOT NULL,
        title TEXT NOT NULL,
        time TEXT NOT NULL,
        role_scope TEXT
    );

    CREATE INDEX IF NOT EXISTS idx_clients_name ON clients(nombres, apellidos);
    CREATE INDEX IF NOT EXISTS idx_vehicles_client ON vehicles(cliente_id);
    CREATE INDEX IF NOT EXISTS idx_orders_vehicle ON work_orders(vehiculo_id);
    CREATE INDEX IF NOT EXISTS idx_orders_mechanic ON work_orders(mechanic_id);
    CREATE INDEX IF NOT EXISTS idx_payments_order ON payments(order_code);
    CREATE INDEX IF NOT EXISTS idx_invoices_order ON invoices(order_code);
    CREATE INDEX IF NOT EXISTS idx_invoice_notifications_client
        ON invoice_notifications(client_id, id DESC);
    CREATE UNIQUE INDEX IF NOT EXISTS idx_appointment_slot
        ON appointments(fecha, hora) WHERE status = 'Programada';
    """
    with connection() as conn:
        conn.executescript(schema)


def seed_demo_data():
    with connection() as conn:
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
                        client_id = ?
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
                INSERT OR IGNORE INTO clients
                    (tipo_documento, numero_documento, nombres, apellidos, telefono,
                     correo, acepta_politica, fecha_aceptacion)
                VALUES (?, ?, ?, ?, ?, ?, 1, ?)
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
                INSERT OR IGNORE INTO users (username, name, email, role, password_hash, client_id)
                VALUES (?, ?, ?, ?, ?, ?)
                """,
                (username, name, email, role, hash_password("demo123"), client_id),
            )

        client_ids = {
            row["numero_documento"]: row["id"]
            for row in conn.execute(
                "SELECT id, numero_documento FROM clients WHERE numero_documento IN (?, ?, ?, ?)",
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
                INSERT OR IGNORE INTO vehicles
                    (cliente_id, marca, modelo, anio, placa, tipo, falla)
                VALUES (?, ?, ?, ?, ?, ?, ?)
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
                INSERT OR IGNORE INTO work_orders
                    (codigo, vehiculo_id, motivo, fecha_ingreso, status, mechanic_id)
                VALUES (?, ?, ?, DATE('now'), ?, ?)
                """,
                order,
            )

        conn.executemany(
            "INSERT OR IGNORE INTO payment_methods (nombre) VALUES (?)",
            [("Efectivo",), ("Transferencia",)],
        )
        existing_activity = conn.execute(
            "SELECT COUNT(*) AS n FROM activities"
        ).fetchone()["n"]
        if existing_activity == 0:
            now = utc_now()
            conn.executemany(
                "INSERT INTO activities (icon, title, time) VALUES (?, ?, ?)",
                [
                    ("✓", "Orden OT-1046 lista para entrega", now),
                    ("＋", "Nueva orden de servicio OT-1048", now),
                    ("↗", "Inventario actualizado", now),
                ],
            )
