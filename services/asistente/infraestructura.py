"""Adaptador de Willaq Uma hacia Google Gemini (API REST generateContent).

Implementa el puerto `Redactor` del dominio. Solo reescribe el texto con los hechos que el motor
de reglas ya eligió. La clave viaja en la cabecera `x-goog-api-key` (nunca en la URL) y no se
registra nada de la pregunta, de la respuesta ni de la clave: los errores son genéricos.
Cualquier fallo devuelve None y el asistente usa sus propios párrafos.
"""
import json
import logging
import os
import re
from pathlib import Path
from typing import Optional

import httpx

from .dominio import instrucciones_sistema
from .textos import IDIOMA_POR_DEFECTO

registro = logging.getLogger('llegueya.asistente')

# Modelo Flash estable (https://ai.google.dev/gemini-api/docs/models, verificado el 01/12/2026).
MODELO_POR_DEFECTO = 'gemini-3.6-flash'
URL_BASE = 'https://generativelanguage.googleapis.com/v1beta/models'


class RedactorGemini:
    def __init__(self, clave: str, modelo: str = MODELO_POR_DEFECTO, http: Optional[httpx.Client] = None,
                 timeout: float = 8.0):
        self._clave = clave
        self.modelo = modelo or MODELO_POR_DEFECTO
        self._timeout = timeout
        self._http = http or httpx.Client(timeout=timeout)

    def redactar(self, pregunta: str, hechos: dict, idioma: str = IDIOMA_POR_DEFECTO) -> Optional[str]:
        # La pregunta es un dato delimitado; se quitan los signos < > para que no pueda cerrar el bloque.
        dato = re.sub(r'[<>]', ' ', pregunta or '')
        # Los hechos incluyen textos escritos por dueños de negocios: se escapan < y > para que no rompan los delimitadores.
        datos = json.dumps(hechos, ensure_ascii=False).replace('<', '\\u003c').replace('>', '\\u003e')
        contenido = f'<pregunta>\n{dato}\n</pregunta>\n<hechos>\n{datos}\n</hechos>'
        cuerpo = {
            'system_instruction': {'parts': [{'text': instrucciones_sistema(idioma)}]},
            'contents': [{'role': 'user', 'parts': [{'text': contenido}]}],
            # Gemini 3.x ignora temperature; maxOutputTokens incluye el razonamiento, por eso se deja margen.
            'generationConfig': {'maxOutputTokens': 2048, 'thinkingConfig': {'thinkingLevel': 'low'}},
        }
        try:
            r = self._http.post(f'{URL_BASE}/{self.modelo}:generateContent', json=cuerpo, timeout=self._timeout,
                                headers={'x-goog-api-key': self._clave, 'content-type': 'application/json'})
            if r.status_code != 200:
                registro.warning('Gemini no disponible (HTTP %s); se usan las reglas.', r.status_code)
                return None
            candidato = (r.json().get('candidates') or [None])[0] or {}
            if candidato.get('finishReason') != 'STOP':   # MAX_TOKENS, SAFETY, RECITATION…: texto parcial, no se usa
                registro.warning('Gemini no terminó la respuesta; se usan las reglas.')
                return None
            partes = (candidato.get('content') or {}).get('parts') or []
            texto = ''.join(p.get('text', '') for p in partes if isinstance(p, dict) and not p.get('thought')).strip()
            return texto or None
        except Exception as e:  # red, tiempo agotado, JSON inválido: nunca se propaga al usuario
            registro.warning('Gemini no disponible (%s); se usan las reglas.', type(e).__name__)
            return None


def leer_clave(entorno=os.environ) -> str:
    clave = (entorno.get('GEMINI_API_KEY') or '').strip()
    archivo = (entorno.get('GEMINI_API_KEY_FILE') or '').strip()
    if not clave and archivo:
        try:
            clave = Path(archivo).read_text(encoding='utf-8').strip()
        except OSError:
            registro.warning('No se pudo leer el archivo de la clave de Gemini; se usan las reglas.')
    return clave


def crear_redactor(entorno=os.environ) -> Optional[RedactorGemini]:
    """Sin clave no hay IA: Willaq Uma sigue respondiendo con su motor de reglas."""
    clave = leer_clave(entorno)
    return RedactorGemini(clave, (entorno.get('GEMINI_MODEL') or '').strip() or MODELO_POR_DEFECTO) if clave else None
