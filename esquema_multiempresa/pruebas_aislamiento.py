"""Fronteras de empresa/rol con datos y credenciales exclusivamente ficticios."""
from datetime import timedelta
from tempfile import TemporaryDirectory
from unittest.mock import patch
from django.core.cache import caches
from django.core.files.base import ContentFile
from django.core.files.storage import default_storage
from django.test import TestCase, override_settings
from django.utils import timezone
from rest_framework.test import APIClient
from apps.core.empresa import usar_empresa
from apps.productos.models import Producto
from apps.usuarios.models import Rol, Usuario
from . import pruebas_soporte as soporte
from .models import AccesoSoporte, AtencionSoporte


@override_settings(PASSWORD_HASHERS=['django.contrib.auth.hashers.MD5PasswordHasher'])
class FronterasAccesoTests(TestCase):
    databases = {'central', 'ferreteria', 'repuestos'}
    clave = soporte.PermisosSoporteTests.clave

    @classmethod
    def setUpTestData(cls):
        soporte.PermisosSoporteTests.setUpTestData.__func__(cls)
        for empresa in (cls.fragua, cls.motor):
            with usar_empresa(empresa):
                Usuario.objects.create_user(pk=95, email='encargado@example.invalid', password=cls.clave,
                    rol=Rol.objects.get(codigo='encargado_bodega'))
                Usuario.objects.create_user(pk=96, email='sin-rol@example.invalid', password=cls.clave)
        with usar_empresa(cls.motor):
            Producto.objects.create(pk=20, sku='SOLO-MOTOR', nombre='Exclusivo de Punto Motor')

    def setUp(self):
        caches['accesos'].clear()
        self.directorio = TemporaryDirectory()
        self.addCleanup(self.directorio.cleanup)
        opciones = override_settings(MEDIA_ROOT=self.directorio.name)
        opciones.enable()
        self.addCleanup(opciones.disable)
        for empresa in (self.fragua, self.motor):
            with usar_empresa(empresa):
                for nombre, contenido in (('productos/ficha.png', 'imagen-'), ('reportes/ficha.csv', 'reporte-'),
                                           ('sin-clasificar.txt', 'privado-')):
                    default_storage.save(nombre, ContentFile((contenido + empresa.codigo).encode()))

    def web(self, empresa, pk=90):
        c = APIClient(HTTP_HOST=empresa.codigo + '.localhost')
        with usar_empresa(empresa):
            c.force_login(Usuario.objects.get(pk=pk))
        c.get('/')
        return c

    def api(self, empresa, pk=90):
        with usar_empresa(empresa):
            email = Usuario.objects.get(pk=pk).email
        c = APIClient(HTTP_HOST=empresa.codigo + '.localhost')
        r = c.post('/api/v1/auth/login/', {'email': email, 'password': self.clave}, format='json')
        self.assertEqual(r.status_code, 200, r.content)
        c.credentials(HTTP_AUTHORIZATION='Bearer ' + r.data['data']['access'])
        return c

    def cuerpo(self, r):
        if not r.streaming:
            return r.content
        try:
            return b''.join(r.streaming_content)
        finally:
            r.close()

    def test_mismo_archivo_no_cambia_empresa_por_parametros(self):
        for empresa in (self.fragua, self.motor):
            r = self.web(empresa, 91).get('/media/productos/ficha.png?empresa=otra&alias_bd=central&database=repuestos')
            self.assertEqual(r.status_code, 200)
            self.assertEqual(self.cuerpo(r), ('imagen-' + empresa.codigo).encode())
            self.assertIn('no-store', r['Cache-Control'])

    def test_archivo_rechaza_cookie_ajena_y_anonimo(self):
        c = self.web(self.fragua)
        r = c.get('/media/productos/ficha.png', HTTP_HOST='punto-motor.localhost')
        self.assertIn(r.status_code, (302, 401, 403))
        self.assertNotIn(b'imagen-punto-motor', self.cuerpo(r))
        self.assertEqual(APIClient(HTTP_HOST='la-fragua.localhost').get('/media/productos/ficha.png').status_code, 302)

    def test_archivo_cuenta_deshabilitada_con_cookie_vigente(self):
        c = self.web(self.fragua, 91)
        self.assertEqual(c.get('/media/productos/ficha.png').status_code, 200)
        Usuario.objects.using('ferreteria').filter(pk=91).update(activo=False)
        self.assertEqual(c.get('/media/productos/ficha.png').status_code, 403)

    def test_archivo_rol_deshabilitado_o_ausente(self):
        c = self.web(self.fragua, 91)
        Rol.objects.using('ferreteria').filter(codigo='operador').update(activo=False)
        self.assertEqual(c.get('/media/productos/ficha.png').status_code, 403)
        self.assertEqual(self.web(self.fragua, 96).get('/media/productos/ficha.png').status_code, 403)

    def test_retirar_permiso_catalogo_bloquea_antes_de_storage(self):
        c = self.web(self.fragua, 91)
        with usar_empresa(self.fragua):
            rol = Rol.objects.get(codigo='operador')
            rol.permisos.remove(rol.permisos.get(codigo='ver_producto'))
        with patch('esquema_multiempresa.urls.default_storage.open') as abrir:
            self.assertEqual(c.get('/media/productos/ficha.png').status_code, 403)
            abrir.assert_not_called()

    def test_archivo_reporte_exige_lectura_y_exportacion(self):
        for pk in (91, 95):
            c = self.web(self.fragua, pk)
            self.assertEqual(c.get('/media/reportes/ficha.csv').status_code, 403)
            self.assertEqual(c.head('/media/reportes/ficha.csv').status_code, 403)
        r = self.web(self.fragua).get('/media/reportes/ficha.csv')
        self.assertEqual(r.status_code, 200)
        self.assertEqual(self.cuerpo(r), b'reporte-la-fragua')
        self.assertIn('attachment', r['Content-Disposition'])

    def test_permiso_extra_exportar_no_sustituye_permiso_de_lectura(self):
        c = self.web(self.fragua, 95)
        with usar_empresa(self.fragua):
            from apps.usuarios.models import Permiso
            rol = Rol.objects.get(codigo='encargado_bodega')
            rol.permisos.add(Permiso.objects.get(codigo='exportar_reportes'))
        r = c.get('/media/reportes/ficha.csv')
        self.assertEqual(r.status_code, 200)
        self.cuerpo(r)
        with usar_empresa(self.fragua):
            rol.permisos.remove(Permiso.objects.get(codigo='ver_reportes'))
        self.assertEqual(c.get('/media/reportes/ficha.csv').status_code, 403)

    def test_traversal_y_ruta_sin_clasificar_se_rechazan(self):
        c = self.web(self.fragua, 91)
        for ruta in ('productos/../reportes/ficha.csv', 'productos/%2e%2e/reportes/ficha.csv',
                     'productos/..\\reportes/ficha.csv'):
            self.assertEqual(c.get('/media/' + ruta).status_code, 404, ruta)
        self.assertEqual(self.web(self.fragua).get('/media/sin-clasificar.txt').status_code, 404)

    def test_roles_no_exportan_reportes_por_api(self):
        for empresa in (self.fragua, self.motor):
            for pk in (91, 95):
                c = self.api(empresa, pk)
                r = c.get('/api/v1/reportes/consulta/?informe=existencias&bodega=1')
                self.assertEqual(r.status_code, 200 if pk == 95 else 403)
                for ruta in ('exportar', 'imprimir'):
                    self.assertEqual(c.get(f'/api/v1/reportes/{ruta}/?informe=existencias&bodega=1').status_code, 403)

    def test_consulta_csv_y_documento_usan_empresa_del_host(self):
        for empresa, ajena in ((self.fragua, self.motor), (self.motor, self.fragua)):
            c = self.api(empresa)
            for ruta in ('consulta', 'exportar', 'imprimir'):
                r = c.get(f'/api/v1/reportes/{ruta}/', {'informe': 'existencias', 'bodega': 1,
                    'empresa': ajena.codigo, 'alias_bd': ajena.alias_bd, 'database': ajena.alias_bd})
                self.assertEqual(r.status_code, 200, ruta)
                contenido = self.cuerpo(r).decode('utf-8-sig')
                self.assertIn(empresa.nombre, contenido)
                self.assertNotIn(ajena.nombre, contenido)

    def test_token_y_objeto_ajenos_no_entran_a_reportes(self):
        c = self.api(self.fragua)
        self.assertEqual(c.get('/api/v1/reportes/consulta/?informe=existencias&bodega=1',
                              HTTP_HOST='punto-motor.localhost').status_code, 401)
        r = c.get('/api/v1/reportes/consulta/?informe=kardex&bodega=1&producto=20')
        self.assertIn(r.status_code, (400, 404))
        self.assertNotIn(b'Exclusivo de Punto Motor', self.cuerpo(r))

    def test_retirar_permiso_y_rol_afecta_reportes_sin_reiniciar_sesion(self):
        c = self.api(self.fragua, 95)
        self.assertEqual(c.get('/api/v1/reportes/consulta/?informe=existencias&bodega=1').status_code, 200)
        with usar_empresa(self.fragua):
            rol = Rol.objects.get(codigo='encargado_bodega')
            rol.permisos.remove(rol.permisos.get(codigo='ver_reportes'))
        self.assertEqual(c.get('/api/v1/reportes/consulta/?informe=existencias&bodega=1').status_code, 403)
        Rol.objects.using('ferreteria').filter(codigo='encargado_bodega').update(activo=False)
        self.assertEqual(c.get('/api/v1/reportes/opciones/').status_code, 403)

    def autorizado(self, alcances=None):
        atencion = AtencionSoporte.objects.using('central').create(empresa=self.fragua,
            tecnico=self.plataforma, asunto='Validación aislada', motivo='Datos ficticios de comprobación')
        ahora = timezone.now()
        acceso = AccesoSoporte.objects.using('central').create(atencion=atencion, tecnico=self.plataforma,
            alcances=alcances or ['reportes', 'exportar'], minutos=30, estado='aprobado', motivo=atencion.motivo,
            decidido_en=ahora, expira_en=ahora + timedelta(minutes=30), aprobador_id=90)
        c = APIClient(HTTP_HOST='localhost')
        c.force_login(self.plataforma)
        return c, acceso

    def consultar_soporte(self, c, acceso, formato=None, **cambios):
        datos = {'empresa': self.fragua.codigo, 'atencion': str(acceso.atencion_id),
                 'informe': 'existencias', 'bodega': 1, **cambios}
        if formato:
            datos['exportar'] = formato
        return c.get('/sistema/reportes/', datos)

    def test_soporte_revocado_no_reutiliza_urls_de_consulta_o_exportacion(self):
        c, acceso = self.autorizado()
        for formato in (None, 'csv', 'pdf'):
            r = self.consultar_soporte(c, acceso, formato)
            self.assertEqual(r.status_code, 200)
            self.cuerpo(r)
        AccesoSoporte.objects.using('central').filter(pk=acceso.pk).update(estado='revocado')
        for formato in (None, 'csv', 'pdf'):
            self.assertEqual(self.consultar_soporte(c, acceso, formato).status_code, 403)

    def test_soporte_vencido_cerrado_o_reasignado_no_exporta(self):
        for cambio in ('vencido', 'cerrado', 'reasignado'):
            c, acceso = self.autorizado()
            if cambio == 'vencido':
                AccesoSoporte.objects.using('central').filter(pk=acceso.pk).update(
                    decidido_en=timezone.now() - timedelta(hours=1), expira_en=timezone.now() - timedelta(seconds=1))
            else:
                AtencionSoporte.objects.using('central').filter(pk=acceso.atencion_id).update(
                    **({'estado': 'cerrada'} if cambio == 'cerrado' else {'tecnico': self.soporte}))
            self.assertIn(self.consultar_soporte(c, acceso, 'csv').status_code, (403, 404))

    def test_soporte_no_amplia_alcances_ni_cambia_empresa_por_url(self):
        c, acceso = self.autorizado(alcances=['reportes'])
        self.assertEqual(self.consultar_soporte(c, acceso).status_code, 200)
        self.assertEqual(self.consultar_soporte(c, acceso, 'csv', alcances='exportar').status_code, 403)
        self.assertIn(self.consultar_soporte(c, acceso, empresa=self.motor.codigo).status_code, (403, 404))
        otra = AtencionSoporte.objects.using('central').create(empresa=self.motor, tecnico=self.soporte,
            asunto='Atención ajena', motivo='Validación aislada')
        self.assertEqual(self.consultar_soporte(c, acceso, atencion=str(otra.pk)).status_code, 403)
        self.assertEqual(c.get('/media/productos/ficha.png', {'empresa': self.fragua.codigo,
                         'atencion': str(acceso.atencion_id)}).status_code, 404)
