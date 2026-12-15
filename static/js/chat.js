/* Chat en tiempo real: mensajes sin recargar, avisos y sonido. */
(function () {
  "use strict";

  const INTERVALO_HILO = 2000;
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
      contexto.resume().catch(() => {});
    }
  }

  document.addEventListener("pointerdown", desbloquearAudio, { once: true });
  document.addEventListener("keydown", desbloquearAudio, { once: true });

  function sonar() {
    const contexto = prepararAudio();
    if (!contexto) return;
    if (contexto.state === "suspended") {
      contexto.resume().catch(() => {});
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
      '<span class="chat-aviso-icono mif-chat-bubble-outline" aria-hidden="true"></span>' +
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

  function marcarUltimoAviso(clave, valor) {
    try {
      window.sessionStorage.setItem(clave, String(valor));
    } catch (error) {
      /* Sin almacenamiento: el aviso se recordará solo mientras dure la página. */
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

  function iniciarHilo(hilo) {
    const estado = {
      hilo: hilo,
      url: hilo.dataset.chatUrl || "",
      ultimo: Number(hilo.dataset.chatUltimo || 0),
      vista: hilo.dataset.chatVista || "cliente",
      conversacion: hilo.dataset.chatConversacion || "",
      nombreVendedor: hilo.dataset.chatNombreVendedor || "",
      consultando: false,
      enviando: false,
    };
    hiloActivo = estado;

    const formulario = document.querySelector("[data-chat-form]");
    if (formulario) {
      const campo = formulario.querySelector("textarea, input[type='text']");
      formulario.addEventListener("submit", function (evento) {
        evento.preventDefault();
        if (estado.enviando) return;
        if (campo && !campo.value.trim()) return;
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
            if (!respuesta.ok) return null;
            return respuesta.json().catch(function () {
              return null;
            });
          })
          .then(function (datos) {
            if (!datos || !datos.ok || !datos.mensaje) {
              window.location.reload();
              return;
            }
            agregarMensaje(estado, datos.mensaje, { sonar: false, alFinal: true });
            if (datos.url_nuevos) {
              estado.url = datos.url_nuevos;
              hilo.dataset.chatUrl = datos.url_nuevos;
              consultarHilo(estado);
            }
            if (datos.conversacion_id) {
              estado.conversacion = String(datos.conversacion_id);
              hilo.dataset.chatConversacion = estado.conversacion;
            }
            if (datos.url_conversacion) {
              window.history.replaceState(null, "", datos.url_conversacion);
            }
            formulario.reset();
            if (campo) campo.focus();
          })
          .catch(function () {
            if (campo) {
              campo.setCustomValidity(
                "No se pudo enviar el mensaje. Revise su conexión e inténtelo otra vez."
              );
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
      });
    }

    if (estado.url) consultarHilo(estado);
    window.setInterval(function () {
      consultarHilo(estado);
    }, INTERVALO_HILO);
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
          if (estado.vista === "cliente") {
            actualizarContadores(datos.total_sin_leer);
          } else {
            actualizarContadoresTienda(datos.total_sin_leer);
          }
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
        if (document.body.dataset.mensajesTienda !== undefined) {
          actualizarContadoresTienda(datos.total);
          const claveTienda = "chat-ultimo-aviso-vendedor";
          let ultimoTienda = leerUltimoAviso(claveTienda);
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
        let ultimo = leerUltimoAviso(clave);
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

  document.addEventListener("DOMContentLoaded", function () {
    const hilo = document.querySelector("[data-chat-hilo]");
    if (hilo) {
      iniciarHilo(hilo);
    }
    if (document.body.dataset.mensajesPendientesUrl) {
      consultarAvisos();
      window.setInterval(consultarAvisos, INTERVALO_AVISOS);
    }
    document.addEventListener("visibilitychange", function () {
      if (document.hidden) return;
      if (hiloActivo) consultarHilo(hiloActivo);
      if (document.body.dataset.mensajesPendientesUrl) consultarAvisos();
    });
  });
})();
