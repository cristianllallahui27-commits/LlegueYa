# Publicar LlegueYa: Render + Supabase + Cloudflare Workers

Arquitectura: el navegador entra al Worker `llegueya-borde` (`https://llegueya-borde.llegueya-borde.workers.dev`), que sirve `apps/web` como estáticos y reenvía `/api/*` al backend Docker en Render (`llegueya-api`). El backend usa PostgreSQL de Supabase. Archivos: `render.yaml`, `Dockerfile`, `infra/cloudflare/borde/`.

## Orden de pasos

### 1. Supabase (base de datos)
1. En Supabase, abre el proyecto y pulsa **Connect**. Copia la cadena del **Session pooler** (host `*.pooler.supabase.com`, puerto 5432; es compatible con IPv4, que Render necesita).
2. Aplica las migraciones pendientes de `supabase/migrations/` en orden (SQL Editor o `supabase db push`) y la semilla de `supabase/seed/` si corresponde.
3. Crea los logins de conexión: abre `supabase/manual/crear-logins-servicios.sql`, reemplaza las contraseñas por otras largas propias y ejecútalo una vez en el SQL Editor (no lo guardes con contraseñas reales ni lo subas a Git). Crea `llegueya_catalogo` y `llegueya_comunidad`; los roles `svc_*` de las migraciones son NOLOGIN y el backend hace `set local role svc_*` tras conectarse.
4. Anota: URL del proyecto (Project Settings > API), clave publicable (`sb_publishable_...`) y arma las dos cadenas DSN.
5. **Fotos (Storage):** en el SQL Editor ejecuta `supabase/migrations/20261201000100_storage_fotos.sql`; crea el bucket privado `llegueya-fotos` (5 MB, JPEG/PNG/WebP, sin políticas para `anon` ni `authenticated`) y se puede repetir sin riesgo.
6. **Clave secreta nueva:** en Project Settings > API Keys > Secret keys pulsa **New secret key** y cópiala (`sb_secret_...`). Si antes existió otra clave `sb_secret_` (por ejemplo la que estuvo en archivos locales), **revócala** en la misma pantalla. La nueva solo va en Render (paso 3); nunca en Git, en el navegador ni en el chat.

### 2. BORDE_CLAVE
Genera un valor aleatorio largo y guárdalo (lo usarás dos veces: en Render y en GitHub, de donde el CI lo carga como secreto del Worker):
`python -c "import secrets; print(secrets.token_urlsafe(48))"`

### 3. Render
1. Render > **New > Blueprint**, conecta el repositorio `cristianllallahui27-commits/LlegueYa`, rama `main`. Render lee `render.yaml` y crea `llegueya-api` (Docker, plan Free, región Virginia).
2. Completa las variables cuando las pida (las que no tienen valor en el Blueprint):

| Variable | Valor / de dónde sale |
|---|---|
| `APP_ORIGIN` | `https://llegueya-borde.llegueya-borde.workers.dev` (URL ya reservada; se confirma en el paso 5). |
| `BORDE_CLAVE` | El valor generado en el paso 2. |
| `SUPABASE_PROJECT_URL` | Supabase > Project Settings > API > Project URL. |
| `SUPABASE_PUBLISHABLE_KEY` | Supabase > Project Settings > API Keys > publishable. |
| `SUPABASE_SECRET_KEY` | La clave secreta nueva del paso 1.6. Solo la usa el almacén de fotos del servidor; el login sigue usando la clave publicable. Sin ella, las fotos van al disco efímero y se pierden al reiniciar. |
| `SUPABASE_GOOGLE_ACTIVO` | `true` si el proveedor Google está activo en Supabase; si no, `false`. |
| `ADMIN_CORREOS` | Correos de administradores, separados por comas. |
| `DB_CATALOGO_DSN` | `postgresql://llegueya_catalogo.<ref>:<clave>@aws-0-<región>.pooler.supabase.com:5432/postgres?sslmode=require` (host y formato exactos en Connect > Session pooler; usuario con sufijo `.<ref>`). |
| `DB_COMUNIDAD_DSN` | Igual con el usuario `llegueya_comunidad.<ref>` y su propia clave. |
| `GEMINI_API_KEY` | Google AI Studio > Get API key (opcional: sin ella el asistente no usa Gemini). |
| `GEMINI_MODEL` | Nombre del modelo vigente en Google AI Studio. |

   Ya fijadas por el Blueprint: `SUPABASE_STORAGE_BUCKET=llegueya-fotos`, `COMUNIDAD_AUTOPUBLICAR=false`, `ASISTENTE_CACHE_TTL=600`, `ASISTENTE_GEMINI_DIARIO=500`.
3. Espera el primer despliegue. La URL será `https://llegueya-api.onrender.com`; si el nombre estaba ocupado, Render añade un sufijo: en ese caso edita `ORIGENES` en `infra/cloudflare/borde/wrangler.jsonc`.
4. Comprueba: `curl https://llegueya-api.onrender.com/api/v1/health` (debe responder 200; las demás rutas `/api` darán 403 sin el Worker: es el candado de origen).

### 4. Cloudflare (Worker) desde GitHub
El Worker lo publica el CI (job `desplegar` de `.github/workflows/ci.yml`); no hace falta `wrangler` en ninguna PC.
1. **Cloudflare:** My Profile > API Tokens > Create Token, plantilla **«Edit Cloudflare Workers»**. Copia el token y, en el panel de Workers, el **Account ID**.
2. **GitHub:** Settings > Environments > **`produccion`** (créalo si no existe) > Environment secrets. Añade tres secretos:
   - `CLOUDFLARE_API_TOKEN`: el token del punto 1.
   - `CLOUDFLARE_ACCOUNT_ID`: el Account ID.
   - `BORDE_CLAVE`: el mismo valor del paso 2 (el CI lo sube como secreto del Worker).
3. **Render** conectado al repositorio con el Blueprint (paso 3).
4. **Desplegar:** haz push a `main`, o en GitHub abre Actions > CI/CD > **Run workflow** (rama `main`). El CI ejecuta todas las pruebas y, si pasan, publica el Worker en `https://llegueya-borde.llegueya-borde.workers.dev`; Render despliega el backend cuando los checks quedan en verde (`autoDeployTrigger: checksPass`).

   Aviso: «Run workflow» solo vuelve a publicar el Worker. Render solo despliega con un commit nuevo en `main` cuyos checks pasan. Para redesplegar el backend sin commit nuevo, usa en Render **Manual Deploy > Deploy latest commit** (o haz un push).

Si hay token de Cloudflare pero falta `BORDE_CLAVE` (o el Account ID), el job falla con un mensaje claro en lugar de publicar un Worker sin firma, porque el backend respondería 403 a todo. Sin token de Cloudflare, la publicación del Worker se omite con un aviso. Los secretos nunca se imprimen en el registro. (No configures `DEPLOY_HOOK_URL` en GitHub: `render.yaml` ya redespliega y un hook causaría doble despliegue.)

### 5. Fijar APP_ORIGIN
Si la URL real del `workers.dev` difiere de `https://llegueya-borde.llegueya-borde.workers.dev`, actualiza `APP_ORIGIN` en Render (sin barra final) y deja que redespliegue. Las escrituras exigen que el `Origin` coincida exactamente con este valor.

### 6. Supabase Auth
Authentication > URL Configuration: **Site URL** = la URL raíz del Worker (`https://llegueya-borde.llegueya-borde.workers.dev`); en **Redirect URLs** agrega literalmente esta (el comodín `*` de Supabase no cruza `/`; la recuperación de clave usa un código de 6 dígitos y no necesita otra URL):
- `https://llegueya-borde.llegueya-borde.workers.dev/api/v1/auth/callback`

Authentication > Emails: configura el SMTP propio y las plantillas «Confirmar registro» y «Reset password» con `{{ .Token }}` (código de 6 dígitos), y deja **Email OTP Length** en 6. Detalle en [CORREO-VERIFICACION.md](CORREO-VERIFICACION.md).

### 7. Google (solo si usas el acceso con Google)
Google Cloud Console > Credenciales > cliente OAuth: en **Orígenes JavaScript autorizados** agrega la URL del Worker. El URI de redirección sigue siendo el de Supabase (`https://<ref>.supabase.co/auth/v1/callback`).

### 8. TAREAS_CLAVE (tarea diaria de vencimientos de planes)
Cada día a las 6:00 (hora de Lima) el workflow **Tareas diarias** (`.github/workflows/tareas.yml`) llama a `POST /api/v1/tareas/vencimientos` a través del Worker: pasa a Básico los negocios cuyo plan venció y avisa a sus dueños 7 días antes, 3 días antes, el día que vence y al vencer. La ruta no usa sesión: exige la cabecera `X-LlegueYa-Tareas` igual a `TAREAS_CLAVE`; sin la variable configurada responde 503.

1. Genera la clave: `python -c "import secrets; print(secrets.token_urlsafe(48))"`.
2. **GitHub:** Settings > Environments > `produccion` > Environment secrets > secreto `TAREAS_CLAVE` con ese valor.
3. **Render:** servicio `llegueya-api` > Environment > variable `TAREAS_CLAVE` con el MISMO valor (el Blueprint la pide por `sync: false`) y guarda para redesplegar.
4. **Probar:** GitHub > Actions > «Tareas diarias» > **Run workflow**. Debe terminar en verde con `HTTP 200` y los conteos (`revisados`, `vencidos`, `cambiados`, `avisos`). Si Render estaba dormido, el workflow espera y reintenta una vez. Un `401` o `403` indica que las claves no coinciden; un `503` que falta `TAREAS_CLAVE` en Render.
5. Nunca pegues la clave en el chat ni en Git. Para probar a mano en local: `TAREAS_CLAVE=prueba` y `curl -X POST -H "X-LlegueYa-Tareas: prueba" http://127.0.0.1:8000/api/v1/tareas/vencimientos`.

## Verificación
```
curl -i https://llegueya-api.onrender.com/api/v1/health          # 200
curl -i https://llegueya-borde.llegueya-borde.workers.dev/api/v1/health   # 200 vía el borde
curl -i https://llegueya-borde.llegueya-borde.workers.dev/__borde/salud   # {"estado":"ok"}
curl -i https://llegueya-api.onrender.com/api/v1/catalogo/lugares       # 403: el candado funciona (ajusta la ruta a una real)
```
Abre la URL del Worker en el navegador e inicia sesión.

## Avisos (plan gratuito)
- **Render Free se duerme** tras ~15 min sin tráfico; la primera petición tarda ~1 minuto en despertar. Dormirse equivale a un reinicio: se cierran todas las sesiones y se pierden los eventos y los negocios (viven en memoria), y lo mismo ocurre en cada redespliegue. Las **fotos no se pierden** si `SUPABASE_SECRET_KEY` está puesta (van a Supabase Storage); aun así, las fotos de un negocio o evento perdido quedan huérfanas en el bucket. Para la demo es aceptable; para producción real hay que pasar eventos y negocios a PostgreSQL.
- **Consejo para la demo:** abre la URL 1-2 minutos antes y carga los datos de demo justo antes de presentar.
- La Cache API del Worker no actúa en `*.workers.dev` (solo en dominios propios), así que la caché del borde no se verá en esta demo.
- La app OAuth de Google está en modo Prueba: solo entran los usuarios de prueba registrados.
- **Supabase Free pausa el proyecto tras 7 días sin actividad**; se reactiva desde el panel.
- El borde no ofrece balanceo real con un solo backend: el failover queda inactivo hasta añadir otro en `ORIGENES`.
- `/__borde/salud` es público y solo informa `ok` o `degradado`.

## Alternativa de emergencia: publicar el Worker desde una PC
Solo si GitHub Actions no está disponible. Desde `infra/cloudflare/borde`:
```
npm ci
npx wrangler login
npx wrangler secret put BORDE_CLAVE     # pega el mismo valor del paso 2
npx wrangler deploy
```
