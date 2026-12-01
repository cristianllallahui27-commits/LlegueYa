"""Caché en memoria con vencimiento (TTL) y tope de entradas; el reloj se puede inyectar en las pruebas.

Segura entre hilos: los endpoints síncronos de FastAPI corren en un grupo de hilos.
"""
import threading
import time


class CacheTTL:
    def __init__(self, ttl=600.0, maximo=500, reloj=time.monotonic):
        self.ttl, self.maximo, self.reloj, self.datos = ttl, maximo, reloj, {}
        self._cerrojo = threading.Lock()

    def obtener(self, clave):
        with self._cerrojo:
            hallado = self.datos.get(clave)
            if hallado and hallado[0] > self.reloj():
                return hallado[1]
            self.datos.pop(clave, None)
            return None

    def guardar(self, clave, valor):
        with self._cerrojo:
            if clave not in self.datos:
                while self.datos and len(self.datos) >= self.maximo:
                    self.datos.pop(next(iter(self.datos)))
            self.datos[clave] = (self.reloj() + self.ttl, valor)
