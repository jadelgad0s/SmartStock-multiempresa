"""La cuota SMS corresponde a cada base empresarial, con proveedor simulado."""
from io import StringIO
from types import SimpleNamespace
from unittest.mock import patch

from django.core.management import call_command
from django.test import TestCase, override_settings

from apps.core.empresa import usar_empresa
from apps.productos.alertas_sms import enviar_alerta_sms, evaluar_alerta_sms
from apps.productos.models import Bodega, EnvioAlertaSMS, LimiteDiarioSMS, Producto, StockBodega, StockMinimo
from apps.productos.test_alertas_sms import AJUSTES, CLIENTE
from .models import Empresa


@override_settings(**{**AJUSTES, 'SMS_ALERTAS_LIMITE_DIARIO': 1,
                     'SMS_ORIGEN_POR_EMPRESA': True, 'DOMINIO_EMPRESAS': 'smartstockchile.cl'})
class ConsumoSMSEmpresasTests(TestCase):
    databases = {'central', 'ferreteria', 'repuestos'}

    @classmethod
    def setUpTestData(cls):
        call_command('registrar_empresas_prueba', stdout=StringIO())

    def test_cada_empresa_agota_su_cuota_sin_duplicar_ni_consumir_la_de_otra(self):
        with patch(CLIENTE) as proveedor:
            proveedor.return_value.messages.create.side_effect = [
                SimpleNamespace(sid='SM' + str(i) * 32, status='queued', error_code=None)
                for i in (1, 2)
            ]
            for empresa in Empresa.objects.all().order_by('alias_bd'):
                with self.subTest(empresa=empresa.alias_bd), usar_empresa(empresa):
                    bodega = Bodega.objects.create(nombre='Central')
                    for codigo in ('UNO', 'DOS'):
                        producto = Producto.objects.create(sku=codigo, nombre='Producto')
                        StockBodega.objects.create(producto=producto, bodega=bodega, cantidad_total=1)
                        StockMinimo.objects.create(producto=producto, bodega=bodega, cantidad_minima=2)
                        evaluar_alerta_sms(producto, bodega)
                    self.assertEqual(LimiteDiarioSMS.objects.count(), 0)
                    for envio in EnvioAlertaSMS.objects.all().order_by('fecha_creacion'):
                        enviar_alerta_sms(envio.pk)
                        enviar_alerta_sms(envio.pk)
                    self.assertEqual(LimiteDiarioSMS.objects.get().intentos, 1)
                    self.assertEqual(EnvioAlertaSMS.objects.filter(estado='ACEPTADO').count(), 1)
                    self.assertEqual(EnvioAlertaSMS.objects.filter(estado='PENDIENTE', intentos=0).count(), 1)
            self.assertEqual(proveedor.return_value.messages.create.call_count, 2)
