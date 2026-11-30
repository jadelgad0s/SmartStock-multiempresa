const {test} = require('node:test');
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const {JSDOM} = require('jsdom');
const root = path.resolve(__dirname, '../..');
const tick = () => new Promise(r => setImmediate(r));
function preparar(t, api) {
    const html = fs.readFileSync(path.join(root, 'templates/productos.html'), 'utf8').replace(/{%[\s\S]*?%}/g, '');
    const dom = new JSDOM(html, {url: 'https://la-fragua.example/productos/', runScripts: 'outside-only'}), w = dom.window;
    t.after(() => w.close());
    w.HTMLCanvasElement.prototype.getContext = () => ({measureText: value => ({width: value.length * 9})});
    for (const file of ['vendor/JsBarcode-3.12.3.min.js', 'vendor/qrcode-1.4.4.js', 'vendor/qrcode-utf8-1.4.4.js', 'js/etiquetas.js']) w.eval(fs.readFileSync(path.join(root, 'static', file), 'utf8'));
    const el = id => w.document.getElementById(id);
    el('herramientasEtiquetas').dataset.empresa = 'Ferretería La Fragua';
    const paginas = [];
    w.open = () => {
        const p = new JSDOM('<html><head></head><body></body></html>', {runScripts: 'outside-only'});
        p.window.print = () => { p.impresiones = (p.impresiones || 0) + 1; };
        paginas.push(p); t.after(() => p.window.close()); return p.window;
    };
    return {w, el, paginas, controller: w.SmartStockEtiquetas.crear({api})};
}
const producto = (id = 1, codes = [{codigo: 'LFD000048', tipo: 'BARRA', es_principal: true}]) => ({id, sku: 'LF-GAS-008', nombre: 'Abrazadera <script>nunca</script>', codigos_barra: codes});

test('imágenes reales CODE128 y QR conservan el valor y el fondo blanco', t => {
    const {w} = preparar(t, async () => {});
    for (const c of [producto().codigos_barra[0], {tipo: 'QR', codigo: 'https://ejemplo.cl/á?x=1&y=2'}]) {
        const svg = w.SmartStockEtiquetas.imagen(c);
        assert.match(svg.textContent, new RegExp(c.tipo === 'QR' ? 'https://' : 'LFD000048'));
        assert.ok(svg.querySelector('rect[fill="#ffffff"], rect[fill="#fff"]'));
        assert.ok(parseFloat(svg.getAttribute('width')) > 100);
        assert.match(svg.getAttribute('aria-label'), /Código/);
        const xml = new w.XMLSerializer().serializeToString(svg);
        assert.equal(new w.DOMParser().parseFromString(xml, 'image/svg+xml').querySelector('parsererror'), null, 'SVG descargable válido');
        if (c.tipo === 'QR') {
            const lineas = [...svg.querySelectorAll('text')].map(n => n.textContent);
            assert.equal(lineas.join(''), c.codigo);
            assert.ok(lineas.every(s => Array.from(s).length * 8 <= parseFloat(svg.getAttribute('width')) - 24), 'el texto del QR cabe sin recortarse');
        }
    }
    assert.throws(() => w.SmartStockEtiquetas.imagen({tipo: 'BARRA', codigo: 'CÓDIGO'}), /CODE128/);
});

test('selección entre páginas se limpia al cambiar filtros y no modifica productos', t => {
    const {w, el, controller} = preparar(t, () => { throw Error('No debe consultar/escribir'); });
    const seleccionar = p => { const c = controller.selector(p); w.document.body.append(c); c.querySelector('input').click(); };
    controller.lista([producto()], 'q='); seleccionar(producto());
    controller.lista([producto(2)], 'q='); seleccionar(producto(2));
    assert.equal(el('seleccionEtiquetas').textContent, '2 seleccionados');
    controller.lista([producto(2)], 'q=otro');
    assert.equal(el('seleccionEtiquetas').textContent, '0 seleccionados');
    assert.ok(el('imprimirSeleccionEtiquetas').disabled);
});

test('vista A4 escapa nombres, imprime el principal y permite imprimir cien etiquetas', async t => {
    const llamadas = [];
    const {controller, paginas, el} = preparar(t, async (url, options) => {
        llamadas.push({url, options});
        return {data: Array.from({length: 100}, (_, i) => producto(i + 1, [{tipo: 'QR', codigo: 'SECUNDARIO'}, producto().codigos_barra[0]]))};
    });
    await controller.imprimir(Array.from({length: 100}, (_, i) => i + 1));
    assert.equal(llamadas.length, 1); assert.equal(llamadas[0].options, undefined);
    const d = paginas[0].window.document;
    assert.equal(d.querySelectorAll('.etiqueta').length, 100);
    assert.equal(d.querySelectorAll('script').length, 0);
    assert.match(d.body.textContent, /Ferretería La Fragua/);
    assert.match(d.body.textContent, /LF-GAS-008/);
    assert.match(d.body.textContent, /LFD000048/);
    assert.ok(parseFloat(d.querySelector('.etiqueta svg').style.width) >= 55, 'la etiqueta aprovecha el ancho para facilitar la lectura');
    assert.doesNotMatch(d.body.textContent, /SECUNDARIO/);
    assert.equal(paginas[0].impresiones, undefined); // revisión antes del diálogo
    d.querySelector('button').click(); assert.equal(paginas[0].impresiones, 1);
    assert.match(el('estadoEtiquetas').textContent, /100 etiquetas/);
});

test('sin códigos no se imprime parcialmente ni se crean códigos implícitos', async t => {
    const llamadas = [];
    const {controller, paginas, el} = preparar(t, async (url, options) => { llamadas.push(options); return {data: [producto(), producto(2, [])]}; });
    await controller.imprimir([1, 2]);
    assert.deepEqual(llamadas, [undefined]);
    assert.match(el('estadoEtiquetas').textContent, /no tiene código/);
    assert.equal(paginas[0].window.document, undefined); // cerrada al fallar la selección completa
});

test('copias inválidas y ventanas bloqueadas explican el problema', async t => {
    const {w, controller, el} = preparar(t, () => { throw Error('No debe consultar'); });
    el('copiasEtiquetas').value = '51'; await controller.imprimir([1]); assert.match(el('estadoEtiquetas').textContent, /1 a 50/);
    el('copiasEtiquetas').value = '1'; w.open = () => null; await controller.imprimir([1]); assert.match(el('estadoEtiquetas').textContent, /pestaña nueva/);
});

test('detalle ofrece descarga y creación solo con permiso y sin códigos', async t => {
    const llamadas = [], {controller, el, w} = preparar(t, async (url, options) => { llamadas.push({url, options}); return {data: {}}; });
    controller.detalle(producto(), true, () => {});
    assert.equal(el('detalleProductoCodigos').querySelectorAll('svg').length, 1);
    assert.match(el('detalleProductoCodigos').textContent, /Principal/);
    assert.match(el('detalleProductoCodigos').textContent, /Descargar PNG/);
    assert.equal(el('detalleProductoCodigos').querySelectorAll('script').length, 0);
    controller.detalle(producto(2, []), false, () => {});
    assert.equal(el('detalleProductoCodigos').querySelectorAll('button').length, 0);
    let recargas = 0; controller.detalle(producto(2, []), true, () => recargas++);
    el('detalleProductoCodigos').querySelector('button').click(); await tick();
    assert.equal(llamadas[0].options.method, 'POST'); assert.match(llamadas[0].url, /\/2\/codigo-interno\//); assert.equal(recargas, 1);
});
