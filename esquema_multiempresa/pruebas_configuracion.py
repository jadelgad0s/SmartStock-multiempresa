"""Carga real del .env único, precedencia y validación sin conectar a Neon."""
import importlib.util
import os
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from decouple import Config, RepositoryEnv
from django.conf import settings
from django.core.exceptions import ImproperlyConfigured
from django.test import SimpleTestCase


HOST = 'ep-super-art-b5mcjw76.c-7.us-east-2.aws.neon.tech'


def url(usuario='fixture'):
    return f'postgresql://{usuario}:clave-privada-de-fixture@{HOST}/smartstock_central?sslmode=require'


class ConfiguracionLocalTests(SimpleTestCase):
    def cargar(self, valor=None, entorno=None):
        with TemporaryDirectory() as carpeta:
            archivo = Path(carpeta) / '.env'
            archivo.write_text('SECRET_KEY=clave-aislada-de-prueba\n' + (
                f'SS_PRUEBAS_CENTRAL_URL={valor}\n' if valor is not None else ''
            ))
            lector = Config(RepositoryEnv(archivo))
            ruta = settings.BASE_DIR / 'local_settings.py'
            spec = importlib.util.spec_from_file_location('perfil_local_aislado', ruta)
            modulo = importlib.util.module_from_spec(spec)
            with patch.dict(os.environ, entorno or {}, clear=True), patch('decouple.config', lector):
                spec.loader.exec_module(modulo)
            return modulo

    def test_env_unico_configura_tres_bases_de_prueba_sin_abrirlas(self):
        perfil = self.cargar(url())
        for alias, nombre in (('central', 'smartstock_central'),
                              ('ferreteria', 'ferreteria_la_fragua'),
                              ('repuestos', 'repuestos_punto_motor')):
            self.assertEqual(perfil.DATABASES[alias]['NAME'], nombre)
            self.assertEqual(perfil.DATABASES[alias]['HOST'], HOST)
            self.assertEqual(perfil.DATABASES[alias]['OPTIONS']['sslmode'], 'require')
            self.assertEqual(perfil.DATABASES[alias]['OPTIONS']['options'],
                             '-c default_transaction_read_only=on')

    def test_variable_del_sistema_prevalece_sobre_env(self):
        perfil = self.cargar(url('archivo'), {'SS_PRUEBAS_CENTRAL_URL': url('entorno')})
        self.assertEqual(perfil.DATABASES['central']['USER'], 'entorno')

    def test_sin_variable_informa_el_archivo_unico(self):
        for valor in (None, ''):
            with self.subTest(valor=valor), self.assertRaisesMessage(
                ImproperlyConfigured, 'Configura SS_PRUEBAS_CENTRAL_URL en .env'
            ):
                self.cargar(valor)

    def test_conserva_validacion_de_destino_y_ssl_sin_mostrar_secretos(self):
        for valor in (url().replace(HOST, 'otro.neon.tech'),
                      url().replace('smartstock_central', 'otra_base'),
                      url().replace('sslmode=require', 'sslmode=disable'),
                      'postgresql://clave-privada-de-fixture@[invalid/base'):
            with self.subTest(valor=valor), self.assertRaises(ImproperlyConfigured) as error:
                self.cargar(valor)
            self.assertNotIn('clave-privada-de-fixture', str(error.exception))
            self.assertNotIn('postgresql://', str(error.exception))
