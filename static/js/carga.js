/* Indicador compartido y bienvenida que acompaña la primera carga de datos. */
(() => {
    'use strict';
    const dialogo = document.getElementById('ss-carga');
    if (typeof dialogo?.showModal !== 'function') return;
    const texto = document.getElementById('ss-carga-texto');
    const pendientes = new Map();
    let temporizador = null;
    let saludoActivo = false, minimoCumplido = false, inicioTerminado = false;
    let esperaBienvenida, finBienvenida, controlador, originales;
    dialogo.addEventListener('cancel', evento => evento.preventDefault());

    function cerrarBienvenida() {
        if (!saludoActivo) return;
        saludoActivo = false;
        controlador?.abort();
        clearTimeout(esperaBienvenida);
        clearTimeout(finBienvenida);
        if (dialogo.open) dialogo.close();
        dialogo.replaceChildren(...originales);
        dialogo.classList.remove('ss-bienvenida');
        dialogo.setAttribute('aria-labelledby', 'ss-carga-texto');
    }

    function actualizar() {
        if (saludoActivo) {
            if (!minimoCumplido || !inicioTerminado || pendientes.size) {
                clearTimeout(finBienvenida);
                finBienvenida = null;
                return;
            }
            // La navegación puede encadenar la carga del módulo en otro microtask.
            if (finBienvenida == null) finBienvenida = setTimeout(() => {
                finBienvenida = null;
                if (saludoActivo && !pendientes.size) { cerrarBienvenida(); actualizar(); }
            }, 120);
            return;
        }
        if (!pendientes.size) {
            clearTimeout(temporizador);
            temporizador = null;
            if (dialogo.open) dialogo.close();
            return;
        }
        texto.textContent = [...pendientes.values()].at(-1);
        if (!dialogo.open && temporizador === null) {
            temporizador = setTimeout(() => {
                temporizador = null;
                dialogo.showModal();
            }, 120);
        }
    }

    const acceso = window.SSAccesoTransicion;
    const datos = acceso?.consumirInicio();
    const plantilla = document.getElementById('ss-bienvenida-template');
    if (datos && plantilla) {
        originales = [...dialogo.childNodes];
        dialogo.replaceChildren(plantilla.content.cloneNode(true));
        dialogo.classList.add('ss-bienvenida');
        dialogo.setAttribute('aria-labelledby', 'ss-bienvenida-titulo');
        const titulo = dialogo.querySelector('[data-bienvenida-titulo]');
        const logo = dialogo.querySelector('[data-bienvenida-logo]');
        const respaldo = dialogo.querySelector('[data-bienvenida-respaldo]');
        titulo.textContent = 'Bienvenido a ' + datos.nombre;
        logo.alt = 'Logo de ' + datos.nombre;
        saludoActivo = true;
        controlador = new AbortController();
        dialogo.showModal();
        titulo.focus({preventScroll: true});
        acceso.prepararLogo(logo, datos.logo, respaldo, controlador.signal).then(() => {
            if (!saludoActivo) return;
            // El mínimo empieza con la imagen decodificada o su respaldo visible.
            esperaBienvenida = setTimeout(() => {
                minimoCumplido = true;
                actualizar();
            }, acceso.duracion);
        });
        const listo = () => {
            // Dejar que todos los módulos registren sus solicitudes iniciales.
            setTimeout(() => { inicioTerminado = true; actualizar(); }, 0);
        };
        if (document.readyState === 'complete') listo();
        else document.addEventListener('DOMContentLoaded', listo, {once: true});
        window.addEventListener('pagehide', cerrarBienvenida, {once: true});
    }

    window.SmartStockCarga = async (mensaje, tarea) => {
        const solicitud = Symbol();
        pendientes.set(solicitud, mensaje);
        actualizar();
        try {
            return await tarea();
        } finally {
            pendientes.delete(solicitud);
            actualizar();
        }
    };
})();
