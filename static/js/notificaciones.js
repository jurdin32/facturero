/* Los mensajes y confirmaciones de la aplicación, con SweetAlert2.
 *
 * Los avisos del servidor (guardado, modificación, eliminación, errores…) se
 * muestran como modales claros y se cierran solos después de unos segundos.
 * Las confirmaciones esperan a que la persona decida. */
(function () {
  "use strict";

  function colorMarca() {
    var valor = window
      .getComputedStyle(document.documentElement)
      .getPropertyValue("--marca")
      .trim();
    return valor || "#1570ef";
  }

  function normalizarTipo(tipo) {
    var etiqueta = String(tipo || "info").toLowerCase();
    if (etiqueta.indexOf("error") >= 0) return "error";
    if (etiqueta.indexOf("warning") >= 0) return "warning";
    if (etiqueta.indexOf("success") >= 0) return "success";
    return "info";
  }

  function tituloDeAccion(texto, tipo) {
    if (tipo === "error") return "No se pudo completar";
    if (tipo === "warning") return "Atención";
    if (tipo === "info") return "Información";
    if (/elimin|borrad/i.test(texto)) return "Registro eliminado";
    if (/anulad|cancelad/i.test(texto)) return "Operación completada";
    if (/cread|registrad|agregad|añadid/i.test(texto)) return "Registro creado";
    if (/guard|actualiz|configur|modific/i.test(texto)) return "Cambios guardados";
    if (/enviad|publicad|respondid/i.test(texto)) return "Acción completada";
    return "Operación realizada";
  }

  function tiempoDeCierre(tipo) {
    if (tipo === "error") return 5200;
    if (tipo === "warning") return 4400;
    if (tipo === "info") return 3400;
    return 3000;
  }

  function botonDeTipo(tipo) {
    return tipo === "error" || tipo === "warning" ? "Entendido" : "Aceptar";
  }

  function escaparHtml(texto) {
    return String(texto)
      .replace(/&/g, "&amp;")
      .replace(/</g, "&lt;")
      .replace(/>/g, "&gt;")
      .replace(/"/g, "&quot;")
      .replace(/'/g, "&#39;");
  }

  if (!window.Swal) {
    window.mensajeSistema = function (opciones) {
      opciones = opciones || {};
      var textos = opciones.textos || [opciones.texto];
      var contenido = textos
        .filter(Boolean)
        .map(function (texto) { return String(texto).trim(); })
        .filter(Boolean);
      window.alert([opciones.titulo || "Mensaje del sistema"].concat(contenido).join("\n\n"));
    };
    window.confirmarAccion = function (opciones) {
      opciones = opciones || {};
      return Promise.resolve(
        window.confirm(opciones.texto || opciones.titulo || "¿Confirma esta acción?")
      );
    };
    return;
  }

  window.mensajeSistema = function (opciones) {
    opciones = opciones || {};
    var tipo = normalizarTipo(opciones.tipo || "success");
    var textos = opciones.textos || [opciones.texto];
    textos = textos
      .filter(Boolean)
      .map(function (texto) { return String(texto).trim(); })
      .filter(Boolean);
    var contenido = textos.join(" ");
    var titulo = opciones.titulo || tituloDeAccion(contenido, tipo);
    var datos = {
      icon: tipo,
      title: titulo,
      confirmButtonText: opciones.boton || botonDeTipo(tipo),
      confirmButtonColor: colorMarca(),
      timer: opciones.timer !== undefined ? opciones.timer : tiempoDeCierre(tipo),
      timerProgressBar: true,
      customClass: {
        popup: textos.length > 1 ? "swal2-app swal2-app-lista" : "swal2-app",
      },
    };
    if (textos.length > 1) {
      datos.html =
        '<ul class="swal2-lista">' +
        textos
          .map(function (texto) {
            return "<li>" + escaparHtml(texto) + "</li>";
          })
          .join("") +
        "</ul>";
    } else {
      datos.text = contenido || undefined;
    }
    if (!datos.timer || datos.timer <= 0) {
      delete datos.timer;
      delete datos.timerProgressBar;
    }
    return window.Swal.fire(datos);
  };

  window.confirmarAccion = function (opciones) {
    opciones = opciones || {};
    var peligro = Boolean(opciones.peligro);
    return window.Swal.fire({
      icon: peligro ? "warning" : "question",
      title: opciones.titulo || "¿Confirma esta acción?",
      text: opciones.texto || "Revise los datos antes de continuar.",
      showCancelButton: true,
      confirmButtonText: opciones.confirmar || "Sí, continuar",
      cancelButtonText: opciones.cancelar || "Cancelar",
      confirmButtonColor: peligro ? "#b42318" : colorMarca(),
      cancelButtonColor: "#6b7280",
      reverseButtons: true,
      focusCancel: true,
      customClass: { popup: "swal2-app" },
    }).then(function (resultado) {
      return Boolean(resultado.isConfirmed);
    });
  };

  function iniciarMensajesDelServidor() {
    var contenedor = document.querySelector("[data-mensajes-sistema]");
    if (!contenedor) return;
    var nodos = Array.prototype.slice.call(contenedor.querySelectorAll("[data-aviso]"));
    if (!nodos.length) return;
    var tipos = nodos.map(function (nodo) {
      return nodo.getAttribute("data-aviso") || "info";
    });
    var tipo = "success";
    if (tipos.some(function (valor) { return normalizarTipo(valor) === "error"; })) {
      tipo = "error";
    } else if (tipos.some(function (valor) { return normalizarTipo(valor) === "warning"; })) {
      tipo = "warning";
    } else if (
      tipos.some(function (valor) { return normalizarTipo(valor) === "info"; }) &&
      !tipos.some(function (valor) { return normalizarTipo(valor) === "success"; })
    ) {
      tipo = "info";
    }
    var textos = nodos.map(function (nodo) { return nodo.textContent.trim(); });
    contenedor.remove();
    window.mensajeSistema({ tipo: tipo, textos: textos });
  }

  document.addEventListener("submit", function (evento) {
    var objetivo = evento.target;
    if (!objetivo || typeof objetivo.closest !== "function") return;
    var formulario = objetivo.closest("form[data-confirmar]");
    if (!formulario || evento.defaultPrevented) return;
    evento.preventDefault();
    window.confirmarAccion({
      titulo: formulario.dataset.titulo || "¿Confirma esta acción?",
      texto: formulario.getAttribute("data-confirmar") || "¿Desea continuar?",
      confirmar: formulario.dataset.aceptar || "Sí, continuar",
      peligro: formulario.dataset.peligro === "1",
    }).then(function (confirmado) {
      if (confirmado) {
        formulario.submit();
      }
    });
  });

  document.addEventListener("click", function (evento) {
    var objetivo = evento.target;
    if (!objetivo || typeof objetivo.closest !== "function") return;
    var boton = objetivo.closest("button[data-confirmar]");
    if (!boton) return;
    var formulario = boton.form;
    if (!formulario) return;
    if (!formulario.noValidate && formulario.checkValidity && !formulario.checkValidity()) {
      return;
    }
    evento.preventDefault();
    window.confirmarAccion({
      titulo: boton.dataset.titulo || "¿Confirma esta acción?",
      texto: boton.getAttribute("data-confirmar") || "¿Desea continuar?",
      confirmar: boton.dataset.aceptar || "Sí, continuar",
      peligro: boton.dataset.peligro === "1",
    }).then(function (confirmado) {
      if (!confirmado) return;
      if (boton.name) {
        var oculto = document.createElement("input");
        oculto.type = "hidden";
        oculto.name = boton.name;
        oculto.value = boton.value;
        formulario.appendChild(oculto);
      }
      formulario.submit();
    });
  });

  if (document.readyState === "loading") {
    document.addEventListener("DOMContentLoaded", iniciarMensajesDelServidor);
  } else {
    iniciarMensajesDelServidor();
  }
})();
