/* La vista previa del banner de la tienda mientras se edita su configuración. */
(function () {
  "use strict";

  function limpiarHtml(html) {
    var caja = document.createElement("div");
    caja.innerHTML = html || "";
    Array.prototype.forEach.call(
      caja.querySelectorAll("script, style, iframe, object, embed"),
      function (nodo) {
        nodo.parentNode.removeChild(nodo);
      }
    );
    Array.prototype.forEach.call(caja.querySelectorAll("*"), function (nodo) {
      Array.prototype.slice.call(nodo.attributes).forEach(function (atributo) {
        var nombre = atributo.name.toLowerCase();
        if (nombre.indexOf("on") === 0) {
          nodo.removeAttribute(atributo.name);
        } else if (
          (nombre === "href" || nombre === "src") &&
          /^\s*javascript:/i.test(atributo.value)
        ) {
          nodo.removeAttribute(atributo.name);
        }
      });
    });
    return caja.innerHTML;
  }

  function arrancar() {
    var vista = document.querySelector("[data-banner-preview]");
    if (!vista) {
      return;
    }
    var formulario = vista.closest("form");
    if (!formulario) {
      return;
    }
    var caja = vista.querySelector("[data-banner-preview-caja]");
    var avatar = vista.querySelector("[data-banner-preview-avatar]");
    var letra = vista.querySelector("[data-banner-preview-letra]");
    var nombre = vista.querySelector("[data-banner-preview-nombre]");
    var resena = vista.querySelector("[data-banner-preview-resena]");
    var inputNombre = formulario.querySelector('[name="nombre"]');
    var inputDescripcion = formulario.querySelector('[name="descripcion"]');
    var inputResena = formulario.querySelector('[name="resena"]');
    var inputColor = formulario.querySelector('[name="color_primario"]');
    var selectorColor = formulario.querySelector("[data-color-selector]");

    function textoDe(elemento) {
      return elemento ? (elemento.value || "").trim() : "";
    }

    function pintarNombre() {
      var valor = textoDe(inputNombre) || "Nombre de la tienda";
      if (nombre) {
        nombre.textContent = valor;
      }
      if (letra) {
        letra.textContent = valor.charAt(0).toUpperCase();
      }
    }

    function pintarResena() {
      if (!resena) {
        return;
      }
      var html = inputResena ? inputResena.value || "" : "";
      var descripcion = textoDe(inputDescripcion);
      resena.innerHTML = "";
      if (html.trim()) {
        if (html.indexOf("<") !== -1) {
          resena.innerHTML = limpiarHtml(html);
        } else {
          var parrafoHtml = document.createElement("p");
          parrafoHtml.textContent = html.trim();
          resena.appendChild(parrafoHtml);
        }
      } else {
        var parrafo = document.createElement("p");
        parrafo.textContent = descripcion || "Productos publicados con factura electrónica y atención directa.";
        resena.appendChild(parrafo);
      }
    }

    function pintarColor(origen) {
      var valor = origen === selectorColor && selectorColor
        ? selectorColor.value
        : textoDe(inputColor);
      if (!/^#[0-9a-f]{6}$/i.test(valor) && selectorColor) {
        valor = selectorColor.value;
      }
      if (/^#[0-9a-f]{6}$/i.test(valor) && caja) {
        caja.style.setProperty("--banner-color", valor);
      }
    }

    function actualizar(evento) {
      pintarNombre();
      pintarResena();
      pintarColor(evento && evento.target);
    }

    formulario.addEventListener("input", actualizar);
    formulario.addEventListener("change", actualizar);
    pintarNombre();
    pintarResena();
    pintarColor();
  }

  if (document.readyState === "loading") {
    document.addEventListener("DOMContentLoaded", arrancar);
  } else {
    arrancar();
  }
})();
