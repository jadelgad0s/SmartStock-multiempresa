"""Límites en memoria: ventanas, IP, concurrencia y respuestas sin datos privados."""
from concurrent.futures import ThreadPoolExecutor
from types import SimpleNamespace
from unittest.mock import patch

from django.test import RequestFactory, SimpleTestCase, override_settings

from .limites_acceso import (
    LimitesAccesoMiddleware, cache_accesos, consumir, huella, ip_cliente,
)


class LimitesAccesoTests(SimpleTestCase):
    def setUp(self):
        cache_accesos().clear()
        self.factory = RequestFactory()
        self.middleware = LimitesAccesoMiddleware(lambda r: None)

    def peticion(self, nombre='login', datos=None, ip='192.0.2.10', path='/api/v1/auth/login/'):
        request = self.factory.post(path, datos or {'email': 'persona@example.invalid'},
                                    content_type='application/json', REMOTE_ADDR=ip)
        request.resolver_match = SimpleNamespace(url_name=nombre)
        return request

    def aplicar(self, request):
        return self.middleware.process_view(request, None, (), {})

    def test_limite_incluye_peticion_permitida_y_expira(self):
        with patch('apps.usuarios.limites_acceso.time.time', return_value=120):
            self.assertEqual(consumir('prueba', 'ip', 2, 60), 0)
            self.assertEqual(consumir('prueba', 'ip', 2, 60), 0)
            self.assertEqual(consumir('prueba', 'ip', 2, 60), 60)
        with patch('apps.usuarios.limites_acceso.time.time', return_value=180):
            self.assertEqual(consumir('prueba', 'ip', 2, 60), 0)

    def test_concurrencia_no_pierde_incrementos(self):
        with patch('apps.usuarios.limites_acceso.time.time', return_value=120):
            with ThreadPoolExecutor(max_workers=8) as pool:
                resultados = list(pool.map(lambda _: consumir('paralelo', 'ip', 5, 60), range(30)))
        self.assertEqual(resultados.count(0), 5)

    @override_settings(SS_AUTH_LIMITS={'login': (2, 60), 'login_identidad': (10, 300)})
    def test_api_y_web_comparten_limite_aunque_cambie_correo(self):
        for nombre, correo in (('login', 'a@x.invalid'), ('login_web', 'b@x.invalid')):
            self.assertIsNone(self.aplicar(self.peticion(nombre, {'email': correo})))
        respuesta = self.aplicar(self.peticion(datos={'email': 'c@x.invalid'}))
        self.assertEqual(respuesta.status_code, 429)
        self.assertGreater(int(respuesta['Retry-After']), 0)
        self.assertEqual(respuesta['Cache-Control'], 'no-store')
        self.assertNotIn('c@x.invalid', respuesta.content.decode())

    @override_settings(SS_AUTH_LIMITS={'login': (20, 60), 'login_identidad': (1, 300)})
    def test_normalizacion_correo_e_ip_independiente(self):
        self.assertIsNone(self.aplicar(self.peticion(datos={'email': ' Usuario@Example.Invalid '})))
        self.assertEqual(self.aplicar(self.peticion(datos={'email': 'usuario@example.invalid'})).status_code, 429)
        self.assertIsNone(self.aplicar(self.peticion(datos={'email': 'usuario@example.invalid'}, ip='192.0.2.11')))

    @override_settings(SS_AUTH_LIMITS={'recuperacion': (1, 900)})
    def test_recuperacion_devuelve_html_con_espera(self):
        request = self.peticion('recuperar_clave', path='/recuperar-clave/')
        self.assertIsNone(self.aplicar(request))
        respuesta = self.aplicar(request)
        self.assertEqual(respuesta.status_code, 429)
        self.assertIn('text/html', respuesta['Content-Type'])
        self.assertContains(respuesta, 'Espera antes de continuar', status_code=429)
        self.assertNotContains(respuesta, 'persona@example.invalid', status_code=429)

    @override_settings(SS_AUTH_LIMITS={'refresh': (1, 60), 'restablecer': (1, 900)})
    def test_refresh_cambio_y_restablecimiento_tienen_limite(self):
        for ruta in ('token_refresh', 'establecer_nueva_clave', 'cambiar_password'):
            cache_accesos().clear()
            self.assertIsNone(self.aplicar(self.peticion(ruta)))
            self.assertEqual(self.aplicar(self.peticion(ruta)).status_code, 429)

    def test_get_y_rutas_ordinarias_no_consumen_limites(self):
        r = self.factory.get('/recuperar-clave/')
        r.resolver_match = SimpleNamespace(url_name='recuperar_clave')
        for _ in range(25):
            self.assertIsNone(self.aplicar(r))
            self.assertIsNone(self.aplicar(self.peticion('estado_sesion')))

    def test_json_invalido_no_salta_limite_por_ip(self):
        with override_settings(SS_AUTH_LIMITS={'login': (1, 60), 'login_identidad': (1, 60)}):
            r = self.peticion()
            r._body = b'{malformado'
            self.assertIsNone(self.aplicar(r))
            self.assertEqual(self.aplicar(r).status_code, 429)

    @override_settings(SS_AUTH_TRUSTED_PROXY_COUNT=0)
    def test_local_ignora_forwarded_y_cf_no_confiables(self):
        r = self.peticion()
        r.META.update(HTTP_X_FORWARDED_FOR='198.51.100.1', HTTP_CF_CONNECTING_IP='198.51.100.2')
        self.assertEqual(ip_cliente(r), '192.0.2.10')

    @override_settings(SS_AUTH_TRUSTED_PROXY_COUNT=1)
    def test_proxy_toma_derecha_y_no_ip_falsa_antepuesta(self):
        r = self.peticion()
        for falsa in ('198.51.100.1', '198.51.100.2'):
            r.META['HTTP_X_FORWARDED_FOR'] = f'{falsa}, 203.0.113.20'
            self.assertEqual(ip_cliente(r), '203.0.113.20')
        r.META['HTTP_X_FORWARDED_FOR'] = 'valor-invalido'
        self.assertEqual(ip_cliente(r), 'desconocida')

    def test_ipv6_y_mapeo_ipv4_canonicos(self):
        r = self.peticion(ip='::ffff:192.0.2.10')
        self.assertEqual(ip_cliente(r), '192.0.2.10')
        r.META['REMOTE_ADDR'] = '2001:0DB8:0000::1'
        self.assertEqual(ip_cliente(r), '2001:db8::1')

    def test_huella_no_contiene_email_y_no_es_sha_sin_clave(self):
        self.assertEqual(len(huella('persona@example.invalid')), 64)
        self.assertNotIn('persona', huella('persona@example.invalid'))
        with override_settings(SECRET_KEY='otra-clave-para-ensayo'):
            otra = huella('persona@example.invalid')
        self.assertNotEqual(otra, huella('persona@example.invalid'))
