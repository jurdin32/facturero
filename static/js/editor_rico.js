/* La descripción larga del producto con RichTextEditor.
 *
 * Se mantiene una instancia independiente por cada campo `[data-editor-rico]`,
 * guardada en un mapa por el id único de su contenedor. Así puede haber varios
 * editores en la misma página (o en el modal que se vuelve a abrir) sin que uno
 * sobrescriba al otro. El HTML se lee de la instancia al enviar, nunca de "la
 * última que tuvo el foco".
 */
(function () {
  "use strict";

  var editores = {};
  var contador = 0;

  function destruirInstancia(id, instancia) {
    try {
      if (instancia && typeof instancia.prepareDestroy === "function") {
        instancia.prepareDestroy();
      }
      if (instancia && typeof instancia.destroy === "function") {
        instancia.destroy();
      }
    } catch (error) {
      // La instancia ya no existe o el contenedor se retiró del documento.
    }
    delete editores[id];
  }

  function limpiar() {
    Object.keys(editores).forEach(function (id) {
      var host = document.getElementById(id);
      if (!host || !document.body.contains(host)) {
        destruirInstancia(id, editores[id]);
      }
    });
  }

  function ponerValor(campo, html) {
    if (!campo || campo.value === html) {
      return;
    }
    campo.value = html;
    campo.dispatchEvent(new Event("input", { bubbles: true }));
  }

  function sincronizar(formulario) {
    if (!formulario) {
      return;
    }
    Array.prototype.forEach.call(
      formulario.querySelectorAll("[data-editor-rico]"),
      function (caja) {
        var host = caja.querySelector("[data-editor-host]");
        var campo = caja.querySelector("[data-campo]");
        var instancia = host ? editores[host.id] : null;
        if (campo && instancia) {
          ponerValor(campo, instancia.getHTMLCode());
        }
      }
    );
  }

  function montar(caja) {
    if (!caja || caja.dataset.editorRicoListo === "1") {
      return;
    }
    var host = caja.querySelector("[data-editor-host]");
    var campo = caja.querySelector("[data-campo]");
    if (!host || !campo || !window.RichTextEditor) {
      return;
    }
    contador += 1;
    var id = "editor-rico-" + contador;
    host.id = id;
    host.innerHTML = "";
    caja.dataset.editorRicoListo = "1";

    var configuracion = {
      toolbar: caja.dataset.editorToolbar || "producto",
      toolbar_producto:
        "{bold,italic,underline,strike,forecolor,backcolor}" +
        "|{justifyleft,justifycenter,justifyright,justifyfull}" +
        "|{insertorderedlist,insertunorderedlist,indent,outdent,insertblockquote}" +
        "|{paragraphs:toggle,fontsize:toggle,lineheight}" +
        " / {removeformat,find}|{insertlink,inserttable,insertcode}" +
        "|{preview,code,selectall}" +
        " #{fullscreenenter,fullscreenexit,undo,redo}",
      toolbar_resumen:
        "{bold,italic,underline,strike,forecolor,backcolor}" +
        "|{justifyleft,justifycenter,justifyright,justifyfull}" +
        "|{insertorderedlist,insertunorderedlist,insertblockquote}" +
        "|{removeformat}|{insertlink}" +
        "|{preview,code,selectall}" +
        " #{fullscreenenter,fullscreenexit,undo,redo}",
      height: caja.dataset.editorAlto || "340px",
      placeholder: caja.dataset.editorPlaceholder || "Materiales, medidas, qué incluye…",
      skin: "rounded-corner",
    };
    var instancia = new window.RichTextEditor("#" + id, configuracion);
    editores[id] = instancia;
    instancia.setHTMLCode(campo.value || "");
    instancia.attachEvent("change", function () {
      ponerValor(campo, instancia.getHTMLCode());
    });

    var formulario = caja.closest("form");
    if (formulario && formulario.dataset.editorRicoEnvio !== "1") {
      formulario.dataset.editorRicoEnvio = "1";
      formulario.addEventListener("submit", function () {
        sincronizar(formulario);
      });
    }
  }

  function arrancar() {
    limpiar();
    Array.prototype.forEach.call(
      document.querySelectorAll("[data-editor-rico]"),
      montar
    );
  }

  if (document.readyState === "loading") {
    document.addEventListener("DOMContentLoaded", arrancar);
  } else {
    arrancar();
  }

  window.EditorRico = {
    arrancar: arrancar,
    montar: montar,
    limpiar: limpiar,
    sincronizar: sincronizar,
    editores: editores,
  };
})();
