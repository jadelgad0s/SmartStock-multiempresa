"""Las etiquetas y las altas de códigos respetan la empresa de la sesión."""
from io import StringIO
from django.core.cache import caches
from django.core.management import call_command
from django.test import TestCase, override_settings
from rest_framework.test import APIClient
from apps.core.empresa import usar_empresa
from apps.productos.models import CodigoBarra, Producto
from apps.usuarios.models import Rol, Usuario
from .models import Empresa


@override_settings(PASSWORD_HASHERS=['django.contrib.auth.hashers.MD5PasswordHasher'])
class EtiquetasPorEmpresaTests(TestCase):
    databases = {'central', 'ferreteria', 'repuestos'}

    def setUp(self):
        caches['accesos'].clear()

    @classmethod
    def setUpTestData(cls):
        call_command('registrar_empresas_prueba', stdout=StringIO())
        cls.empresas = [Empresa.objects.get(codigo=c) for c in ('la-fragua', 'punto-motor')]
        for empresa in cls.empresas:
            call_command('seed_empresa', empresa.codigo, sin_admin=True, stdout=StringIO())
            with usar_empresa(empresa):
                Usuario.objects.create_user(pk=90, email='admin@example.invalid', password='solo-pruebas', rol=Rol.objects.get(codigo='administrador'))
                Producto.objects.create(pk=10, sku='MISMO-SKU', nombre=empresa.nombre)

    def ingresar(self, empresa):
        c = APIClient(enforce_csrf_checks=True, HTTP_HOST=empresa.codigo + '.localhost')
        c.get('/')
        r = c.post('/api/v1/auth/login-web/', {'email': 'admin@example.invalid', 'password': 'solo-pruebas'}, format='json', HTTP_X_CSRFTOKEN=c.cookies['csrftoken'].value)
        self.assertEqual(r.status_code, 200, r.data)
        token = r.data['data']['access']
        c.credentials(HTTP_AUTHORIZATION='Bearer ' + token)
        return c, token

    def test_mismos_ids_y_sku_no_comparten_codigos_ni_tokens(self):
        a, token = self.ingresar(self.empresas[0])
        b, _ = self.ingresar(self.empresas[1])
        r = a.post('/api/v1/productos/10/codigo-interno/', {}, format='json')
        self.assertEqual(r.status_code, 200, r.data)
        ra = a.get('/api/v1/productos/etiquetas/?ids=10').data['data'][0]
        rb = b.get('/api/v1/productos/etiquetas/?ids=10').data['data'][0]
        self.assertEqual(ra['nombre'], self.empresas[0].nombre)
        self.assertEqual(rb['nombre'], self.empresas[1].nombre)
        self.assertEqual(len(ra['codigos_barra']), 1)
        self.assertEqual(rb['codigos_barra'], [])
        b.credentials(HTTP_AUTHORIZATION='Bearer ' + token)
        self.assertIn(b.get('/api/v1/productos/etiquetas/?ids=10').status_code, (401, 403))
        self.assertIn(b.post('/api/v1/productos/10/codigo-interno/', {}, format='json').status_code, (401, 403))
        with usar_empresa(self.empresas[1]):
            self.assertEqual(CodigoBarra.objects.count(), 0)
