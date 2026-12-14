/* El catálogo con el alta individual en modal y la carga masiva por pasos.
 *
 * El alta y la edición son las mismas pantallas de siempre, pero se traen como
 * fragmento y se enseñan en un modal sin salir del listado. La carga masiva lee
 * la plantilla, pide la vista previa al servidor y solo importa lo que el usuario
 * confirma.
 */
(function () {
  "use strict";

  var modalProducto = document.getElementById("modal-producto");
  var panelProducto = modalProducto
    ? modalProducto.querySelector("[data-modal-producto-panel]")
    : null;
  var modalCarga = document.getElementById("modal-carga");
  var ultimoEnfocado = null;

  function hayModalAbierto() {
    return !!(
      (modalProducto && !modalProducto.hidden) ||
      (modalCarga && !modalCarga.hidden)
    );
  }

  function bloquearFondo() {
    document.body.classList.add("con-modal");
  }

  function desbloquearFondo() {
    if (!hayModalAbierto()) {
      document.body.classList.remove("con-modal");
    }
  }

  function abrirModal(modal, disparador) {
    if (!modal) {
      return;
    }
    ultimoEnfocado = disparador || null;
    modal.hidden = false;
    bloquearFondo();
  }

  function cerrarModal(modal) {
    if (!modal || modal.hidden) {
      return;
    }
    if (modal === modalProducto && panelProducto) {
      panelProducto.innerHTML = "";
      if (window.EditorRico && typeof window.EditorRico.limpiar === "function") {
        window.EditorRico.limpiar();
      }
    }
    modal.hidden = true;
    desbloquearFondo();
    if (ultimoEnfocado && typeof ultimoEnfocado.focus === "function") {
      ultimoEnfocado.focus();
    }
    ultimoEnfocado = null;
  }

  function conModalEnUrl(url) {
    return url + (url.indexOf("?") === -1 ? "?" : "&") + "modal=1";
  }

  function crear(etiqueta, clase, texto) {
    var elemento = document.createElement(etiqueta);
    if (clase) {
      elemento.className = clase;
    }
    if (texto !== undefined && texto !== null) {
      elemento.textContent = texto;
    }
    return elemento;
  }

  function leerJson(respuesta) {
    return respuesta.text().then(function (texto) {
      var datos = null;
      try {
        datos = JSON.parse(texto);
      } catch (error) {
        datos = null;
      }
      if (!respuesta.ok) {
        var mensaje =
          datos && datos.error
            ? datos.error
            : "El servidor respondió con un error (" + respuesta.status + ").";
        throw new Error(mensaje);
      }
      if (!datos) {
        throw new Error("La respuesta del servidor no es válida.");
      }
      return datos;
    });
  }

  /* ------------------------------------------------ el modal de un producto */

  function iniciarWidgets(raiz) {
    if (window.Metro && typeof window.Metro.initWidgets === "function") {
      window.Metro.initWidgets(raiz.querySelectorAll("[data-role]"));
    }
    if (window.AsistenteProducto) {
      window.AsistenteProducto.arrancar();
    }
    if (window.PrecioProducto) {
      window.PrecioProducto.arrancar();
    }
    if (window.EditorRico) {
      window.EditorRico.arrancar();
    }
    if (window.FotosProducto) {
      window.FotosProducto.arrancar();
    }
  }

  function errorEnFormulario(panel, mensaje) {
    var caja = panel.querySelector("[data-producto-error]");
    if (!caja) {
      caja = crear("p", "carga-error");
      caja.setAttribute("data-producto-error", "");
      caja.setAttribute("role", "alert");
      var cuerpo = panel.querySelector(".modal-caja-cuerpo") || panel;
      cuerpo.insertBefore(caja, cuerpo.firstChild);
    }
    caja.textContent = mensaje;
    caja.hidden = false;
  }

  function prepararEnvioProducto(panel) {
    var formulario = panel.querySelector("[data-formulario-producto]");
    if (!formulario || formulario.dataset.envioListo === "1") {
      return;
    }
    formulario.dataset.envioListo = "1";
    formulario.addEventListener("submit", function (evento) {
      evento.preventDefault();
      if (formulario.dataset.enviando === "1") {
        return;
      }
      formulario.dataset.enviando = "1";
      var anterior = panel.querySelector("[data-producto-error]");
      if (anterior) {
        anterior.hidden = true;
      }
      var datos = new FormData(formulario);
      fetch(formulario.action, {
        method: "POST",
        body: datos,
        credentials: "same-origin",
        headers: {
          "X-Requested-With": "fetch",
          Accept: "application/json",
        },
      })
        .then(leerJson)
        .then(function (respuesta) {
          formulario.dataset.enviando = "";
          if (respuesta.ok) {
            window.location.href = respuesta.redirect || window.location.href;
            return;
          }
          if (respuesta.html) {
            panelProducto.innerHTML = respuesta.html;
            iniciarWidgets(panelProducto);
            prepararEnvioProducto(panelProducto);
            return;
          }
          errorEnFormulario(panelProducto, respuesta.error || "No se pudo guardar.");
        })
        .catch(function (error) {
          formulario.dataset.enviando = "";
          errorEnFormulario(panelProducto, error.message || "No se pudo guardar.");
        });
    });
  }

  function abrirProducto(url, disparador) {
    if (!modalProducto || !panelProducto) {
      window.location.href = url;
      return;
    }
    abrirModal(modalProducto, disparador);
    panelProducto.innerHTML =
      '<div class="modal-caja-cargando">' +
      '<span class="mif-refresh" aria-hidden="true"></span> Cargando…' +
      "</div>";
    fetch(conModalEnUrl(url), {
      credentials: "same-origin",
      headers: {
        "X-Requested-With": "fetch",
        Accept: "text/html",
      },
    })
      .then(function (respuesta) {
        if (!respuesta.ok) {
          throw new Error("No se pudo abrir la ficha.");
        }
        return respuesta.text();
      })
      .then(function (html) {
        panelProducto.innerHTML = html;
        iniciarWidgets(panelProducto);
        prepararEnvioProducto(panelProducto);
        var primero = panelProducto.querySelector(
          "input:not([type=hidden]), select, textarea"
        );
        if (primero && typeof primero.focus === "function") {
          primero.focus({ preventScroll: true });
        }
      })
      .catch(function () {
        cerrarModal(modalProducto);
        window.location.href = url;
      });
  }

  /* ------------------------------------------------- la carga masiva */

  if (modalCarga) {
    var secciones = Array.prototype.slice.call(
      modalCarga.querySelectorAll("[data-seccion-carga]")
    );
    var pasos = Array.prototype.slice.call(
      modalCarga.querySelectorAll("[data-paso-carga]")
    );
    var cuenta = modalCarga.querySelector("[data-carga-cuenta]");
    var barra = modalCarga.querySelector(".progress-component .bar");
    var entrada = modalCarga.querySelector("[data-carga-archivo]");
    var cajaError = modalCarga.querySelector("[data-carga-error]");
    var botonRevisar = modalCarga.querySelector("[data-carga-revisar]");
    var botonImportar = modalCarga.querySelector("[data-carga-importar]");
    var botonVolver = modalCarga.querySelector("[data-carga-volver]");
    var botonCerrar = modalCarga.querySelector("[data-cerrar-carga]");
    var botonVer = modalCarga.querySelector("[data-carga-ver]");
    var cajaResumen = modalCarga.querySelector("[data-carga-resumen]");
    var cajaVista = modalCarga.querySelector("[data-carga-vista]");
    var cajaResultado = modalCarga.querySelector("[data-carga-resultado]");
    var notaFotos = modalCarga.querySelector("[data-carga-nota-fotos]");
    var urlRevisar = modalCarga.dataset.urlRevisar;
    var urlImportar = modalCarga.dataset.urlImportar;
    var archivo = null;
    var paso = 1;
    var importados = 0;
    var huboImportacion = false;

    function irPaso(numero) {
      paso = numero;
      secciones.forEach(function (seccion) {
        seccion.hidden = Number(seccion.dataset.seccionCarga) !== numero;
      });
      pasos.forEach(function (item) {
        var suyo = Number(item.dataset.pasoCarga);
        var enlace = item.querySelector("a");
        item.classList.toggle("paso-activo", suyo === numero);
        item.classList.toggle("paso-hecho", suyo < numero);
        if (enlace) {
          if (suyo === numero) {
            enlace.setAttribute("aria-current", "step");
          } else {
            enlace.removeAttribute("aria-current");
          }
        }
      });
      if (cuenta) {
        cuenta.textContent = numero + " de 3";
      }
      if (barra) {
        barra.style.width = Math.round((numero / 3) * 100) + "%";
      }
    }

    function resetCarga() {
      archivo = null;
      importados = 0;
      huboImportacion = false;
      if (entrada) {
        entrada.value = "";
      }
      if (cajaError) {
        cajaError.hidden = true;
        cajaError.textContent = "";
      }
      if (cajaResumen) {
        cajaResumen.innerHTML = "";
      }
      if (cajaVista) {
        cajaVista.innerHTML = "";
      }
      if (cajaResultado) {
        cajaResultado.innerHTML = "";
      }
      if (notaFotos) {
        notaFotos.hidden = true;
      }
      if (botonImportar) {
        botonImportar.disabled = true;
      }
      irPaso(1);
    }

    function mostrarErrorCarga(texto) {
      if (!cajaError) {
        return;
      }
      cajaError.textContent = texto;
      cajaError.hidden = false;
      cajaError.scrollIntoView({ block: "nearest" });
    }

    function formularioArchivo() {
      var datos = new FormData();
      datos.append("archivo", archivo);
      var token = modalCarga.querySelector('input[name="csrfmiddlewaretoken"]');
      if (token && token.value) {
        datos.append("csrfmiddlewaretoken", token.value);
      }
      return datos;
    }

    function ocupar(boton, ocupado) {
      if (!boton) {
        return;
      }
      boton.disabled = !!ocupado;
      boton.setAttribute("aria-busy", ocupado ? "true" : "false");
    }

    function tarjetaDato(etiqueta, valor, clase) {
      var caja = crear("div", "carga-dato" + (clase ? " " + clase : ""));
      caja.appendChild(crear("span", "carga-dato-valor", String(valor)));
      caja.appendChild(crear("span", "carga-dato-etiqueta", etiqueta));
      return caja;
    }

    function tablaFilas(filas, conEstado) {
      var caja = crear("div", "carga-tabla-caja");
      var tabla = crear("table", "table small carga-tabla");
      var cabecera = crear("thead");
      var filaCabecera = crear("tr");
      ["Fila", "Estado", "Descripción", "Errores", "Fotos"].forEach(
        function (texto) {
          filaCabecera.appendChild(crear("th", "", texto));
        }
      );
      cabecera.appendChild(filaCabecera);
      tabla.appendChild(cabecera);
      var cuerpo = crear("tbody");
      filas.forEach(function (fila) {
        var tr = crear("tr", fila.valido ? "" : "carga-fila-error");
        tr.appendChild(crear("td", "carga-numero", String(fila.numero)));
        var tdEstado = crear("td");
        var estadoTexto =
          fila.estado === "importado"
            ? "Importado"
            : fila.valido
            ? "Listo"
            : "Con errores";
        var chip = crear(
          "span",
          "chip soft " +
            (fila.estado === "importado"
              ? "success"
              : fila.valido
              ? "primary"
              : "alert"),
          estadoTexto
        );
        tdEstado.appendChild(chip);
        tr.appendChild(tdEstado);
        tr.appendChild(crear("td", "", fila.descripcion || "—"));
        var tdErrores = crear("td");
        if (fila.errores && fila.errores.length) {
          var lista = crear("ul", "carga-errores");
          fila.errores.forEach(function (error) {
            lista.appendChild(crear("li", "", error));
          });
          tdErrores.appendChild(lista);
        } else {
          tdErrores.textContent = "—";
        }
        tr.appendChild(tdErrores);
        tr.appendChild(crear("td", "carga-numero", String(fila.fotos || 0)));
        cuerpo.appendChild(tr);
      });
      tabla.appendChild(cuerpo);
      caja.appendChild(tabla);
      return caja;
    }

    function pintarVistaPrevia(datos) {
      var resumen = datos.resumen || {};
      cajaResumen.innerHTML = "";
      cajaResumen.appendChild(tarjetaDato("Filas leídas", resumen.total || 0));
      cajaResumen.appendChild(
        tarjetaDato("Listas para importar", resumen.validos || 0, "carga-dato-bien")
      );
      cajaResumen.appendChild(
        tarjetaDato(
          "Con errores",
          resumen.con_errores || 0,
          resumen.con_errores ? "carga-dato-mal" : ""
        )
      );
      var filas = datos.filas || [];
      var conFotos = filas.filter(function (fila) {
        return fila.fotos > 0;
      }).length;
      if (notaFotos) {
        notaFotos.textContent = conFotos
          ? "Se cargarán las fotos indicadas en " +
            conFotos +
            " fila(s) al confirmar la importación."
          : "";
        notaFotos.hidden = !conFotos;
      }
      var mostradas = filas.slice(0, 250);
      cajaVista.innerHTML = "";
      cajaVista.appendChild(tablaFilas(mostradas));
      if (filas.length > mostradas.length) {
        cajaVista.appendChild(
          crear(
            "p",
            "ayuda",
            "Se muestran las primeras " +
              mostradas.length +
              " de " +
              filas.length +
              " filas; la importación procesa todas."
          )
        );
      }
      var validos = resumen.validos || 0;
      if (botonImportar) {
        botonImportar.disabled = validos === 0;
        botonImportar.innerHTML =
          '<span class="mif-checkmark" aria-hidden="true"></span> Importar ' +
          (validos === 1 ? "1 producto" : validos + " productos");
      }
    }

    function pintarResultado(datos) {
      cajaResultado.innerHTML = "";
      var resumen = crear("div", "carga-resumen");
      resumen.appendChild(
        tarjetaDato("Importados", datos.importados || 0, "carga-dato-bien")
      );
      resumen.appendChild(
        tarjetaDato(
          "Con errores",
          datos.con_errores || 0,
          datos.con_errores ? "carga-dato-mal" : ""
        )
      );
      resumen.appendChild(tarjetaDato("Total", datos.total || 0));
      cajaResultado.appendChild(resumen);
      cajaResultado.appendChild(
        crear(
          "p",
          "ayuda",
          datos.importados
            ? "Los productos importados ya están disponibles en el catálogo."
            : "No se importó ningún producto. Corrija los errores y vuelva a intentarlo."
        )
      );
      var filas = datos.filas || [];
      if (filas.length) {
        cajaResultado.appendChild(tablaFilas(filas));
      }
    }

    function revisarArchivo() {
      if (!entrada || !entrada.files || !entrada.files[0]) {
        mostrarErrorCarga("Elija un archivo Excel (.xlsx) o CSV.");
        return;
      }
      archivo = entrada.files[0];
      if (cajaError) {
        cajaError.hidden = true;
      }
      ocupar(botonRevisar, true);
      fetch(urlRevisar, {
        method: "POST",
        body: formularioArchivo(),
        credentials: "same-origin",
        headers: {
          "X-Requested-With": "fetch",
          Accept: "application/json",
        },
      })
        .then(leerJson)
        .then(function (datos) {
          ocupar(botonRevisar, false);
          if (!datos.ok) {
            mostrarErrorCarga(datos.error || "No se pudo revisar el archivo.");
            return;
          }
          pintarVistaPrevia(datos);
          irPaso(2);
        })
        .catch(function (error) {
          ocupar(botonRevisar, false);
          mostrarErrorCarga(error.message || "No se pudo revisar el archivo.");
        });
    }

    function importarArchivo() {
      if (!archivo) {
        mostrarErrorCarga("Elija un archivo Excel (.xlsx) o CSV.");
        irPaso(1);
        return;
      }
      ocupar(botonImportar, true);
      fetch(urlImportar, {
        method: "POST",
        body: formularioArchivo(),
        credentials: "same-origin",
        headers: {
          "X-Requested-With": "fetch",
          Accept: "application/json",
        },
      })
        .then(leerJson)
        .then(function (datos) {
          ocupar(botonImportar, false);
          if (!datos.ok) {
            irPaso(1);
            mostrarErrorCarga(datos.error || "No se pudo importar el archivo.");
            return;
          }
          importados = datos.importados || 0;
          if (importados > 0) {
            huboImportacion = true;
          }
          pintarResultado(datos);
          irPaso(3);
        })
        .catch(function (error) {
          ocupar(botonImportar, false);
          mostrarErrorCarga(error.message || "No se pudo importar el archivo.");
        });
    }

    function cerrarCarga() {
      var recargar = huboImportacion;
      cerrarModal(modalCarga);
      if (recargar) {
        window.location.reload();
      }
    }

    if (entrada) {
      entrada.addEventListener("change", function () {
        archivo = entrada.files && entrada.files[0] ? entrada.files[0] : null;
        if (cajaError) {
          cajaError.hidden = true;
        }
      });
    }
    if (botonRevisar) {
      botonRevisar.addEventListener("click", revisarArchivo);
    }
    if (botonImportar) {
      botonImportar.addEventListener("click", importarArchivo);
    }
    if (botonVolver) {
      botonVolver.addEventListener("click", function () {
        irPaso(1);
      });
    }
    if (botonCerrar) {
      botonCerrar.addEventListener("click", cerrarCarga);
    }
    if (botonVer) {
      botonVer.addEventListener("click", function () {
        window.location.reload();
      });
    }
    modalCarga.addEventListener("click", function (evento) {
      if (evento.target.closest("[data-ir-carga]")) {
        evento.preventDefault();
        var numero = Number(evento.target.closest("[data-ir-carga]").dataset.irCarga);
        if (numero === 1 || (numero === 2 && cajaVista.children.length) || (numero === 3 && cajaResultado.children.length)) {
          irPaso(numero);
        }
      }
    });

    window.abrirCargaMasiva = function (disparador) {
      resetCarga();
      abrirModal(modalCarga, disparador || null);
    };
    window.cerrarCargaMasiva = cerrarCarga;
  }

  /* ------------------------------------------------------------ eventos */

  document.addEventListener("submit", function (evento) {
    var formulario = evento.target.closest("form[data-confirmar-eliminar]");
    if (!formulario) {
      return;
    }
    evento.preventDefault();
    var confirmar = function () {
      formulario.submit();
    };
    if (!window.Metro || !Metro.dialog) {
      if (window.confirm(formulario.dataset.confirmarEliminar || "¿Eliminar el producto?")) {
        confirmar();
      }
      return;
    }
    Metro.dialog.create({
      title: formulario.dataset.titulo || "Eliminar el producto",
      content: formulario.dataset.confirmarEliminar,
      closeButton: true,
      defaultActions: false,
      clsDialog: "dialogo-confirmar",
      customButtons: [
        {
          text: formulario.dataset.aceptar || "Eliminarlo",
          cls: "js-dialog-close primary",
          onclick: confirmar,
        },
        { text: "Cancelar", cls: "js-dialog-close" },
      ],
    });
  });

  document.addEventListener("click", function (evento) {
    var enlaceProducto = evento.target.closest("[data-abrir-producto]");
    if (enlaceProducto) {
      evento.preventDefault();
      abrirProducto(enlaceProducto.href, enlaceProducto);
      return;
    }
    var abrirCarga = evento.target.closest("[data-abrir-carga]");
    if (abrirCarga && window.abrirCargaMasiva) {
      evento.preventDefault();
      window.abrirCargaMasiva(abrirCarga);
      return;
    }
    if (modalProducto && !modalProducto.hidden) {
      if (
        evento.target.closest("[data-cerrar-modal]") ||
        evento.target === modalProducto
      ) {
        evento.preventDefault();
        cerrarModal(modalProducto);
        return;
      }
    }
    if (modalCarga && !modalCarga.hidden) {
      if (
        evento.target.closest("[data-cerrar-carga]") ||
        evento.target === modalCarga
      ) {
        evento.preventDefault();
        if (window.cerrarCargaMasiva) {
          window.cerrarCargaMasiva();
        } else {
          cerrarModal(modalCarga);
        }
      }
    }
  });

  document.addEventListener("keydown", function (evento) {
    if (evento.key !== "Escape") {
      return;
    }
    if (modalProducto && !modalProducto.hidden) {
      cerrarModal(modalProducto);
    } else if (modalCarga && !modalCarga.hidden) {
      if (window.cerrarCargaMasiva) {
        window.cerrarCargaMasiva();
      } else {
        cerrarModal(modalCarga);
      }
    }
  });
})();
