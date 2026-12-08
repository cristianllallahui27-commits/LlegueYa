# Publicar LlegueYa: Render + Supabase + Cloudflare Workers

Arquitectura: el navegador entra al Worker `llegueya-borde` (`https://llegueya-borde.llegueya-borde.workers.dev`), que sirve `apps/web` como estáticos y reenvía `/api/*` al backend Docker en Render (`llegueya-api`). El backend usa PostgreSQL de Supabase. Archivos: `render.yaml`, `Dockerfile`, `infra/cloudflare/borde/`.

## Orden de pasos

### 1. Supabase (base de datos)
1. En Supabase, abre el proyecto y pulsa **Connect**. Copia la cadena del **Session pooler** (host `*.pooler.supabase.com`, puerto 5432; es compatible con IPv4, que Render necesita).
2. Aplica las migraciones pendientes de `supabase/migrations/` en orden (SQL Editor o `supabase db push`) y la semilla de `supabase/seed/` si corresponde.
3. Crea los logins de conexión: abre `supabase/manual/crear-logins-servicios.sql`, reemplaza las contraseñas por otras largas propias y ejecútalo una vez en el SQL Editor (no lo guardes con contraseñas reales ni lo subas a Git). Crea `llegueya_catalogo`, `llegueya_comunidad`, `llegueya_eventos`, `llegueya_publicidad` y `llegueya_notificaciones` (ver la sección «Que nada se pierda al reiniciar» más abajo); los roles `svc_*` de las migraciones son NOLOGIN y el backend hace `set local role svc_*` tras conectarse.
4. Anota: URL del proyecto (Project Settings > API), clave publicable (`sb_publishable_...`) y deja que el script de la sección «Que nada se pierda al reiniciar» arme las cinco cadenas DSN.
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
| `DB_EVENTOS_DSN` | Igual con `llegueya_eventos.<ref>`. Ver «Que nada se pierda al reiniciar». |
| `DB_PUBLICIDAD_DSN` | Igual con `llegueya_publicidad.<ref>`. |
| `DB_NOTIFICACIONES_DSN` | Igual con `llegueya_notificaciones.<ref>`. |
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

### 9. Cobro con Izipay (pasarela de pago de los planes)
Los planes Plus y Premium se cobran en línea. Mientras no haya cuenta de Izipay, la app usa el **simulador** (`PAGOS_PROVEEDOR=simulador`, el valor por defecto): imita a Izipay con el mismo protocolo y la misma firma, pero no cobra dinero y muestra la página «Izipay — modo simulador». En el `/api/v1/health` aparece `pagos: simulador` y, con APP_ORIGIN https, una advertencia.

**Simulador en https:** como activa planes sin cobrar, con APP_ORIGIN https solo funciona si `PAGOS_SIMULADOR_PERMITIDO=true` (explícito, pensado solo para la demostración; en `render.yaml` va con `sync: false`, así que se pone a mano en Render > Environment). Sin él, los pagos quedan «no disponibles por ahora» (422) y el servidor arranca igual. Además, el simulador exige sesión y solo el dueño de la orden puede aprobar o rechazar. Al tener Izipay, **quita esa variable** y pasa a `PAGOS_PROVEEDOR=izipay`. La clave del simulador es `PAGOS_SIMULADOR_CLAVE` o, si falta, se deriva de `BORDE_CLAVE`/`SUPABASE_SECRET_KEY` (estable entre reinicios). Con izipay en https e `IZIPAY_MODO=TEST`, `/health` avisa que el cobro es de prueba.

Pasar a Izipay real es solo configuración (Render > `llegueya-api` > Environment):

| Variable | Valor |
|---|---|
| `PAGOS_PROVEEDOR` | `izipay` |
| `IZIPAY_SITE_ID` | número de tienda (Shop ID) del back office de Izipay |
| `IZIPAY_CLAVE` | clave de **TEST** o de **PRODUCCION** (secreta; solo en Render) |
| `IZIPAY_MODO` | `TEST` o `PRODUCTION`, igual que la clave |
| `IZIPAY_URL_PAGO` | opcional; por defecto `https://secure.micuentaweb.pe/vads-payment/` |

Con `PAGOS_PROVEEDOR=izipay` y sin `IZIPAY_SITE_ID` o `IZIPAY_CLAVE`, el servidor **no arranca** (error claro en el log): no cae en silencio al simulador.

1. **Migración:** aplica `20261207000100_orden_pago` (tabla `publicidad.orden_pago`; ver el paso de migraciones más abajo). Sin ella, el cobro falla con PostgreSQL.
2. **URL de notificación (IPN)** en el back office de Izipay: Configuración > Reglas de notificaciones > «URL de notificación al final del pago» (y la de rechazo) = `https://<tu-worker>/api/v1/pagos/izipay/ipn`. Izipay la llama de servidor a servidor con los datos firmados; solo esa ruta queda sin comprobación de origen, porque la acepta la **firma** (HMAC-SHA256 con tu clave). El Worker no limita esa ruta (Izipay reintenta).
3. **Retorno del navegador:** `https://<tu-worker>/api/v1/pagos/retorno` (la app la envía en cada pago). No activa nada: solo lleva a la persona a `#/mi-espacio?pestana=negocio&pago=<orden>` para ver el estado.
4. **Probar** primero con la clave de TEST y las tarjetas de prueba de Izipay; pasa a `PRODUCTION` con la clave de producción solo después.
5. Un cobro que Izipay confirma pero que ya no corresponde al negocio (cambió de plan, ya estaba pagado a mano) queda con la orden en estado `revisar` y un error en el log: administración debe resolverlo o reembolsar.
6. El Worker tiene un límite para el retorno y el simulador (`LIMITE_PAGOS`, binding nuevo en `wrangler.jsonc`): vuelve a desplegar el Worker.

> Los detalles del protocolo (campos `vads_*`, firma, estados, trans_id de 6 dígitos) se tomaron de la documentación de Lyra y de los repositorios oficiales de Izipay (izipay-pe). **Confírmalos con tu asesor de Izipay** al recibir la cuenta, en especial si exigen otra versión de la API o campos adicionales.

## Verificación
```
curl -i https://llegueya-api.onrender.com/api/v1/health          # 200
curl -i https://llegueya-borde.llegueya-borde.workers.dev/api/v1/health   # 200 vía el borde
curl -i https://llegueya-borde.llegueya-borde.workers.dev/__borde/salud   # {"estado":"ok"}
curl -i https://llegueya-api.onrender.com/api/v1/catalogo/lugares       # 403: el candado funciona (ajusta la ruta a una real)
```
Abre la URL del Worker en el navegador e inicia sesión.

## Que nada se pierda al reiniciar (Catálogo, Comunidad, Eventos, Negocios y Avisos en Supabase)

Render Free se reinicia seguido. Si Render no tiene las claves de conexión a la base (las variables `DB_..._DSN`), los lugares editados, las publicaciones, el calendario, los negocios (con su plan pagado) y los avisos de la campana viven solo en la memoria del servidor y **se borran en cada reinicio**. Las fotos sí se conservan (van a Supabase Storage). Para comprobar cómo está tu servidor, abre `https://llegueya-api.onrender.com/api/v1/health`: el bloque `persistencia` dice `configurado` (hay cadena de conexión a la base) o `memoria` para cada servicio, y `advertencias` explica qué falta.

### Parte 1: preparar la base (se hace una sola vez; lo ejecuta quien administra el proyecto)
Un script hace todo: aplica las migraciones pendientes, completa el catálogo, crea los cinco logins con contraseñas nuevas y fuertes, y guarda las claves listas para pegar. No muestra ninguna contraseña en pantalla y al servidor las envía ya cifradas (verificador SCRAM), así no quedan en el registro de la base. Primero un simulacro (no toca nada), luego en serio:
```
.venv\Scripts\python scripts\preparar-credenciales-supabase.py --sincronizar-catalogo
.venv\Scripts\python scripts\preparar-credenciales-supabase.py --aplicar --sincronizar-catalogo
```
Sin más opciones aplica, en este orden, las migraciones que a la base real le faltan: `20261120000100_categorias_y_baja`, `20261123000100_entrada_lugar`, `20261124000100_terminales`, `20261203000100_eventos_persistencia`, `20261203000200_publicidad_notificaciones`, `20261206000100_avatar_url_propio` y `20261207000100_orden_pago`. Cada una va en su propia transacción: si una falla, se revierte, se muestra el archivo y el motivo, y el script se detiene. Todas se pueden repetir sin riesgo.

**`--sincronizar-catalogo`**: cuando el catálogo pasa a la base, solo ve lo que hay en ella (hoy 8 lugares, no 11, y sin terminales ni entradas). Esta opción copia desde los datos del proyecto **solo lo que falta**: los lugares nuevos (con sus fotos), las terminales y, donde la entrada (costo y dónde comprarla) esté vacía, la rellena. **Nunca** cambia ni borra nada de lo que ya existe, ni lo que editó el administrador. Va en una sola transacción y se puede repetir.

Usa las variables `PGHOST`, `PGUSER`, `PGPASSWORD`... del `.env` (el usuario de migración de Supabase). Si tu región de Supabase no es `us-east-1`, añade `--host-pooler <host>` con el host que sale en Supabase > Connect > Session pooler. `TAREAS_CLAVE` se genera una vez y se conserva si repites el script (con `--sin-tareas` no se escribe). Si repites el script, las contraseñas de los logins **cambian** y hay que volver a pegar las claves en Render.

### Parte 2: pegar las claves en Render (lo único que haces tú)
1. Abre el archivo `tmp/dsn-render.txt` de este proyecto (lo creó el script; tiene 6 líneas con `NOMBRE=valor`).
2. En Render abre `llegueya-api` > **Environment** y pulsa **Add**. Para cada línea del archivo, escribe lo que está **antes** del `=` en *Key* (por ejemplo `DB_CATALOGO_DSN`) y lo que está **después** en *Value*. Son seis: `DB_CATALOGO_DSN`, `DB_COMUNIDAD_DSN`, `DB_EVENTOS_DSN`, `DB_PUBLICIDAD_DSN`, `DB_NOTIFICACIONES_DSN` y `TAREAS_CLAVE`.
3. Pulsa **Save, rebuild and deploy**. Espera a que termine y abre el enlace de `/api/v1/health`: todo debe decir `configurado` (hay cadena de conexión) y no debe haber `advertencias`.
4. `TAREAS_CLAVE` también va como secreto `TAREAS_CLAVE` en GitHub (Settings > Environments > produccion), con el mismo valor, para la tarea diaria de vencimientos.
5. Borra `tmp/dsn-render.txt` cuando termines: contiene claves.
6. Prueba (sin ensuciar los datos reales): entra como administrador, crea un **evento de prueba** en el calendario, pulsa **Manual Deploy** en Render para reiniciar el servidor y comprueba que el evento sigue ahí; luego bórralo. No crees negocios de prueba en producción.

Notas:
- Si una variable falta, ese servicio sigue funcionando en memoria (cada una es independiente), pero se pierde al reiniciar.
- Las contraseñas solo existen en Supabase, en `tmp/dsn-render.txt` y en Render, nunca en el repositorio.
- Las sesiones de usuario siguen en memoria: tras un reinicio hay que volver a iniciar sesión.

### En Docker local
`docker compose` ya usa PostgreSQL para Catálogo, Comunidad, Eventos, Publicidad y Notificaciones. En `.env.docker` tiene que estar `DB_EVENTOS_PASSWORD`, `DB_PUBLICIDAD_PASSWORD` y `DB_NOTIFICACIONES_PASSWORD` (ver `env.docker.ejemplo`). Si tu volumen de base de datos ya existía (el script de inicio solo corre con el volumen vacío), aplica lo nuevo sin borrar datos con estos tres comandos (sirven igual en PowerShell, CMD y Git Bash):
```
docker compose --env-file .env.docker up -d db
docker compose --env-file .env.docker exec -T db sh /infra/aplicar-persistencia.sh
docker compose --env-file .env.docker up -d --build
```

## Avisos (plan gratuito)
- **Render Free se duerme** tras ~15 min sin tráfico; la primera petición tarda ~1 minuto en despertar. Dormirse equivale a un reinicio: se cierran todas las sesiones (viven en memoria), y lo mismo ocurre en cada redespliegue. Los eventos, los negocios (planes, fotos, pagos) y los avisos de la campana **sí se conservan** si configuraste las cinco DSN de la sección «Que nada se pierda al reiniciar»; sin ellas viven en memoria y se pierden. Las **fotos no se pierden** si `SUPABASE_SECRET_KEY` está puesta (van a Supabase Storage); aun así, las fotos de un negocio o evento perdido quedan huérfanas en el bucket. Con las cinco DSN ya no quedan huérfanas las fotos de los negocios.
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
