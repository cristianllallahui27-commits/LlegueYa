# Publicar LlegueYa: Render + Supabase + Cloudflare Workers

Arquitectura: el navegador entra al Worker `llegueya-borde` (`*.workers.dev`), que sirve `apps/web` como estáticos y reenvía `/api/*` al backend Docker en Render (`llegueya-api`). El backend usa PostgreSQL de Supabase. Archivos: `render.yaml`, `Dockerfile`, `infra/cloudflare/borde/`.

## Orden de pasos

### 1. Supabase (base de datos)
1. En Supabase, abre el proyecto y pulsa **Connect**. Copia la cadena del **Session pooler** (host `*.pooler.supabase.com`, puerto 5432; es compatible con IPv4, que Render necesita).
2. Aplica las migraciones pendientes de `supabase/migrations/` en orden (SQL Editor o `supabase db push`) y la semilla de `supabase/seed/` si corresponde.
3. Crea los logins de conexión: abre `supabase/manual/crear-logins-servicios.sql`, reemplaza las contraseñas por otras largas propias y ejecútalo una vez en el SQL Editor (no lo guardes con contraseñas reales ni lo subas a Git). Crea `llegueya_catalogo` y `llegueya_comunidad`; los roles `svc_*` de las migraciones son NOLOGIN y el backend hace `set local role svc_*` tras conectarse.
4. Anota: URL del proyecto (Project Settings > API), clave publicable (`sb_publishable_...`) y arma las dos cadenas DSN.

### 2. BORDE_CLAVE
Genera un valor aleatorio largo y guárdalo (lo usarás dos veces, en Render y en Cloudflare):
`python -c "import secrets; print(secrets.token_urlsafe(48))"`

### 3. Render
1. Render > **New > Blueprint**, conecta el repositorio `cristianllallahui27-commits/LlegueYa`, rama `main`. Render lee `render.yaml` y crea `llegueya-api` (Docker, plan Free, región Virginia).
2. Completa las variables cuando las pida (las que no tienen valor en el Blueprint):

| Variable | Valor / de dónde sale |
|---|---|
| `APP_ORIGIN` | Provisional: `https://llegueya-borde.<tu-subdominio>.workers.dev`. Se confirma en el paso 5. |
| `BORDE_CLAVE` | El valor generado en el paso 2. |
| `SUPABASE_PROJECT_URL` | Supabase > Project Settings > API > Project URL. |
| `SUPABASE_PUBLISHABLE_KEY` | Supabase > Project Settings > API Keys > publishable. |
| `SUPABASE_GOOGLE_ACTIVO` | `true` si el proveedor Google está activo en Supabase; si no, `false`. |
| `ADMIN_CORREOS` | Correos de administradores, separados por comas. |
| `DB_CATALOGO_DSN` | `postgresql://llegueya_catalogo.<ref>:<clave>@aws-0-<región>.pooler.supabase.com:5432/postgres?sslmode=require` (host y formato exactos en Connect > Session pooler; usuario con sufijo `.<ref>`). |
| `DB_COMUNIDAD_DSN` | Igual con el usuario `llegueya_comunidad.<ref>` y su propia clave. |
| `GEMINI_API_KEY` | Google AI Studio > Get API key (opcional: sin ella el asistente no usa Gemini). |
| `GEMINI_MODEL` | Nombre del modelo vigente en Google AI Studio. |

   Ya fijadas por el Blueprint: `COMUNIDAD_AUTOPUBLICAR=false`, `ASISTENTE_CACHE_TTL=600`, `ASISTENTE_GEMINI_DIARIO=500`.
3. Espera el primer despliegue. La URL será `https://llegueya-api.onrender.com`; si el nombre estaba ocupado, Render añade un sufijo: en ese caso edita `ORIGENES` en `infra/cloudflare/borde/wrangler.jsonc`.
4. Comprueba: `curl https://llegueya-api.onrender.com/api/v1/health` (debe responder 200; las demás rutas `/api` darán 403 sin el Worker: es el candado de origen).

### 4. Cloudflare (Worker)
Desde `infra/cloudflare/borde`:
```
npm ci
npx wrangler login
npx wrangler secret put BORDE_CLAVE     # pega el mismo valor del paso 2
npx wrangler deploy
```
`wrangler deploy` imprime la URL `https://llegueya-borde.<subdominio>.workers.dev`. (No configures `DEPLOY_HOOK_URL` en GitHub: `render.yaml` ya redespliega con `autoDeployTrigger: checksPass` y un hook causaría doble despliegue.) (Opcional, para CI: crea un token con la plantilla «Edit Cloudflare Workers» y guárdalo en GitHub como `CLOUDFLARE_API_TOKEN` y `CLOUDFLARE_ACCOUNT_ID`.)

### 5. Fijar APP_ORIGIN
Si la URL real del `workers.dev` difiere de la provisional, actualiza `APP_ORIGIN` en Render (sin barra final) y deja que redespliegue. Las escrituras exigen que el `Origin` coincida exactamente con este valor.

### 6. Supabase Auth
Authentication > URL Configuration: **Site URL** = la URL raíz del Worker (`https://llegueya-borde.<sub>.workers.dev`); en **Redirect URLs** agrega literalmente estas dos (el comodín `*` de Supabase no cruza `/`):
- `https://llegueya-borde.<sub>.workers.dev/api/v1/auth/callback`
- `https://llegueya-borde.<sub>.workers.dev/api/v1/auth/recuperacion`

### 7. Google (solo si usas el acceso con Google)
Google Cloud Console > Credenciales > cliente OAuth: en **Orígenes JavaScript autorizados** agrega la URL del Worker. El URI de redirección sigue siendo el de Supabase (`https://<ref>.supabase.co/auth/v1/callback`).

## Verificación
```
curl -i https://llegueya-api.onrender.com/api/v1/health          # 200
curl -i https://llegueya-borde.<subdominio>.workers.dev/api/v1/health   # 200 vía el borde
curl -i https://llegueya-borde.<subdominio>.workers.dev/__borde/salud   # {"estado":"ok"}
curl -i https://llegueya-api.onrender.com/api/v1/catalogo/lugares       # 403: el candado funciona (ajusta la ruta a una real)
```
Abre la URL del Worker en el navegador e inicia sesión.

## Avisos (plan gratuito)
- **Render Free se duerme** tras ~15 min sin tráfico; la primera petición tarda ~1 minuto en despertar. Dormirse equivale a un reinicio: se cierran todas las sesiones y se pierden los eventos, negocios y fotos subidas (viven en memoria o disco efímero), y lo mismo ocurre en cada redespliegue. Para la demo es aceptable; para producción real hay que moverlos a almacenamiento externo (p. ej. Supabase Storage).
- **Consejo para la demo:** abre la URL 1-2 minutos antes y carga los datos de demo justo antes de presentar.
- La Cache API del Worker no actúa en `*.workers.dev` (solo en dominios propios), así que la caché del borde no se verá en esta demo.
- La app OAuth de Google está en modo Prueba: solo entran los usuarios de prueba registrados.
- **Supabase Free pausa el proyecto tras 7 días sin actividad**; se reactiva desde el panel.
- El borde no ofrece balanceo real con un solo backend: el failover queda inactivo hasta añadir otro en `ORIGENES`.
- `/__borde/salud` es público y solo informa `ok` o `degradado`.
