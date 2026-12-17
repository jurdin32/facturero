/* Chat en tiempo real por WebSocket, con avisos, sonido y respaldo por sondeo. */
(function () {
  "use strict";

  const INTERVALO_HILO = 2500;
  const INTERVALO_AVISOS = 3000;
  const TITULO_BASE = document.title;

  let audio = null;
  let audioListo = false;

  function prepararAudio() {
    if (audioListo) return audio;
    try {
      const Contexto = window.AudioContext || window.webkitAudioContext;
      if (!Contexto) return null;
      audio = new Contexto();
      audioListo = true;
    } catch (error) {
      audio = null;
    }
    return audio;
  }

  function desbloquearAudio() {
    const contexto = prepararAudio();
    if (!contexto) return;
    if (contexto.state === "suspended") {
      contexto.resume().catch(function () {});
    }
  }

  document.addEventListener("pointerdown", desbloquearAudio, { once: true });
  document.addEventListener("keydown", desbloquearAudio, { once: true });

  function sonar() {
    const contexto = prepararAudio();
    if (!contexto) return;
    if (contexto.state === "suspended") {
      contexto.resume().catch(function () {});
    }
    const ahora = contexto.currentTime;
    [880, 1174.66].forEach(function (frecuencia, indice) {
      const oscilador = contexto.createOscillator();
      const volumen = contexto.createGain();
      oscilador.type = "sine";
      oscilador.frequency.value = frecuencia;
      const inicio = ahora + indice * 0.16;
      volumen.gain.setValueAtTime(0.0001, inicio);
      volumen.gain.exponentialRampToValueAtTime(0.16, inicio + 0.02);
      volumen.gain.exponentialRampToValueAtTime(0.0001, inicio + 0.22);
      oscilador.connect(volumen);
      volumen.connect(contexto.destination);
      oscilador.start(inicio);
      oscilador.stop(inicio + 0.24);
    });
  }

  function escapar(texto) {
    const nodo = document.createElement("span");
    nodo.textContent = texto || "";
    return nodo.innerHTML;
  }

  function urlSocket(ruta) {
    if (!ruta) return "";
    if (/^wss?:\/\//i.test(ruta)) return ruta;
    const protocolo = window.location.protocol === "https:" ? "wss:" : "ws:";
    return protocolo + "//" + window.location.host + ruta;
  }

  function mostrarAviso(datos) {
    if (!datos || !datos.url || !datos.mensaje_id) return;
    let caja = document.querySelector("[data-notificaciones-mensajes]");
    if (!caja) {
      caja = document.createElement("div");
      caja.className = "chat-avisos";
      caja.setAttribute("data-notificaciones-mensajes", "");
      caja.setAttribute("aria-live", "polite");
      document.body.appendChild(caja);
    }
    const aviso = document.createElement("a");
    aviso.className = "chat-aviso";
    aviso.href = datos.url;
    aviso.dataset.mensajeId = String(datos.mensaje_id);
    aviso.innerHTML =
      '<span class="chat-aviso-icono" aria-hidden="true">' +
      '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><path d="M21 12a8 8 0 0 1-8 8H7l-4 3v-5a8 8 0 0 1 8-8h2a8 8 0 0 1 8 2z"></path></svg>' +
      "</span>" +
      '<span class="chat-aviso-texto"><strong>' +
      escapar(datos.titulo || "Nuevo mensaje") +
      "</strong><span>" +
      escapar(datos.texto || "Tiene un mensaje nuevo.") +
      "</span></span>";
    caja.appendChild(aviso);
    window.setTimeout(function () {
      if (aviso.isConnected) aviso.remove();
    }, 7000);
  }

  function actualizarContadores(total) {
    const cantidad = Number(total) || 0;
    document.querySelectorAll("[data-mensajes-sin-leer]").forEach(function (nodo) {
      nodo.textContent = cantidad;
      nodo.hidden = cantidad === 0;
    });
    document.title = cantidad > 0 ? "(" + cantidad + ") " + TITULO_BASE : TITULO_BASE;
  }

  function actualizarContadoresTienda(total) {
    const cantidad = Number(total) || 0;
    document
      .querySelectorAll("[data-mensajes-tienda-sin-leer]")
      .forEach(function (nodo) {
        nodo.textContent = cantidad;
        nodo.hidden = cantidad === 0;
      });
  }

  function esVistaVendedor() {
    return document.body.dataset.mensajesTienda !== undefined;
  }

  function aplicarContador(total, vista) {
    if (vista === "vendedor" || esVistaVendedor()) {
      actualizarContadoresTienda(total);
    } else {
      actualizarContadores(total);
    }
  }

  function marcarUltimoAviso(clave, valor) {
    try {
      window.sessionStorage.setItem(clave, String(valor));
    } catch (error) {
      /* Sin almacenamiento: el aviso se recuerda solo mientras dure la página. */
    }
  }

  function leerUltimoAviso(clave) {
    try {
      return Number(window.sessionStorage.getItem(clave) || 0);
    } catch (error) {
      return 0;
    }
  }

  let hiloActivo = null;

  function limpiarFormulario(formulario, campo) {
    if (formulario) {
      formulario.reset();
      mostrarErrorChat(formulario, "");
      if (typeof formulario.actualizarArchivos === "function") {
        formulario.actualizarArchivos();
      }
    }
    if (campo) {
      campo.value = "";
      campo.defaultValue = "";
      campo.style.height = "auto";
      campo.focus();
    }
  }

  function mostrarErrorChat(formulario, texto) {
    if (!formulario) return;
    const aviso = formulario.querySelector("[data-chat-error]");
    if (!aviso) return;
    aviso.textContent = texto || "";
    aviso.hidden = !texto;
  }

  function tamanoLegible(bytes) {
    const numero = Number(bytes) || 0;
    if (numero < 1024) return numero + " B";
    if (numero < 1024 * 1024) return Math.round(numero / 1024) + " KB";
    return (numero / (1024 * 1024)).toFixed(1).replace(".", ",") + " MB";
  }

  function iniciarHilo(hilo) {
    const estado = {
      hilo: hilo,
      url: hilo.dataset.chatUrl || "",
      socketUrl: hilo.dataset.chatSocket || "",
      socket: null,
      socketAbierto: false,
      reintentos: 0,
      temporal: null,
      ultimo: Number(hilo.dataset.chatUltimo || 0),
      vista: hilo.dataset.chatVista || "cliente",
      conversacion: hilo.dataset.chatConversacion || "",
      nombreVendedor: hilo.dataset.chatNombreVendedor || "",
      consultando: false,
      enviando: false,
    };
    hiloActivo = estado;

    const formulario = document.querySelector("[data-chat-form]");
    const campo = formulario
      ? formulario.querySelector("textarea, input[type='text']")
      : null;
    const campoArchivos = formulario
      ? formulario.querySelector('input[type="file"][name="archivos"]')
      : null;
    const listaArchivos = formulario
      ? formulario.querySelector("[data-chat-archivos-lista]")
      : null;

    function archivosSeleccionados() {
      if (!campoArchivos || !campoArchivos.files) return [];
      return Array.prototype.slice.call(campoArchivos.files);
    }

    function quitarArchivo(indice) {
      const archivos = archivosSeleccionados();
      if (!campoArchivos) return;
      try {
        const transferencia = new DataTransfer();
        archivos.forEach(function (archivo, posicion) {
          if (posicion !== indice) transferencia.items.add(archivo);
        });
        campoArchivos.files = transferencia.files;
      } catch (error) {
        campoArchivos.value = "";
      }
      actualizarArchivos();
    }

    function actualizarArchivos() {
      if (!listaArchivos) return;
      const archivos = archivosSeleccionados();
      listaArchivos.innerHTML = "";
      listaArchivos.hidden = archivos.length === 0;
      archivos.forEach(function (archivo, indice) {
        const fila = document.createElement("span");
        fila.className = "chat-archivo-previo";
        const nombre = document.createElement("span");
        nombre.className = "chat-archivo-previo-nombre";
        nombre.textContent = archivo.name + " · " + tamanoLegible(archivo.size);
        nombre.title = archivo.name;
        const quitar = document.createElement("button");
        quitar.type = "button";
        quitar.setAttribute("aria-label", "Quitar " + archivo.name);
        quitar.title = "Quitar archivo";
        quitar.textContent = "×";
        quitar.addEventListener("click", function () {
          quitarArchivo(indice);
        });
        fila.appendChild(nombre);
        fila.appendChild(quitar);
        listaArchivos.appendChild(fila);
      });
    }

    if (formulario) formulario.actualizarArchivos = actualizarArchivos;
    if (campoArchivos) campoArchivos.addEventListener("change", actualizarArchivos);
    actualizarArchivos();

    if (campo) {
      campo.addEventListener("input", function () {
        campo.style.height = "auto";
        campo.style.height = Math.min(campo.scrollHeight, 110) + "px";
      });
      campo.addEventListener("keydown", function (evento) {
        if (evento.key === "Enter" && !evento.shiftKey) {
          evento.preventDefault();
          if (formulario.requestSubmit) formulario.requestSubmit();
          else formulario.dispatchEvent(new Event("submit", { cancelable: true }));
        }
      });
    }

    if (formulario) {
      formulario.addEventListener("submit", function (evento) {
        evento.preventDefault();
        if (estado.enviando) return;
        const texto = campo ? campo.value.trim() : "";
        const hayArchivos = archivosSeleccionados().length > 0;
        if (!texto && !hayArchivos) return;
        mostrarErrorChat(formulario, "");
        if (
          !hayArchivos &&
          estado.socket &&
          estado.socket.readyState === WebSocket.OPEN
        ) {
          try {
            estado.socket.send(JSON.stringify({ tipo: "mensaje", texto: texto }));
          } catch (error) {
            estado.socket.close();
          }
          limpiarFormulario(formulario, campo);
          return;
        }
        enviarPorHttp(estado, formulario, campo);
      });
    }

    if (estado.socketUrl) conectarHilo(estado);
  }

  function enviarPorHttp(estado, formulario, campo) {
    const datos = new FormData(formulario);
    estado.enviando = true;
    const boton = formulario.querySelector("[type='submit']");
    if (boton) boton.disabled = true;
    const accion = formulario.getAttribute("action") || window.location.href;
    fetch(accion, {
      method: "POST",
      body: datos,
      credentials: "same-origin",
      headers: { "X-Requested-With": "XMLHttpRequest" },
    })
      .then(function (respuesta) {
        return respuesta
          .json()
          .catch(function () {
            return {};
          })
          .then(function (datos) {
            return { ok: respuesta.ok, datos: datos || {} };
          });
      })
      .then(function (resultado) {
        const datos = resultado.datos || {};
        if (!resultado.ok || !datos.ok || !datos.mensaje) {
          if (datos.error) {
            mostrarErrorChat(formulario, datos.error);
            return;
          }
          window.location.reload();
          return;
        }
        mostrarErrorChat(formulario, "");
        agregarMensaje(estado, datos.mensaje, { alFinal: true });
        if (datos.url_nuevos) {
          estado.url = datos.url_nuevos;
          estado.hilo.dataset.chatUrl = datos.url_nuevos;
        }
        if (datos.conversacion_id) {
          estado.conversacion = String(datos.conversacion_id);
          estado.hilo.dataset.chatConversacion = estado.conversacion;
        }
        if (datos.ws_url && !estado.socketUrl) {
          estado.socketUrl = datos.ws_url;
          conectarHilo(estado);
        }
        if (datos.url_conversacion) {
          window.history.replaceState(null, "", datos.url_conversacion);
        }
        limpiarFormulario(formulario, campo);
      })
      .catch(function () {
        const textoError =
          "No se pudo enviar el mensaje. Revise su conexión e inténtelo otra vez.";
        if (formulario && formulario.querySelector("[data-chat-error]")) {
          mostrarErrorChat(formulario, textoError);
          return;
        }
        if (campo) {
          campo.setCustomValidity(textoError);
          campo.reportValidity();
          window.setTimeout(function () {
            campo.setCustomValidity("");
          }, 4000);
        }
      })
      .finally(function () {
        estado.enviando = false;
        if (boton) boton.disabled = false;
      });
  }

  function conectarHilo(estado) {
    if (!estado.socketUrl || estado.socket) return;
    let socket;
    try {
      socket = new WebSocket(urlSocket(estado.socketUrl));
    } catch (error) {
      iniciarRespaldoHilo(estado);
      return;
    }
    estado.socket = socket;
    socket.onopen = function () {
      estado.socketAbierto = true;
      estado.reintentos = 0;
      detenerRespaldoHilo(estado);
      try {
        socket.send(
          JSON.stringify({ tipo: "sincronizar", desde: estado.ultimo })
        );
      } catch (error) {
        /* la sincronización se reintenta al reconectar */
      }
      if (estado.ultimo > 0) enviarLeido(estado);
    };
    socket.onmessage = function (evento) {
      let datos;
      try {
        datos = JSON.parse(evento.data);
      } catch (error) {
        return;
      }
      atenderHilo(estado, datos);
    };
    socket.onclose = function () {
      estado.socket = null;
      estado.socketAbierto = false;
      iniciarRespaldoHilo(estado);
      const espera = Math.min(10000, 1000 * Math.pow(2, estado.reintentos));
      estado.reintentos += 1;
      window.setTimeout(function () {
        conectarHilo(estado);
      }, espera);
    };
    socket.onerror = function () {
      try {
        socket.close();
      } catch (error) {
        /* el cierre programa el respaldo */
      }
    };
  }

  function iniciarRespaldoHilo(estado) {
    if (estado.temporal) return;
    consultarHilo(estado);
    estado.temporal = window.setInterval(function () {
      consultarHilo(estado);
    }, INTERVALO_HILO);
  }

  function detenerRespaldoHilo(estado) {
    if (estado.temporal) {
      window.clearInterval(estado.temporal);
      estado.temporal = null;
    }
  }

  function enviarLeido(estado) {
    if (!estado.socket || estado.socket.readyState !== WebSocket.OPEN) return;
    if (!estado.ultimo) return;
    try {
      estado.socket.send(JSON.stringify({ tipo: "leido", hasta: estado.ultimo }));
    } catch (error) {
      /* se reintentará en el próximo mensaje */
    }
  }

  function atenderHilo(estado, datos) {
    if (!datos) return;
    if (datos.tipo === "contadores") {
      aplicarContador(datos.total, estado.vista);
      return;
    }
    if (datos.tipo === "mensaje" && datos.mensaje) {
      const nuevo = agregarMensaje(estado, datos.mensaje, { alFinal: false });
      if (!nuevo) return;
      if (esDeOtraParte(estado, datos.mensaje)) {
        sonar();
        if (document.hidden) {
          mostrarAviso({
            mensaje_id: datos.mensaje.id,
            titulo:
              estado.vista === "cliente"
                ? estado.nombreVendedor || "Nuevo mensaje"
                : "Nuevo mensaje",
            texto: "Tiene un mensaje nuevo en el chat.",
            url: window.location.href,
          });
        } else {
          enviarLeido(estado);
        }
      }
      return;
    }
    if (datos.tipo === "error") {
      const campo = document.querySelector("[data-chat-form] textarea");
      if (campo) {
        campo.setCustomValidity(datos.texto || "No se pudo enviar el mensaje.");
        campo.reportValidity();
        window.setTimeout(function () {
          campo.setCustomValidity("");
        }, 4000);
      }
    }
  }

  function agregarMensaje(estado, datos, opciones) {
    if (!datos || !datos.id) return false;
    if (estado.hilo.querySelector('[data-mensaje-id="' + datos.id + '"]')) return false;
    const vacio = estado.hilo.querySelector(".chat-vacio");
    if (vacio) vacio.remove();
    const estabaCerca =
      estado.hilo.scrollHeight - estado.hilo.scrollTop - estado.hilo.clientHeight < 140;
    estado.hilo.insertAdjacentHTML("beforeend", datos.html);
    if (Number(datos.id) > estado.ultimo) {
      estado.ultimo = Number(datos.id);
      estado.hilo.dataset.chatUltimo = String(estado.ultimo);
    }
    if (opciones && opciones.alFinal) {
      estado.hilo.scrollTop = estado.hilo.scrollHeight;
    } else if (estabaCerca) {
      estado.hilo.scrollTop = estado.hilo.scrollHeight;
    }
    return true;
  }

  function esDeOtraParte(estado, mensaje) {
    return estado.vista === "cliente" ? Boolean(mensaje.es_vendedor) : !mensaje.es_vendedor;
  }

  function consultarHilo(estado) {
    if (estado.consultando || !estado.url || document.hidden) return;
    if (estado.socket && estado.socket.readyState === WebSocket.OPEN) return;
    estado.consultando = true;
    fetch(estado.url + "?desde=" + encodeURIComponent(estado.ultimo), {
      credentials: "same-origin",
      headers: { "X-Requested-With": "XMLHttpRequest" },
    })
      .then(function (respuesta) {
        if (!respuesta.ok) throw new Error("http");
        return respuesta.json();
      })
      .then(function (datos) {
        if (!datos || !datos.ok) return;
        let sonaron = 0;
        (datos.mensajes || []).forEach(function (mensaje) {
          const nuevo = agregarMensaje(estado, mensaje, { alFinal: false });
          if (nuevo && esDeOtraParte(estado, mensaje)) {
            sonaron += 1;
          }
        });
        if (sonaron > 0) {
          sonar();
          marcarUltimoAviso(
            estado.vista === "cliente"
              ? "chat-ultimo-aviso-cliente"
              : "chat-ultimo-aviso-vendedor",
            estado.ultimo
          );
          if (document.hidden && estado.vista === "cliente") {
            mostrarAviso({
              mensaje_id: estado.ultimo,
              titulo: estado.nombreVendedor || "Nuevo mensaje",
              texto: "Tiene un mensaje nuevo en el chat.",
              url: window.location.href,
            });
          }
        }
        if (typeof datos.total_sin_leer === "number") {
          aplicarContador(datos.total_sin_leer, estado.vista);
        }
      })
      .catch(function () {})
      .finally(function () {
        estado.consultando = false;
      });
  }

  function consultarAvisos() {
    const url = document.body.dataset.mensajesPendientesUrl;
    if (!url || document.hidden) return;
    fetch(url, {
      credentials: "same-origin",
      headers: { "X-Requested-With": "XMLHttpRequest" },
    })
      .then(function (respuesta) {
        if (!respuesta.ok) throw new Error("http");
        return respuesta.json();
      })
      .then(function (datos) {
        if (!datos || !datos.ok) return;
        if (esVistaVendedor()) {
          actualizarContadoresTienda(datos.total);
          const claveTienda = "chat-ultimo-aviso-vendedor";
          const ultimoTienda = leerUltimoAviso(claveTienda);
          if (!ultimoTienda) {
            if (datos.mensaje_id) marcarUltimoAviso(claveTienda, datos.mensaje_id);
            return;
          }
          if (!datos.mensaje_id || datos.mensaje_id <= ultimoTienda) return;
          marcarUltimoAviso(claveTienda, datos.mensaje_id);
          if (
            hiloActivo &&
            String(datos.conversacion) === String(hiloActivo.conversacion)
          ) {
            return;
          }
          sonar();
          mostrarAviso(datos);
          return;
        }
        actualizarContadores(datos.total);
        const clave = "chat-ultimo-aviso-cliente";
        const ultimo = leerUltimoAviso(clave);
        if (!ultimo) {
          if (datos.mensaje_id) marcarUltimoAviso(clave, datos.mensaje_id);
          return;
        }
        if (!datos.mensaje_id || datos.mensaje_id <= ultimo) return;
        marcarUltimoAviso(clave, datos.mensaje_id);
        if (hiloActivo && String(datos.conversacion) === String(hiloActivo.conversacion)) {
          return;
        }
        sonar();
        mostrarAviso(datos);
      })
      .catch(function () {});
  }

  function atenderNotificacion(datos) {
    if (!datos) return;
    if (datos.tipo === "contadores") {
      aplicarContador(datos.total, datos.vista);
      return;
    }
    if (datos.tipo !== "notificacion") return;
    aplicarContador(datos.total, datos.vista);
    const clave =
      datos.vista === "vendedor"
        ? "chat-ultimo-aviso-vendedor"
        : "chat-ultimo-aviso-cliente";
    if (datos.mensaje_id && datos.mensaje_id <= leerUltimoAviso(clave)) return;
    if (datos.mensaje_id) marcarUltimoAviso(clave, datos.mensaje_id);
    if (hiloActivo && String(datos.conversacion) === String(hiloActivo.conversacion)) {
      return;
    }
    sonar();
    mostrarAviso(datos);
  }

  let avisosSocket = null;
  let avisosTemporal = null;
  let avisosReintentos = 0;

  function iniciarRespaldoAvisos() {
    if (avisosTemporal) return;
    consultarAvisos();
    avisosTemporal = window.setInterval(consultarAvisos, INTERVALO_AVISOS);
  }

  function detenerRespaldoAvisos() {
    if (avisosTemporal) {
      window.clearInterval(avisosTemporal);
      avisosTemporal = null;
    }
  }

  function conectarAvisos() {
    const ruta = document.body.dataset.wsNotificaciones;
    if (!ruta) {
      iniciarRespaldoAvisos();
      return;
    }
    let socket;
    try {
      socket = new WebSocket(urlSocket(ruta));
    } catch (error) {
      iniciarRespaldoAvisos();
      return;
    }
    avisosSocket = socket;
    socket.onopen = function () {
      avisosReintentos = 0;
      detenerRespaldoAvisos();
    };
    socket.onmessage = function (evento) {
      let datos;
      try {
        datos = JSON.parse(evento.data);
      } catch (error) {
        return;
      }
      atenderNotificacion(datos);
    };
    socket.onclose = function () {
      avisosSocket = null;
      iniciarRespaldoAvisos();
      const espera = Math.min(10000, 1000 * Math.pow(2, avisosReintentos));
      avisosReintentos += 1;
      window.setTimeout(conectarAvisos, espera);
    };
    socket.onerror = function () {
      try {
        socket.close();
      } catch (error) {
        /* el cierre programa el respaldo */
      }
    };
  }

  function iniciarBuscadorConversaciones() {
    const lista = document.querySelector("[data-chat-lista]");
    if (!lista) return;
    const buscador = document.querySelector("[data-chat-buscar]");
    const botones = Array.from(document.querySelectorAll("[data-chat-filtro]"));
    const contactos = Array.from(lista.querySelectorAll("[data-chat-contacto]"));
    const sinResultados = lista.querySelector("[data-chat-sin-resultados]");
    let filtro = "todas";

    function aplicar() {
      const texto = (buscador ? buscador.value : "").toLowerCase().trim();
      let visibles = 0;
      contactos.forEach(function (contacto) {
        const coincideTexto =
          !texto || (contacto.dataset.chatTexto || "").indexOf(texto) !== -1;
        const sinLeer = contacto.dataset.chatSinLeer === "1";
        const coincideFiltro = filtro === "todas" || sinLeer;
        const visible = coincideTexto && coincideFiltro;
        contacto.hidden = !visible;
        if (visible) visibles += 1;
      });
      if (sinResultados) sinResultados.hidden = visibles > 0 || contactos.length === 0;
    }

    if (buscador) buscador.addEventListener("input", aplicar);
    botones.forEach(function (boton) {
      boton.addEventListener("click", function () {
        filtro = boton.dataset.chatFiltro || "todas";
        botones.forEach(function (otro) {
          const activo = otro === boton;
          otro.classList.toggle("activo", activo);
          otro.setAttribute("aria-selected", activo ? "true" : "false");
        });
        aplicar();
      });
    });
  }

  document.addEventListener("DOMContentLoaded", function () {
    const hilo = document.querySelector("[data-chat-hilo]");
    if (hilo) iniciarHilo(hilo);
    iniciarBuscadorConversaciones();
    if (document.body.dataset.wsNotificaciones || document.body.dataset.mensajesPendientesUrl) {
      conectarAvisos();
    }
    document.addEventListener("visibilitychange", function () {
      if (document.hidden) return;
      if (hiloActivo) {
        if (hiloActivo.socketAbierto) enviarLeido(hiloActivo);
        else consultarHilo(hiloActivo);
      }
      if (!avisosSocket || avisosSocket.readyState !== WebSocket.OPEN) {
        consultarAvisos();
      }
    });
  });
})();
