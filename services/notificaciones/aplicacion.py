"""Casos de uso de Notificaciones: crear sin duplicar, listar las del usuario y marcarlas como leídas."""
import re
import uuid
from datetime import datetime, timezone
from typing import Optional, Protocol
from .dominio import NoEncontrada, Notificacion, ReglaNotificacion

DESTINO_ADMIN = 'rol:admin'   # aviso para todos los administradores (cada uno recibe su copia al abrir la campana)
MAX_POR_USUARIO = 200      # las más antiguas se descartan; la campana solo muestra las recientes
ENLACE_INTERNO = re.compile(r'^#/[a-z0-9\-/?=&]{0,120}$')


def ahora():
    return datetime.now(timezone.utc)


class RepositorioNotificaciones(Protocol):
    def guardar(self, notificacion: Notificacion) -> bool: ...   # False si era un duplicado y se descartó
    def por_clave(self, usuario_id: str, clave: str) -> Optional[Notificacion]: ...
    def de_usuario(self, usuario_id: str) -> list: ...
    def obtener(self, usuario_id: str, notificacion_id: str) -> Optional[Notificacion]: ...
    def podar(self, usuario_id: str, maximo: int) -> None: ...


def _texto(valor, maximo, campo):
    if not isinstance(valor, str) or not valor.strip() or '\x00' in valor:
        raise ReglaNotificacion(f'Completa: {campo}.')
    return valor.strip()[:maximo]


class Notificaciones:
    def __init__(self, repo: RepositorioNotificaciones, reloj=ahora, nuevo_id=lambda: str(uuid.uuid4())):
        self.repo, self.reloj, self.nuevo_id = repo, reloj, nuevo_id

    def crear(self, usuario_id, tipo, titulo, texto, enlace='', clave='') -> Optional[Notificacion]:
        """Crea el aviso y lo devuelve; si ya existía uno con esa clave para ese usuario, no hace nada y devuelve None."""
        if clave and self.repo.por_clave(usuario_id, clave) is not None:
            return None
        if enlace and not ENLACE_INTERNO.match(enlace):
            raise ReglaNotificacion('El enlace debe ser una pantalla interna de la app.')
        n = Notificacion(self.nuevo_id(), _texto(usuario_id, 60, 'Usuario'), _texto(tipo, 40, 'Tipo'),
                         _texto(titulo, 120, 'Título'), _texto(texto, 400, 'Texto'), self.reloj(), enlace, False, clave or '')
        if not self.repo.guardar(n):
            return None          # otro proceso creó el mismo aviso un instante antes
        self.repo.podar(usuario_id, MAX_POR_USUARIO)
        return n

    def avisar(self, usuario_id, tipo, titulo, texto, enlace='', clave='') -> bool:
        """Puerto que usan otros servicios (p. ej. Publicidad): True si el aviso se creó, False si ya existía."""
        return self.crear(usuario_id, tipo, titulo, texto, enlace, clave) is not None

    def avisar_admins(self, tipo, titulo, texto, enlace='', clave='') -> bool:
        """Aviso para el rol administrador: se guarda una vez y `sincronizar_admin` lo copia a cada administrador."""
        return self.crear(DESTINO_ADMIN, tipo, titulo, texto, enlace, clave) is not None

    def sincronizar_admin(self, usuario_id, maximo=30) -> int:
        """Copia a la campana de este administrador los avisos de rol recientes que aún no tiene (idempotente por clave)."""
        nuevos = 0
        tiene = {n.clave for n in self.repo.de_usuario(usuario_id) if n.clave}   # una sola lectura
        for base in sorted(self.repo.de_usuario(DESTINO_ADMIN), key=lambda n: n.creada, reverse=True)[:maximo]:
            clave = ('adm:' + base.clave)[:200] if base.clave else ''
            if clave and clave in tiene:
                continue
            if self.crear(usuario_id, base.tipo, base.titulo, base.texto, base.enlace, clave) is not None:
                nuevos += 1
        return nuevos

    def listar(self, usuario_id, limite=50) -> list:
        """Las más recientes primero; solo las del usuario."""
        return sorted(self.repo.de_usuario(usuario_id), key=lambda n: n.creada, reverse=True)[:max(1, min(limite, MAX_POR_USUARIO))]

    def sin_leer(self, usuario_id) -> int:
        return sum(1 for n in self.repo.de_usuario(usuario_id) if not n.leida)

    def marcar_leida(self, usuario_id, notificacion_id) -> Notificacion:
        n = self.repo.obtener(usuario_id, notificacion_id)
        if n is None:
            raise NoEncontrada(notificacion_id)
        if not n.leida:
            n.leida = True
            self.repo.guardar(n)
        return n

    def marcar_todas(self, usuario_id) -> int:
        """Marca como leídas todas las del usuario y devuelve cuántas cambiaron."""
        pendientes = [n for n in self.repo.de_usuario(usuario_id) if not n.leida]
        for n in pendientes:
            n.leida = True
            self.repo.guardar(n)
        return len(pendientes)
