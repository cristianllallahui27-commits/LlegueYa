# 3. Configuración

Este documento lista **qué se configura y dónde**, nunca los valores. Ningún secreto se guarda en el repositorio: `.env`, `.env.docker` y los paneles de cada proveedor quedan fuera de Git. `.env.example` y `env.docker.ejemplo` son plantillas sin secretos.

## 3.1 Variables de entorno por entorno

Leyenda de entornos: **Local** = `iniciar-llegueya.bat` o `uvicorn` con `.env`; **Docker** = `compose.yaml` con `.env.docker`; **Render** = panel del servicio (las que `render.yaml` marca con `sync: false` se piden al crear el Blueprint); **Worker** = `wrangler.jsonc` y secretos de Wrangler; **GitHub** = *secrets* del repositorio.

### Backend (leídas por el código de `services/`)

| Variable | Para qué sirve | Local | Docker | Render | De dónde sale el valor |
|---|---|---|---|---|---|
| `APP_ORIGIN` | Origen público de la app: cabecera `Origin` aceptada en escrituras (CSRF), redirecciones y HSTS si es `https` | `http://127.0.0.1:8000` (lo fija el `.bat`) | Opcional (por defecto `http://127.0.0.1:8000`) | Obligatoria | URL del Worker, sin barra final (`<URL_PUBLICA>`) |
| `BORDE_CLAVE` | Secreto compartido con el Worker: candado de origen y confianza en `X-LlegueYa-IP` | Vacía | Opcional (vacía = sin candado) | Obligatoria | Se genera una vez (`python -c "import secrets; print(secrets.token_urlsafe(48))"`); el mismo valor va en Render y en el Worker |
| `SUPABASE_PROJECT_URL` | URL del proyecto Supabase (Auth y Storage) | Opcional | Opcional | Obligatoria | Supabase > Project Settings > API |
| `SUPABASE_PUBLISHABLE_KEY` | Clave publicable (`sb_publishable_...`) de Supabase. El inicio de sesión sigue exigiendo esta clave, no la secreta | Opcional | Opcional | Obligatoria | Supabase > Project Settings > API Keys |
| `SUPABASE_SECRET_KEY` | Clave secreta (`sb_secret_...`) que usa **solo** el almacén de fotos del servidor para hablar con Supabase Storage. Con ella y `SUPABASE_PROJECT_URL`, las fotos van al bucket; vacía, van al disco. Crea una clave **nueva** (no reutilices ninguna anterior); nunca en el navegador ni en Git | Vacía (disco) | Vacía (disco) | Recomendada: sin ella las fotos se pierden al reiniciar (`sync: false` en `render.yaml`) | Supabase > Project Settings > API Keys > Secret keys > New secret key |
| `SUPABASE_STORAGE_BUCKET` | Nombre del bucket privado de fotos | `llegueya-fotos` | `llegueya-fotos` | `llegueya-fotos` (fijada en `render.yaml`) | Lo crea la migración `20261201000100_storage_fotos.sql`; debe coincidir con su nombre |
| `SUPABASE_GOOGLE_ACTIVO` | Activa el botón de Google (`true`/`false`) | `false` | `false` | Obligatoria | `true` solo si el proveedor Google está activo en Supabase |
| `ADMIN_CORREOS` | Correos con acceso al panel de administración, separados por comas | Opcional | Opcional | Obligatoria | Decisión del equipo |
| `DB_CATALOGO_DSN` | Cadena PostgreSQL del Catálogo | Vacía (memoria) | La arma `compose.yaml` hacia el contenedor `db` | Obligatoria | Supabase > Connect > Session pooler, usuario `llegueya_catalogo.<ref>` |
| `DB_COMUNIDAD_DSN` | Cadena PostgreSQL de Comunidad | Vacía (memoria) | La arma `compose.yaml` | Obligatoria | Igual, usuario `llegueya_comunidad.<ref>` |
| `COMUNIDAD_AUTOPUBLICAR` | Publica sin moderar | `true` (lo fija el `.bat`) | `true` por defecto | `true` (fijada en `render.yaml`) | `true`: publica sin revisión previa; `false` activa la moderación previa |
| `GEMINI_API_KEY` | Clave de la API de Gemini; vacía = sin IA | Opcional | Opcional | Opcional | Google AI Studio > Get API key |
| `GEMINI_API_KEY_FILE` | Alternativa: ruta a un archivo que contiene la clave | Opcional | No se usa | No se usa | Archivo local fuera de Git |
| `GEMINI_MODEL` | Modelo de Gemini; vacía = el modelo por defecto del código | Opcional | Opcional | Opcional | Nombre vigente en Google AI Studio |
| `ASISTENTE_CACHE_TTL` | Segundos de caché de una respuesta redactada | 600 | 600 | 600 (fijada en `render.yaml`) | Valor por defecto |
| `ASISTENTE_GEMINI_DIARIO` | Tope diario de llamadas a Gemini | 500 | 500 | 500 (fijada en `render.yaml`) | Protege la cuota gratuita |
| `CATALOGO_CACHE_TTL` | Segundos de caché del catálogo | 60 | 60 | 60 (por defecto) | Valor por defecto |
| `AUTH_LIMITE_MINUTO` | Intentos de autenticación por minuto y por IP | 10 | 10 | 10 (por defecto) | Valor por defecto |
| `CATALOGO_FOTOS_DIR`, `COMUNIDAD_FOTOS_DIR`, `PUBLICIDAD_FOTOS_DIR` | Carpetas de fotos subidas | Carpetas de `data/` | `/app/data/...` (volumen `llegueya_fotos`) | Sin configurar: disco efímero; no se usan si hay `SUPABASE_PROJECT_URL` y `SUPABASE_SECRET_KEY` (las fotos van a Storage) | Las fija `compose.yaml` |
| `IDENTIDAD_URL` | Verificador de sesión por HTTP cuando Catálogo o Comunidad se despliegan solos | No se usa | No se usa | No se usa | Solo para despliegue por separado |
| `PORT` | Puerto en el que escucha uvicorn | 8000 | 8000 | Lo inyecta Render | Automática |

### Docker Compose (`.env.docker`)

| Variable | Para qué sirve | De dónde sale |
|---|---|---|
| `POSTGRES_PASSWORD`, `DB_CATALOGO_PASSWORD`, `DB_COMUNIDAD_PASSWORD` | Contraseñas del PostgreSQL local y de los roles de servicio | Las define cada persona; sin símbolos `@ : / '` |

El resto de variables de la tabla anterior se leen del mismo archivo con los valores por defecto que muestra `compose.yaml`. Plantilla: `env.docker.ejemplo`.

### Worker de Cloudflare

| Nombre | Tipo | Para qué sirve | De dónde sale |
|---|---|---|---|
| `ORIGENES` | Variable en `wrangler.jsonc` (no secreta) | Lista de backends separados por coma; hoy `https://llegueya-api.onrender.com` | Si Render asigna otra URL, se edita el archivo |
| `BORDE_CLAVE` | Secreto de Wrangler | Mismo valor que en Render | `npx wrangler secret put BORDE_CLAVE` |
| `ASSETS` | *Binding* de activos | Sirve `apps/web`; solo `/api/*` y `/__borde/*` ejecutan el Worker | `wrangler.jsonc` |

### GitHub Actions

| Secreto | Para qué sirve | De dónde sale |
|---|---|---|
| `CLOUDFLARE_API_TOKEN` | Publicar el Worker desde el job `desplegar` | Token de Cloudflare con la plantilla «Edit Cloudflare Workers» |
| `CLOUDFLARE_ACCOUNT_ID` | Cuenta de Cloudflare | Panel de Cloudflare |
| `DEPLOY_HOOK_URL` | *Deploy hook* de Render | **No configurarlo**: Render ya redespliega con `autoDeployTrigger: checksPass` y un hook causaría doble despliegue |

El job `desplegar` usa el entorno `produccion` de GitHub. Si no existe `CLOUDFLARE_API_TOKEN`, los pasos de Cloudflare se omiten.

### Migraciones desde un equipo local (solo para quien migra)

`PGHOST`, `PGPORT`, `PGDATABASE`, `PGUSER`, `PGPASSWORD`, `PGSSLMODE` y `PGSSLROOTCERT` de `.env.example` sirven al cliente que aplica migraciones; el backend nunca usa `postgres` ni la clave `service_role`.

## 3.2 Supabase

| Elemento | Configuración |
|---|---|
| Migraciones | Aplicar en orden las de `supabase/migrations/` (SQL Editor o `supabase db push`) y, si corresponde, la semilla de `supabase/seed/` |
| Logins de servicio | Ejecutar una vez `supabase/manual/crear-logins-servicios.sql` con contraseñas propias largas (no guardar el archivo con contraseñas reales). Crea `llegueya_catalogo` y `llegueya_comunidad`; los roles `svc_*` no tienen login y el backend hace `set local role svc_*` |
| Conexión | **Session pooler** (host `*.pooler.supabase.com`, puerto 5432), compatible con IPv4 que Render necesita; usuario con sufijo `.<ref>` |
| Auth > URL Configuration | **Site URL** = `<URL_PUBLICA>` (raíz del Worker, sin barra final) |
| Auth > Redirect URLs | Una entrada literal (el comodín `*` no cruza `/`): `<URL_PUBLICA>/api/v1/auth/callback` |
| Auth > SMTP y plantillas | SMTP propio y plantillas «Confirmar registro» y «Reset password» con `{{ .Token }}` para el código de 6 dígitos (y **Email OTP Length** = 6): [Código de verificación](../06-desarrollo/CORREO-VERIFICACION.md) |
| Plan | Free: el proyecto se pausa tras 7 días sin actividad y se reactiva desde el panel |

## 3.3 Google

| Elemento | Configuración |
|---|---|
| Google Cloud Console > Credenciales > cliente OAuth | En **Orígenes JavaScript autorizados** se agrega `<URL_PUBLICA>`. El URI de redirección sigue siendo el de Supabase (`https://<ref>.supabase.co/auth/v1/callback`) |
| Pantalla de consentimiento | En modo **Prueba**: solo entran los usuarios de prueba registrados |
| Supabase > Auth > Providers > Google | Activo, con el ID y el secreto del cliente OAuth; luego `SUPABASE_GOOGLE_ACTIVO=true` en Render |
| Gemini (Google AI Studio) | Clave de API creada en AI Studio y guardada solo como variable de Render |

Detalle: [Google y Supabase](../06-desarrollo/GOOGLE-SUPABASE.md).

## 3.4 Cloudflare

| Elemento | Configuración |
|---|---|
| Worker | `name: llegueya-borde`, `main: src/borde.js`, activos desde `apps/web` con `run_worker_first` para `/api/*` y `/__borde/*`, `observability` activado |
| Publicación | `npx wrangler deploy` desde `infra/cloudflare/borde`; imprime `<URL_PUBLICA>` |
| Secreto | `npx wrangler secret put BORDE_CLAVE` |
| Dominio | Dominio de prueba actual `https://llegueya.lat` (custom domains declarados en `routes` de `wrangler.jsonc`; `DOMINIO_OFICIAL` es la var del Worker y `APP_ORIGIN` la de Render). `*.workers.dev` queda como respaldo técnico y redirige. La Cache API del Worker actúa en ambos. Para el `.com` definitivo: [DESPLIEGUE-RENDER-CLOUDFLARE.md](../06-desarrollo/DESPLIEGUE-RENDER-CLOUDFLARE.md#dominio-llegueyalat-dominio-de-prueba-actual) |

## 3.5 Render

`render.yaml` define el servicio `llegueya-api` (Docker, plan `free`, región `virginia`, rama `main`, `healthCheckPath: /api/v1/health`, `autoDeployTrigger: checksPass`). Las variables sin valor en el archivo se completan en el panel al crear el Blueprint, con las fuentes indicadas en §3.1. Paso a paso: [guía operativa](../06-desarrollo/DESPLIEGUE-RENDER-CLOUDFLARE.md).
