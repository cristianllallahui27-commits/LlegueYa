# 6. Reproducibilidad

Cómo reconstruir y comprobar la solución desde un clon limpio del repositorio. Requisitos generales: Git, Python 3.12 y Node.js 22 (Jest y Wrangler); Docker Desktop para la opción con contenedores.

```bash
git clone https://github.com/cristianllallahui27-commits/LlegueYa.git
cd LlegueYa
```

## 6.1 Ejecución local (Windows)

La forma simple es `iniciar-llegueya.bat`: crea `.venv`, instala `requirements-dev.txt`, libera el puerto 8000 si hace falta (o usa el 8001), fija `APP_ORIGIN` y `COMUNIDAD_AUTOPUBLICAR=true` (solo local), abre el navegador y arranca uvicorn con recarga en <http://127.0.0.1:8000>.

Sin las variables de Supabase, los servicios usan repositorios en memoria y datos de demostración; para cuentas reales hay que completar `.env` ([Google y Supabase](../06-desarrollo/GOOGLE-SUPABASE.md), [Correos en local](../06-desarrollo/CORREOS-EN-LOCAL.md)). Equivalente a mano:

```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements-dev.txt
.\.venv\Scripts\python.exe -m uvicorn services.gateway.composicion:crear_app --factory --host 127.0.0.1 --port 8000 --no-access-log
```

Para probar sin cuentas reales, `demo-admin.bat` abre el servidor de pruebas (`tests/servidor_e2e.py`) en el puerto 8010 con un proveedor de identidad doble.

## 6.2 Docker Compose (aplicación + PostgreSQL)

```powershell
Copy-Item env.docker.ejemplo .env.docker      # completar 3 contraseñas propias (sin @ : / ')
docker compose --env-file .env.docker config
docker compose --env-file .env.docker up --build -d
docker compose --env-file .env.docker ps      # db y app en "healthy"
curl http://127.0.0.1:8000/api/v1/health
```

Levanta `db` (PostgreSQL 16 con volumen, migraciones y semilla de `supabase/`) y `app` (la misma imagen del `Dockerfile` que se despliega en Render: usuario sin root y *healthcheck*; Compose además monta el sistema de archivos en solo lectura). Detener con `docker compose --env-file .env.docker down`; **nunca** `down -v`, que borra el volumen. Detalle: [Docker y laboratorios](../06-desarrollo/DOCKER-Y-LABS.md).

## 6.3 Pruebas

| Qué | Comando | Notas |
|---|---|---|
| Python (unitarias, integración HTTP, arquitectura) | `python -m pytest -q tests` | Con `TEST_DATABASE_URL` también corren las pruebas contra PostgreSQL real. `test_openapi_y_swagger` falla si faltan los archivos de `vendor/swagger-ui` |
| Cobertura por servicio | `python -m coverage run -m pytest tests -q`, `python -m coverage json`, `python scripts/comprobar-cobertura.py` | Puerta de ≥ 90 % por servicio |
| Jest (lógica web, borde, API) | `npm install` y `npm test` | `npm run test:cobertura` añade el reporte en `reports/jest-coverage/` |
| Contrato OpenAPI | `python scripts/exportar-openapi.py --check` | Falla si el contrato exportado no coincide con el código |
| End to End | Servidor de pruebas en 8010 (`python -m uvicorn tests.servidor_e2e:app --port 8010`) y `node tests/web-navegador.mjs` | Requiere Playwright |
| Carga | `k6 run -e BASE_URL=http://127.0.0.1:8010 -e PERFIL=humo tests/carga/k6-plataforma.js` | Perfiles mayores en [Sprint 2, Doc. 7](../07-sprint2/07-validacion-atributos-calidad.md) |
| Base de datos | `node supabase/tests/validar-base.mjs` | Migraciones, RLS y permisos |
| Documentación | `node tests/calidad-local.mjs` | Valida el lector HTML del SDD y sus enlaces (requiere Playwright) |

## 6.4 Scripts de `scripts/`

| Script | Qué hace |
|---|---|
| `comprobar-cobertura.py` | Puerta de calidad: ≥ 90 % de líneas y de ramas por servicio, a partir de `coverage json` |
| `exportar-openapi.py` | Exporta el contrato OpenAPI a `docs/07-sprint2/api/openapi.json`; con `--check` falla si está desactualizado (lo usa el CI) |
| `generar_postman.py` | Genera la colección y el entorno de Postman desde el OpenAPI real (`infra/postman/`) |
| `analizar-bd-y-cache.py` | Crea una base desechable con las migraciones reales, carga volumen y mide RLS, índices y latencias (evidencia del Sprint 2) |
| `resumir-k6.py` | Resume una corrida de k6 por etapas de la rampa |
| `prueba-failover.sh` | Prueba de disponibilidad: dos backends detrás del Worker (en `wrangler dev`), se apaga uno y k6 mide el efecto |
| `generar-seed-catalogo.py` | Genera `supabase/seed/catalogo-demostracion.sql` desde los datos de demostración del Catálogo |
| `preparar-sql-supabase.py` | Genera el instalador inicial transaccional a partir de las migraciones versionadas |
| `generar-base-inicial.py` | Generador de la línea base inicial de migraciones; **no ejecutar** después de publicar migraciones |
| `reparar-docker.ps1` | Arranca Docker Desktop limpio en Windows cuando fallan sus sockets (no borra imágenes ni volúmenes) |

## 6.5 Publicación

1. Completar los servicios externos y variables según el [Doc. 3](03-configuracion.md).
2. Seguir la [guía operativa](../06-desarrollo/DESPLIEGUE-RENDER-CLOUDFLARE.md): Supabase, `BORDE_CLAVE`, Blueprint de Render, `wrangler deploy` en `infra/cloudflare/borde`, `APP_ORIGIN`, Supabase Auth y Google.
3. Comprobar con los comandos del [Doc. 4 §4.5](04-integracion-y-despliegue.md#45-verificación-posterior-al-despliegue) en `<URL_PUBLICA>`.
4. Guardar las evidencias de [`evidencias/`](evidencias/README.md).
