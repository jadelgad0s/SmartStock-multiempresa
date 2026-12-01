/* Preparación de la marca y bienvenida posterior a validar la sesión. */
(() => {
  'use strict';
  const panel = document.getElementById('ss-acceso-transicion');
  const contenido = document.getElementById('ss-login-contenido');
  const imagen = document.getElementById('ss-acceso-logo');
  const titulo = document.getElementById('ss-acceso-titulo');
  const descripcion = document.getElementById('ss-acceso-descripcion');
  const indicador = document.getElementById('ss-acceso-indicador');
  const respaldo = document.getElementById('ss-acceso-respaldo');
  const paso = document.getElementById('ss-acceso-paso');
  const region = panel?.closest('.ss-auth-form');
  const logoInicial = imagen?.src || '';
  const CLAVE = 'smartstock:bienvenida-inicio';
  const DURACION = 1300;
  let cancelarActual;

  const nombreSeguro = valor => typeof valor === 'string' && valor.trim()
    ? valor.trim().slice(0, 160) : panel?.dataset.nombre || 'SmartStock';
  const logoSeguro = valor => {
    if (typeof valor !== 'string' || !valor) return logoInicial;
    try {
      const base = new URL(panel?.dataset.marcaBase || '/static/branding/', location.href);
      const url = new URL(valor, location.href);
      return url.origin === base.origin && url.pathname.startsWith(base.pathname)
        && !url.username && !url.password && !url.search && !url.hash ? url.href : logoInicial;
    } catch (_) { return logoInicial; }
  };

  // Solo guarda presentación en el origen de destino; nunca credenciales ni tickets.
  const prepararInicio = (datos, destino) => {
    if (typeof destino !== 'string' || !/^\/(?:[a-z-]+\/)*$/.test(destino)) return false;
    try {
      const valor = JSON.stringify({nombre: nombreSeguro(datos?.nombre), logo: logoSeguro(datos?.logo),
        destino, expira: Date.now() + 15000});
      sessionStorage.setItem(CLAVE, valor);
      return sessionStorage.getItem(CLAVE) === valor;
    } catch (_) { return false; }
  };
  const consumirInicio = () => {
    try {
      const valor = sessionStorage.getItem(CLAVE);
      sessionStorage.removeItem(CLAVE);
      if (!valor) return null;
      const datos = JSON.parse(valor);
      if (!datos || typeof datos.nombre !== 'string' || !datos.nombre.trim()
          || datos.destino !== location.pathname || !Number.isFinite(datos.expira)
          || datos.expira < Date.now() || datos.expira > Date.now() + 15000) return null;
      return {nombre: nombreSeguro(datos.nombre), logo: logoSeguro(datos.logo)};
    } catch (_) { return null; }
  };

  const prepararLogo = (img, url, alternativa, signal) => new Promise(resolve => {
    if (!img) { resolve(false); return; }
    let terminado = false;
    const terminar = listo => {
      if (terminado) return;
      terminado = true;
      clearTimeout(limite);
      img.removeEventListener('load', cargar);
      img.removeEventListener('error', fallar);
      signal?.removeEventListener('abort', cancelar);
      if (!signal?.aborted) {
        img.hidden = !listo;
        if (alternativa) alternativa.hidden = listo;
      }
      resolve(listo);
    };
    const cargar = () => {
      if (!img.naturalWidth) { terminar(false); return; }
      if (typeof img.decode === 'function') {
        try { Promise.resolve(img.decode()).then(() => terminar(true), () => terminar(false)); }
        catch (_) { terminar(false); }
      } else terminar(true);
    };
    const fallar = () => terminar(false);
    const cancelar = () => terminar(false);
    const limite = setTimeout(fallar, 800);
    img.hidden = true;
    if (alternativa) alternativa.hidden = false;
    if (signal?.aborted) { terminar(false); return; }
    signal?.addEventListener('abort', cancelar, {once: true});
    img.addEventListener('load', cargar);
    img.addEventListener('error', fallar);
    if (!url) { terminar(false); return; }
    if (img.src !== url) img.src = url;
    if (img.complete) cargar();
  });

  const cancelar = () => cancelarActual?.();
  const restaurar = () => {
    cancelar();
    if (panel) panel.hidden = true;
    if (contenido) contenido.hidden = false;
    region?.classList.remove('ss-auth-en-transicion');
    if (contenido) region?.setAttribute('aria-labelledby', 'titulo-acceso');
  };
  // Alternativa cuando el almacenamiento de sesión no está disponible.
  const mostrar = (datos = {}) => {
    cancelar();
    if (!panel) return Promise.resolve(true);
    const nombre = nombreSeguro(datos.nombre);
    titulo.textContent = 'Bienvenido a ' + nombre;
    descripcion.textContent = 'Estamos preparando tu espacio de trabajo.';
    imagen.alt = 'Logo de ' + nombre;
    indicador.hidden = false;
    if (contenido) contenido.hidden = true;
    if (paso) paso.hidden = true;
    panel.hidden = false;
    region?.classList.add('ss-auth-en-transicion');
    region?.setAttribute('aria-labelledby', 'ss-acceso-titulo');
    titulo.focus({preventScroll: true});
    return new Promise(resolve => {
      const controlador = new AbortController();
      let terminado = false, espera;
      const terminar = continuar => {
        if (terminado) return;
        terminado = true;
        controlador.abort();
        clearTimeout(espera);
        cancelarActual = undefined;
        resolve(continuar);
      };
      cancelarActual = () => terminar(false);
      prepararLogo(imagen, logoSeguro(datos.logo), respaldo, controlador.signal).then(() => {
        if (!terminado) espera = setTimeout(() => terminar(true), DURACION);
      });
    });
  };
  const error = () => {
    if (contenido) { restaurar(); return; }
    cancelar();
    if (paso) paso.hidden = true;
    if (panel) {
      panel.hidden = false;
      titulo.textContent = 'No pudimos abrir tu sesión';
      descripcion.textContent = 'Vuelve a iniciar sesión para continuar.';
      indicador.hidden = true;
    }
  };
  window.SSAccesoTransicion = {mostrar, restaurar, cancelar, error, logoSeguro,
    prepararInicio, consumirInicio, prepararLogo, duracion: DURACION};
})();
