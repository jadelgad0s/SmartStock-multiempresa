# Buscar y registrar códigos en el catálogo de una empresa

En **Catálogo → Nuevo producto → Buscar código en el catálogo de la empresa**, escribe un SKU o código y pulsa **Buscar en catálogo** o Enter. Un lector USB puede escribirlo en ese campo. **Escanear** utiliza la cámara del navegador, requiere permiso y funciona en HTTPS o localhost.

La consulta utiliza exclusivamente la base de la empresa resuelta por el servidor. Incluye productos activos e inactivos. No consulta Open Food Facts ni utiliza fichas externas almacenadas para completar un producto nuevo de una empresa.

## Producto ya registrado

Una coincidencia muestra nombre, SKU y estado, ofrece abrir su ficha y bloquea la creación de un duplicado. Si el producto existe con otro código, abre su ficha para añadir ese código en lugar de crear otra ficha.

## Código nuevo

El código consultado queda preparado en el formulario. Completa SKU, nombre, precio y los demás datos, y confirma **Crear producto** para guardarlo. Consultar el código no crea productos, existencias ni movimientos.

Al cambiar la consulta se retira el código añadido automáticamente y se conservan los campos y códigos escritos manualmente. El lector físico, la cámara y los códigos secundarios continúan disponibles. Se reconocen los QR internos que contienen un SKU o una dirección de productos del dominio de la propia empresa.

## API

`GET /api/v1/productos/consultar-codigo/?codigo=CODIGO`

- Requiere una cuenta activa, JWT de la empresa y permiso crear_producto.
- Devuelve el formato habitual con success, mensaje y data.
- Una coincidencia devuelve estado existente y los datos del producto. Un código nuevo devuelve no_encontrado y permite completar la ficha manualmente.
- Los datos de entrada inválidos devuelven 400; una coincidencia ambigua devuelve 409.
- La API de creación de productos de una empresa rechaza asociar una ficha externa. Los productos anteriores conservan su historial.

La [referencia del proyecto original](../historial/consulta-externa-proyecto-original.md) documenta el comportamiento de consulta externa que permanece en el perfil general anterior.

## Comprobación

Con el entorno activado, desde la raíz del proyecto:

```bat
python manage.py test esquema_multiempresa.pruebas_web --settings=esquema_multiempresa.testing --verbosity 2
npm --prefix tests/js ci
npm --prefix tests/js test
```

El recorrido de [Chrome](../../esquema_multiempresa/selenium_suite.py) comprueba código nuevo, alta confirmada y producto inactivo existente en ambas empresas. Consulta la [guía de pruebas](../desarrollo/pruebas.md) para ejecutarlo con bases desechables.

## Imágenes y etiquetas

En **Catálogo → Ver detalle → Códigos asociados** se muestra una imagen de cada código de barras o QR y se destaca el principal. Los botones **Descargar PNG**, **Descargar SVG** e **Imprimir etiqueta** conservan su valor. También puedes acceder desde **Más acciones → Imprimir etiqueta** en cada fila.

Para una impresión conjunta:

1. Marca **Etiqueta** junto a cada producto o **Seleccionar esta página**.
2. Avanza de página para sumar productos a la selección, hasta 200. Cambiar la búsqueda, los filtros o el orden limpia la selección.
3. Elige las copias por producto (1–50, máximo 1.000 etiquetas por impresión).
4. Pulsa **Imprimir etiquetas**. Revisa la pestaña nueva y pulsa **Imprimir / Guardar PDF**. Usa A4, escala 100 % y desactiva los encabezados y pies del navegador.

Cada etiqueta contiene empresa, nombre del producto, SKU e imagen con su valor. La impresión conjunta utiliza el principal o, si un registro antiguo no tiene principal, su primer código. Para imprimir uno secundario, usa su botón en el detalle. Si falta un código o no puede representarse, se informa el producto y se detiene toda la impresión para evitar hojas incompletas.

Las etiquetas habituales tienen 90 mm de ancho; un código más largo ocupa 190 mm para conservar barras legibles. Los valores que exceden el ancho A4 requieren descargar el SVG y preparar un papel mayor. No reduzcas la escala para hacerlos caber. La imagen es negra sobre blanco y conserva los márgenes necesarios para la lectura. El lector debe admitir CODE128 o QR, según el caso; prueba una etiqueta física antes de imprimir toda la tirada.

### Productos sin código

En **Nuevo producto** puedes mantener marcada **Crear código interno automáticamente si no agrego un código**. Si introduces un código del fabricante, se conserva ese código. En un producto existente sin códigos, una cuenta con permiso de edición puede pulsar **Crear código interno** desde su detalle.

Los nuevos identificadores tienen formato `SS-` seguido de 12 caracteres hexadecimales. Son identificadores internos CODE128, no números EAN/GTIN asignados por GS1. Repetir la solicitud devuelve el código existente; nunca reemplaza códigos ni cambia el SKU. Los códigos anteriores, como `LFD000048`, mantienen su valor y se muestran sin recargar el catálogo ni migrar sus registros.

### Seguridad y funcionamiento

- Las bibliotecas JsBarcode y qrcode-generator se sirven desde SmartStock, con versiones y licencias en `static/vendor/`. La generación de imágenes no llama a una API externa.
- Consultar, descargar e imprimir requiere acceso al catálogo. Crear un código requiere `editar_producto`; el alta automática de un producto utiliza `crear_producto`.
- Cada operación utiliza la empresa de la sesión. No acepta un alias de base de datos enviado por el navegador.
- Imprimir y descargar no crean movimientos, modifican existencias ni envían SMS.
- No se agregan dependencias de Python, migraciones ni servicios de pago.

API añadida:

- `GET /api/v1/productos/etiquetas/?ids=1,2,3`: datos mínimos de hasta 200 productos del catálogo de la empresa, incluidos sus códigos. No incluye stock.
- `POST /api/v1/productos/{id}/codigo-interno/`: genera un código únicamente si el producto carece de códigos y registra el cambio en auditoría.
- `POST /api/v1/productos/`: admite `generar_codigo_interno: true`; actúa solo cuando `codigos_barra` está vacío.

Pruebas específicas:

```bat
python manage.py test apps.productos.test_etiquetas --settings=config.settings.testing
python manage.py test esquema_multiempresa.pruebas_etiquetas --settings=esquema_multiempresa.testing
node --test tests/js/etiquetas.test.cjs
```
