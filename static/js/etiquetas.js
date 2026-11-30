/* Etiquetas locales: ningún valor se envía a un generador externo. */
(() => {
    'use strict';
    const NS = 'http://www.w3.org/2000/svg';
    const node = (tag, text, cls, doc = document) => {
        const n = doc.createElement(tag); if (text !== undefined) n.textContent = text;
        if (cls) n.className = cls; return n;
    };
    function imagen(codigo) {
        let svg;
        if (codigo.tipo === 'QR') {
            if (typeof window.qrcode !== 'function') throw new Error('No se cargó el generador QR. Actualiza la página para volver a intentarlo.');
            const qr = window.qrcode(0, 'M'); qr.addData(codigo.codigo); qr.make();
            svg = new DOMParser().parseFromString(qr.createSvgTag(4, 16), 'image/svg+xml').documentElement;
            const ancho = Number(svg.getAttribute('width').replace('px', ''));
            // Ajusta el texto al ancho real del QR, incluido un margen lateral.
            const caracteres = Array.from(codigo.codigo), porLinea = Math.max(8, Math.floor((ancho - 24) / 8));
            const lineas = [];
            for (let i = 0; i < caracteres.length; i += porLinea) lineas.push(caracteres.slice(i, i + porLinea).join(''));
            const alto = ancho + 18 * lineas.length + 8;
            svg.setAttribute('height', alto); svg.setAttribute('viewBox', `0 0 ${ancho} ${alto}`);
            const fondo = document.createElementNS(NS, 'rect');
            fondo.setAttribute('width', '100%'); fondo.setAttribute('height', '100%'); fondo.setAttribute('fill', '#fff'); svg.prepend(fondo);
            lineas.forEach((linea, i) => {
                const t = document.createElementNS(NS, 'text'); t.textContent = linea;
                for (const [k, v] of Object.entries({x: ancho / 2, y: ancho + 18 * (i + 1), 'text-anchor': 'middle', 'font-size': 13, 'font-family': 'monospace', fill: '#000'})) t.setAttribute(k, v);
                svg.append(t);
            });
        } else {
            if (typeof window.JsBarcode !== 'function') throw new Error('No se cargó el generador de barras. Actualiza la página para volver a intentarlo.');
            if (!/^[\x20-\x7e]+$/.test(codigo.codigo)) throw new Error('Este valor no admite CODE128. Conserva el código y usa un QR si contiene caracteres especiales.');
            svg = document.createElementNS(NS, 'svg');
            window.JsBarcode(svg, codigo.codigo, {format: 'CODE128', width: 2, height: 80,
                displayValue: true, font: 'monospace', fontSize: 18, margin: 20,
                background: '#ffffff', lineColor: '#000000'});
        }
        // XMLSerializer declara el espacio de nombres del elemento. Evita que
        // el atributo ordinario que añade JsBarcode produzca un xmlns duplicado.
        svg.removeAttribute('xmlns');
        svg.setAttribute('role', 'img'); svg.setAttribute('aria-label', (codigo.tipo === 'QR' ? 'Código QR ' : 'Código de barras ') + codigo.codigo);
        return svg;
    }
    const serializar = svg => new XMLSerializer().serializeToString(svg);
    function descargar(svg, nombre, formato) {
        const entregar = blob => {
            const url = URL.createObjectURL(blob), a = node('a'); a.href = url; a.download = nombre + '.' + formato;
            document.body.append(a); a.click(); a.remove(); setTimeout(() => URL.revokeObjectURL(url), 30000);
        };
        if (formato === 'svg') { entregar(new Blob([serializar(svg)], {type: 'image/svg+xml;charset=utf-8'})); return Promise.resolve(); }
        return new Promise((resolve, reject) => {
            const img = new Image(), url = URL.createObjectURL(new Blob([serializar(svg)], {type: 'image/svg+xml;charset=utf-8'}));
            img.onload = () => {
                try {
                    const canvas = document.createElement('canvas'); canvas.width = img.naturalWidth * 3; canvas.height = img.naturalHeight * 3;
                    const ctx = canvas.getContext('2d'); ctx.fillStyle = '#fff'; ctx.fillRect(0, 0, canvas.width, canvas.height); ctx.drawImage(img, 0, 0, canvas.width, canvas.height);
                    canvas.toBlob(blob => { if (!blob) { reject(new Error('No se pudo descargar la imagen.')); return; } entregar(blob); resolve(); }, 'image/png');
                } catch (error) { reject(error); } finally { URL.revokeObjectURL(url); }
            };
            img.onerror = () => { URL.revokeObjectURL(url); reject(new Error('No se pudo preparar la imagen PNG. Descarga el SVG.')); }; img.src = url;
        });
    }
    function crear({api}) {
        const el = id => document.getElementById(id), panel = el('herramientasEtiquetas');
        const empresa = panel.dataset.empresa, seleccion = new Set();
        let visibles = [], consulta = null, pendiente = false;
        const estado = texto => { el('estadoEtiquetas').textContent = texto; };
        function actualizar() {
            el('seleccionEtiquetas').textContent = seleccion.size + ' seleccionados';
            el('imprimirSeleccionEtiquetas').disabled = pendiente || !seleccion.size;
            el('limpiarSeleccionEtiquetas').disabled = pendiente || !seleccion.size;
            const todos = visibles.length > 0 && visibles.every(p => seleccion.has(p.id));
            el('seleccionarPaginaEtiquetas').checked = todos;
            el('seleccionarPaginaEtiquetas').indeterminate = !todos && visibles.some(p => seleccion.has(p.id));
            el('seleccionarPaginaEtiquetas').disabled = !visibles.length || pendiente;
            document.querySelectorAll('[data-etiqueta-id]').forEach(c => { c.checked = seleccion.has(Number(c.dataset.etiquetaId)); c.disabled = pendiente; });
        }
        function selector(p) {
            const label = node('label', undefined, 'ss-label-select'), c = node('input'); c.type = 'checkbox';
            c.dataset.etiquetaId = p.id; c.checked = seleccion.has(p.id); c.disabled = pendiente;
            c.setAttribute('aria-label', 'Seleccionar etiqueta de ' + p.nombre + ', SKU ' + p.sku);
            c.addEventListener('change', () => {
                if (c.checked && seleccion.size >= 200) { c.checked = false; estado('Puedes seleccionar hasta 200 productos.'); return; }
                if (c.checked) seleccion.add(p.id); else seleccion.delete(p.id); actualizar();
            });
            label.append(c, document.createTextNode(' Etiqueta')); return label;
        }
        function lista(productos, filtro) {
            if (consulta !== null && consulta !== filtro) { seleccion.clear(); estado('Selección limpiada al cambiar los filtros.'); }
            consulta = filtro; visibles = Array.isArray(productos) ? productos : []; actualizar();
        }
        el('seleccionarPaginaEtiquetas').addEventListener('change', e => {
            for (const p of visibles) {
                if (!e.target.checked) seleccion.delete(p.id);
                else if (seleccion.size < 200) seleccion.add(p.id);
            }
            if (e.target.checked && !visibles.every(p => seleccion.has(p.id))) estado('Límite de 200 productos por impresión.'); actualizar();
        });
        el('limpiarSeleccionEtiquetas').addEventListener('click', () => { seleccion.clear(); estado('Selección limpiada.'); actualizar(); });
        function construirHoja(ventana, etiquetas, copias) {
            const doc = ventana.document; doc.documentElement.lang = 'es'; doc.title = 'Etiquetas · ' + empresa;
            doc.head.replaceChildren(); doc.body.replaceChildren();
            const style = node('style', `@page{size:A4;margin:10mm}*{box-sizing:border-box}body{margin:0;background:#f1f5f9;color:#111;font:14px Arial,sans-serif}.herramientas{padding:20px;position:sticky;top:0;background:white;border-bottom:1px solid #ddd}.herramientas button{padding:10px 18px;margin-right:12px;cursor:pointer}.hoja{display:flex;flex-wrap:wrap;align-content:start;gap:4mm;width:190mm;margin:20px auto}.etiqueta{width:90mm;min-height:55mm;border:1px dashed #aaa;padding:2mm;background:#fff;break-inside:avoid;page-break-inside:avoid;text-align:center;overflow-wrap:anywhere}.etiqueta.ancha{width:190mm}.empresa{font-size:10pt;font-weight:bold;margin:0 0 1mm}.nombre{font-size:11pt;font-weight:bold;margin:0 0 1mm}.sku{font-size:9pt;margin:0 0 1mm}.etiqueta svg{display:block;margin:0 auto;max-width:none}.codigo{font-size:8pt}@media print{body{background:#fff}.herramientas{display:none}.hoja{margin:0;gap:4mm}.etiqueta{border-color:#ddd}}`, '', doc);
            doc.head.append(style); const tools = node('div', undefined, 'herramientas', doc);
            const print = node('button', 'Imprimir / Guardar PDF', '', doc); print.type = 'button'; print.addEventListener('click', () => ventana.print());
            tools.append(print, node('span', etiquetas.length * copias + ' etiquetas · A4 · Escala 100 % · Desactiva encabezados y pies. Recorta por las líneas.', '', doc));
            const hoja = node('main', undefined, 'hoja', doc);
            for (const {producto, codigo, svg} of etiquetas) {
                const w = Number(svg.getAttribute('width').replace('px', ''));
                const minimo = w * 25.4 / 192; // Módulo mínimo de 0,264 mm; nunca comprimir barras.
                const ancho = codigo.tipo === 'QR' ? 32 : Math.max(minimo, Math.min(74, minimo * 2));
                if (ancho > 185) throw new Error('El código de ' + producto.sku + ' requiere una etiqueta mayor que A4. Descarga el SVG para imprimirlo a su tamaño.');
                for (let i = 0; i < copias; i++) {
                    const card = node('article', undefined, 'etiqueta' + (ancho > 85 ? ' ancha' : ''), doc);
                    card.append(node('p', empresa, 'empresa', doc), node('p', producto.nombre, 'nombre', doc), node('p', 'SKU: ' + producto.sku, 'sku', doc));
                    const codeImage = doc.importNode(svg, true); codeImage.style.width = ancho + 'mm'; codeImage.style.height = 'auto';
                    card.append(codeImage, node('span', codigo.tipo === 'QR' ? 'QR' : 'CODE128 · Uso interno / catálogo', 'codigo', doc)); hoja.append(card);
                }
            }
            doc.body.append(tools, hoja);
        }
        async function imprimir(ids, valor = null) {
            if (pendiente || !ids.length) return;
            const copias = valor === null ? Number(el('copiasEtiquetas').value) : 1;
            if (!Number.isInteger(copias) || copias < 1 || copias > 50 || copias * ids.length > 1000) { estado('Elige de 1 a 50 copias, hasta 1.000 etiquetas por impresión.'); return; }
            const ventana = window.open('', '_blank');
            if (!ventana) { estado('Permite abrir la vista de impresión en una pestaña nueva y vuelve a intentarlo.'); return; }
            ventana.opener = null; ventana.document.title = 'Preparando etiquetas'; ventana.document.body.textContent = 'Preparando etiquetas…';
            pendiente = true; actualizar(); estado('Preparando etiquetas…');
            try {
                const json = await api('/api/v1/productos/etiquetas/?' + new URLSearchParams({ids: ids.join(',')}));
                const productos = json.data;
                if (!Array.isArray(productos) || productos.length !== ids.length) throw new Error('No se pudieron leer todos los productos seleccionados.');
                const etiquetas = productos.map(p => {
                    const c = valor !== null ? p.codigos_barra.find(c => c.codigo === valor) : p.codigos_barra.find(c => c.es_principal) || p.codigos_barra[0];
                    if (!c) throw new Error(p.sku + ' no tiene código disponible. Abre «Ver detalle» para asociar o crear uno. No se imprimió la selección.');
                    return {producto: p, codigo: c, svg: imagen(c)};
                });
                if (ventana.closed) throw new Error('La vista de impresión fue cerrada. Vuelve a intentarlo.');
                construirHoja(ventana, etiquetas, copias); estado('Vista de impresión lista: ' + etiquetas.length * copias + ' etiquetas.');
            } catch (error) { ventana.close(); estado(error.message); }
            finally { pendiente = false; actualizar(); }
        }
        el('imprimirSeleccionEtiquetas').addEventListener('click', () => imprimir([...seleccion]));
        function detalle(producto, editar, recargar) {
            const container = el('detalleProductoCodigos'); container.replaceChildren();
            const aviso = node('p', '', 'small'); aviso.setAttribute('role', 'status'); container.append(aviso);
            if (!producto.codigos_barra.length) {
                container.append(node('p', 'Sin códigos asociados.', 'text-muted'));
                if (editar) {
                    const btn = node('button', 'Crear código interno', 'btn btn-outline-primary'); btn.type = 'button';
                    btn.addEventListener('click', async () => {
                        btn.disabled = true; aviso.textContent = 'Creando código…';
                        try { await api('/api/v1/productos/' + producto.id + '/codigo-interno/', {method: 'POST'}); recargar(); }
                        catch (error) { aviso.textContent = error.message; btn.disabled = false; }
                    }); container.append(btn);
                }
            }
            for (const c of producto.codigos_barra) {
                const card = node('section', undefined, 'ss-code-preview' + (c.es_principal ? ' ss-code-primary' : ''));
                card.append(node('h6', (c.tipo === 'QR' ? 'QR' : 'Código de barras · CODE128') + (c.es_principal ? ' · Principal' : '')));
                try {
                    const svg = imagen(c), scroll = node('div', undefined, 'ss-code-image'); scroll.append(svg); card.append(scroll);
                    const actions = node('div', undefined, 'ss-code-actions');
                    for (const formato of ['png', 'svg']) {
                        const btn = node('button', 'Descargar ' + formato.toUpperCase(), 'btn btn-sm btn-outline-secondary'); btn.type = 'button';
                        btn.addEventListener('click', async () => {
                            btn.disabled = true; aviso.textContent = '';
                            try { await descargar(svg, (producto.sku + '-' + c.codigo).replace(/[^\w-]/g, '_').slice(0, 90), formato); }
                            catch (error) { aviso.textContent = error.message; } finally { btn.disabled = false; }
                        }); actions.append(btn);
                    }
                    const btn = node('button', 'Imprimir etiqueta', 'btn btn-sm btn-outline-primary'); btn.type = 'button';
                    btn.addEventListener('click', () => imprimir([producto.id], c.codigo)); actions.append(btn); card.append(actions);
                } catch (error) { card.append(node('p', error.message, 'text-danger')); }
                card.append(node('p', c.codigo, 'ss-code-value')); container.append(card);
            }
        }
        return {selector, lista, detalle, imprimir};
    }
    window.SmartStockEtiquetas = {crear, imagen};
})();
