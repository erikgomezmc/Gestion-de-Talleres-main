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

## Problemas encontrados durante el desarrollo y cómo se resolvieron

Durante la construcción del proyecto aparecieron varios errores comunes al trabajar con frontend, API y base de datos en equipos Windows. Esta sección documenta las soluciones aplicadas.

### PowerShell bloqueaba la activación del entorno virtual

Al intentar ejecutar `Activate.ps1`, Windows podía mostrar un mensaje indicando que la ejecución de scripts estaba deshabilitada.

**Solución:** se dejó documentada una opción que no requiere cambiar la política de ejecución global. Desde la carpeta `backend`, se usa directamente el ejecutable del entorno:

```powershell
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\python.exe app.py
```

También puede activarse el entorno temporalmente en una sesión de PowerShell con `Set-ExecutionPolicy -Scope Process -ExecutionPolicy Bypass`, pero esta alternativa no afecta permanentemente la configuración del equipo.

### El navegador no podía comunicarse con la API

Al abrir el frontend de una forma distinta a la indicada o iniciar solamente el archivo HTML, el navegador podía mostrar errores de conexión o mensajes CORS. Esto ocurría porque el frontend y la API no estaban ejecutándose como orígenes permitidos.

**Solución:** se inició el frontend con `py -m http.server 8000` y se dejó el frontend configurado para consultar `http://127.0.0.1:5000/api`. La API permite por defecto los orígenes `http://localhost:8000` y `http://127.0.0.1:8000`. Live Server usa normalmente el puerto `5500`, por lo que no está permitido y debe evitarse o añadirse explícitamente en `FRONTEND_ORIGINS`.

### Los datos no aparecían o daban error de conexión

Este problema podía ocurrir al ejecutar la API desde una carpeta distinta o al confundir el servidor de archivos estáticos con el servidor Flask.

**Solución:** se separaron ambos procesos:

- La terminal ubicada en `backend` ejecuta `py app.py` y expone la API en el puerto `5000`.
- La segunda terminal ubicada en la raíz ejecuta `py -m http.server 8000` y sirve los archivos HTML, CSS y JavaScript.

Si se muestra `address already in use`, debe cerrarse el proceso que usa el puerto correspondiente o cambiarse `PORT` en la configuración antes de iniciar la API.

### La API reportaba una ruta o módulo que no existía

Las rutas importan módulos relativos a la carpeta `backend`. Ejecutar el proyecto desde la carpeta equivocada podía impedir encontrar `src` o `data`.

**Solución:** se verificó la ubicación con `cd backend` antes de iniciar Flask. El servidor debe iniciarse con `py app.py` desde `backend`, mientras que el frontend se sirve desde la raíz que contiene `login.html`.

### SQLite daba errores al guardar información

Al comenzar, era necesario crear varias tablas relacionadas y conservar clientes, vehículos, citas, órdenes, pagos y facturas sin romper las referencias entre ellos.

**Solución:** se centralizó la creación del esquema en `init_db()` y la carga de datos de demostración en `seed_demo_data()`. Además, se activaron las claves externas y se usa `busy_timeout` para reducir errores por conexiones simultáneas. La API crea automáticamente `backend/data/taller_norte.db` en el primer arranque.

Si una base local quedó desactualizada o contiene datos inconsistentes durante las pruebas, se puede detener Flask y sustituirla por una copia nueva después de haber respaldado la información. No se deben borrar ni compartir bases que contengan datos reales.

### Fallaban la autorización o las credenciales

El token JWT puede fallar si cambia el secreto después de iniciar una sesión, si no se define una variable al iniciar Flask o si el navegador conserva una sesión anterior.

**Solución:** se utilizó `JWT_SECRET` con un valor de prueba antes de arrancar la API, se confirmó que todos los procesos usan el mismo secreto y se añadió una limpieza de la sesión guardada en `localStorage` cuando el token no es válido.

En despliegues reales debe generarse un secreto largo y aleatorio; no debe reutilizarse el valor de demostración ni compartirse el archivo de base de datos.

### Los scripts del navegador no se cargaban correctamente

Al abrir módulos JavaScript con rutas incorrectas o al usar una versión antigua del navegador, podían aparecer errores de importación o funciones sin definir.

**Solución:** los archivos HTML incluyen los scripts necesarios desde la raíz del proyecto y `api.js` expone las operaciones mediante módulos ES. Además, se verificó el uso de rutas relativas como `./js/api.js` y se recomienda actualizar el navegador si no reconoce `fetch`, `Headers` o las funciones modernas usadas por la interfaz.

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
