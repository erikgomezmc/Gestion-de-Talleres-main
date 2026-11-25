import {
  addPaymentMethod,
  aprobarFactura,
  changeStock,
  convertAppointment,
  createWorkOrder,
  crearFactura,
  cerrarSesion,
  editarFactura,
  getWorkOrderBalance,
  marcarNotificacionLeida,
  obtenerActividad,
  obtenerClienteDetalle,
  obtenerDatosTaller,
  obtenerFacturas,
  obtenerNotificaciones,
  obtenerOrdenes,
  registerPayment,
  saveAppointment,
  saveClient,
  savePart,
  saveSupplier,
  saveVehicle,
  setClientActive,
  setPaymentMethodActive,
  updateWorkOrder
} from "./api.js";

const SESSION_KEY = "tallerNorteSession";
const ROLE_LABELS = {
  mecanico: "Mecánico",
  cliente: "Cliente",
  proveedor: "Proveedor",
  administrador: "Administrador / Encargado",
  propietario: "Propietario"
};
const ROLE_NAVIGATION = {
  mecanico: [
    { id: "resumen", label: "Resumen", icon: "⌂" },
    { id: "ordenes", label: "Mis órdenes", icon: "▤" },
    { id: "vehiculos", label: "Vehículos", icon: "▱" }
  ],
  cliente: [
    { id: "resumen", label: "Resumen", icon: "⌂" },
    { id: "estado", label: "Estado de mi vehículo", icon: "◉" },
    { id: "historial", label: "Historial de servicios", icon: "◷" },
    { id: "facturas", label: "Facturas", icon: "$" }
  ],
  proveedor: [
    { id: "resumen", label: "Resumen", icon: "⌂" },
    { id: "inventario", label: "Inventario", icon: "▦" }
  ],
  administrador: [
    { id: "resumen", label: "Resumen", icon: "⌂" },
    { id: "clientes", label: "Clientes", icon: "♙" },
    { id: "vehiculos", label: "Vehículos", icon: "▱" },
    { id: "citas", label: "Citas", icon: "◷" },
    { id: "ordenes", label: "Órdenes de servicio", icon: "▤" },
    { id: "pagos", label: "Pagos", icon: "$" },
    { id: "facturas", label: "Facturación", icon: "▤" },
    { id: "inventario", label: "Inventario", icon: "▦" }
  ],
  propietario: [
    { id: "resumen", label: "Resumen", icon: "⌂" },
    { id: "clientes", label: "Clientes", icon: "♙" },
    { id: "vehiculos", label: "Vehículos", icon: "▱" },
    { id: "citas", label: "Citas", icon: "◷" },
    { id: "ordenes", label: "Órdenes de servicio", icon: "▤" },
    { id: "pagos", label: "Pagos", icon: "$" },
    { id: "facturas", label: "Facturación", icon: "▤" },
    { id: "inventario", label: "Inventario", icon: "▦" }
  ]
};
const ORDER_STATUSES = ["Pendiente", "En reparación", "Terminada", "Entregada"];
let selectedClientId = null;
let selectedClientDetail = null;
let selectedVehicleId = null;
let editingClientId = null;
let clientPage = 1;
let clientSearch = "";
let clientActiveFilter = "activos";
let vehicleSearch = "";
let notice = "";
let renderRequestId = 0;

const session = readSession();
if (!session) {
  window.location.replace("login.html");
} else {
  initializeDashboard(session);
}

function readSession() {
  try {
    const storedSession = JSON.parse(localStorage.getItem(SESSION_KEY));
    if (!storedSession || !storedSession.token || !ROLE_LABELS[storedSession.role] || !storedSession.name) {
      localStorage.removeItem(SESSION_KEY);
      return null;
    }
    return storedSession;
  } catch {
    localStorage.removeItem(SESSION_KEY);
    return null;
  }
}

function initializeDashboard(user) {
  document.querySelector("#header-name").textContent = user.name;
  document.querySelector("#header-role").textContent = ROLE_LABELS[user.role];
  document.querySelector("#header-avatar").textContent = user.name.charAt(0).toUpperCase();
  renderNavigation(user.role);
  renderContent("resumen", user);

  document.querySelector("#logout-button").addEventListener("click", async () => {
    try {
      await cerrarSesion();
    } catch (error) {
      notice = error instanceof Error ? error.message : "No se pudo cerrar la sesión en el servidor.";
    }
    localStorage.removeItem(SESSION_KEY);
    window.location.replace("login.html");
  });

  const shell = document.querySelector(".app-shell");
  const menuToggle = document.querySelector("#menu-toggle");
  const closeMenu = () => {
    shell.classList.remove("sidebar-open");
    menuToggle.setAttribute("aria-expanded", "false");
  };
  menuToggle.addEventListener("click", () => {
    const isOpen = shell.classList.toggle("sidebar-open");
    menuToggle.setAttribute("aria-expanded", String(isOpen));
  });
  document.querySelector("#sidebar-backdrop").addEventListener("click", closeMenu);
  document.querySelector("#dashboard-content").addEventListener("submit", handleFormSubmit);
  document.querySelector("#dashboard-content").addEventListener("click", handleContentClick);
  document.querySelector("#dashboard-content").addEventListener("change", handleContentChange);
}

function renderNavigation(role) {
  const navigation = document.querySelector("#main-navigation");
  navigation.replaceChildren();
  for (const item of ROLE_NAVIGATION[role]) {
    const link = document.createElement("a");
    link.className = "nav-item";
    link.href = `#${item.id}`;
    link.dataset.section = item.id;
    link.innerHTML = `<span class="nav-icon" aria-hidden="true">${item.icon}</span><span>${item.label}</span>`;
    link.addEventListener("click", (event) => {
      event.preventDefault();
      editingClientId = null;
      renderContent(item.id, session);
      document.querySelector(".app-shell").classList.remove("sidebar-open");
      document.querySelector("#menu-toggle").setAttribute("aria-expanded", "false");
    });
    navigation.append(link);
  }
}

async function renderContent(section, user) {
  const requestId = ++renderRequestId;
  const content = document.querySelector("#dashboard-content");
  const currentSection = (ROLE_NAVIGATION[user.role] || []).find((item) => item.id === section);
  if (!currentSection) return;

  document.querySelector("#current-section").textContent = currentSection.label;
  document.querySelectorAll(".nav-item").forEach((item) => {
    const isActive = item.dataset.section === section;
    item.classList.toggle("active", isActive);
    if (isActive) item.setAttribute("aria-current", "page");
    else item.removeAttribute("aria-current");
  });
  content.setAttribute("aria-busy", "true");
  try {
    if (section === "resumen") {
      const [orders, activities, state] = await Promise.all([
        obtenerOrdenes(),
        obtenerActividad(),
        obtenerDatosTaller()
      ]);
      if (requestId !== renderRequestId) return;
      content.innerHTML = renderSummary(user, orders, activities, state);
    } else {
      const filters = section === "clientes"
        ? { page: clientPage, pageSize: 10, search: clientSearch, active: clientActiveFilter }
        : {};
      if (section === "facturas") {
        const [state, invoices, notifications] = await Promise.all([
          obtenerDatosTaller(),
          obtenerFacturas(),
          user.role === "cliente" ? obtenerNotificaciones() : Promise.resolve([])
        ]);
        if (requestId !== renderRequestId) return;
        content.innerHTML = renderInvoices(state, invoices, notifications, user);
        content.removeAttribute("aria-busy");
        content.focus({ preventScroll: true });
        return;
      }
      let state = await obtenerDatosTaller(filters);
      if (section === "clientes" && state.clientPagination.page > state.clientPagination.pages) {
        clientPage = state.clientPagination.pages;
        state = await obtenerDatosTaller({ ...filters, page: clientPage });
      }
      selectedClientDetail = selectedClientId
        ? await obtenerClienteDetalle(selectedClientId)
        : null;
      if (requestId !== renderRequestId) return;
      const renderers = {
        clientes: () => renderClients(state, selectedClientDetail),
        vehiculos: () => renderVehicles(state),
        citas: () => renderAppointments(state),
        ordenes: () => renderOrders(state, user),
        pagos: () => renderPayments(state),
        facturas: () => renderInvoices(state, [], [], user),
        inventario: () => renderInventory(state, user),
        estado: () => renderClientOrders(state, user),
        historial: () => renderClientOrders(state, user)
      };
      content.innerHTML = renderers[section] ? renderers[section]() : "";
    }
    content.removeAttribute("aria-busy");
  } catch (error) {
    if (requestId !== renderRequestId) return;
    content.innerHTML = `<section class="panel empty-panel"><div><span class="empty-panel-icon" aria-hidden="true">!</span><h2>No se pudo cargar la sección</h2><p>${escapeHtml(error instanceof Error ? error.message : "Intenta de nuevo más tarde.")}</p></div></section>`;
    content.removeAttribute("aria-busy");
  }
  content.focus({ preventScroll: true });
}

function renderSummary(user, orders, activities, state) {
  const isClient = user.role === "cliente";
  const isMechanic = user.role === "mecanico";
  const visibleOrders = isClient
    ? orders.filter((order) => order.customer === user.name)
    : isMechanic
      ? orders.filter((order) => order.mechanic === user.name)
      : orders;
  const activeOrders = visibleOrders.filter((order) => !["Terminada", "Entregada", "Listo para entrega"].includes(order.status));
  const stats = [
    { label: isMechanic ? "Mis órdenes activas" : isClient ? "Servicios en curso" : "Órdenes activas", value: String(activeOrders.length).padStart(2, "0"), icon: "▤", foot: "En el taller" },
    { label: "En reparación", value: String(visibleOrders.filter((order) => order.status === "En reparación").length).padStart(2, "0"), icon: "⚙", foot: "En proceso actualmente" },
    { label: "Listos para entrega", value: String(visibleOrders.filter((order) => ["Terminada", "Listo para entrega"].includes(order.status)).length).padStart(2, "0"), icon: "✓", foot: "Pendientes de entrega" },
    { label: "Ingresos registrados", value: formatCurrency(state.payments.reduce((sum, payment) => sum + payment.valor, 0)), icon: "$", foot: "Pagos registrados" }
  ];

  return `
    ${renderNotice()}
    <div class="welcome-row">
      <div><span class="eyebrow">PANEL DE CONTROL</span><h1>Hola, ${escapeHtml(user.name.split(" ")[0])} <span aria-hidden="true">👋</span></h1><p>${isClient ? "Aquí puedes consultar las novedades de tu vehículo." : "Aquí tienes lo más importante de tu taller hoy."}</p></div>
      <div class="date-pill"><span aria-hidden="true">◷</span>${new Intl.DateTimeFormat("es-MX", { dateStyle: "long" }).format(new Date())}</div>
    </div>
    <section class="stats-grid" aria-label="Indicadores">
      ${stats.map((stat) => `<article class="stat-card"><div class="stat-heading"><span>${stat.label}</span><span class="stat-icon" aria-hidden="true">${stat.icon}</span></div><div class="stat-value stat-value-compact">${escapeHtml(stat.value)}</div><div class="stat-foot">${stat.foot}</div></article>`).join("")}
    </section>
    <div class="content-grid">
      <section class="panel">
        <div class="panel-header"><div><h2>${isClient ? "Estado de mi vehículo" : isMechanic ? "Mis órdenes de trabajo" : "Órdenes recientes"}</h2><p>${isClient ? "Seguimiento de tus servicios" : "Resumen de actividad del taller"}</p></div></div>
        <div class="table-wrap"><table class="orders-table"><thead><tr><th>ORDEN</th><th>VEHÍCULO</th><th>CLIENTE</th><th>ESTADO</th></tr></thead><tbody>${visibleOrders.length ? visibleOrders.map((order) => `<tr><td>${escapeHtml(order.id)}</td><td>${escapeHtml(order.vehicle)}</td><td>${escapeHtml(order.customer)}</td><td><span class="status-badge ${statusClass(order.status)}">${escapeHtml(order.status)}</span></td></tr>`).join("") : `<tr><td class="table-empty" colspan="4">No hay órdenes para mostrar.</td></tr>`}</tbody></table></div>
      </section>
      <section class="panel">
        <div class="panel-header"><div><h2>Actividad reciente</h2><p>Lo que sucede en tu taller</p></div></div>
        <div class="activity-list">${activities.length ? activities.map((activity) => `<div class="activity-item"><span class="activity-icon" aria-hidden="true">${escapeHtml(activity.icon)}</span><div class="activity-copy"><strong>${escapeHtml(activity.title)}</strong><span>${escapeHtml(activity.time)}</span></div></div>`).join("") : `<p class="muted small-copy">Aún no hay actividad registrada.</p>`}</div>
      </section>
    </div>`;
}

function renderClients(state, detail) {
  const clients = state.clients;
  const pagination = state.clientPagination;
  const pageCount = pagination.pages;
  const selectedClient = detail && detail.client;
  const editingClient = selectedClient && selectedClient.id === editingClientId
    ? selectedClient
    : clients.find((client) => client.id === editingClientId);
  return `
    ${renderNotice()}
    <div class="welcome-row"><div><span class="eyebrow">GESTIÓN DEL TALLER</span><h1>Clientes</h1><p>Consulta, registra, actualiza y desactiva clientes sin borrar su historial.</p></div></div>
    <div class="management-grid">
      <section class="panel">
        <div class="panel-header"><div><h2>Directorio de clientes</h2><p>${pagination.total} registro(s)</p></div></div>
        <form class="toolbar" data-action="client-search">
          <label class="sr-only" for="client-search">Buscar por documento, nombre, teléfono o placa</label>
          <input id="client-search" name="query" type="search" placeholder="Documento, nombre, teléfono o placa" value="${escapeHtml(clientSearch)}">
          <select name="active" aria-label="Filtrar clientes">
            <option value="activos" ${clientActiveFilter === "activos" ? "selected" : ""}>Activos</option>
            <option value="inactivos" ${clientActiveFilter === "inactivos" ? "selected" : ""}>Inactivos</option>
            <option value="todos" ${clientActiveFilter === "todos" ? "selected" : ""}>Todos</option>
          </select>
          <button class="button button-primary" type="submit">Buscar</button>
        </form>
        <div class="table-wrap"><table class="orders-table"><thead><tr><th>CLIENTE</th><th>DOCUMENTO</th><th>TELÉFONO</th><th>ESTADO</th><th>ACCIONES</th></tr></thead><tbody>
        ${clients.length ? clients.map((client) => `<tr>
          <td>${escapeHtml(client.nombres)} ${escapeHtml(client.apellidos)}</td><td>${escapeHtml(client.tipoDocumento)} ${escapeHtml(client.numeroDocumento)}</td><td>${escapeHtml(client.telefono)}</td><td>${client.activo ? "Activo" : "Inactivo"}</td>
          <td class="action-cell"><button class="text-link" type="button" data-action="client-detail" data-id="${client.id}">Detalle</button><button class="text-link" type="button" data-action="client-edit" data-id="${client.id}">Editar</button><button class="text-link" type="button" data-action="client-toggle" data-id="${client.id}" data-active="${!client.activo}">${client.activo ? "Desactivar" : "Reactivar"}</button></td>
        </tr>`).join("") : `<tr><td class="table-empty" colspan="5">No hay clientes que coincidan con el filtro.</td></tr>`}
        </tbody></table></div>
        <div class="pagination"><button class="text-link" type="button" data-action="client-page" data-page="${Math.max(1, clientPage - 1)}" ${clientPage <= 1 ? "disabled" : ""}>← Anterior</button><span>Página ${clientPage} de ${pageCount}</span><button class="text-link" type="button" data-action="client-page" data-page="${Math.min(pageCount, clientPage + 1)}" ${clientPage >= pageCount ? "disabled" : ""}>Siguiente →</button></div>
      </section>
      <section class="panel form-panel">
        <div class="panel-header"><div><h2>${editingClientId ? "Actualizar cliente" : "Registrar cliente"}</h2><p>El documento debe ser único y la aceptación es obligatoria.</p></div></div>
        ${renderClientForm(editingClient)}
      </section>
    </div>
    ${selectedClient ? renderClientDetail(detail) : ""}`;
}

function renderClientForm(client) {
  return `<form class="workflow-form" data-action="client-save">
    ${client ? `<input type="hidden" name="id" value="${client.id}">` : ""}
    <div class="form-grid">
      <label>Tipo de documento<select name="tipoDocumento" required><option value="">Selecciona</option>${["CC", "CE", "NIT", "Pasaporte", "Otro"].map((item) => `<option ${client && client.tipoDocumento === item ? "selected" : ""}>${item}</option>`).join("")}</select></label>
      <label>Número de documento<input name="numeroDocumento" required value="${escapeHtml(client ? client.numeroDocumento : "")}"></label>
      <label>Nombres<input name="nombres" required value="${escapeHtml(client ? client.nombres : "")}"></label>
      <label>Apellidos<input name="apellidos" required value="${escapeHtml(client ? client.apellidos : "")}"></label>
      <label>Teléfono<input name="telefono" type="tel" inputmode="numeric" pattern="[0-9]+" required value="${escapeHtml(client ? client.telefono : "")}"></label>
      <label>Correo electrónico<input name="correo" type="email" value="${escapeHtml(client ? client.correo : "")}"></label>
      <label class="span-two">Dirección<input name="direccion" value="${escapeHtml(client ? client.direccion : "")}"></label>
    </div>
    <div class="privacy-notice"><strong>Política de tratamiento de datos personales</strong><p>Taller Norte tratará estos datos para identificar al cliente, gestionar vehículos, citas, reparaciones, pagos y comunicaciones relacionadas con el servicio, conforme a la Ley 1581 de 2012. El titular puede consultar, actualizar, rectificar o solicitar la supresión de sus datos mediante el canal de contacto definido por el taller. Responsable y canal de atención: administración de Taller Norte (datos de contacto pendientes de confirmar antes de usar con clientes reales).</p></div>
    <label class="checkbox-row"><input type="checkbox" name="aceptaPolitica" required ${client && client.aceptaPolitica ? "checked" : ""}><span>Declaro que el titular acepta la política de tratamiento de datos personales.</span></label>
    <p class="form-hint">La fecha de aceptación y de registro se asigna automáticamente. Las solicitudes de supresión deben revisarse conforme al procedimiento definido por el responsable.</p>
    <button class="button button-primary" type="submit">${client ? "Guardar cambios" : "Registrar cliente"}</button>
    ${client ? `<button class="button button-secondary" type="button" data-action="client-cancel-edit">Cancelar</button>` : ""}
  </form>`;
}

function renderClientDetail(detail) {
  const { client, vehicles, orders, payments } = detail;
  return `<section class="panel detail-panel"><div class="panel-header"><div><h2>Historial: ${escapeHtml(client.nombres)} ${escapeHtml(client.apellidos)}</h2><p>Consentimiento: ${client.fechaAceptacion || "No registrado"} · Registro: ${client.fechaRegistro} · Modificación: ${client.fechaModificacion || "Sin modificaciones"}</p></div><button class="text-link" type="button" data-action="client-detail-close">Cerrar</button></div>
    <div class="detail-grid"><div><h3>Vehículos (${vehicles.length})</h3>${vehicles.map((vehicle) => `<p>${escapeHtml(vehicle.placa)} · ${escapeHtml(vehicle.marca)} ${escapeHtml(vehicle.modelo)}</p>`).join("") || "<p>Sin vehículos.</p>"}</div>
    <div><h3>Órdenes (${orders.length})</h3>${orders.map((order) => `<p>${escapeHtml(order.id)} · ${escapeHtml(order.status)} · ${escapeHtml(order.motivo)}${order.observaciones ? ` · ${escapeHtml(order.observaciones)}` : ""}</p>`).join("") || "<p>Sin órdenes.</p>"}</div>
    <div><h3>Pagos (${payments.length})</h3>${payments.map((payment) => `<p>${escapeHtml(payment.orderId)} · ${formatCurrency(payment.valor)} · ${escapeHtml(payment.fecha)}</p>`).join("") || "<p>Sin pagos.</p>"}</div></div>
  </section>`;
}

function renderVehicles(state) {
  const matches = state.vehicles.filter((vehicle) => {
    const client = state.clients.find((item) => item.id === vehicle.clienteId);
    const search = `${vehicle.placa} ${vehicle.marca} ${vehicle.modelo} ${client ? client.nombres + " " + client.apellidos : ""}`.toLowerCase();
    return search.includes(vehicleSearch.toLowerCase());
  });
  const activeClients = state.clients.filter((client) => client.activo);
  const selectedVehicle = state.vehicles.find((vehicle) => vehicle.id === selectedVehicleId);
  return `${renderNotice()}<div class="welcome-row"><div><span class="eyebrow">TALLER</span><h1>Vehículos</h1><p>Registro asociado a clientes activos, búsqueda por placa e historial de reparaciones.</p></div></div>
    <div class="management-grid">
      <section class="panel"><div class="panel-header"><div><h2>Vehículos registrados</h2><p>Busca por placa, marca, modelo o cliente.</p></div></div>
        <form class="toolbar" data-action="vehicle-search"><input name="query" type="search" aria-label="Buscar vehículo" placeholder="Buscar por placa..." value="${escapeHtml(vehicleSearch)}"><button class="button button-primary">Buscar</button></form>
        <div class="table-wrap"><table class="orders-table"><thead><tr><th>PLACA</th><th>VEHÍCULO</th><th>CLIENTE</th><th>FALLA / OBSERVACIÓN</th><th>HISTORIAL</th></tr></thead><tbody>${matches.map((vehicle) => {
          const client = state.clients.find((item) => item.id === vehicle.clienteId);
          const vehicleOrders = state.orders.filter((order) => order.vehiculoId === vehicle.id);
          return `<tr><td>${escapeHtml(vehicle.placa)}</td><td>${escapeHtml(vehicle.marca)} ${escapeHtml(vehicle.modelo)} ${escapeHtml(vehicle.anio)}</td><td>${client ? escapeHtml(client.nombres + " " + client.apellidos) : "—"}</td><td>${escapeHtml(vehicle.falla || vehicle.observaciones || "—")}</td><td>${vehicleOrders.length} reparación(es) <button class="text-link" type="button" data-action="vehicle-history" data-id="${vehicle.id}">Ver</button></td></tr>`;
        }).join("") || `<tr><td class="table-empty" colspan="5">No hay vehículos registrados.</td></tr>`}</tbody></table></div></section>
      <section class="panel form-panel"><div class="panel-header"><div><h2>Registrar vehículo / ingreso</h2><p>Un vehículo siempre debe pertenecer a un cliente activo.</p></div></div>
        ${activeClients.length ? `<form class="workflow-form" data-action="vehicle-save"><div class="form-grid">
          <label>Cliente<select name="clienteId" required><option value="">Selecciona cliente</option>${activeClients.map((client) => `<option value="${client.id}">${escapeHtml(client.nombres)} ${escapeHtml(client.apellidos)} · ${escapeHtml(client.numeroDocumento)}</option>`).join("")}</select></label>
          <label>Placa<input name="placa" required></label><label>Marca<input name="marca" required></label><label>Modelo<input name="modelo" required></label>
          <label>Año<input name="anio" inputmode="numeric"></label><label>Tipo<select name="tipo"><option>Automóvil</option><option>Motocicleta</option><option>Camioneta</option><option>Otro</option></select></label>
          <label class="span-two">Falla reportada<textarea name="falla" rows="2"></textarea></label><label class="span-two">Observaciones del mecánico<textarea name="observaciones" rows="2"></textarea></label>
        </div><button class="button button-primary">Guardar vehículo</button></form>` : `<p class="form-hint">Registra primero un cliente activo.</p>`}
      </section>
    </div>
    ${selectedVehicle ? renderVehicleHistory(state, selectedVehicle) : ""}`;
}

function renderVehicleHistory(state, vehicle) {
  const orders = state.orders.filter((order) => order.vehiculoId === vehicle.id);
  return `<section class="panel detail-panel"><div class="panel-header"><div><h2>Reparaciones anteriores · ${escapeHtml(vehicle.placa)}</h2><p>${escapeHtml(vehicle.marca)} ${escapeHtml(vehicle.modelo)} · Falla actual: ${escapeHtml(vehicle.falla || "Sin falla registrada")}</p></div><button class="text-link" type="button" data-action="vehicle-history-close">Cerrar</button></div><div class="compact-list">${orders.map((order) => `<div><span>${escapeHtml(order.id)} · ${escapeHtml(order.fechaIngreso)} · ${escapeHtml(order.motivo)}${order.observaciones ? ` · ${escapeHtml(order.observaciones)}` : ""}</span><small>${escapeHtml(order.status)}</small></div>`).join("") || "<p>Sin reparaciones anteriores.</p>"}</div></section>`;
}

function renderAppointments(state) {
  const vehicles = state.vehicles.filter((vehicle) => state.clients.some((client) => client.id === vehicle.clienteId && client.activo));
  const date = localDate();
  return `${renderNotice()}<div class="welcome-row"><div><span class="eyebrow">AGENDA</span><h1>Citas</h1><p>El sistema no permite reservar dos citas en el mismo horario.</p></div></div>
    <div class="management-grid">
      <section class="panel"><div class="panel-header"><div><h2>Citas programadas</h2><p>Las citas pueden convertirse en órdenes de trabajo.</p></div></div>
        <div class="table-wrap"><table class="orders-table"><thead><tr><th>FECHA Y HORA</th><th>CLIENTE / VEHÍCULO</th><th>MOTIVO</th><th>ESTADO</th><th></th></tr></thead><tbody>${state.appointments.map((appointment) => {
          const vehicle = state.vehicles.find((item) => item.id === appointment.vehiculoId);
          const client = vehicle && state.clients.find((item) => item.id === vehicle.clienteId);
          return `<tr><td>${escapeHtml(appointment.fecha)} ${escapeHtml(appointment.hora)}</td><td>${client ? escapeHtml(client.nombres + " " + client.apellidos) : "—"} · ${vehicle ? escapeHtml(vehicle.placa) : "—"}</td><td>${escapeHtml(appointment.motivo)}</td><td>${escapeHtml(appointment.status)}</td><td>${appointment.status === "Programada" ? `<form class="inline-form appointment-convert-form" data-action="appointment-convert"><input type="hidden" name="appointmentId" value="${appointment.id}"><label>Valor estimado<input name="total" type="number" min="0" step="1" value="0" aria-label="Valor estimado de la orden"></label><button class="text-link">Convertir en OT</button></form>` : escapeHtml(appointment.orderId || "")}</td></tr>`;
        }).join("") || `<tr><td class="table-empty" colspan="5">No hay citas programadas.</td></tr>`}</tbody></table></div>
      </section>
      <section class="panel form-panel"><div class="panel-header"><div><h2>Agendar cita</h2><p>Solo se muestran vehículos de clientes activos.</p></div></div>
        ${vehicles.length ? `<form class="workflow-form" data-action="appointment-save"><label>Vehículo<select name="vehiculoId" required><option value="">Selecciona</option>${vehicles.map((vehicle) => `<option value="${vehicle.id}">${escapeHtml(vehicle.placa)} · ${escapeHtml(vehicle.marca)} ${escapeHtml(vehicle.modelo)}</option>`).join("")}</select></label><div class="form-grid"><label>Fecha<input type="date" name="fecha" required min="${date}"></label><label>Hora<input type="time" name="hora" required></label></div><label>Motivo<textarea name="motivo" rows="3" required></textarea></label><button class="button button-primary">Agendar cita</button></form>` : `<p class="form-hint">Registra un vehículo de un cliente activo antes de agendar.</p>`}
      </section>
    </div>`;
}

function renderOrders(state, user) {
  const orders = state.orders.filter((order) => user.role !== "mecanico" || order.mechanic === user.name);
  const vehicles = state.vehicles;
  const date = localDate();
  return `${renderNotice()}<div class="welcome-row"><div><span class="eyebrow">TALLER</span><h1>Órdenes de trabajo</h1><p>Registra motivos, observaciones y actualiza el estado de cada reparación.</p></div></div>
    <div class="management-grid">
      <section class="panel"><div class="panel-header"><div><h2>Órdenes registradas</h2><p>Pendiente → En reparación → Terminada → Entregada</p></div></div>
        <div class="table-wrap"><table class="orders-table"><thead><tr><th>ORDEN</th><th>VEHÍCULO / CLIENTE</th><th>MOTIVO</th><th>ESTADO</th><th>ACTUALIZAR</th></tr></thead><tbody>${orders.map((order) => {
          const vehicle = vehicles.find((item) => item.id === order.vehiculoId);
          const client = vehicle && state.clients.find((item) => item.id === vehicle.clienteId);
          return `<tr><td>${escapeHtml(order.id)}<br><span class="muted">${escapeHtml(order.fechaIngreso)}</span></td><td>${vehicle ? escapeHtml(vehicle.placa + " · " + vehicle.marca + " " + vehicle.modelo) : "—"}<br>${client ? escapeHtml(client.nombres + " " + client.apellidos) : "—"}</td><td>${escapeHtml(order.motivo)}</td><td>${escapeHtml(order.status)}</td><td><form class="inline-form" data-action="order-update"><input type="hidden" name="orderId" value="${escapeHtml(order.id)}"><select name="status" aria-label="Nuevo estado">${ORDER_STATUSES.map((status) => `<option ${status === order.status ? "selected" : ""}>${status}</option>`).join("")}</select><input name="observaciones" placeholder="Observación del mecánico" value="${escapeHtml(order.observaciones || (vehicle ? vehicle.observaciones : ""))}"><button class="text-link">Guardar</button></form></td></tr>`;
        }).join("") || `<tr><td class="table-empty" colspan="5">No hay órdenes asignadas.</td></tr>`}</tbody></table></div>
      </section>
      ${user.role === "mecanico" ? "" : `<section class="panel form-panel"><div class="panel-header"><div><h2>Nueva orden de trabajo</h2><p>Puede crearse directamente o al convertir una cita.</p></div></div>
        <form class="workflow-form" data-action="order-save"><label>Vehículo<select name="vehiculoId" required><option value="">Selecciona</option>${vehicles.map((vehicle) => `<option value="${vehicle.id}">${escapeHtml(vehicle.placa)} · ${escapeHtml(vehicle.marca)} ${escapeHtml(vehicle.modelo)}</option>`).join("")}</select></label><label>Motivo / falla<textarea name="motivo" rows="3" required></textarea></label><div class="form-grid"><label>Fecha de ingreso<input type="date" name="fechaIngreso" value="${date}" required></label><label>Valor estimado (COP)<input type="number" name="total" min="0" step="1" value="0"></label></div><label>Mecánico asignado<input name="mechanic" value="${user.role === "mecanico" ? escapeHtml(user.name) : ""}"></label><button class="button button-primary">Crear orden</button></form>
      </section>`}
    </div>`;
}

function renderPayments(state) {
  const activeMethods = state.paymentMethods.filter((method) => method.activo);
  const ordersWithBalance = state.orders.filter((order) => getWorkOrderBalance(state, order) > 0);
  const date = localDate();
  return `${renderNotice()}<div class="welcome-row"><div><span class="eyebrow">CAJA</span><h1>Pagos</h1><p>Registra abonos y consulta el saldo pendiente por orden.</p></div></div>
    <div class="management-grid">
      <section class="panel"><div class="panel-header"><div><h2>Saldo de órdenes</h2><p>Los pagos registrados se conservan en el historial del cliente.</p></div></div><div class="table-wrap"><table class="orders-table"><thead><tr><th>ORDEN</th><th>TOTAL</th><th>PAGADO</th><th>SALDO PENDIENTE</th></tr></thead><tbody>${state.orders.map((order) => {
        const paid = order.total - getWorkOrderBalance(state, order);
        return `<tr><td>${escapeHtml(order.id)}</td><td>${formatCurrency(order.total)}</td><td>${formatCurrency(paid)}</td><td>${formatCurrency(getWorkOrderBalance(state, order))}</td></tr>`;
      }).join("")}</tbody></table></div>
        <div class="panel-header"><div><h2>Métodos de pago</h2><p>Agrega, edita o desactiva métodos.</p></div></div><form class="toolbar" data-action="payment-method-save"><input type="hidden" name="id" value=""><input name="nombre" required placeholder="Nuevo método de pago"><button class="button button-primary">Agregar</button></form>
        <div class="compact-list">${state.paymentMethods.map((method) => `<div><span>${escapeHtml(method.nombre)} · ${method.activo ? "Activo" : "Inactivo"}</span><button class="text-link" type="button" data-action="payment-method-edit" data-id="${method.id}">Editar</button><button class="text-link" type="button" data-action="payment-method-toggle" data-id="${method.id}" data-active="${!method.activo}">${method.activo ? "Desactivar" : "Activar"}</button></div>`).join("") || "<p>No hay métodos.</p>"}</div>
      </section>
      <section class="panel form-panel"><div class="panel-header"><div><h2>Registrar pago</h2><p>Valor, fecha y método de pago.</p></div></div>
        ${ordersWithBalance.length && activeMethods.length ? `<form class="workflow-form" data-action="payment-save"><label>Orden<select name="orderId" required><option value="">Selecciona</option>${ordersWithBalance.map((order) => `<option value="${escapeHtml(order.id)}">${escapeHtml(order.id)} · saldo ${formatCurrency(getWorkOrderBalance(state, order))}</option>`).join("")}</select></label><label>Valor (COP)<input name="valor" type="number" min="1" step="1" required></label><label>Fecha<input name="fecha" type="date" value="${date}" required></label><label>Método<select name="paymentMethodId" required>${activeMethods.map((method) => `<option value="${method.id}">${escapeHtml(method.nombre)}</option>`).join("")}</select></label><button class="button button-primary">Registrar pago</button></form>` : `<p class="form-hint">Se requiere una orden con saldo pendiente y un método activo.</p>`}
        <h3 class="subheading">Pagos recientes</h3><div class="compact-list">${state.payments.slice(-8).reverse().map((payment) => {
          const method = state.paymentMethods.find((item) => item.id === payment.paymentMethodId);
          return `<div><span>${escapeHtml(payment.orderId)} · ${formatCurrency(payment.valor)} · ${escapeHtml(payment.fecha)}</span><small>${method ? escapeHtml(method.nombre) : "Método eliminado"}</small></div>`;
        }).join("") || "<p>Sin pagos registrados.</p>"}</div>
      </section>
    </div>`;
}

function renderInvoices(state, invoices, notifications, user) {
  const isClient = user.role === "cliente";
  const existingOrderIds = new Set(invoices.map((invoice) => invoice.orderId));
  const availableOrders = state.orders.filter((order) => !existingOrderIds.has(order.id));
  const date = localDate();
  const notificationPanel = isClient
    ? `<section class="panel"><div class="panel-header"><div><h2>Notificaciones</h2><p>Avisos de aprobación de tus facturas.</p></div></div><div class="compact-list">${notifications.map((item) => `<div><span>${escapeHtml(item.message)} · ${escapeHtml(item.createdAt)}</span>${item.readAt ? "<small>Leída</small>" : `<button class="text-link" type="button" data-action="notification-read" data-id="${item.id}">Marcar como leída</button>`}</div>`).join("") || "<p>No tienes notificaciones.</p>"}</div></section>`
    : "";
  const invoiceRows = invoices.map((invoice) => {
    const editable = !isClient && invoice.status === "Pendiente de aprobación";
    const actions = editable
      ? `<form class="inline-form" data-action="invoice-update"><input type="hidden" name="invoiceId" value="${invoice.id}"><input name="description" aria-label="Descripción" value="${escapeHtml(invoice.description)}" required><input name="total" type="number" min="0" step="1" aria-label="Total" value="${invoice.total}" required><input name="fecha" type="date" aria-label="Fecha" value="${escapeHtml(invoice.fecha)}" required><button class="text-link">Guardar</button></form><button class="text-link" type="button" data-action="invoice-approve" data-id="${invoice.id}">Aprobar</button>`
      : `<span class="muted">${invoice.approvedBy ? `Aprobada por ${escapeHtml(invoice.approvedBy)}` : "Edición bloqueada"}</span>`;
    return `<tr><td>${escapeHtml(invoice.numero)}</td><td>${escapeHtml(invoice.orderId)}</td><td>${escapeHtml(invoice.clientName)} · ${escapeHtml(invoice.plate)}</td><td>${escapeHtml(invoice.fecha)}</td><td>${formatCurrency(invoice.total)}</td><td><span class="status-badge ${invoice.status === "Aprobada" ? "status-ready" : ""}">${escapeHtml(invoice.status)}</span></td>${isClient ? "" : `<td class="action-cell">${actions}</td>`}</tr>`;
  }).join("");
  const createPanel = !isClient
    ? `<section class="panel form-panel"><div class="panel-header"><div><h2>Registrar factura</h2><p>La factura queda pendiente hasta su aprobación.</p></div></div>${availableOrders.length ? `<form class="workflow-form" data-action="invoice-save"><label>Orden de trabajo<select name="orderId" required><option value="">Selecciona una orden</option>${availableOrders.map((order) => `<option value="${escapeHtml(order.id)}" data-total="${order.total}">${escapeHtml(order.id)} · ${escapeHtml(order.customer)} · total actual ${formatCurrency(order.total)}</option>`).join("")}</select></label><label>Descripción<input name="description" required placeholder="Servicio realizado"></label><label>Total (COP)<input name="total" type="number" min="0" step="1" placeholder="Se sugiere el total de la orden" required></label><label>Fecha<input name="fecha" type="date" value="${date}" required></label><button class="button button-primary">Registrar factura</button></form>` : `<p class="form-hint">No hay órdenes disponibles sin factura.</p>`}</section>`
    : "";
  return `${renderNotice()}<div class="welcome-row"><div><span class="eyebrow">${isClient ? "MI CUENTA" : "CAJA"}</span><h1>${isClient ? "Mis facturas" : "Facturación"}</h1><p>${isClient ? "Consulta tus facturas y las notificaciones de aprobación." : "Registra facturas de órdenes de trabajo, edítalas antes de aprobarlas y notifica al cliente."}</p></div></div>
    ${notificationPanel}
    <section class="panel"><div class="panel-header"><div><h2>${isClient ? "Historial de facturas" : "Facturas registradas"}</h2><p>${invoices.length} factura(s)</p></div></div><div class="table-wrap"><table class="orders-table"><thead><tr><th>NÚMERO</th><th>ORDEN</th><th>CLIENTE / VEHÍCULO</th><th>FECHA</th><th>TOTAL</th><th>ESTADO</th>${isClient ? "" : "<th>ACCIONES</th>"}</tr></thead><tbody>${invoiceRows || `<tr><td class="table-empty" colspan="${isClient ? 6 : 7}">No hay facturas registradas.</td></tr>`}</tbody></table></div></section>
    ${createPanel}`;
}

function renderInventory(state, user) {
  const lowStock = state.parts.filter((part) => part.stock <= part.minimo);
  const activeSuppliers = state.suppliers.filter((supplier) => supplier.activo);
  return `${renderNotice()}<div class="welcome-row"><div><span class="eyebrow">REPUESTOS</span><h1>Inventario</h1><p>Controla existencias, proveedores, entradas, consumos y alertas de stock mínimo.</p></div></div>
    ${lowStock.length ? `<div class="stock-alert" role="status">Stock bajo o mínimo: ${lowStock.map((part) => escapeHtml(part.nombre)).join(", ")}</div>` : ""}
    <div class="management-grid">
      <section class="panel"><div class="panel-header"><div><h2>Repuestos</h2><p>${state.parts.length} producto(s)</p></div></div><div class="table-wrap"><table class="orders-table"><thead><tr><th>REPUESTO</th><th>SKU</th><th>PROVEEDOR</th><th>STOCK</th><th>MÍNIMO</th></tr></thead><tbody>${state.parts.map((part) => {
        const supplier = state.suppliers.find((item) => item.id === part.supplierId);
        return `<tr><td>${escapeHtml(part.nombre)}</td><td>${escapeHtml(part.sku || "—")}</td><td>${supplier ? escapeHtml(supplier.nombre) : "—"}</td><td>${part.stock}</td><td>${part.minimo}</td></tr>`;
      }).join("") || `<tr><td class="table-empty" colspan="5">Aún no hay repuestos registrados.</td></tr>`}</tbody></table></div>
        <div class="panel-header"><div><h2>Proveedores</h2></div></div><div class="compact-list">${state.suppliers.map((supplier) => `<div><span>${escapeHtml(supplier.nombre)} · ${escapeHtml(supplier.telefono || supplier.correo || "")}</span></div>`).join("") || "<p>Sin proveedores.</p>"}</div>
      </section>
      <section class="panel form-panel"><div class="panel-header"><div><h2>Registrar repuesto</h2></div></div>
        <form class="workflow-form" data-action="part-save"><label>Nombre<input name="nombre" required></label><div class="form-grid"><label>SKU<input name="sku"></label><label>Stock inicial<input name="stock" type="number" min="0" step="1" value="0" required></label><label>Stock mínimo<input name="minimo" type="number" min="0" step="1" value="0" required></label></div><label>Proveedor<select name="supplierId"><option value="">Sin proveedor</option>${activeSuppliers.map((supplier) => `<option value="${supplier.id}">${escapeHtml(supplier.nombre)}</option>`).join("")}</select></label><button class="button button-primary">Guardar repuesto</button></form>
        <h3 class="subheading">Registrar proveedor</h3><form class="workflow-form" data-action="supplier-save"><label>Nombre<input name="nombre" required></label><div class="form-grid"><label>Teléfono<input name="telefono" inputmode="numeric"></label><label>Correo<input name="correo" type="email"></label></div><button class="button button-secondary">Guardar proveedor</button></form>
        <h3 class="subheading">Movimiento de stock</h3><form class="workflow-form" data-action="stock-change"><label>Repuesto<select name="partId" required><option value="">Selecciona</option>${state.parts.map((part) => `<option value="${part.id}">${escapeHtml(part.nombre)} · ${part.stock} disponibles</option>`).join("")}</select></label><div class="form-grid"><label>Movimiento<select name="kind"><option value="entry">Entrada</option>${user.role === "proveedor" ? "" : '<option value="use">Uso en orden</option>'}</select></label><label>Cantidad<input name="cantidad" type="number" min="1" step="1" required></label></div>${user.role === "proveedor" ? "" : `<label>Orden (para uso)<select name="orderId"><option value="">Selecciona</option>${state.orders.map((order) => `<option value="${escapeHtml(order.id)}">${escapeHtml(order.id)}</option>`).join("")}</select></label>`}<button class="button button-secondary">Aplicar movimiento</button></form>
      </section>
    </div>`;
}

function renderClientOrders(state, user) {
  const client = state.clients.find((item) => `${item.nombres} ${item.apellidos}` === user.name);
  const vehicleIds = client ? state.vehicles.filter((vehicle) => vehicle.clienteId === client.id).map((vehicle) => vehicle.id) : [];
  const orders = state.orders.filter((order) => vehicleIds.includes(order.vehiculoId));
  return `${renderNotice()}<div class="welcome-row"><div><span class="eyebrow">MI CUENTA</span><h1>${user.role === "cliente" ? "Historial de servicios" : "Estado del vehículo"}</h1><p>Consulta el estado de tus reparaciones registradas.</p></div></div>
    <section class="panel"><div class="table-wrap"><table class="orders-table"><thead><tr><th>ORDEN</th><th>FECHA</th><th>MOTIVO</th><th>ESTADO</th><th>SALDO</th></tr></thead><tbody>${orders.map((order) => `<tr><td>${escapeHtml(order.id)}</td><td>${escapeHtml(order.fechaIngreso)}</td><td>${escapeHtml(order.motivo)}</td><td>${escapeHtml(order.status)}</td><td>${formatCurrency(getWorkOrderBalance(state, order))}</td></tr>`).join("") || `<tr><td class="table-empty" colspan="5">No hay servicios asociados a esta cuenta de demostración.</td></tr>`}</tbody></table></div></section>`;
}

function renderNotice() {
  if (!notice) return "";
  const content = `<div class="inline-notice" role="status">${escapeHtml(notice)}</div>`;
  notice = "";
  return content;
}

async function handleFormSubmit(event) {
  const form = event.target.closest("form[data-action]");
  if (!form) return;
  event.preventDefault();
  const data = Object.fromEntries(new FormData(form).entries());
  try {
    switch (form.dataset.action) {
      case "client-search":
        clientSearch = String(data.query || "").trim();
        clientActiveFilter = String(data.active || "activos");
        clientPage = 1;
        break;
      case "client-save":
        if (data.id) {
          const previous = selectedClientDetail && selectedClientDetail.client;
          if (previous && previous.numeroDocumento !== String(data.numeroDocumento || "").trim() &&
              !window.confirm("Estás cambiando el número de documento del cliente. ¿Deseas continuar?")) return;
        }
        await saveClient({ ...data, aceptaPolitica: form.elements.aceptaPolitica.checked });
        editingClientId = null;
        selectedClientId = null;
        notice = "Los datos del cliente se guardaron correctamente.";
        break;
      case "vehicle-search":
        vehicleSearch = String(data.query || "").trim();
        break;
      case "vehicle-save":
        await saveVehicle(data);
        notice = "Vehículo registrado correctamente.";
        break;
      case "appointment-save":
        await saveAppointment(data);
        notice = "Cita agendada correctamente.";
        break;
      case "appointment-convert": {
        const order = await convertAppointment(data.appointmentId, data.total);
        notice = `La cita se convirtió en la orden ${order.id}.`;
        break;
      }
      case "order-save":
        await createWorkOrder(data);
        notice = "Orden de trabajo creada correctamente.";
        break;
      case "order-update":
        await updateWorkOrder(data.orderId, data.status, data.observaciones);
        notice = "Orden actualizada correctamente.";
        break;
      case "payment-method-save":
        await addPaymentMethod(data.nombre, data.id || null);
        notice = "Método de pago guardado correctamente.";
        break;
      case "payment-save":
        await registerPayment(data);
        notice = "Pago registrado correctamente.";
        break;
      case "invoice-save":
        await crearFactura(data);
        notice = "Factura registrada y pendiente de aprobación.";
        break;
      case "invoice-update":
        await editarFactura(data.invoiceId, {
          description: data.description,
          total: data.total,
          fecha: data.fecha
        });
        notice = "Factura actualizada correctamente.";
        break;
      case "supplier-save":
        await saveSupplier(data);
        notice = "Proveedor registrado correctamente.";
        break;
      case "part-save":
        await savePart(data);
        notice = "Repuesto registrado correctamente.";
        break;
      case "stock-change":
        await changeStock(data);
        notice = "Movimiento de inventario registrado.";
        break;
      default:
        return;
    }
    renderContent(document.querySelector("#current-section").textContent === "Resumen" ? "resumen" : currentSectionId(), session);
  } catch (error) {
    notice = error instanceof Error ? error.message : "No se pudo guardar la información.";
    renderContent(currentSectionId(), session);
  }
}

function currentSectionId() {
  return document.querySelector(".nav-item.active")?.dataset.section || "resumen";
}

async function handleContentClick(event) {
  const button = event.target.closest("[data-action]");
  if (!button) return;
  const id = button.dataset.id;
  try {
    switch (button.dataset.action) {
      case "client-detail":
        selectedClientId = Number(id);
        break;
      case "client-detail-close":
        selectedClientId = null;
        break;
      case "client-edit":
        editingClientId = Number(id);
        selectedClientId = Number(id);
        break;
      case "client-cancel-edit":
        editingClientId = null;
        break;
      case "client-toggle":
        await setClientActive(id, button.dataset.active === "true");
        notice = button.dataset.active === "true" ? "Cliente reactivado; su historial se conserva." : "Cliente desactivado; su historial se conserva.";
        break;
      case "client-page":
        clientPage = Number(button.dataset.page);
        break;
      case "vehicle-history":
        selectedVehicleId = Number(id);
        break;
      case "vehicle-history-close":
        selectedVehicleId = null;
        break;
      case "payment-method-toggle":
        await setPaymentMethodActive(id, button.dataset.active === "true");
        notice = "Estado del método actualizado.";
        break;
      case "invoice-approve":
        if (!window.confirm("Al aprobar la factura ya no se podrá editar. ¿Deseas continuar?")) return;
        await aprobarFactura(id);
        notice = "Factura aprobada y notificación registrada para el cliente.";
        break;
      case "notification-read":
        await marcarNotificacionLeida(id);
        notice = "Notificación marcada como leída.";
        break;
      case "payment-method-edit": {
        const state = await obtenerDatosTaller();
        const method = state.paymentMethods.find((item) => item.id === Number(id));
        const name = window.prompt("Nombre del método de pago", method ? method.nombre : "");
        if (name === null) return;
        await addPaymentMethod(name, id);
        notice = "Método de pago actualizado.";
        break;
      }
      default:
        return;
    }
  } catch (error) {
    notice = error instanceof Error ? error.message : "No se pudo completar la acción.";
  }
  renderContent(currentSectionId(), session);
}

function handleContentChange(event) {
  const orderSelect = event.target.closest('form[data-action="invoice-save"] select[name="orderId"]');
  if (!orderSelect) return;
  const selectedOption = orderSelect.selectedOptions[0];
  const totalInput = orderSelect.form.elements.total;
  if (selectedOption && selectedOption.dataset.total !== undefined) {
    totalInput.value = selectedOption.dataset.total;
  }
}

function statusClass(status) {
  if (["Terminada", "Entregada", "Listo para entrega"].includes(status)) return "status-ready";
  if (status === "En reparación") return "status-progress";
  return "";
}

function formatCurrency(value) {
  return new Intl.NumberFormat("es-CO", { style: "currency", currency: "COP", maximumFractionDigits: 0 }).format(value || 0);
}

function localDate() {
  const date = new Date();
  return `${date.getFullYear()}-${String(date.getMonth() + 1).padStart(2, "0")}-${String(date.getDate()).padStart(2, "0")}`;
}

function escapeHtml(value) {
  return String(value).replace(/[&<>"']/g, (character) => ({
    "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;"
  })[character]);
}

document.addEventListener("click", (event) => {
  const target = event.target.closest("[data-section-link]");
  if (target && session) renderContent(target.dataset.sectionLink, session);
});
