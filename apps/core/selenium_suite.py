"""Pruebas web de SmartStock con Chrome y una base de datos de prueba SQLite.

Ejecutar con Selenium instalado y los ajustes aislados de Django:
python manage.py test apps.core.selenium_suite --settings=config.settings.testing

Define SMARTSTOCK_SELENIUM_VISIBLE=1 para abrir Chrome y ver las acciones.
"""

import atexit
from io import StringIO
from os import getenv
from pathlib import Path
from tempfile import TemporaryDirectory
from time import sleep
from urllib.parse import urlsplit

from django.conf import settings
from django.contrib.staticfiles.testing import StaticLiveServerTestCase
from django.core.management import call_command
from selenium import webdriver
from selenium.webdriver.common.by import By
from selenium.webdriver.common.keys import Keys
from selenium.webdriver.support import expected_conditions as EC
from selenium.webdriver.support.ui import Select, WebDriverWait

from apps.productos.models import Bodega, DetalleMovimiento, Movimiento, Producto, StockBodega
from apps.usuarios.models import Rol, Usuario


if (settings.SETTINGS_MODULE != 'config.settings.testing'
        or settings.DATABASES['default']['ENGINE'] != 'django.db.backends.sqlite3'
        or settings.DATABASES['default']['NAME'] != ':memory:'):
    raise RuntimeError('Ejecuta Selenium con config.settings.testing y SS_TEST_POSTGRES desactivado.')


# LiveServer comparte la conexión SQLite en memoria entre el hilo de prueba
# y las peticiones del navegador. Un archivo temporal permite conexiones
# independientes para las lecturas de historial, bodegas y notificaciones.
_datos_selenium = TemporaryDirectory(prefix='smartstock-selenium-')
atexit.register(_datos_selenium.cleanup)
settings.DATABASES['default'].setdefault('TEST', {})['NAME'] = str(Path(_datos_selenium.name) / 'pruebas.sqlite3')


class SmartStockSeleniumTests(StaticLiveServerTestCase):
    clave = 'Solo-Pruebas-Selenium-42!'

    def setUp(self):
        call_command('seed', sin_admin=True, stdout=StringIO())
        self.modo_visible = getenv('SMARTSTOCK_SELENIUM_VISIBLE') == '1'
        opciones = webdriver.ChromeOptions()
        if not self.modo_visible:
            opciones.add_argument('--headless=new')
        opciones.add_argument('--window-size=1440,1000')
        self.navegador = webdriver.Chrome(options=opciones)
        self.addCleanup(self.navegador.quit)
        self.addCleanup(self.pausa_demostracion)
        self.navegador.set_page_load_timeout(30)
        self.espera = WebDriverWait(self.navegador, 15)

    def pausa_demostracion(self):
        if self.modo_visible:
            sleep(2)

    def iniciar_sesion(self, codigo_rol, clave_incorrecta=False):
        usuario = Usuario.objects.create_user(
            email=f'{codigo_rol}@selenium.test', password=self.clave,
            nombres='Cuenta', apellidos='de prueba', rol=Rol.objects.get(codigo=codigo_rol),
        )
        self.navegador.get(self.live_server_url + '/')
        self.navegador.find_element(By.ID, 'email').send_keys(usuario.email)
        self.navegador.find_element(By.ID, 'password').send_keys(
            'Contraseña incorrecta' if clave_incorrecta else self.clave,
        )
        self.clic('login-submit')
        return usuario

    def clic(self, control):
        self.pausa_demostracion()
        self.espera.until(EC.element_to_be_clickable((By.ID, control))).click()

    def clic_en(self, selector):
        """Clic real después de centrar y comprobar que no haya una capa encima."""
        control = self.espera.until(EC.element_to_be_clickable((By.CSS_SELECTOR, selector)))
        self.navegador.execute_script("arguments[0].scrollIntoView({block:'center', behavior:'instant'});", control)
        self.espera.until(lambda _: self.navegador.execute_script("""
            const e = arguments[0], r = e.getBoundingClientRect();
            const hit = document.elementFromPoint(r.left + r.width / 2, r.top + r.height / 2);
            return hit === e || e.contains(hit);
        """, control))
        control.click()

    def esperar_modulo(self, ruta):
        # El catálogo conserva los filtros en la URL al terminar de cargar.
        self.espera.until(lambda _: urlsplit(self.navegador.current_url).path == ruta
                          and urlsplit(self.navegador.current_url).netloc == urlsplit(self.live_server_url).netloc)
        self.espera.until(EC.visibility_of_element_located((
            By.CSS_SELECTOR, '.ss-app-layout[data-ss-autorizado]',
        )))
        self.espera.until(EC.invisibility_of_element_located((
            By.CSS_SELECTOR, '#ss-carga.ss-bienvenida[open]',
        )))
        self.pausa_demostracion()

    def preparar_stock(self):
        producto = Producto.objects.create(sku='BEB-TEST', nombre='Bebida de prueba')
        bodega = Bodega.objects.create(nombre='Bodega Selenium')
        return StockBodega.objects.create(producto=producto, bodega=bodega, cantidad_total=10)

    def abrir_movimiento(self, sku, tipo, cantidad):
        # La pantalla permite reintentar una lectura de bodegas fallida.
        # Esperamos ese estado o la carga correcta antes de utilizar el escáner.
        self.espera.until(lambda navegador:
            navegador.find_element(By.ID, 'inputEscaner').is_enabled()
            or navegador.find_element(By.ID, 'reintentarBodegasMovimiento').is_displayed())
        if self.navegador.find_element(By.ID, 'reintentarBodegasMovimiento').is_displayed():
            self.clic('reintentarBodegasMovimiento')
        escaner = self.espera.until(EC.element_to_be_clickable((By.ID, 'inputEscaner')))
        escaner.send_keys(sku, Keys.ENTER)
        self.espera.until(EC.visibility_of_element_located((By.ID, 'modalAccionMovimiento')))
        self.assertEqual(self.navegador.find_element(By.ID, 'movSkuProducto').text, f'SKU: {sku}')
        Select(self.navegador.find_element(By.ID, 'movTipo')).select_by_value(tipo)
        campo = self.navegador.find_element(By.ID, 'movCantidad')
        campo.clear()
        campo.send_keys(str(cantidad))

    def test_administrador_ingresa_al_dashboard_y_cierra_sesion(self):
        self.iniciar_sesion('administrador')
        self.esperar_modulo('/dashboard/')
        self.clic('btn-logout')
        self.espera.until(EC.url_to_be(self.live_server_url + '/'))
        self.navegador.get(self.live_server_url + '/dashboard/')
        self.espera.until(EC.visibility_of_element_located((By.ID, 'login-form')))

    def test_encargado_ingresa_al_inicio_de_bodega(self):
        self.iniciar_sesion('encargado_bodega')
        self.esperar_modulo('/inicio-bodega/')
        self.assertEqual(self.navegador.find_element(By.ID, 'tituloInicioBodega').text, 'Inicio de bodega')

    def test_operador_no_accede_a_usuarios(self):
        self.iniciar_sesion('operador')
        self.esperar_modulo('/movimientos/')
        self.assertFalse(self.navegador.find_element(By.ID, 'menu-usuarios').is_displayed())
        self.navegador.get(self.live_server_url + '/usuarios/')
        self.esperar_modulo('/movimientos/')

    def test_login_rechaza_una_contrasena_incorrecta(self):
        self.iniciar_sesion('administrador', clave_incorrecta=True)
        aviso = self.espera.until(EC.visibility_of_element_located((By.ID, 'alert-box')))
        self.assertIn('No pudimos iniciar sesión', aviso.text)
        self.assertEqual(self.navegador.current_url, self.live_server_url + '/')

    def test_catalogo_filtra_por_sku_y_limpia_la_busqueda(self):
        Producto.objects.create(sku='TAL-TEST', nombre='Taladro de prueba')
        Producto.objects.create(sku='MAR-TEST', nombre='Martillo de prueba')
        self.iniciar_sesion('administrador')
        self.esperar_modulo('/dashboard/')
        self.navegador.get(self.live_server_url + '/productos/')
        self.esperar_modulo('/productos/')
        self.espera.until(EC.text_to_be_present_in_element((By.ID, 'totalProductos'), '2 productos en total'))
        self.navegador.find_element(By.ID, 'buscadorProductos').send_keys('TAL-TEST')
        self.espera.until(EC.text_to_be_present_in_element((By.ID, 'totalProductos'), '1 resultados'))
        celdas_sku = self.navegador.find_elements(By.CSS_SELECTOR, '#listaProductos .ss-product-sku')
        self.assertEqual([celda.text for celda in celdas_sku], ['TAL-TEST'])
        self.clic('limpiarFiltrosProductos')
        self.espera.until(EC.text_to_be_present_in_element((By.ID, 'totalProductos'), '2 productos en total'))
        self.assertEqual(self.navegador.find_element(By.ID, 'buscadorProductos').get_property('value'), '')

    def test_entrada_y_salida_actualizan_stock_e_historial(self):
        stock = self.preparar_stock()
        usuario = self.iniciar_sesion('operador')
        self.esperar_modulo('/movimientos/')

        for tipo, cantidad, saldo in (('ENTRADA', 24, 34), ('SALIDA', 3, 31)):
            with self.subTest(tipo=tipo):
                self.abrir_movimiento(stock.producto.sku, tipo, cantidad)
                self.espera.until(EC.text_to_be_present_in_element((By.ID, 'movResumenConfirmacion'), f'{saldo} unidades'))
                self.clic('confirmarMovimiento')
                self.espera.until(EC.invisibility_of_element_located((By.ID, 'modalAccionMovimiento')))
                self.espera.until(lambda navegador: any(
                    fila.find_element(By.CSS_SELECTOR, '.ss-mov-type').text == tipo.capitalize()
                    and fila.find_element(By.CSS_SELECTOR, '.ss-mov-quantity').text == f'{cantidad} unidades'
                    for fila in navegador.find_elements(By.CSS_SELECTOR, '#listaMovimientos .ss-mov-row')
                ))
                stock.refresh_from_db()
                self.assertEqual(stock.cantidad_total, saldo)
                self.pausa_demostracion()

        movimientos = DetalleMovimiento.objects.filter(
            producto=stock.producto, movimiento__usuario=usuario, movimiento__bodega=stock.bodega,
        ).order_by('pk').values_list('movimiento__tipo__nombre', 'cantidad')
        self.assertEqual(list(movimientos), [('ENTRADA', 24), ('SALIDA', 3)])

    def test_recepciones_con_costos_y_salida_fifo_se_muestran_en_el_historial(self):
        from apps.productos.models import DetalleLote, Lote
        producto = Producto.objects.create(sku='FIFO-WEB', nombre='Producto FIFO')
        Bodega.objects.create(nombre='Bodega Central', direccion='Prueba')
        self.iniciar_sesion('operador')
        self.esperar_modulo('/movimientos/')
        for referencia, costo in (('Recepción antigua', '100'), ('Recepción nueva', '200')):
            self.abrir_movimiento(producto.sku, 'ENTRADA', 5)
            self.navegador.find_element(By.ID, 'movReferenciaLote').send_keys(referencia)
            self.navegador.find_element(By.ID, 'movCostoUnitario').send_keys(costo)
            self.clic('confirmarMovimiento')
            self.espera.until(EC.invisibility_of_element_located((By.ID, 'modalAccionMovimiento')))
        self.abrir_movimiento(producto.sku, 'SALIDA', 7)
        self.assertTrue(self.navegador.find_element(By.ID, 'movAyudaFifo').is_displayed())
        self.clic('confirmarMovimiento')
        self.espera.until(EC.invisibility_of_element_located((By.ID, 'modalAccionMovimiento')))
        self.espera.until(lambda _: StockBodega.objects.get(producto=producto).cantidad_total == 3)
        lotes = list(Lote.objects.filter(producto=producto).order_by('pk'))
        consumidos = DetalleLote.objects.filter(detalle_movimiento__movimiento__tipo__nombre='SALIDA').order_by('lote_id')
        self.assertEqual(list(consumidos.values_list('lote_id', 'cantidad')), [(lotes[0].pk, 5), (lotes[1].pk, 2)])
        self.espera.until(EC.element_to_be_clickable((By.CSS_SELECTOR, '#listaMovimientos button[data-detalle]'))).click()
        self.espera.until(EC.text_to_be_present_in_element((By.ID, 'detalleMovLotes'), 'Recepción antigua'))
        self.assertIn('Recepción nueva', self.navegador.find_element(By.ID, 'detalleMovLotes').text)
        self.navegador.set_window_size(390, 844)
        self.navegador.get(self.live_server_url + '/productos/')
        self.esperar_modulo('/productos/')
        self.clic_en('[data-accion="detalle"]')
        self.clic('verLotesProducto')
        self.espera.until(EC.text_to_be_present_in_element((By.ID, 'filasLotesProducto'), 'Recepción antigua'))
        posicion = self.navegador.execute_script("const r = document.getElementById('verLotesProducto').getBoundingClientRect(); return [r.top, r.bottom, innerHeight];")
        self.assertGreaterEqual(posicion[0], 0)
        self.assertLessEqual(posicion[1], posicion[2])

    def test_salida_sin_stock_suficiente_no_se_puede_confirmar(self):
        stock = self.preparar_stock()
        self.iniciar_sesion('operador')
        self.esperar_modulo('/movimientos/')
        self.abrir_movimiento(stock.producto.sku, 'SALIDA', 11)
        self.espera.until(EC.text_to_be_present_in_element((By.ID, 'movResumenConfirmacion'), 'Stock insuficiente'))
        self.assertFalse(self.navegador.find_element(By.ID, 'confirmarMovimiento').is_enabled())
        self.assertFalse(Movimiento.objects.exists())
        stock.refresh_from_db()
        self.assertEqual(stock.cantidad_total, 10)

    def test_etiquetas_descarga_imprime_y_genera_codigo_desde_el_catalogo(self):
        from xml.etree import ElementTree
        from apps.productos.models import CodigoBarra
        con = Producto.objects.create(sku='ETIQ-PRUEBA', nombre='Tuerca de prueba')
        sin = Producto.objects.create(sku='ETIQ-SIN', nombre='Tornillo sin código')
        CodigoBarra.objects.create(producto=con, codigo='LFD000048', es_principal=True)
        CodigoBarra.objects.create(producto=con, codigo='https://ejemplo.invalid/qr', tipo='QR')
        Bodega.objects.create(nombre='Bodega Central', direccion='Pruebas')
        self.iniciar_sesion('administrador')
        self.esperar_modulo('/dashboard/')
        self.navegador.get(self.live_server_url + '/productos/')
        self.esperar_modulo('/productos/')
        self.clic_en(f'[data-accion="detalle"][data-id="{con.pk}"]')
        self.espera.until(lambda _: len(self.navegador.find_elements(By.CSS_SELECTOR, '.ss-code-preview svg')) == 2)
        self.assertIn('Principal', self.navegador.find_element(By.ID, 'detalleProductoCodigos').text)
        with TemporaryDirectory(prefix='smartstock-etiquetas-descargas-') as carpeta:
            self.navegador.execute_cdp_cmd('Page.setDownloadBehavior', {'behavior': 'allow', 'downloadPath': carpeta})
            for formato in ('PNG', 'SVG'):
                boton = self.navegador.find_element(By.XPATH, f'(//*[@id="detalleProductoCodigos"]//button[text()="Descargar {formato}"])[1]')
                boton.click()
                archivo = Path(carpeta) / ('ETIQ-PRUEBA-LFD000048.' + formato.lower())
                self.espera.until(lambda _: archivo.exists() and archivo.stat().st_size > 100)
                if formato == 'PNG':
                    self.assertEqual(archivo.read_bytes()[:8], b'\x89PNG\r\n\x1a\n')
                else:
                    ElementTree.parse(archivo)  # Un SVG descargado debe ser XML válido.
        original = self.navegador.current_window_handle
        self.navegador.find_element(By.XPATH, '(//*[@id="detalleProductoCodigos"]//button[text()="Imprimir etiqueta"])[1]').click()
        self.espera.until(lambda _: len(self.navegador.window_handles) == 2)
        nueva = next(w for w in self.navegador.window_handles if w != original)
        self.navegador.switch_to.window(nueva)
        self.espera.until(EC.presence_of_element_located((By.CSS_SELECTOR, '.etiqueta svg')))
        texto = self.navegador.find_element(By.TAG_NAME, 'body').text
        self.assertIn('ETIQ-PRUEBA', texto)
        self.assertIn('Tuerca de prueba', texto)
        self.assertEqual(len(self.navegador.find_elements(By.CSS_SELECTOR, '.etiqueta')), 1)
        self.navegador.save_screenshot('/tmp/ss-etiquetas-impresion.png')
        self.navegador.close()
        self.navegador.switch_to.window(original)
        self.navegador.set_window_size(390, 844)
        self.navegador.save_screenshot('/tmp/ss-etiquetas-detalle-movil.png')
        self.assertTrue(self.navegador.execute_script('return document.documentElement.scrollWidth <= innerWidth'))
        self.clic_en('#modalDetalleProducto .modal-footer [data-bs-dismiss="modal"]')
        self.espera.until(EC.invisibility_of_element_located((By.ID, 'modalDetalleProducto')))
        self.clic_en(f'[data-accion="detalle"][data-id="{sin.pk}"]')
        self.espera.until(EC.element_to_be_clickable((By.XPATH, '//button[text()="Crear código interno"]'))).click()
        self.espera.until(lambda _: CodigoBarra.objects.filter(producto=sin).exists())
        self.espera.until(EC.presence_of_element_located((By.CSS_SELECTOR, '.ss-code-preview svg')))
        self.assertRegex(CodigoBarra.objects.get(producto=sin).codigo, r'^SS-[A-F0-9]{12}$')
        self.clic_en('#modalDetalleProducto .modal-footer [data-bs-dismiss="modal"]')
        self.espera.until(EC.invisibility_of_element_located((By.ID, 'modalDetalleProducto')))
        self.clic_en('#seleccionarPaginaEtiquetas')
        self.assertIn('2 seleccionados', self.navegador.find_element(By.ID, 'seleccionEtiquetas').text)
        self.navegador.find_element(By.ID, 'copiasEtiquetas').clear()
        self.navegador.find_element(By.ID, 'copiasEtiquetas').send_keys('2')
        self.clic_en('#imprimirSeleccionEtiquetas')
        self.espera.until(lambda _: len(self.navegador.window_handles) == 2)
        nueva = next(w for w in self.navegador.window_handles if w != original)
        self.navegador.switch_to.window(nueva)
        self.espera.until(lambda _: len(self.navegador.find_elements(By.CSS_SELECTOR, '.etiqueta')) == 4)
        self.navegador.close()
        self.navegador.switch_to.window(original)
        self.navegador.save_screenshot('/tmp/ss-etiquetas-catalogo-movil.png')
