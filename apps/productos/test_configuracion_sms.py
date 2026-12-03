"""El control previo al despliegue nunca envía SMS ni revela valores privados."""
from io import StringIO
from unittest.mock import patch

from django.core.management import call_command, CommandError
from django.test import SimpleTestCase, override_settings

from .test_alertas_sms import AJUSTES, CLIENTE


@override_settings(**AJUSTES)
class ConfiguracionSMSTests(SimpleTestCase):
    def ejecutar(self):
        salida = StringIO()
        with patch(CLIENTE) as proveedor:
            call_command('verificar_configuracion_sms', stdout=salida)
        proveedor.assert_not_called()
        return salida.getvalue()

    @override_settings(BASES_EMPRESA=('ferreteria', 'repuestos'))
    def test_comprobacion_sin_bases_ni_red_explica_cuota_y_no_expone_secretos(self):
        salida = self.ejecutar()
        self.assertIn('20 intentos diarios por empresa', salida)
        self.assertIn('Destinatarios autorizados: 1', salida)
        self.assertIn('no es un límite de facturación', salida)
        for clave in ('TWILIO_ACCOUNT_SID', 'TWILIO_AUTH_TOKEN', 'TWILIO_FROM_NUMBER'):
            self.assertNotIn(AJUSTES[clave], salida)
        self.assertNotIn(AJUSTES['SMS_ALERTAS_DESTINATARIOS'][0], salida)

    @override_settings(BASES_EMPRESA=())
    def test_perfil_general_identifica_el_alcance_sin_exigir_contexto_empresa(self):
        self.assertIn('20 intentos diarios por instalación', self.ejecutar())

    def test_activo_con_credenciales_o_limites_invalidos_impide_continuar(self):
        for cambios in (
            {'TWILIO_AUTH_TOKEN': ''}, {'TWILIO_ACCOUNT_SID': 'secreto-no-valido'},
            {'TWILIO_FROM_NUMBER': ''}, {'SMS_ALERTAS_DESTINATARIOS': ['numero-privado-no-valido']},
            {'SMS_ALERTAS_LIMITE_DIARIO': 0}, {'SMS_ALERTAS_LIMITE_DIARIO': 1001},
            {'SMS_ALERTAS_TIMEOUT': 0}, {'SMS_ALERTAS_TIMEOUT': 6},
            {'TWILIO_PUBLIC_BASE_URL': 'https://usuario:credencial@ejemplo.invalid'},
        ):
            with self.subTest(claves=list(cambios)), override_settings(**cambios):
                with self.assertRaises(CommandError) as error, patch(CLIENTE) as proveedor:
                    call_command('verificar_configuracion_sms', stdout=StringIO())
                proveedor.assert_not_called()
                self.assertIn('SMS activos con configuración inválida', str(error.exception))
                for valor in cambios.values():
                    if isinstance(valor, str) and valor:
                        self.assertNotIn(valor, str(error.exception))
                self.assertNotIn('numero-privado-no-valido', str(error.exception))

    @override_settings(SMS_ALERTAS_ACTIVAS=False, TWILIO_AUTH_TOKEN='', SMS_ALERTAS_DESTINATARIOS=[])
    def test_pausado_permite_arrancar_sin_credenciales_de_twilio(self):
        self.assertIn('SMS pausados', self.ejecutar())
