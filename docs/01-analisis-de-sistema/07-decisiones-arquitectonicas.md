# Decisiones arquitectónicas

Registro de decisiones de diseño de LlegueYa. No acredita implementación ni despliegue.

| ID | Decisión | Justificación y consecuencias |
|---|---|---|
| ADR-001 | Servicios de negocio independientes | Separar Identidad, Catálogo, Comunidad, Eventos/avisos, Publicidad, Recomendaciones y Asistente permite desplegar y escalar según demanda; introduce fallos de red y operación distribuida. |
| ADR-002 | Clean Architecture por servicio | Dominio y aplicación dependen de contratos; infraestructura implementa adaptadores. |
| ADR-003 | Cachés y proyecciones de lectura | Reducen consultas repetidas; se invalidan al retirar contenido o suspender negocios. No autorizan publicidad por sí solas. |
| ADR-004 | Archivos externos y CDN | Derivados aprobados y portadas públicas separados de originales pendientes, documentos y galerías restringidas. |
| ADR-005 | Integraciones mediante puertos | Mapas, IA, archivos y correo se reemplazan sin cambiar reglas de dominio. |
| ADR-006 | Entradas mediante enlaces verificados | La venta de entradas permanece externa y el navegador abre el enlace. Los planes de publicidad se cobran con la pasarela Izipay (formulario de redirección «vads», sin scripts de terceros) detrás de un puerto; mientras no haya credenciales funciona un simulador con el mismo protocolo y firma. La IPN firmada es el único camino que activa un plan; el registro manual del administrador se conserva. |
| ADR-007 | Elegibilidad por actividad | Catálogo revisa requisitos y evidencia del negocio; solo servicios elegibles aparecen comercialmente. |
| ADR-008 | Moderación y autoría | Publicaciones, comentarios, fotos y propuestas requieren revisión según su flujo; retirar un padre revoca visibilidad de hijos. |
| ADR-009 | Autenticación y autorización por recurso | Turista único con modalidades de acceso; API y archivos restringen detalle y datos personales. |
| ADR-010 | Agrupación por capacidades de negocio | Calendario/avisos comparten servicio; experiencias/reseñas/contenido comparten Comunidad. Evita un servicio por entidad. |
| ADR-011 | Publicación social con adjuntos | Un relato o comentario reúne texto/fotos; comentarios no modifican puntuación de servicios. |
| ADR-012 | Avisos persistidos e idempotentes | Versiones de eventos y claves únicas evitan recordatorios duplicados u obsoletos. |
| ADR-013 | Publicidad con tarifa administrativa | Planes, pagos y campañas tienen estados separados, evidencia privada y condiciones contratadas persistidas. |
| ADR-014 | Recomendaciones estructuradas | Se calcula presupuesto y compatibilidad antes de redactar con IA; precios ausentes se comunican. |
| ADR-015 | Datos propios por despliegue | Cada servicio posee sus almacenes, credenciales y transacciones; no lee ni escribe tablas ajenas. |
| ADR-016 | Beneficio gratuito inicial configurable | Un mes calendario por defecto desde primera activación aprobada; uno por negocio, política versionada y ajustes auditados. |
| ADR-017 | Mayor exposición patrocinada por plan | Cuotas, segmentación, frecuencia y prioridad entre candidatos compatibles; patrocinio identificado y métricas agregadas. |
| ADR-018 | REST y eventos durables | Consultas inmediatas por REST; cambios con outbox/inbox, versiones, deduplicación y conciliación. |
| ADR-019 | Categorías turísticas con respaldo | Clase/categoría acreditada separada de tipo, atributos y valoración de viajeros; evidencia privada revisada. |
| ADR-020 | Propuestas comunitarias de eventos y lugares | Usuarios registrados aportan fotos/ubicación; administrador publica; promoción consulta el estado del objetivo en su servicio dueño. |
| ADR-021 | Descubrimiento público y detalle autenticado | Tarjetas públicas; fichas completas y galerías requieren sesión. API y acceso a archivos cumplen la misma política. |
| ADR-022 | Interacción social autenticada en Comunidad | Likes únicos por usuario/objetivo y comentarios con respuestas en hilos sin ciclos. Comunidad valida visibilidad con el dueño de la foto; moderación y retiro de padres ocultan hijos. |
| ADR-023 | Supabase con separación por esquemas | Un proyecto PostgreSQL gestionado y siete esquemas privados, cuentas técnicas mínimas, Auth y Storage separados. No equivale a siete bases físicas y concentra disponibilidad. Diseño detallado en SDD 02/04/08. |
| ADR-024 | Docker y Cloudflare | APIs independientes con entornos reproducibles; borde HTTPS/CDN público y protección según plan, sin cachear datos personales. Hosting de contenedores se elige aparte. |
| ADR-025 | Gemini detrás de un puerto | Asistente usa Gemini desde servidor, contexto autorizado y validación de fuentes/cifras. Modelo exacto se evaluará; sin claves en navegador. |
| ADR-026 | Mapa interactivo sin ubicación del usuario | Leaflet y teselas OSM para piloto sujeto a política; proveedor intercambiable, sin GPS/geocodificación/rutas. Lista alternativa ante fallo. |
| ADR-027 | Perfil, lectura y movilidad independiente | Perfil propio editable, colecciones privadas y terminales/embarques en Catálogo. No reservas/pasajes, mensajería privada ni nuevo servicio por entidad. |

## Alternativas consideradas

Una unidad única de despliegue simplifica operación pero acopla capacidades; se eligen siete servicios agrupados por negocio. Crear un servicio por entidad agrega coordinación sin beneficio demostrado. Compartir tablas simplifica consultas pero rompe propiedad de datos. Se prefieren contratos y proyecciones controladas.

El patrocinio sin etiquetas, las categorías autodeclaradas como acreditadas y los eventos publicados sin revisión contradicen la confianza buscada. Ocultar campos únicamente en la interfaz no protege el detalle: se controla en el servidor y en la entrega de archivos.

## Trazabilidad

[Drivers](06-drivers-arquitectonicos.md), [RF01-RF65](03-requisitos-funcionales.md), [diseño de servicios](../04-especificacion-funcional/02-arquitectura-y-diseno.md) y [catálogo/eventos](../04-especificacion-funcional/05-catalogo-eventos-y-actividades.md).
[Diseño detallado y trazabilidad](../05-sdd/README.md).
