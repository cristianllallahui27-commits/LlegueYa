# Evidencias del Sprint 3

Esta carpeta guarda las evidencias del despliegue. **Aún no hay ninguna capturada**: el despliegue en la URL pública está pendiente. Cada fila indica qué obtener, cómo y con qué nombre guardarlo. No se agregan resultados que no se hayan ejecutado.

Estado: `PENDIENTE` hasta que el archivo exista en esta carpeta.

| # | Evidencia | Cómo obtenerla | Archivo sugerido | Estado |
|---|---|---|---|---|
| 1 | Salida de la salud del backend | `curl -i <URL_RENDER>/api/v1/health` | `salud-backend.txt` | PENDIENTE |
| 2 | Salida de la salud vía el borde | `curl -i <URL_PUBLICA>/api/v1/health` | `salud-por-borde.txt` | PENDIENTE |
| 3 | Salud del borde | `curl -i <URL_PUBLICA>/__borde/salud` (esperado `{"estado":"ok"}`) | `salud-borde.txt` | PENDIENTE |
| 4 | Candado de origen | `curl -i <URL_RENDER>/api/v1/catalogo/lugares` (esperado 403) y la misma ruta por `<URL_PUBLICA>` (esperado 200) | `candado-origen.txt` | PENDIENTE |
| 5 | Aplicación en la URL pública | Captura de `<URL_PUBLICA>` en el navegador, con la barra de direcciones visible | `app-url-publica.png` | PENDIENTE |
| 6 | Flujo funcional | Capturas: inicio de sesión, muro, publicación en revisión y aprobada | `flujo-*.png` | PENDIENTE |
| 7 | Willaq Uma con la marca «Redactado con IA» | Captura de una respuesta redactada (o, si Gemini no respondió, de la respuesta de respaldo, indicándolo) | `willaq-ia.png` | PENDIENTE |
| 8 | Panel de Render | Servicio `llegueya-api`: último despliegue activo, región, plan y estado de salud | `render-panel.png` | PENDIENTE |
| 9 | Panel de Cloudflare | Worker `llegueya-borde`: despliegue activo y registros de observabilidad | `cloudflare-worker.png` | PENDIENTE |
| 10 | Ejecución de GitHub Actions | Captura de la ejecución «CI/CD» en `main` con los jobs `backend`, `jest`, `web`, `carga`, `imagen` y `desplegar` | `actions-ci.png` | PENDIENTE |
| 11 | Resultado de pytest | Salida de `python -m pytest -q tests` (resumen final) | `pytest.txt` | PENDIENTE |
| 12 | Resultado de Jest | Salida de `npm test` (resumen final) | `jest.txt` | PENDIENTE |
| 13 | Supabase | Captura de la configuración de Auth (Site URL y Redirect URLs, sin claves) y de las tablas con RLS | `supabase-auth.png` | PENDIENTE |
| 14 | Repositorio | Captura del árbol del repositorio con `Dockerfile`, `render.yaml`, `compose.yaml`, `infra/`, `scripts/` | `repo.png` | PENDIENTE |

Antes de guardar una captura o un archivo, comprobar que **no muestre claves, DSN, contraseñas ni `BORDE_CLAVE`**. Si aparece alguno, taparlo o rotarlo.

Resultados anteriores de calidad (Sprint 2): [`../../07-sprint2/evidencias/`](../../07-sprint2/evidencias/).
