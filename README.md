# Taller Norte — Gestión de taller

Aplicación web para administrar clientes, vehículos, citas, órdenes de trabajo, pagos e inventario. La interfaz está hecha con HTML, CSS y JavaScript; la API utiliza Flask y SQLite.

## Requisitos

- Python 3.10 o posterior.
- Un navegador moderno.
- PowerShell o una terminal.

## Iniciar en Windows

1. Abre en VS Code la carpeta del proyecto y selecciona **Terminal → New Terminal**.
2. En la primera terminal, prepara el entorno e inicia la API ejecutando estos comandos uno por uno:

```powershell
cd backend
py -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -r requirements.txt
$env:JWT_SECRET = "secreto-local-de-prueba"
py app.py
```

La primera vez, `pip install` puede tardar. Cuando Flask indique que está ejecutándose en `http://127.0.0.1:5000`, deja esta terminal abierta.

Si PowerShell bloquea `Activate.ps1`, usa estos comandos en la primera terminal en lugar de activar el entorno:

```powershell
cd backend
py -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
$env:JWT_SECRET = "secreto-local-de-prueba"
.\.venv\Scripts\python.exe app.py
```

3. Abre una segunda terminal con **Terminal → New Terminal** y asegúrate de estar en la carpeta raíz del proyecto (la que contiene `login.html`). Si la ruta de la terminal termina en `\backend`, ejecuta `cd ..` para volver a la raíz. Luego inicia el frontend:

```powershell
py -m http.server 8000
```

4. Abre <http://localhost:8000/login.html> en el navegador e inicia sesión con `admin` y la contraseña `demo123`.
5. Mantén las dos terminales abiertas mientras usas la aplicación. Para detener cada servidor, presiona `Ctrl+C` en su terminal.

La API crea `backend/data/taller_norte.db` y la inicializa con datos de demostración en el primer arranque. El frontend apunta por defecto a `http://127.0.0.1:5000/api`; usa el puerto `8000` para servir la interfaz. El puerto `5500` de Live Server no está permitido por la configuración CORS predeterminada.

`backend/.env.example` documenta las variables disponibles; `app.py` no carga archivos `.env` automáticamente. Define las variables en la terminal con `$env:NOMBRE = "valor"` antes de iniciar la API.

Para usar otra URL de API, define `window.TALLER_API_BASE` antes de cargar `js/api.js`. Si sirves el frontend desde otro puerto/origen, añade ese origen a `FRONTEND_ORIGINS` antes de iniciar la API.

## Cuentas de demostración

La contraseña para todas las cuentas es `demo123`.

| Rol | Usuario |
|---|---|
| Propietario | `propietario` |
| Administrador | `admin` |
| Mecánico | `mecanico` |
| Cliente | `cliente` |
| Proveedor | `proveedor` |

## Funciones conectadas a la API

- Inicio/cierre de sesión con token y autorización por rol en el servidor.
- Clientes: consentimiento obligatorio, documento único, búsqueda y filtros, paginación, detalle con historial y desactivación/reactivación lógica.
- Vehículos: registro asociado a clientes activos, búsqueda y consulta de reparaciones.
- Citas: validación de horario ocupado y conversión a orden de trabajo.
- Órdenes: creación y actualización de estado/observaciones.
- Pagos: métodos activos, abonos y cálculo de saldo pendiente.
- Facturación interna: facturas numeradas por orden, edición mientras están pendientes, aprobación por administrador/propietario y notificación dentro de la cuenta del cliente.
- Inventario: proveedores, repuestos, stock inicial, entradas y consumo asociado a órdenes.

Las facturas son registros internos del taller; esta función no genera comprobantes fiscales ni factura electrónica validada por la DIAN.

## Pruebas

Desde `backend`:

```powershell
py -m pytest -q
```

## Seguridad y datos personales

Este proyecto sigue siendo una **demo educativa**, no un sistema listo para producción. Cambia `JWT_SECRET`, despliega únicamente detrás de HTTPS, revisa las cuentas de prueba, las copias de seguridad, la política de acceso y la protección del token almacenado por el navegador antes de manejar datos reales. No publiques la base de datos ni el secreto.

La política visible es un borrador: antes de recopilar datos reales, confirma con el responsable el texto, las finalidades, el canal de atención y el procedimiento para consultas, reclamos y solicitudes de supresión conforme a la Ley 1581 de 2012. La aplicación conserva el historial y permite desactivar/reactivar clientes; no anonimiza ni elimina sus datos.
