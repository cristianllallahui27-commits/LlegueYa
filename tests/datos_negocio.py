"""RUC reales y públicos de empresas grandes (dígito verificador válido) y ubicación en Huamanga, para las pruebas."""
RUCS = ['20100113610', '20100055237', '20100047218', '20100053455', '20100017491', '20100128218', '20100128056',
        '20109072177', '20131312955', '20100030595']
HUAMANGA = {'direccion': 'Jr. 28 de Julio 100, Huamanga', 'lat': -13.1588, 'lon': -74.2239}


def ubic(i=0):
    """Datos obligatorios de identidad y ubicación de un negocio (el índice da un RUC distinto)."""
    return {'ruc': RUCS[i], **HUAMANGA}

# Persona natural (prefijo 10): los dígitos 3 a 10 son el DNI, por eso el público la ve enmascarada. Ficticio, con dígito válido.
RUC_NATURAL = '10123456781'
