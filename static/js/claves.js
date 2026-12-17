/* El ojito para ver lo que se escribe en cualquier campo de clave.
 *
 * Se pone solo: busca los campos «password» que haya en la pantalla y les añade
 * un botón para mostrar u ocultar la clave. No cambia los formularios ni los
 * nombres de los campos; el valor viaja igual al servidor.
 */
(function () {
  "use strict";

  var OJO = '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M2 12s3.6-6 10-6 10 6 10 6-3.6 6-10 6S2 12 2 12Z"></path><circle cx="12" cy="12" r="2.6"></circle></svg>';
  var OJO_OCULTO = '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M3 3l18 18"></path><path d="M10.6 6.2A10.5 10.5 0 0 1 12 6c6.4 0 10 6 10 6a17.2 17.2 0 0 1-3.2 3.6"></path><path d="M6.2 6.8C3.6 8.5 2 12 2 12s3.6 6 10 6c1.3 0 2.4-.2 3.5-.6"></path><path d="M9.9 9.9a3 3 0 0 0 4.2 4.2"></path></svg>';

  function actualizarBoton(campo, boton) {
    var visible = campo.type === "text";
    boton.innerHTML = visible ? OJO_OCULTO : OJO;
    boton.setAttribute("aria-label", visible ? "Ocultar clave" : "Mostrar clave");
    boton.setAttribute("title", visible ? "Ocultar clave" : "Mostrar clave");
    boton.setAttribute("aria-pressed", visible ? "true" : "false");
  }

  function crearBoton(campo) {
    var boton = document.createElement("button");
    boton.type = "button";
    boton.className = "ver-clave-campo";
    boton.addEventListener("click", function (evento) {
      evento.preventDefault();
      campo.type = campo.type === "password" ? "text" : "password";
      actualizarBoton(campo, boton);
      campo.focus();
    });
    if (window.MutationObserver) {
      new MutationObserver(function () {
        actualizarBoton(campo, boton);
      }).observe(campo, { attributes: true, attributeFilter: ["type"] });
    }
    actualizarBoton(campo, boton);
    return boton;
  }

  function mejorar(campo) {
    if (!campo || campo.type !== "password" || campo.dataset.claveLista === "1") {
      return;
    }
    if (!campo.parentNode) {
      return;
    }
    campo.dataset.claveLista = "1";

    var envoltura = document.createElement("span");
    envoltura.className = "clave-envoltura";

    var metro = campo.closest(".input");
    var caja = metro || campo;
    caja.parentNode.insertBefore(envoltura, caja);
    envoltura.appendChild(caja);
    if (metro) {
      envoltura.classList.add("clave-envoltura-metro");
    }
    envoltura.appendChild(crearBoton(campo));
  }

  function escanear(raiz) {
    if (!raiz || !raiz.querySelectorAll) {
      return;
    }
    if (raiz.matches && raiz.matches('input[type="password"]')) {
      mejorar(raiz);
    }
    var campos = raiz.querySelectorAll('input[type="password"]');
    for (var i = 0; i < campos.length; i += 1) {
      mejorar(campos[i]);
    }
  }

  var iniciado = false;

  function iniciar() {
    if (iniciado) {
      return;
    }
    iniciado = true;
    escanear(document);
    if (window.MutationObserver) {
      new MutationObserver(function (cambios) {
        for (var i = 0; i < cambios.length; i += 1) {
          var nodos = cambios[i].addedNodes;
          for (var j = 0; j < nodos.length; j += 1) {
            if (nodos[j].nodeType === 1) {
              escanear(nodos[j]);
            }
          }
        }
      }).observe(document.documentElement, { childList: true, subtree: true });
    }
    document.addEventListener("focusin", function (evento) {
      var campo = evento.target;
      if (campo && campo.matches && campo.matches('input[type="password"]')) {
        mejorar(campo);
      }
    });
  }

  if (document.readyState === "loading") {
    if (document.body) {
      iniciar();
    }
    document.addEventListener("DOMContentLoaded", iniciar);
  } else {
    iniciar();
  }
})();
