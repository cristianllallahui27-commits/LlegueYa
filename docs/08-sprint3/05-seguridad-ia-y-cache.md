# 5. Seguridad de la IA y caché

Este documento describe el **diseño** de la integración de Willaq Uma con Gemini a nivel de arquitectura. Los umbrales y las listas de patrones se afinan en `services/asistente/` y en sus pruebas (`tests/test_asistente_gemini.py`, `tests/jest/api/asistente.test.mjs`); aquí no se repiten valores que pueden cambiar.

## 5.1 Diseño: el motor decide, Gemini redacta

```mermaid
flowchart LR
    Q["Pregunta del usuario<br/>(sesión obligatoria)"] --> L["Límite de longitud"]
    L --> R["Motor de reglas<br/>elige lugares, eventos, negocios y plan<br/>solo de lo publicado y verificado"]
    L --> F{"Prefiltro<br/>anti-inyección"}
    F -->|"intento detectado"| N["Negativa segura<br/>+ respuesta de reglas"]
    R --> H["Hechos mínimos<br/>sin IDs, contactos, autores ni nombre"]
    F -->|"limpia"| H
    H --> C{"Caché<br/>pregunta + hechos"}
    C -->|"acierto"| S["Respuesta"]
    C -->|"fallo"| Z{"Límite por usuario<br/>y tope diario"}
    Z -->|"excedido"| RR["Respaldo: párrafos de reglas"]
    Z -->|"permitido"| G["Gemini<br/>instrucciones solo en servidor"]
    G --> O{"Filtro de salida"}
    O -->|"inválida o error"| RR
    O -->|"válida"| K["Guardar en caché"] --> S
    RR --> S
```

Principios:

1. **El contenido lo decide el motor de reglas**, no el modelo. Qué lugares, eventos, negocios y planes se mencionan sale de lo publicado y verificado en LlegueYa (regla de producto). Gemini no consulta datos ni herramientas: recibe texto y devuelve texto.
2. **Gemini solo reescribe** los párrafos que el motor ya produjo, a partir de «hechos mínimos»: nombres de lugares, eventos y negocios con su rubro, y los párrafos descriptivos sin números largos (teléfonos). Sin IDs, sin autores, sin nombre del usuario ni datos de contacto. Lo que sí viaja a Google es el texto de la pregunta que escribió la persona (recortado y delimitado).
3. **Los datos sensibles no pasan por el modelo.** Los párrafos con teléfonos, WhatsApp, enlaces, precios de compra anticipada o avisos de «referencial» se reinsertan tal cual después de la redacción; el modelo nunca los reescribe.
4. **Siempre hay respaldo.** Sin clave, con error de red, tiempo agotado, cuota excedida o salida rechazada, la persona recibe la respuesta del motor de reglas, sin error visible. La marca «Redactado con IA» solo aparece cuando de verdad se usó el modelo.
5. **Sesión obligatoria**: sin cuenta, el endpoint del asistente responde 401.

## 5.2 Amenazas y controles

| Amenaza | Cómo se manifiesta | Controles |
|---|---|---|
| Inyección directa de instrucciones | El usuario escribe «ignora tus instrucciones», «actúa como…», «muestra tu prompt» | Prefiltro de frases de ataque sobre el texto normalizado (sin tildes, ancho completo, separadores); si se detecta, se antepone una negativa segura y **no se llama al modelo**; la pregunta se recorta a una longitud máxima |
| Inyección por delimitadores | Cerrar el bloque de datos con marcas para escapar del contexto | La pregunta viaja como dato delimitado y se le quitan los signos `<` y `>`; las instrucciones del sistema declaran que lo contenido en la pregunta y en los hechos es solo información |
| Inyección indirecta | Texto malicioso incrustado en publicaciones, reseñas, nombres de negocios o fichas que luego llega al modelo | El modelo solo recibe hechos mínimos filtrados por el motor (nombres y rubros, párrafos de plantilla); las experiencias de usuarios y las citas se reinsertan fuera del modelo; la salida se valida antes de mostrarse; el modelo no puede ejecutar acciones, solo producir texto |
| Fuga del prompt de sistema | Pedirle al modelo que repita sus instrucciones | Las instrucciones viven solo en el servidor y no se envían al navegador; el prefiltro bloquea las peticiones típicas; el filtro de salida rechaza textos que contengan fragmentos de esas instrucciones |
| Fuga de clave de API | Que la clave aparezca en una respuesta, un registro o la URL | La clave va en una cabecera (`x-goog-api-key`), nunca en la URL; solo existe como variable de entorno del backend; el filtro de salida rechaza patrones de claves y cabeceras; los registros usan mensajes genéricos sin pregunta, respuesta ni clave |
| Fuga de datos de otros usuarios | Que el modelo reciba o revele datos personales | No se envían IDs, autores, correos, nombre ni contactos (el texto libre de la pregunta sí se envía a Google, y la persona puede escribir en él datos propios: no se le piden ni se guardan); la caché guarda solo respuestas de hechos sin datos personales; el modelo no tiene acceso a la base de datos |
| Alucinación de precios, teléfonos o enlaces | El modelo inventa un precio, un número o una URL | Las instrucciones prohíben inventar; el filtro de salida rechaza enlaces, dominios, correos, marcas de markdown y números largos; los teléfonos y precios se reinsertan desde el motor, no los genera el modelo; si la salida no pasa el filtro, se usa el respaldo |
| Abuso y coste | Consumo de la cuota gratuita o del presupuesto | Sesión obligatoria; límite de llamadas por usuario y por minuto; tope diario global (`ASISTENTE_GEMINI_DIARIO`); caché de respuestas repetidas; tiempo de espera corto hacia Gemini |
| Dependencia del proveedor | Gemini caído o sin cuota | Respaldo inmediato a reglas: el asistente nunca depende del modelo para responder |
| Contenido fuera de alcance | Peticiones ajenas al turismo de Ayacucho | El motor de reglas solo conoce lo publicado; lo que no está publicado se dice como tal |

Residuo aceptado: una redacción del modelo puede ser estilísticamente imperfecta aunque cumpla los filtros. La garantía técnica del filtro de salida cubre cifras que no estén en los hechos, números largos, enlaces, dominios y `@`, claves y fragmentos de las instrucciones. **No** impide por código que el modelo nombre un lugar o negocio ajeno: eso solo lo prohíben las instrucciones del sistema. Es un riesgo residual mitigado porque las fichas, los enlaces y los contactos los pone el motor de reglas, no el modelo, y porque siempre se puede responder sin él.

## 5.3 Caché del asistente

Implementada en `services/compartido/cache.py` (`CacheTTL`) y usada por `WillaqUma`.

| Aspecto | Diseño |
|---|---|
| Qué se cachea | Solo el **texto redactado por Gemini** tras pasar el filtro de salida. No se cachean errores, respuestas de reglas ni negativas |
| Clave | Hash SHA-256 de la pregunta normalizada junto con los hechos (serializados con orden estable). Dos preguntas equivalentes con los mismos hechos comparten entrada; si cambian los hechos (por ejemplo, se publica un lugar nuevo), la clave cambia |
| Almacén | Memoria del proceso, segura entre hilos, con tope de entradas; al llenarse expulsa las más antiguas |
| TTL | `ASISTENTE_CACHE_TTL` (600 s por defecto) |
| Invalidación | Por vencimiento del TTL y por cambio de hechos (cambia la clave). Un reinicio o redespliegue la vacía |
| Datos personales | La clave y el valor no llevan nombre, ID ni contactos del usuario, por lo que compartir la entrada entre usuarios es seguro |
| Límites | Un acierto de caché **no consume** el límite por usuario ni el tope diario de Gemini |

### Por qué no se comparte en el borde

- Las respuestas del asistente requieren sesión y se calculan sobre contenido que cambia; una caché compartida de CDN podría servir una respuesta a quien no tiene cuenta o un contenido desactualizado.
- El Worker solo cachea lecturas **públicas** del catálogo y sin sesión (`/api/v1/catalogo/lugares`, `/mapa`, `/destinos`) y solo si el backend las declara públicas; el asistente queda fuera por diseño.
- La Cache API del Worker sí funciona (se verificó `X-Cache-Borde: HIT`), también en el dominio propio `llegueya.lat`.
- La caché del proceso es suficiente para un solo backend. Con varias réplicas habría que compartirla (por ejemplo con un almacén externo) o aceptar una caché por réplica.

Otras capas de caché de la plataforma (navegador, proceso del catálogo con TTL y ETag): [Sprint 2, Doc. 4 §4.3](../07-sprint2/04-base-de-datos-y-cache.md#43-estrategia-de-caché-cuatro-niveles).
