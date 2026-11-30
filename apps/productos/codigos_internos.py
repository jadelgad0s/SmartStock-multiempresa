"""Identificadores internos CODE128; no son códigos comerciales GS1/EAN."""
from uuid import uuid4

from django.db import IntegrityError

from apps.core.empresa import transaccion_operativa
from .models import CodigoBarra


def asegurar_codigo_interno(producto):
    """El llamador bloquea el producto dentro de su transacción de empresa.

    Repetir una solicitud conserva todos los códigos existentes y su principal.
    La restricción única de la BD resuelve posibles colisiones entre productos.
    """
    existentes = producto.codigos_barra.order_by('-es_principal', 'id')
    if existentes.exists():
        return existentes.first(), False
    for intento in range(5):
        try:
            with transaccion_operativa():
                return CodigoBarra.objects.create(
                    producto=producto, codigo='SS-' + uuid4().hex[:12].upper(),
                    tipo='BARRA', es_principal=True,
                ), True
        except IntegrityError:
            if intento == 4:
                raise
