/* Lo poco que necesita la tienda en el navegador: cambiar la foto de la galería y
 * compartir la ficha. Todo lo demás —el carrito, el pedido— se resuelve en el
 * servidor, para que funcione igual con el JavaScript apagado.
 */
(function () {
  "use strict";

  /* La foto grande cambia de `<img>` a `<video>` según lo que se pulse: un video
   * necesita sus controles y no se puede pintar con un `src` de imagen. */
  function ponerEnLaGaleria(caja, direccion, video) {
    var actual = caja.querySelector("img, video");
    var nuevo;
    if (video) {
      nuevo = document.createElement("video");
      nuevo.src = direccion;
      nuevo.controls = true;
      nuevo.autoplay = true;
      nuevo.playsInline = true;
    } else {
      nuevo = document.createElement("img");
      nuevo.src = direccion;
      nuevo.alt = actual ? actual.getAttribute("alt") || "" : "";
    }
    nuevo.id = "foto-principal";
    if (actual) {
      actual.parentNode.replaceChild(nuevo, actual);
    } else {
      caja.appendChild(nuevo);
    }
  }

  /* El escaparate de la portada: pasa solo cada cinco segundos y se detiene
   * mientras el ratón está encima o algo de dentro tiene el foco, que si no se
   * mueve justo cuando se va a pulsar. Respeta a quien pidió menos movimiento. */
  function escaparate() {
    var caja = document.querySelector("[data-slider]");
    if (!caja) {
      return;
    }
    var slides = Array.prototype.slice.call(caja.querySelectorAll("[data-slide]"));
    var puntos = Array.prototype.slice.call(caja.querySelectorAll("[data-punto]"));
    if (slides.length < 2) {
      return;
    }
    var CADA = 5000;
    var actual = 0;
    var reloj = null;
    var quieto =
      window.matchMedia && window.matchMedia("(prefers-reduced-motion: reduce)").matches;

    function mostrar(indice) {
      actual = (indice + slides.length) % slides.length;
      slides.forEach(function (slide, i) {
        var activa = i === actual;
        slide.classList.toggle("activa", activa);
        if (activa) {
          slide.setAttribute("aria-current", "true");
        } else {
          slide.removeAttribute("aria-current");
        }
      });
      puntos.forEach(function (punto, i) {
        punto.classList.toggle("activo", i === actual);
        punto.setAttribute("aria-selected", i === actual ? "true" : "false");
      });
    }

    function parar() {
      if (reloj) {
        window.clearInterval(reloj);
        reloj = null;
      }
    }

    function andar() {
      parar();
      if (quieto) {
        return;
      }
      reloj = window.setInterval(function () {
        mostrar(actual + 1);
      }, CADA);
    }

    caja.addEventListener("mouseenter", parar);
    caja.addEventListener("mouseleave", andar);
    caja.addEventListener("focusin", parar);
    caja.addEventListener("focusout", andar);

    var antes = caja.querySelector("[data-antes]");
    var despues = caja.querySelector("[data-despues]");
    if (antes) {
      antes.addEventListener("click", function () {
        mostrar(actual - 1);
        andar();
      });
    }
    if (despues) {
      despues.addEventListener("click", function () {
        mostrar(actual + 1);
        andar();
      });
    }
    puntos.forEach(function (punto, i) {
      punto.addEventListener("click", function () {
        mostrar(i);
        andar();
      });
    });

    // Con el teclado, las flechas mueven el escaparate cuando tiene el foco.
    caja.addEventListener("keydown", function (evento) {
      if (evento.key === "ArrowLeft") {
        mostrar(actual - 1);
        andar();
      } else if (evento.key === "ArrowRight") {
        mostrar(actual + 1);
        andar();
      }
    });

    andar();
  }

  function galeria() {
    var miniaturas = document.querySelectorAll("[data-foto]");
    var caja = document.getElementById("foto-principal-caja");
    if (!caja) {
      return;
    }
    Array.prototype.forEach.call(miniaturas, function (miniatura) {
      miniatura.addEventListener("click", function () {
        ponerEnLaGaleria(
          caja,
          miniatura.getAttribute("data-foto"),
          miniatura.getAttribute("data-video") === "1"
        );
        Array.prototype.forEach.call(miniaturas, function (otra) {
          otra.classList.remove("activa");
        });
        miniatura.classList.add("activa");
      });
    });
  }

  function avisar(boton, texto) {
    var antes = boton.textContent;
    boton.textContent = texto;
    window.setTimeout(function () {
      boton.textContent = antes;
    }, 2000);
  }

  function compartir() {
    var botones = document.querySelectorAll("[data-compartir]");
    Array.prototype.forEach.call(botones, function (boton) {
      boton.addEventListener("click", function () {
        var direccion = boton.getAttribute("data-compartir");
        if (navigator.share) {
          navigator.share({ url: direccion }).catch(function () {});
          return;
        }
        if (navigator.clipboard) {
          navigator.clipboard.writeText(direccion).then(function () {
            avisar(boton, "Enlace copiado");
          });
        }
      });
    });
  }

  function estrellas() {
    var elige = document.querySelectorAll("[data-estrellas-texto]");
    Array.prototype.forEach.call(elige, function (texto) {
      var grupo = texto.parentNode.querySelector(".estrellas-elige");
      if (!grupo) {
        return;
      }
      grupo.addEventListener("change", function () {
        var elegida = grupo.querySelector("input:checked");
        var rotulo = elegida ? grupo.querySelector('label[for="' + elegida.id + '"]') : null;
        texto.textContent = rotulo ? rotulo.getAttribute("title") : "";
      });
    });
  }

  /* El carrito, sin botones: al cambiar la cantidad se manda sola y los importes se
   * repintan con lo que responde el servidor. Sin JavaScript queda el botón de
   * siempre, que envía el formulario completo.
   */
  function carrito() {
    var caja = document.querySelector("[data-carrito]");
    if (!caja || !window.fetch || !window.FormData) {
      return;
    }
    var direccion = caja.getAttribute("data-url");
    var formulario = caja.querySelector("form");
    var testigo = caja.querySelector("input[name=csrfmiddlewaretoken]");
    var contadores = document.querySelectorAll(".contador-carrito");

    var sobra = caja.querySelector(".solo-sin-js");
    if (sobra) {
      sobra.style.display = "none";
    }

    function filaDe(elemento) {
      return elemento.closest("tr");
    }

    function poner(selector, texto) {
      var sitio = caja.querySelector(selector);
      if (sitio) {
        sitio.textContent = texto;
      }
    }

    function pintar(datos, fila) {
      if (datos.quitada) {
        if (fila && fila.parentNode) {
          fila.parentNode.removeChild(fila);
        }
      } else if (fila) {
        var subtotal = fila.querySelector("[data-subtotal]");
        if (subtotal) {
          subtotal.textContent = "$ " + datos.linea;
        }
      }
      poner("[data-subtotal-resumen]", "$ " + datos.subtotal);
      poner("[data-iva]", "$ " + datos.iva);
      poner("[data-total]", "$ " + datos.total);
      Array.prototype.forEach.call(contadores, function (contador) {
        contador.textContent = datos.unidades;
      });
      if (datos.vacia) {
        window.location.reload();
      }
    }

    function enviar(producto, cantidad, fila) {
      var cuerpo = new FormData();
      cuerpo.append("producto", producto);
      cuerpo.append("cantidad", cantidad);
      if (testigo) {
        cuerpo.append("csrfmiddlewaretoken", testigo.value);
      }
      if (fila) {
        fila.classList.add("guardando");
      }
      function terminar() {
        if (fila) {
          fila.classList.remove("guardando");
        }
      }
      fetch(direccion, {
        method: "POST",
        body: cuerpo,
        headers: { "X-Requested-With": "XMLHttpRequest" },
        credentials: "same-origin"
      })
        .then(function (respuesta) { return respuesta.json(); })
        .then(function (datos) {
          terminar();
          if (datos && datos.ok) {
            pintar(datos, fila);
          }
        })
        .catch(terminar);
    }

    caja.addEventListener("input", function (evento) {
      var campo = evento.target.closest("[data-cantidad]");
      if (!campo || campo.value === "") {
        return;
      }
      window.clearTimeout(campo.espera);
      campo.espera = window.setTimeout(function () {
        enviar(campo.getAttribute("data-producto"), campo.value, filaDe(campo));
      }, 350);
    });

    caja.addEventListener("change", function (evento) {
      var campo = evento.target.closest("[data-cantidad]");
      if (!campo) {
        return;
      }
      window.clearTimeout(campo.espera);
      enviar(campo.getAttribute("data-producto"), campo.value, filaDe(campo));
    });

    caja.addEventListener("click", function (evento) {
      var boton = evento.target.closest("[data-quitar]");
      if (!boton) {
        return;
      }
      evento.preventDefault();
      enviar(boton.getAttribute("data-quitar"), "0", filaDe(boton));
    });

    if (formulario) {
      // Con el carrito al día no hay nada que enviar: Enter no recarga la página.
      formulario.addEventListener("submit", function (evento) {
        evento.preventDefault();
      });
    }
  }

  function whatsapp() {
    // En el móvil se comparte la foto como archivo adjunto si el navegador
    // lo permite; en escritorio (o si falla) queda el enlace normal a wa.me.
    document.querySelectorAll("[data-whatsapp-share]").forEach(function (boton) {
      boton.addEventListener("click", function (evento) {
        var foto = boton.getAttribute("data-foto");
        if (!foto || !navigator.share || !navigator.canShare) {
          return;
        }
        evento.preventDefault();
        var nombre = (boton.getAttribute("data-producto") || "producto")
          .replace(/[^a-z0-9]+/gi, "-")
          .replace(/^-+|-+$/g, "")
          .toLowerCase() || "producto";
        var texto =
          "Hola, quiero información del producto:\n\n" +
          (boton.getAttribute("data-producto") || "") +
          "\nPrecio: " + (boton.getAttribute("data-precio") || "") +
          "\nEnlace: " + (boton.getAttribute("data-enlace") || "");
        fetch(foto)
          .then(function (respuesta) {
            if (!respuesta.ok) { throw new Error("foto"); }
            return respuesta.blob();
          })
          .then(function (blob) {
            var tipo = blob.type || "image/jpeg";
            var archivo = new File(
              [blob],
              nombre + "." + (tipo.split("/")[1] || "jpg"),
              { type: tipo }
            );
            if (!navigator.canShare({ files: [archivo] })) {
              window.location.href = boton.getAttribute("href");
              return;
            }
            return navigator.share({
              files: [archivo],
              title: boton.getAttribute("data-producto") || "",
              text: texto
            });
          })
          .catch(function (error) {
            if (!error || error.name !== "AbortError") {
              window.location.href = boton.getAttribute("href");
            }
          });
      });
    });
  }

  function pestañasFicha() {
    var caja = document.querySelector(".ficha-ek-tabs");
    if (!caja) {
      return;
    }
    var botones = caja.querySelectorAll("[data-ficha-tab]");
    if (!botones.length) {
      return;
    }
    caja.setAttribute("data-tabs-listas", "1");

    function activar(id) {
      Array.prototype.forEach.call(botones, function (boton) {
        var activo = boton.getAttribute("data-ficha-tab") === id;
        boton.classList.toggle("activa", activo);
        boton.setAttribute("aria-selected", activo ? "true" : "false");
        var panel = document.getElementById(boton.getAttribute("data-ficha-tab"));
        if (panel) {
          panel.classList.toggle("activa", activo);
        }
      });
    }

    Array.prototype.forEach.call(botones, function (boton) {
      boton.addEventListener("click", function () {
        activar(boton.getAttribute("data-ficha-tab"));
      });
    });
    document.querySelectorAll('a[href="#opiniones"]').forEach(function (enlace) {
      enlace.addEventListener("click", function () {
        activar("panel-opiniones");
      });
    });
    if (window.location.hash === "#opiniones" || window.location.hash === "#panel-opiniones") {
      activar("panel-opiniones");
    }
  }

  function cantidadFicha() {
    var caja = document.querySelector(".compra-ficha");
    if (!caja) {
      return;
    }
    var campo = caja.querySelector("#cantidad");
    if (!campo) {
      return;
    }
    function ajustar(delta) {
      var actual = parseFloat(campo.value);
      if (isNaN(actual)) {
        actual = 1;
      }
      var nuevo = Math.max(0.001, actual + delta);
      campo.value = String(Math.round(nuevo * 1000) / 1000);
    }
    var restar = caja.querySelector("[data-cantidad-restar]");
    var sumar = caja.querySelector("[data-cantidad-sumar]");
    if (restar) {
      restar.addEventListener("click", function () { ajustar(-1); });
    }
    if (sumar) {
      sumar.addEventListener("click", function () { ajustar(1); });
    }
  }

  function pasosCarrito() {
    var caja = document.querySelector("[data-carrito]");
    if (!caja) {
      return;
    }
    caja.addEventListener("click", function (evento) {
      var boton = evento.target.closest("[data-carrito-restar], [data-carrito-sumar]");
      if (!boton) {
        return;
      }
      var fila = boton.closest("tr");
      var campo = fila ? fila.querySelector("[data-cantidad]") : null;
      if (!campo) {
        return;
      }
      var actual = parseFloat(campo.value);
      if (isNaN(actual)) {
        actual = 1;
      }
      var delta = boton.hasAttribute("data-carrito-sumar") ? 1 : -1;
      campo.value = String(Math.max(1, Math.round((actual + delta) * 1000) / 1000));
      campo.dispatchEvent(new Event("input", { bubbles: true }));
    });
  }

  function cuentaTabs() {
    var caja = document.querySelector(".cuenta-ek");
    if (!caja) {
      return;
    }
    var botones = caja.querySelectorAll("[data-cuenta-tab]");
    var paneles = caja.querySelectorAll(".cuenta-ek-panel");
    if (!botones.length || !paneles.length) {
      return;
    }
    caja.setAttribute("data-tabs-listas", "1");

    function activar(id) {
      Array.prototype.forEach.call(botones, function (boton) {
        var activo = boton.getAttribute("data-cuenta-tab") === id;
        boton.classList.toggle("activa", activo);
        if (boton.hasAttribute("aria-selected")) {
          boton.setAttribute("aria-selected", activo ? "true" : "false");
        }
      });
      Array.prototype.forEach.call(paneles, function (panel) {
        panel.classList.toggle("activa", panel.id === id);
      });
    }

    Array.prototype.forEach.call(botones, function (boton) {
      boton.addEventListener("click", function () {
        activar(boton.getAttribute("data-cuenta-tab"));
      });
    });
    Array.prototype.forEach.call(caja.querySelectorAll("[data-cuenta-ir]"), function (enlace) {
      enlace.addEventListener("click", function (evento) {
        evento.preventDefault();
        activar(enlace.getAttribute("data-cuenta-ir"));
      });
    });
    var hash = window.location.hash.replace("#", "");
    if (hash) {
      Array.prototype.forEach.call(paneles, function (panel) {
        if (panel.id === hash) {
          activar(panel.id);
        }
      });
    } else {
      var inicial = caja.getAttribute("data-panel-inicial");
      if (inicial) {
        activar(inicial);
      }
    }
    var parametros = window.URLSearchParams ? new URLSearchParams(window.location.search) : null;
    if (parametros && parametros.get("preguntas_pagina")) {
      activar("panel-preguntas");
    }
    if (parametros && parametros.get("editar_direccion")) {
      activar("panel-datos");
      var formularioDireccion = document.getElementById("formulario-direccion");
      if (formularioDireccion) {
        formularioDireccion.scrollIntoView({ block: "center" });
      }
    }
  }

  function direccionCheckout() {
    var seleccion = document.querySelector("[data-direccion-guardada]");
    var cajasOtra = document.querySelectorAll("[data-campo-otra-direccion]");
    if (!seleccion || !cajasOtra.length) {
      return;
    }
    var campos = [];
    Array.prototype.forEach.call(cajasOtra, function (caja) {
      var campo = caja.querySelector("input, textarea");
      if (campo) {
        campos.push(campo);
      }
    });
    var observaciones = document.querySelector("[data-observaciones-entrega]");
    function actualizarObservaciones() {
      if (!observaciones || !seleccion.value) {
        return;
      }
      var opcion = seleccion.options[seleccion.selectedIndex];
      if (opcion) {
        observaciones.value = opcion.getAttribute("data-observaciones") || "";
      }
    }
    function actualizar(enfocar) {
      var usarOtra = !seleccion.value;
      Array.prototype.forEach.call(cajasOtra, function (caja) {
        caja.hidden = !usarOtra;
      });
      if (!usarOtra) {
        campos.forEach(function (campo) {
          campo.value = "";
        });
      }
      if (usarOtra && enfocar && campos.length) {
        campos[0].focus();
      }
    }
    seleccion.addEventListener("change", function () {
      actualizarObservaciones();
      actualizar(true);
    });
    actualizar(false);
  }

  function facturacionCheckout() {
    var casilla = document.querySelector("[data-mismos-datos-facturacion]");
    var caja = document.querySelector("[data-campos-facturacion]");
    if (!casilla || !caja) {
      return;
    }
    function actualizar(enfocar) {
      caja.hidden = casilla.checked;
      if (!casilla.checked && enfocar) {
        var primero = caja.querySelector("input, textarea, select");
        if (primero) {
          primero.focus();
        }
      }
    }
    casilla.addEventListener("change", function () {
      actualizar(true);
    });
    actualizar(false);
  }

  function menuMovil() {
    var menu = document.querySelector(".menu-movil");
    if (!menu) {
      return;
    }
    document.addEventListener("click", function (evento) {
      if (menu.open && !menu.contains(evento.target)) {
        menu.open = false;
      }
    });
    document.addEventListener("keydown", function (evento) {
      if (evento.key === "Escape" && menu.open) {
        menu.open = false;
        var boton = menu.querySelector(".menu-movil-boton");
        if (boton) {
          boton.focus();
        }
      }
    });
  }

  function menuCategorias() {
    var menu = document.querySelector(".menu-categorias");
    if (!menu) {
      return;
    }
    document.addEventListener("click", function (evento) {
      if (menu.open && !menu.contains(evento.target)) {
        menu.open = false;
      }
    });
    document.addEventListener("keydown", function (evento) {
      if (evento.key === "Escape" && menu.open) {
        menu.open = false;
        var boton = menu.querySelector(".menu-categorias-boton");
        if (boton) {
          boton.focus();
        }
      }
    });
  }

  function arrancar() {
    escaparate();
    menuMovil();
    menuCategorias();
    galeria();
    compartir();
    estrellas();
    carrito();
    whatsapp();
    pestañasFicha();
    cantidadFicha();
    pasosCarrito();
    cuentaTabs();
    direccionCheckout();
    facturacionCheckout();
  }

  if (document.readyState === "loading") {
    document.addEventListener("DOMContentLoaded", arrancar);
  } else {
    arrancar();
  }
})();
