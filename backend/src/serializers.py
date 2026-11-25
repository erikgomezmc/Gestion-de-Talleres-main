def serialize_client(row):
    return {
        "id": row["id"],
        "tipoDocumento": row["tipo_documento"],
        "numeroDocumento": row["numero_documento"],
        "nombres": row["nombres"],
        "apellidos": row["apellidos"],
        "telefono": row["telefono"],
        "correo": row["correo"] or "",
        "direccion": row["direccion"] or "",
        "aceptaPolitica": bool(row["acepta_politica"]),
        "fechaAceptacion": row["fecha_aceptacion"],
        "fechaRegistro": row["fecha_registro"],
        "fechaModificacion": row["fecha_modificacion"],
        "activo": bool(row["activo"]),
    }


def serialize_vehicle(row):
    return {
        "id": row["id"],
        "clienteId": row["cliente_id"],
        "marca": row["marca"],
        "modelo": row["modelo"],
        "anio": row["anio"] or "",
        "placa": row["placa"],
        "tipo": row["tipo"],
        "falla": row["falla"] or "",
        "observaciones": row["observaciones"] or "",
    }


def serialize_appointment(row):
    return {
        "id": row["id"],
        "vehiculoId": row["vehiculo_id"],
        "fecha": row["fecha"],
        "hora": row["hora"],
        "motivo": row["motivo"],
        "status": row["status"],
        "orderId": row["order_code"],
    }


def serialize_order(row):
    vehicle_label = f"{row['marca']} {row['modelo']}"
    if row["anio"]:
        vehicle_label += f" · {row['anio']}"
    return {
        "id": row["codigo"],
        "vehiculoId": row["vehiculo_id"],
        "motivo": row["motivo"],
        "fechaIngreso": row["fecha_ingreso"],
        "status": row["status"],
        "mechanic": row["mechanic_name"] or "Sin asignar",
        "total": row["total"],
        "observaciones": row["observaciones"] or "",
        "citaId": row["cita_id"],
        "vehicle": vehicle_label,
        "customer": f"{row['nombres']} {row['apellidos']}",
    }


def serialize_payment_method(row):
    return {"id": row["id"], "nombre": row["nombre"], "activo": bool(row["activo"])}


def serialize_payment(row):
    return {
        "id": row["id"],
        "orderId": row["order_code"],
        "valor": row["valor"],
        "fecha": row["fecha"],
        "paymentMethodId": row["payment_method_id"],
    }


def serialize_invoice(row):
    return {
        "id": row["id"],
        "numero": row["numero"],
        "orderId": row["order_code"],
        "clientId": row["client_id"],
        "clientName": f"{row['nombres']} {row['apellidos']}",
        "plate": row["placa"],
        "description": row["descripcion"],
        "total": row["total"],
        "fecha": row["fecha"],
        "status": row["status"],
        "approvedAt": row["approved_at"],
        "approvedBy": row["approved_by_name"],
        "modifiedAt": row["fecha_modificacion"],
    }


def serialize_supplier(row):
    return {
        "id": row["id"],
        "nombre": row["nombre"],
        "telefono": row["telefono"] or "",
        "correo": row["correo"] or "",
        "activo": bool(row["activo"]),
    }


def serialize_part(row):
    return {
        "id": row["id"],
        "nombre": row["nombre"],
        "sku": row["sku"] or "",
        "supplierId": row["supplier_id"],
        "stock": row["stock"],
        "minimo": row["minimo"],
    }


def serialize_stock_movement(row):
    return {
        "id": row["id"],
        "partId": row["part_id"],
        "kind": row["kind"],
        "cantidad": row["cantidad"],
        "orderId": row["order_code"],
        "fecha": row["fecha"],
    }
