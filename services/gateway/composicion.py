"""Composición local de LlegueYa (un proceso, como «gateway» de desarrollo).

Reúne Identidad, Catálogo, Comunidad, Eventos, Publicidad, Recomendaciones, Willaq Uma y el panel de administración detrás de un
mismo origen y sirve la web. Cada servicio conserva su propio paquete y su
propio `crear_app()` para desplegarse por separado (ver compose.yaml y
infra/nginx). Aquí la sesión se verifica en proceso.
"""
import os
from fastapi import FastAPI
from fastapi.staticfiles import StaticFiles
from services.asistente.aplicacion import Experiencia, TopeDiario, WillaqUma
from services.asistente.infraestructura import crear_redactor
from services.asistente.presentacion import crear_router as router_asistente
from services.catalogo.composicion import crear_ajustes, crear_almacen_catalogo, crear_catalogo, crear_terminales
from services.catalogo.presentacion import crear_router as router_catalogo
from services.compartido.almacen import crear_almacen
from services.compartido.cache import CacheTTL
from services.compartido.documentacion import publicar_documentacion
from services.compartido.seguridad import aplicar_seguridad
from services.comunidad.composicion import crear_comunidad
from services.comunidad.presentacion import crear_router as router_comunidad
from services.eventos.aplicacion import Calendario
from services.eventos.composicion import crear_repositorio_eventos
from services.eventos.presentacion import crear_router as router_eventos
from services.identidad.composicion import ROOT, leer_configuracion
from services.identidad.presentacion import crear_router as router_identidad, verificador_local
from services.compartido.sesion import lista_admin
from services.notificaciones.aplicacion import Notificaciones
from services.notificaciones.composicion import crear_repositorio_notificaciones
from services.notificaciones.presentacion import crear_router as router_notificaciones
from services.publicidad.aplicacion import Publicidad
from services.publicidad.composicion import crear_pasarela_pagos, crear_repositorio_publicidad
from services.publicidad.infraestructura import AlmacenNegocios
from services.publicidad.presentacion import crear_router as router_publicidad, crear_router_pagos as router_pagos
from services.recomendaciones.aplicacion import Viajes
from services.recomendaciones.infraestructura import RepositorioMemoria as ViajesMemoria
from services.recomendaciones.presentacion import crear_router as router_recomendaciones
from .salud import calcular as calcular_salud, instalar as instalar_salud
from .administracion import crear_router as router_admin
from .tareas import crear_router as router_tareas


def crear_app(configuracion=None, reloj=None):
    """`configuracion` = (origin, acceso); las pruebas E2E inyectan un proveedor de identidad doble.
    `reloj` (solo pruebas): función que devuelve la hora actual con zona (UTC) para Publicidad."""
    origin, acceso = configuracion or leer_configuracion()
    es_admin = lista_admin(os.getenv('ADMIN_CORREOS', ''))
    verificar = verificador_local(acceso, es_admin)
    if acceso is not None:
        acceso.es_admin = es_admin   # las cuentas de ADMIN_CORREOS pueden llamarse «Administración»
    catalogo = crear_catalogo(os.getenv('DB_CATALOGO_DSN', ''), float(os.getenv('CATALOGO_CACHE_TTL', '60')))
    terminales = crear_terminales(os.getenv('DB_CATALOGO_DSN', ''))
    calendario = Calendario(crear_repositorio_eventos())   # PostgreSQL con DB_EVENTOS_DSN; si no, memoria
    comunidad = crear_comunidad()
    almacen_catalogo = crear_almacen_catalogo()

    def experiencias():
        # Solo lo que cualquiera puede ver en el muro: publicaciones aprobadas.
        return [Experiencia(v.publicacion.id, v.publicacion.autor.nombre, v.publicacion.texto, v.publicacion.lugar_slug)
                for v in comunidad.muro(None, 0, 30) if v.publicacion.estado == 'publicado']

    pasarela = crear_pasarela_pagos(origin=origin)   # izipay | simulador (por defecto); izipay sin datos completos falla aquí, al arrancar
    carpeta_negocios = os.getenv('PUBLICIDAD_FOTOS_DIR') or ROOT / 'data' / 'fotos' / 'negocios'
    notificaciones = Notificaciones(crear_repositorio_notificaciones())   # PostgreSQL con DB_NOTIFICACIONES_DSN; si no, memoria
    comunidad.avisar_admins = notificaciones.avisar_admins   # un reporte nuevo avisa a los administradores
    def renombrar_autor(usuario_id, nombre):
        """Un seudónimo nuevo (o retirado) se refleja en lo ya publicado: Comunidad y, si lo ofrece, las reseñas de Publicidad."""
        try:
            comunidad.renombrar_autor(usuario_id, nombre)
        finally:
            en_publicidad = getattr(publicidad, 'renombrar_autor', None)   # Publicidad ya lo ofrece (reseñas de guías); getattr evita romper si se arma sin él
            if en_publicidad is not None:
                en_publicidad(usuario_id, nombre)
    if acceso is not None:
        acceso.al_cambiar_nombre = renombrar_autor
    # Publicidad: PostgreSQL con DB_PUBLICIDAD_DSN; si no, memoria. Avisa al dueño por el puerto Notificador; no conoce la infraestructura de Notificaciones.
    publicidad = Publicidad(crear_repositorio_publicidad(), almacen=AlmacenNegocios(crear_almacen(carpeta_negocios, 'negocios')),
                            notificador=notificaciones, ttl_planes=float(os.getenv('PUBLICIDAD_PLANES_TTL', '30')),
                            pasarela=pasarela, origen=origin,
                            avisar_admins=notificaciones.avisar_admins,   # un pago reportado con Link de Pago avisa a administración
                            **({'reloj': reloj} if reloj else {}))
    catalogo.notificador = notificaciones.avisar            # puertos de la campana: lugar publicado o rechazado (al guía) y propuesto (a administración)
    catalogo.avisar_admins = notificaciones.avisar_admins
    catalogo.guia_acreditado = publicidad.guia_acreditado   # puerto: el Catálogo pregunta a Publicidad si el guía está acreditado
    # Puertos inversos (Publicidad no importa Catálogo ni Comunidad): lugares publicados donde guía el guía, y nombre público de quien reseña.
    publicidad.lugares_publicados = lambda slugs: {l.slug: l.nombre for l in catalogo.repositorio.listar() if l.slug in set(slugs)}
    publicidad.nombre_publico = lambda uid: getattr(comunidad.repo.autor_de(uid), 'nombre', None)
    asistente = WillaqUma(lambda: catalogo.repositorio.listar(), lambda: calendario.proximos(), experiencias,
                          negocios=lambda: [n for n in publicidad.directorio() if n.rubro != 'guia'],   # Willaq aún no conoce el nivel «guia»
                           transporte=lambda: terminales.por_lugar(),
                          # Gemini solo redacta; sin GEMINI_API_KEY(_FILE) no hay redactor y todo sigue con reglas.
                          redactor=crear_redactor(),
                          cache=CacheTTL(ttl=float(os.getenv('ASISTENTE_CACHE_TTL', '600')), maximo=500),
                          tope_diario=TopeDiario(int(os.getenv('ASISTENTE_GEMINI_DIARIO', '500'))))

    app = FastAPI(title='LlegueYa', docs_url=None, redoc_url=None, openapi_url=None)
    aplicar_seguridad(app, origin)
    viajes = Viajes(ViajesMemoria(), lambda slug: catalogo.repositorio.obtener(slug))
    google_activo = os.getenv('SUPABASE_GOOGLE_ACTIVO', 'false').lower() == 'true'
    instalar_salud(app, calcular_salud(os.environ, almacen_catalogo, origin))
    app.include_router(router_identidad(acceso, origin, es_admin, google_activo), tags=['Identidad'])
    app.include_router(router_catalogo(catalogo, verificar, terminales, almacen_catalogo, crear_ajustes(os.getenv('DB_CATALOGO_DSN', ''))), tags=['Catálogo'])
    app.include_router(router_comunidad(comunidad, verificar), tags=['Comunidad'])
    app.include_router(router_eventos(calendario, verificar), tags=['Eventos'])
    app.include_router(router_asistente(asistente, verificar), tags=['Asistente'])
    app.include_router(router_publicidad(publicidad, verificar), tags=['Publicidad'])
    app.include_router(router_pagos(publicidad, verificar), tags=['Pagos'])
    app.include_router(router_recomendaciones(viajes, verificar), tags=['Recomendaciones'])
    app.include_router(router_notificaciones(notificaciones, verificar), tags=['Notificaciones'])
    app.include_router(router_tareas(publicidad))
    app.include_router(router_admin(acceso, comunidad, publicidad, verificar, notificaciones), tags=['Administración'])
    publicar_documentacion(app)
    app.mount('/', StaticFiles(directory=ROOT / 'apps' / 'web', html=True), name='web')
    return app
