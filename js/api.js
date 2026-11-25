const API_BASE = (window.TALLER_API_BASE || "http://127.0.0.1:5000/api").replace(/\/$/, "");
const SESSION_KEY = "tallerNorteSession";

function getToken() {
  try {
    const session = JSON.parse(localStorage.getItem(SESSION_KEY));
    return session && session.token ? session.token : null;
  } catch {
    return null;
  }
}

async function request(path, options = {}) {
  const headers = new Headers(options.headers || {});
  if (options.body !== undefined) headers.set("Content-Type", "application/json");
  const token = getToken();
  if (token) headers.set("Authorization", `Bearer ${token}`);

  let response;
  try {
    response = await fetch(`${API_BASE}${path}`, { ...options, headers });
  } catch {
    throw new Error("No se pudo conectar con el backend. Verifica que la API esté iniciada.");
  }

  const responseText = await response.text();
  let payload = {};
  if (responseText) {
    try {
      payload = JSON.parse(responseText);
    } catch {
      payload = { error: responseText };
    }
  }
  if (!response.ok) {
    if (response.status === 401 && !path.endsWith("/auth/login")) {
      localStorage.removeItem(SESSION_KEY);
      window.location.replace("login.html");
    }
    throw new Error(payload.error || `La solicitud falló (${response.status}).`);
  }
  return payload;
}

function jsonBody(value) {
  return JSON.stringify(value);
}

export async function loginUsuario(username, password) {
  return request("/auth/login", {
    method: "POST",
    body: jsonBody({ username, password })
  });
}

export async function cerrarSesion() {
  return request("/auth/logout", { method: "POST" });
}

export async function obtenerOrdenes() {
  return request("/ordenes");
}

export async function obtenerActividad() {
  return request("/actividad");
}

export async function obtenerDatosTaller(filters = {}) {
  const params = new URLSearchParams();
  if (filters.page) params.set("page", String(filters.page));
  if (filters.pageSize) params.set("page_size", String(filters.pageSize));
  if (filters.search) params.set("q", filters.search);
  if (filters.active) params.set("activo", filters.active);
  const query = params.toString();
  return request(`/datos${query ? `?${query}` : ""}`);
}

export async function obtenerClienteDetalle(id) {
  return request(`/clientes/${encodeURIComponent(id)}`);
}

export async function obtenerFacturas() {
  return request("/facturas");
}

export async function crearFactura(invoice) {
  return request("/facturas", {
    method: "POST",
    body: jsonBody({
      ...invoice,
      total: Number(invoice.total),
      orderId: String(invoice.orderId)
    })
  });
}

export async function editarFactura(id, invoice) {
  return request(`/facturas/${encodeURIComponent(id)}`, {
    method: "PATCH",
    body: jsonBody({
      ...invoice,
      total: Number(invoice.total)
    })
  });
}

export async function aprobarFactura(id) {
  return request(`/facturas/${encodeURIComponent(id)}/aprobar`, { method: "POST" });
}

export async function obtenerNotificaciones() {
  return request("/notificaciones");
}

export async function marcarNotificacionLeida(id) {
  return request(`/notificaciones/${encodeURIComponent(id)}/leida`, { method: "POST" });
}

export async function saveClient(client) {
  const { id, ...payload } = client;
  return request(id ? `/clientes/${encodeURIComponent(id)}` : "/clientes", {
    method: id ? "PATCH" : "POST",
    body: jsonBody(payload)
  });
}

export async function setClientActive(id, active) {
  return request(`/clientes/${encodeURIComponent(id)}/estado`, {
    method: "PATCH",
    body: jsonBody({ activo: Boolean(active) })
  });
}

export async function saveVehicle(vehicle) {
  return request("/vehiculos", {
    method: "POST",
    body: jsonBody({ ...vehicle, clienteId: Number(vehicle.clienteId) })
  });
}

export async function saveAppointment(appointment) {
  return request("/citas", {
    method: "POST",
    body: jsonBody({ ...appointment, vehiculoId: Number(appointment.vehiculoId) })
  });
}

export async function createWorkOrder(order) {
  const payload = {
    ...order,
    vehiculoId: Number(order.vehiculoId),
    total: Number(order.total || 0)
  };
  delete payload.citaId;
  return request("/ordenes", { method: "POST", body: jsonBody(payload) });
}

export async function convertAppointment(appointmentId, total) {
  return request(`/citas/${encodeURIComponent(appointmentId)}/convertir`, {
    method: "POST",
    body: jsonBody({ total: Number(total) })
  });
}

export async function updateWorkOrder(orderId, status, observations) {
  return request(`/ordenes/${encodeURIComponent(orderId)}`, {
    method: "PATCH",
    body: jsonBody({ status, observaciones: observations })
  });
}

export async function addPaymentMethod(name, id) {
  return request(id ? `/metodos-pago/${encodeURIComponent(id)}` : "/metodos-pago", {
    method: id ? "PATCH" : "POST",
    body: jsonBody({ nombre: name })
  });
}

export async function setPaymentMethodActive(id, active) {
  return request(`/metodos-pago/${encodeURIComponent(id)}`, {
    method: "PATCH",
    body: jsonBody({ activo: Boolean(active) })
  });
}

export async function registerPayment(payment) {
  return request("/pagos", {
    method: "POST",
    body: jsonBody({
      ...payment,
      valor: Number(payment.valor),
      paymentMethodId: Number(payment.paymentMethodId)
    })
  });
}

export async function saveSupplier(supplier) {
  return request("/proveedores", { method: "POST", body: jsonBody(supplier) });
}

export async function savePart(part) {
  return request("/repuestos", {
    method: "POST",
    body: jsonBody({
      ...part,
      stock: Number(part.stock),
      minimo: Number(part.minimo),
      supplierId: part.supplierId ? Number(part.supplierId) : null
    })
  });
}

export async function changeStock(movement) {
  return request("/inventario/movimientos", {
    method: "POST",
    body: jsonBody({
      ...movement,
      partId: Number(movement.partId),
      cantidad: Number(movement.cantidad)
    })
  });
}

export function getWorkOrderBalance(state, order) {
  const paid = state.payments
    .filter((payment) => payment.orderId === order.id)
    .reduce((sum, payment) => sum + payment.valor, 0);
  return order.total - paid;
}
