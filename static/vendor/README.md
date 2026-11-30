# Generadores de códigos incluidos en SmartStock

Se sirven desde `/static/vendor/`, sin peticiones de generación a terceros.

- JsBarcode **3.12.3**: `JsBarcode-3.12.3.min.js`, distribución oficial del paquete npm `jsbarcode` (archivo `dist/JsBarcode.all.min.js`). [Fuente](https://github.com/lindell/JsBarcode). Licencia MIT en `JsBarcode-LICENSE.txt`.
- qrcode-generator **1.4.4**: `qrcode-1.4.4.js` y `qrcode-utf8-1.4.4.js`, archivos originales `qrcode.js` y `qrcode_UTF8.js` del paquete npm. [Fuente](https://github.com/kazuhikoarase/qrcode-generator). Copyright Kazuhiko Arase; licencia MIT conservada en las cabeceras y en `qrcode-LICENSE.txt`.

Las versiones se fijan para que las etiquetas no dependan de una CDN. CODE128 conserva el valor almacenado; no asigna GTIN/EAN ni acredita un registro GS1. El escáner debe admitir CODE128 o QR, según la etiqueta.
