"""Página HTML del simulador de Izipay (presentación). Sin estilos ni scripts en línea (CSP); todo texto va escapado."""
from html import escape

SIMBOLO = {'PEN': 'S/', 'USD': 'US$'}


def _pagina(titulo: str, cuerpo: str) -> str:
    return ('<!doctype html><html lang="es"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1">'
            '<meta name="robots" content="noindex">'
            f'<title>{escape(titulo)}</title><link rel="stylesheet" href="/css/pago-simulado.css"></head><body>{cuerpo}</body></html>')


def pagina_pago(orden, plan_nombre: str, accion: str = '/api/v1/pagos/simulador/decision') -> str:
    monto = f'{SIMBOLO.get(orden.moneda, escape(orden.moneda))} {orden.monto:.2f}'

    def decision(valor, clase, texto):
        return (f'<form method="post" action="{escape(accion, quote=True)}"><input type="hidden" name="orden" value="{escape(orden.id, quote=True)}">'
                f'<input type="hidden" name="decision" value="{valor}"><button class="{clase}" type="submit">{texto}</button></form>')
    return _pagina('Izipay — modo simulador', (
        '<main class="pago"><p class="pago-aviso">Izipay — modo simulador · no se cobra dinero</p>'
        f'<div class="pago-cuerpo"><h1>Pagar plan de LlegueYa</h1><p class="pago-plan">Plan {escape(plan_nombre)}</p>'
        f'<p class="pago-monto">{monto} <small>{escape(orden.moneda)}</small></p></div>'
        f'<div class="pago-acciones">{decision("aprobar", "aprobar", "Pagar (aprobar)")}{decision("rechazar", "rechazar", "Rechazar")}</div>'
        '<p class="pago-pie">Es una práctica del flujo de pago: no se usa ninguna tarjeta real.</p></main>'))


def pagina_error(mensaje: str) -> str:
    return _pagina('Izipay — modo simulador', f'<main class="pago"><p class="pago-aviso">Izipay — modo simulador · no se cobra dinero</p>'
                   f'<div class="pago-cuerpo"><h1>No se pudo mostrar el pago</h1><p class="pago-plan">{escape(mensaje)}</p></div></main>')
