# PrestiCad

Sistema de Préstamos Académicos — gestión integral de préstamos de materiales (equipos, libros y objetos) dentro de una institución educativa: registro de usuarios, inventario, reservas, préstamos, devoluciones, sanciones y reportes.

Documento base del proyecto: `docs/scrum/` (requisitos, backlog, sprint backlog, historias de usuario y tareas) y `docs/Requerimientos.md`.

---

## Arquitectura: Monolito Modular

PrestiCad es un **monolito modular**: un único backend desplegable (un proceso Django) organizado internamente en **módulos independientes**, alineados a los Bounded Contexts del modelo DDD (`docs/diagrams/`), NO en capas técnicas.

Cada módulo es autocontenido:

- Sus propios modelos, migraciones, servicios y endpoints.
- Comunicación con otros módulos únicamente a través de interfaces internas (servicios/contractos), nunca accediendo a tablas de otro módulo.
- Puede evolucionar (o extraerse a un microservicio) sin romper al resto.

**Beneficio:** simplicidad operativa de un monolito (deploy único, transacciones ACID locales) + límites de responsabilidad claros de una arquitectura modular.

### Módulos del dominio

| Módulo | Bounded Context | Responsabilidad |
|--------|-----------------|-----------------|
| `usuarios` | Identidad y Acceso | Registro, roles, autenticación, perfil |
| `inventario` | Bienes y Conservación | Catálogo de materiales y su estado |
| `prestamos` | Ciclo de Préstamo | Préstamos, devoluciones y garantías |
| `reservas` | Reservas y Espera | Reservas confirmadas, lista de espera y excepciones |
| `reputacion` | Reputación y Confianza | Puntaje, Tiers y sanciones |

> Los módulos se incorporan como "Django apps" dentro de `backend/apps/` cuando su primera historia entra al sprint. Hoy solo existe `usuarios`.

---

## Stack Tecnológico

| Capa | Tecnología | Versión |
|------|-----------|---------|
| Backend | Python + Django + Django REST Framework | Python 3.14 · Django + DRF (Django REST Framework) (versiones gestionadas en `backend/requirements.txt`) |
| Base de datos | PostgreSQL | 16 (Docker) |
| Frontend | React + Vite | Node 22 |
| Contenedores | Docker + Docker Compose | — |
| Autenticación | Sesiones Django / passwords hasheados (bcrypt) | — |

---

## Estructura del monorepo

```
Presticad/
├── docs/                # Documentación (requisitos, scrum, DDD)
├── backend/             # Django + DRF (Django REST Framework) - (monolito modular)
│   ├── config/          # Settings, urls, orquestación (sin lógica de negocio)
│   └── apps/            # Módulos del dominio
│       └── usuarios/
├── frontend/            # React + Vite SPA
│   ├── Dockerfile       # Build multi-stage → Nginx (deploy)
│   └── Dockerfile.dev   # Servidor de desarrollo
├── docker-compose.yml   # Stack de desarrollo
└── .env                 # Variables de entorno (no versionar)
```

---

## Setup del equipo

Requisitos: Docker y Docker Compose.

```bash
cp .env.example .env
docker compose up --build
```

Servicios:

- **db** — PostgreSQL en `localhost:5432`.
- **backend** — API en `http://localhost:8000`; ejecuta las migraciones al arrancar.
- **frontend** — SPA en `http://localhost:5173`; proxy `/api` → backend.

### Datos de prueba

Al iniciar el backend en desarrollo, se crean automáticamente dos cuentas administrativas iniciales. Ambas usan la contraseña `PresticadDemo2026!`:

| Rol | Correo |
|-----|--------|
| Administrador | `administrador@presticad.test` |
| Gestor de Almacén | `gestor@presticad.test` |

La creación es idempotente: si las cuentas ya existen, no se restablecen sus contraseñas ni roles. Estas credenciales públicas son solo para desarrollo local; nunca deben usarse en producción. Los alumnos y docentes de la clase tienen el rol prestatario.

#### Carga completa de la demo

Con el backend en ejecución, carga los 48 alumnos, cinco docentes, las cuentas administrativas, los artículos con sus imágenes y ejemplares, y el escenario de préstamos y reservas:

```bash
docker compose exec backend sh -c 'python manage.py cargar_demo_clase && python manage.py crear_usuarios_prueba && python manage.py cargar_inventario_demo && python manage.py cargar_prestamos_reservas_demo'
```

La carga añade ocho préstamos activos, siete préstamos devueltos con historiales variados (a tiempo, con tardanza, daño parcial y daño total), tres reservas confirmadas para el próximo día laborable, dos solicitudes excepcionales en espera de aprobación y seis reservas históricas (convertidas, canceladas, expiradas y rechazadas). Los reportes de daño demo se generan con el mismo generador PDF que usa una devolución real. La reserva confirmada histórica que venció registra su sanción auditable de reputación según `RESERVA_PENALIZACION_PUNTOS`; los préstamos devueltos históricos no recalculan bonificaciones o sanciones sobre los puntajes actuales. Las excepciones incluyen documentos PDF ficticios para la demo; no son documentos personales reales. Los correos disponibles se conservan; los demás se generan con el patrón institucional UNSA. Los DNIs y teléfonos son genéricos. Usa `CONTRASENA_USUARIOS_PRUEBA` si está configurada; de lo contrario, en desarrollo usa la contraseña de demo inicial. Los comandos de carga se pueden volver a ejecutar: los usuarios y artículos existentes se reutilizan, y el escenario de préstamos y reservas omite registros demo ya creados.

#### Reiniciar los datos locales

`flush` elimina **todos los registros de la base de datos**, no solo los datos de demo. Conserva las tablas y migraciones; no elimina los archivos locales de `backend/media/`. Úsalo solo si quieres reiniciar por completo la base local.

Con Docker, desde la raíz del proyecto:

```bash
docker compose exec backend python manage.py migrate
docker compose exec backend python manage.py flush
```

Confirma escribiendo `yes`. Luego vuelve a cargar la demo con el comando de carga completa anterior.

### Procesamiento de Reservas y Vencimientos (Cron)

El módulo de reservas cuenta con un comando administrativo para procesar expiraciones y autopromociones atómicas:

```bash
docker compose exec backend python manage.py procesar_reservas
```

**Comportamiento operativo:**
1. **Reservas confirmadas vencidas (24 h de vigencia):** Libera el ejemplar reservado a `disponible` y aplica la deducción configurable (`RESERVA_PENALIZACION_PUNTOS`, por defecto 20 puntos de reputación).
2. **Solicitudes en espera expiradas (72 h de vigencia):** Pasa la solicitud a estado `expirada` sin consumir inventario ni penalizar al prestatario.
3. **Autopromoción automática:** Al liberar ejemplares de reservas vencidas, promueve atómicamente a la solicitud en espera con mayor prioridad, antigüedad y Tier.

**Ejecución periódica recomendada:**
En Docker Compose, el servicio `scheduler` ejecuta el comando cada cinco minutos. En producción o servidores locales fuera de Compose, configurar una tarea cron periódica (por ejemplo, cada 5 minutos):
```bash
*/5 * * * * docker compose exec -T backend python manage.py procesar_reservas >> /var/log/presticad_reservas.log 2>&1
```

Tests:

```bash
docker compose exec backend python manage.py test
```

---

## Convenciones de desarrollo

- **Módulos:** crear una nueva app con `python manage.py startapp <modulo> apps/<modulo>` y registrarla en `INSTALLED_APPS` como `apps.<modulo>`.
- **Configuración:** variables de entorno en `.env` (referencias en `.env.example`).
- **Migraciones:** siempre vía `migrate` (arranque automático en Docker); nunca editar la BD a mano.
- **API:** REST con DRF (Django REST Framework), respuestas JSON, errores descriptivos en español.
- **Estilo:** seguir las convenciones de Django (naming `snake_case`, apps con `models/serializers/services/views` separados).

### Idioma

- **Todo el código se escribe en español**: nombres de modelos, campos, tablas, endpoints, variables, funciones y clases.
- Los **mensajes de error, validaciones y respuestas de la API** se devuelven en español.
- El **frontend** también en español: etiquetas, placeholders, botones y notificaciones.
- Comentarios en código (los mínimos necesarios) siempre en español.
- Ejemplo: modelo `Usuario` con campo `reputacion_puntaje`, endpoint `POST /api/usuarios/`, error `"El email ya está registrado"`.

### Estructura de un módulo

Cada Django app (módulo) dentro de `backend/apps/<modulo>/` se organiza así:

```
backend/apps/<modulo>/
├── models.py        # Entidades del dominio (estructura + validaciones simples)
├── migrations/      # Migraciones (solo vía makemigrations/migrate)
├── serializers.py   # Contratos de la API (entrada/salida JSON)
├── services.py      # Reglas de negocio y lógica del módulo
├── views.py         # Endpoints (delgados: validan y delegan en servicios)
├── urls.py          # Rutas propias, incluidas con prefijo /api/<modulo>/
├── permissions.py   # Control de acceso del módulo (si aplica)
├── constants.py     # Enums/choices del dominio (tipo, rol, estado, tier)
├── admin.py         # Registro en Django Admin
└── tests.py         # Pruebas del módulo
```

Reglas:

- **Vistas delgadas** (`views.py`): solo validan y orquestan; la lógica de negocio vive en `services.py`.
- **`constants.py`** centraliza los choices (p. ej. tipos de usuario, estados, Tiers) para que no se dupliquen strings.
- Cada módulo define su propio `urls.py` y se monta en `config/urls.py` con prefijo `/api/<modulo>/` (ej. `/api/usuarios/`).
- Un módulo nunca importa modelos de otro módulo directamente; se comunica vía servicios.
