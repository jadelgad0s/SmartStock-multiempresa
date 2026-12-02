/* La actividad humana renueva el plazo; las consultas automáticas solo lo verifican. */
(() => {
    'use strict';
    const formulario = document.getElementById('ss-cerrar-sesion');
    if (!formulario) return;
    const CLAVE = 'smartstock-sesion-estado';
    const fetchOriginal = window.fetch.bind(window);
    let sesion = null;
    let vence = 0;
    let cerrando = false;
    let renovando = false;
    let ultimaRenovacion = -Infinity;
    let pendienteActividad = false;
    let verificacion = 0;
    let comprobacion = null;

    const aviso = document.createElement('dialog');
    aviso.className = 'ss-sesion-aviso';
    aviso.setAttribute('aria-labelledby', 'ss-sesion-titulo');
    aviso.setAttribute('aria-describedby', 'ss-sesion-ayuda');
    aviso.innerHTML = '<h2 id="ss-sesion-titulo">Tu sesión está por vencer</h2>' +
        '<p id="ss-sesion-ayuda">Continúa para mantener tu sesión abierta. Guarda los cambios pendientes antes de salir.</p>' +
        '<p id="ss-sesion-tiempo"></p><p id="ss-sesion-error" role="alert" hidden></p>' +
        '<div class="ss-sesion-acciones"><button type="button" class="btn btn-outline-secondary" data-sesion-salir>Cerrar sesión</button>' +
        '<button type="button" class="btn btn-primary" data-sesion-continuar>Continuar sesión</button></div>';
    document.body.appendChild(aviso);
    const continuar = aviso.querySelector('[data-sesion-continuar]');
    const error = aviso.querySelector('#ss-sesion-error');

    function csrf() {
        return formulario.querySelector('[name="csrfmiddlewaretoken"]').value;
    }
    function publicar(datos) {
        try { localStorage.setItem(CLAVE, JSON.stringify(datos)); } catch (_) {}
    }
    function limpiar() {
        for (const clave of ['access_token', 'refresh_token', 'usuario', CLAVE]) {
            try { localStorage.removeItem(clave); } catch (_) {}
        }
    }
    function salir(caducada = true) {
        if (cerrando) return;
        cerrando = true;
        if (sesion) publicar({id: sesion.id, cerrada: true});
        const refresh = localStorage.getItem('refresh_token') || '';
        limpiar();
        if (!caducada) {
            // El cierre explícito espera la navegación del POST: no se muestra
            // el login antes de que el servidor elimine la cookie y la familia.
            formulario.elements.namedItem('refresh').value = refresh;
            formulario.requestSubmit();
            return;
        }
        const cuerpo = new URLSearchParams({csrfmiddlewaretoken: csrf(), refresh});
        // El servidor revoca la familia de tokens incluso cuando el refresh ya venció.
        fetchOriginal(formulario.action, {method: 'POST', body: cuerpo, credentials: 'same-origin',
            keepalive: true, cache: 'no-store'}).catch(() => {});
        location.replace(caducada ? '/?sesion=caducada' : '/');
    }
    function mostrar() {
        if (!sesion || cerrando) return;
        const restante = Math.ceil((vence - performance.now()) / 1000);
        if (restante <= 0) { salir(); return; }
        if (restante <= sesion.aviso_segundos) {
            aviso.querySelector('#ss-sesion-tiempo').textContent =
                'La sesión se cerrará en ' + Math.floor(restante / 60) + ' min ' + (restante % 60) + ' s.';
            if (!aviso.open) aviso.showModal();
        } else if (aviso.open) {
            aviso.close();
        }
    }
    function aplicar(datos) {
        if (!datos || typeof datos.id !== 'string' || !Number.isFinite(datos.expira) ||
                !Number.isFinite(datos.ahora) || !Number.isFinite(datos.aviso_segundos)) {
            throw new Error('No pudimos comprobar el vencimiento de la sesión.');
        }
        if (sesion && sesion.id !== datos.id) { location.reload(); return; }
        sesion = datos;
        vence = performance.now() + Math.max(0, datos.expira - datos.ahora) * 1000;
        mostrar();
    }
    async function consultar(actividad = false) {
        const version = ++verificacion;
        const respuesta = await fetchOriginal('/sesion/', {
            method: actividad ? 'POST' : 'GET', credentials: 'same-origin', cache: 'no-store',
            headers: actividad ? {'X-CSRFToken': csrf()} : {}, keepalive: actividad,
        });
        if (cerrando || version !== verificacion) return;
        if (respuesta.status === 401) { salir(); return; }
        if (!respuesta.ok) throw new Error('No pudimos comprobar la sesión. Inténtalo nuevamente.');
        const datos = await respuesta.json();
        if (version !== verificacion || cerrando) return;
        aplicar(datos);
        if (actividad) publicar({id: datos.id, expira: datos.expira});
    }
    async function renovar() {
        if (renovando || cerrando) return;
        if (!sesion) return comprobar();
        if (performance.now() >= vence) { salir(); return; }
        renovando = true;
        pendienteActividad = false;
        continuar.disabled = true;
        error.hidden = true;
        try {
            await consultar(true);
            ultimaRenovacion = performance.now();
        } catch (e) {
            error.textContent = e.message;
            error.hidden = false;
        } finally {
            renovando = false;
            continuar.disabled = false;
        }
    }
    async function comprobar() {
        if (comprobacion || renovando || cerrando) return;
        // No se registra actividad por abrir otra pestaña o volver al navegador.
        comprobacion = consultar().catch(() => {
            if (!sesion) {
                error.textContent = 'No pudimos comprobar tu sesión. Recarga la página para continuar.';
                error.hidden = false;
                if (!aviso.open) aviso.showModal();
            }
        }).finally(() => { comprobacion = null; });
        return comprobacion;
    }
    function actividad(evento) {
        if (!evento.isTrusted || document.hidden || aviso.open || !sesion || cerrando) return;
        if (performance.now() >= vence) { salir(); return; }
        pendienteActividad = true;
        if (performance.now() - ultimaRenovacion >= 15000) renovar();
    }
    continuar.addEventListener('click', renovar);
    aviso.querySelector('[data-sesion-salir]').addEventListener('click', () => salir(false));
    aviso.addEventListener('cancel', evento => evento.preventDefault());
    for (const nombre of ['pointerdown', 'keydown', 'input', 'scroll', 'touchstart']) {
        document.addEventListener(nombre, actividad, {passive: true, capture: true});
    }
    window.addEventListener('storage', evento => {
        if (cerrando || !sesion) return;
        if (evento.key === null || evento.key === 'access_token' && evento.newValue === null) {
            cerrando = true; limpiar(); location.replace('/'); return;
        }
        if (evento.key !== CLAVE || !evento.newValue) return;
        try {
            const dato = JSON.parse(evento.newValue);
            if (dato.id !== sesion.id) { location.reload(); return; }
            if (dato.cerrada) { cerrando = true; limpiar(); location.replace('/?sesion=caducada'); return; }
            comprobar();
        } catch (_) {}
    });
    formulario.addEventListener('submit', () => {
        if (sesion) publicar({id: sesion.id, cerrada: true});
        limpiar();
    });
    document.addEventListener('visibilitychange', () => {
        if (!document.hidden) { mostrar(); comprobar(); }
    });
    window.addEventListener('pageshow', evento => {
        if (evento.persisted) { mostrar(); comprobar(); }
    });
    window.fetch = async (...args) => {
        const respuesta = await fetchOriginal(...args);
        if (respuesta.headers?.get('X-SmartStock-Session-Expired') === '1') salir();
        return respuesta;
    };
    setInterval(() => {
        mostrar();
        if (pendienteActividad && !aviso.open && performance.now() - ultimaRenovacion >= 15000) renovar();
    }, 1000);
    setInterval(() => { if (!document.hidden) comprobar(); }, 30000);
    comprobar();
})();
