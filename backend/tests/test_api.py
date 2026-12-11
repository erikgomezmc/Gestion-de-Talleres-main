import os
import uuid
from datetime import date, timedelta

import psycopg
import pytest

from app import create_app


# Las pruebas necesitan un PostgreSQL de pruebas (local o un proyecto de
# Supabase solo para pruebas). Cada prueba trabaja en un esquema temporal
# propio que se borra al terminar, así que no toca las tablas de "public".
TEST_DATABASE_URL = os.getenv("TEST_DATABASE_URL", "").strip()

pytestmark = pytest.mark.skipif(
    not TEST_DATABASE_URL,
    reason="Define TEST_DATABASE_URL para ejecutar las pruebas contra PostgreSQL.",
)


@pytest.fixture
def client():
    schema = f"taller_test_{uuid.uuid4().hex[:12]}"
    with psycopg.connect(TEST_DATABASE_URL, autocommit=True) as admin:
        admin.execute(f'CREATE SCHEMA "{schema}"')
    try:
        app = create_app(
            {
                "TESTING": True,
                "RATELIMIT_ENABLED": False,
                "DATABASE_URL": TEST_DATABASE_URL,
                "DB_SCHEMA": schema,
                "SEED_DEMO_DATA": True,
                "JWT_SECRET": "test-secret-with-enough-entropy-for-tests",
            }
        )
        yield app.test_client()
    finally:
        with psycopg.connect(TEST_DATABASE_URL, autocommit=True) as admin:
            admin.execute(f'DROP SCHEMA "{schema}" CASCADE')


def authenticate(client, username="admin"):
    response = client.post(
        "/api/auth/login",
        json={"username": username, "password": "demo123"},
    )
    assert response.status_code == 200
    return {"Authorization": f"Bearer {response.json['token']}"}


def client_payload(document="9001001001"):
    return {
        "tipoDocumento": "CC",
        "numeroDocumento": document,
        "nombres": "Ana",
        "apellidos": "Prueba",
        "telefono": "3001234567",
        "correo": "",
        "direccion": "",
        "aceptaPolitica": True,
    }


def test_client_consent_unique_document_and_logical_deactivation(client):
    headers = authenticate(client)
    payload = client_payload()

    without_consent = {**payload, "aceptaPolitica": False}
    assert client.post("/api/clientes", json=without_consent, headers=headers).status_code == 400

    created = client.post("/api/clientes", json=payload, headers=headers)
    assert created.status_code == 201
    client_id = created.json["id"]
    assert client.post("/api/clientes", json=payload, headers=headers).status_code == 409

    deactivated = client.patch(
        f"/api/clientes/{client_id}/estado",
        json={"activo": False},
        headers=headers,
    )
    assert deactivated.status_code == 200
    assert deactivated.json["activo"] is False

    inactive = client.get(
        "/api/clientes?activo=inactivos",
        headers=headers,
    )
    assert any(item["id"] == client_id for item in inactive.json["items"])

    vehicle = client.post(
        "/api/vehiculos",
        json={
            "clienteId": client_id,
            "marca": "Honda",
            "modelo": "Civic",
            "placa": "TST123",
            "tipo": "Automóvil",
        },
        headers=headers,
    )
    assert vehicle.status_code == 409


def test_appointment_conversion_and_partial_payment(client):
    headers = authenticate(client)
    created_client = client.post(
        "/api/clientes",
        json=client_payload("9001001002"),
        headers=headers,
    )
    assert created_client.status_code == 201
    vehicle = client.post(
        "/api/vehiculos",
        json={
            "clienteId": created_client.json["id"],
            "marca": "Mazda",
            "modelo": "3",
            "placa": "TST124",
            "tipo": "Automóvil",
        },
        headers=headers,
    )
    assert vehicle.status_code == 201

    appointment_payload = {
        "vehiculoId": vehicle.json["id"],
        "fecha": (date.today() + timedelta(days=2)).isoformat(),
        "hora": "10:00",
        "motivo": "Revisión general",
    }
    appointment = client.post("/api/citas", json=appointment_payload, headers=headers)
    assert appointment.status_code == 201
    conflict = client.post("/api/citas", json=appointment_payload, headers=headers)
    assert conflict.status_code == 409

    order = client.post(
        f"/api/citas/{appointment.json['id']}/convertir",
        json={"total": 1500},
        headers=headers,
    )
    assert order.status_code == 201
    assert order.json["total"] == 1500

    methods = client.get("/api/metodos-pago", headers=headers)
    method_id = methods.json[0]["id"]
    payment = client.post(
        "/api/pagos",
        json={
            "orderId": order.json["id"],
            "paymentMethodId": method_id,
            "valor": 500,
            "fecha": date.today().isoformat(),
        },
        headers=headers,
    )
    assert payment.status_code == 201

    overpayment = client.post(
        "/api/pagos",
        json={
            "orderId": order.json["id"],
            "paymentMethodId": method_id,
            "valor": 1001,
            "fecha": date.today().isoformat(),
        },
        headers=headers,
    )
    assert overpayment.status_code == 409


def test_inventory_stock_is_transactional_and_role_restricted(client):
    admin_headers = authenticate(client)
    part = client.post(
        "/api/repuestos",
        json={"nombre": "Filtro", "sku": "FLT-01", "stock": 4, "minimo": 1},
        headers=admin_headers,
    )
    assert part.status_code == 201

    insufficient = client.post(
        "/api/inventario/movimientos",
        json={"partId": part.json["id"], "kind": "use", "cantidad": 5, "orderId": "OT-1048"},
        headers=admin_headers,
    )
    assert insufficient.status_code == 409

    usage = client.post(
        "/api/inventario/movimientos",
        json={"partId": part.json["id"], "kind": "use", "cantidad": 2, "orderId": "OT-1048"},
        headers=admin_headers,
    )
    assert usage.status_code == 200
    assert usage.json["part"]["stock"] == 2

    supplier_headers = authenticate(client, "proveedor")
    forbidden_usage = client.post(
        "/api/inventario/movimientos",
        json={"partId": part.json["id"], "kind": "use", "cantidad": 1, "orderId": "OT-1048"},
        headers=supplier_headers,
    )
    assert forbidden_usage.status_code == 403


def test_invoice_lifecycle_and_client_approval_notification(client):
    admin_headers = authenticate(client)
    customer = client.get(
        "/api/clientes?q=1001001002",
        headers=admin_headers,
    )
    customer_id = customer.json["items"][0]["id"]
    vehicle = client.post(
        "/api/vehiculos",
        json={
            "clienteId": customer_id,
            "marca": "Ford",
            "modelo": "Focus",
            "placa": "FAC101",
            "tipo": "Automóvil",
        },
        headers=admin_headers,
    )
    assert vehicle.status_code == 201
    order = client.post(
        "/api/ordenes",
        json={
            "vehiculoId": vehicle.json["id"],
            "motivo": "Mantenimiento",
            "fechaIngreso": date.today().isoformat(),
            "total": 70000,
        },
        headers=admin_headers,
    )
    assert order.status_code == 201

    created = client.post(
        "/api/facturas",
        json={
            "orderId": order.json["id"],
            "description": "Mantenimiento y repuestos",
            "total": 85000,
            "fecha": date.today().isoformat(),
        },
        headers=admin_headers,
    )
    assert created.status_code == 201
    invoice = created.json
    assert invoice["numero"].startswith("FAC-")
    assert invoice["status"] == "Pendiente de aprobación"
    assert client.post(
        "/api/facturas",
        json={"orderId": order.json["id"], "total": 85000},
        headers=admin_headers,
    ).status_code == 409

    payment_method = client.get(
        "/api/metodos-pago",
        headers=admin_headers,
    ).json[0]
    payment = client.post(
        "/api/pagos",
        json={
            "orderId": order.json["id"],
            "paymentMethodId": payment_method["id"],
            "valor": 50000,
            "fecha": date.today().isoformat(),
        },
        headers=admin_headers,
    )
    assert payment.status_code == 201

    below_paid_amount = client.patch(
        f"/api/facturas/{invoice['id']}",
        json={"total": 40000},
        headers=admin_headers,
    )
    assert below_paid_amount.status_code == 409

    updated = client.patch(
        f"/api/facturas/{invoice['id']}",
        json={"description": "Mantenimiento actualizado", "total": 90000},
        headers=admin_headers,
    )
    assert updated.status_code == 200
    assert updated.json["description"] == "Mantenimiento actualizado"

    client_headers = authenticate(client, "cliente")
    client_invoices = client.get("/api/facturas", headers=client_headers)
    assert client_invoices.status_code == 200
    assert [item["id"] for item in client_invoices.json] == [invoice["id"]]
    assert client.get("/api/notificaciones", headers=client_headers).json == []

    supplier_headers = authenticate(client, "proveedor")
    assert client.post(
        f"/api/facturas/{invoice['id']}/aprobar",
        headers=supplier_headers,
    ).status_code == 403

    approved = client.post(
        f"/api/facturas/{invoice['id']}/aprobar",
        headers=admin_headers,
    )
    assert approved.status_code == 200
    assert approved.json["notified"] is True
    assert approved.json["invoice"]["status"] == "Aprobada"

    notifications = client.get("/api/notificaciones", headers=client_headers)
    assert notifications.status_code == 200
    assert notifications.json[0]["invoiceNumber"] == invoice["numero"]
    read = client.post(
        f"/api/notificaciones/{notifications.json[0]['id']}/leida",
        headers=client_headers,
    )
    assert read.status_code == 200
    assert read.json["readAt"]
    assert client.post(
        f"/api/facturas/{invoice['id']}/aprobar",
        headers=admin_headers,
    ).status_code == 409
    assert client.patch(
        f"/api/facturas/{invoice['id']}",
        json={"description": "Ya no editable"},
        headers=admin_headers,
    ).status_code == 409
