/* Arma el enlace de rastreo de la empresa de mensajería mientras se escribe y
 * reconoce el enlace cuando se pega a mano. Los datos vienen del catálogo de
 * `tienda.mensajerias` que la plantilla entrega como JSON.
 */
(function () {
  "use strict";

  var datos = document.getElementById("datos-mensajerias");
  if (!datos) {
    return;
  }

  var empresas = [];
  try {
    empresas = JSON.parse(datos.textContent || "[]");
  } catch (error) {
    return;
  }

  function normalizar(texto) {
    return (texto || "")
      .normalize("NFD")
      .replace(/[\u0300-\u036f]/g, "")
      .replace(/\s+/g, " ")
      .trim()
      .toLowerCase();
  }

  var porNombre = {};
  var porDominio = [];
  empresas.forEach(function (empresa) {
    porNombre[normalizar(empresa.nombre)] = empresa;
    (empresa.dominios || []).forEach(function (dominio) {
      porDominio.push({ dominio: dominio, empresa: empresa });
    });
  });

  function empresaDe(nombre) {
    return porNombre[normalizar(nombre)] || null;
  }

  function construirUrl(empresa, codigo) {
    if (!empresa || !codigo) {
      return "";
    }
    if (empresa.url_plantilla && empresa.url_plantilla.indexOf("{guia}") !== -1) {
      return empresa.url_plantilla.replace("{guia}", encodeURIComponent(codigo));
    }
    return empresa.url_rastreo || "";
  }

  function detectarUrl(valor) {
    var enlace = (valor || "").trim();
    if (!enlace) {
      return null;
    }
    if (!/^https?:\/\//i.test(enlace)) {
      enlace = "https://" + enlace;
    }
    var url;
    try {
      url = new URL(enlace);
    } catch (error) {
      return null;
    }
    var host = (url.hostname || "").toLowerCase();
    if (host.indexOf("www.") === 0) {
      host = host.slice(4);
    }
    var encontrada = null;
    for (var i = 0; i < porDominio.length; i += 1) {
      var dominio = porDominio[i].dominio;
      if (host === dominio || host.slice(-dominio.length - 1) === "." + dominio) {
        encontrada = porDominio[i].empresa;
        break;
      }
    }
    if (!encontrada) {
      return null;
    }
    var codigo = "";
    var params = url.searchParams;
    [
      encontrada.parametro_guia,
      "guia",
      "tracking",
      "tracknum",
      "trknbr",
      "tracking-id",
    ].forEach(function (clave) {
      if (!codigo && clave && params.get(clave)) {
        codigo = (params.get(clave) || "").trim();
      }
    });
    return { empresa: encontrada.nombre, codigo: codigo };
  }

  document.querySelectorAll("[data-envio-form]").forEach(function (form) {
    var select = form.querySelector('[name="empresa_transporte"]');
    var otra = form.querySelector('[name="otra_empresa"]');
    var codigo = form.querySelector('[name="codigo_seguimiento"]');
    var enlace = form.querySelector('[name="url_seguimiento"]');
    var cajaOtra = form.querySelector("[data-campo-otra-empresa]");
    var ayuda = form.querySelector("[data-mensajeria-ayuda]");
    if (!select || !codigo || !enlace) {
      return;
    }

    var ultimoAuto = "";
    var radiosTipo = form.querySelectorAll('[name="tipo_guia"]');

    function esGuiaDeTerceros() {
      var marcado = null;
      Array.prototype.forEach.call(radiosTipo, function (radio) {
        if (radio.checked) {
          marcado = radio;
        }
      });
      return marcado ? marcado.value === "terceros" : false;
    }

    function nombreEmpresa() {
      if (select.value === "__otra__") {
        return otra ? (otra.value || "").trim() : "";
      }
      return select.value || "";
    }

    function mostrarOtra() {
      if (cajaOtra) {
        cajaOtra.hidden = !esGuiaDeTerceros() || select.value !== "__otra__";
      }
    }

    function mostrarTipoDeGuia() {
      var terceros = esGuiaDeTerceros();
      Array.prototype.forEach.call(
        form.querySelectorAll("[data-solo-propia]"),
        function (elemento) {
          elemento.hidden = terceros;
        }
      );
      Array.prototype.forEach.call(
        form.querySelectorAll("[data-solo-terceros]"),
        function (elemento) {
          elemento.hidden = !terceros;
        }
      );
      mostrarOtra();
    }

    function actualizar() {
      mostrarOtra();
      var empresa = empresaDe(nombreEmpresa());
      if (ayuda) {
        ayuda.textContent =
          empresa && empresa.ayuda
            ? empresa.ayuda
            : "Elija la empresa; con el número de guía el enlace de rastreo se arma solo.";
      }
      var generada = construirUrl(empresa, (codigo.value || "").trim());
      if (!generada) {
        return;
      }
      if (!enlace.value || enlace.value === ultimoAuto) {
        enlace.value = generada;
        ultimoAuto = generada;
      }
    }

    function reconocerEnlace() {
      var reconocida = detectarUrl(enlace.value);
      if (!reconocida) {
        return;
      }
      var existe = Array.prototype.some.call(select.options, function (opcion) {
        return opcion.value === reconocida.empresa;
      });
      if (existe && !select.value) {
        select.value = reconocida.empresa;
      }
      if (reconocida.codigo && !codigo.value) {
        codigo.value = reconocida.codigo;
      }
      if (select.value) {
        mostrarOtra();
        var empresa = empresaDe(nombreEmpresa());
        var generada = construirUrl(empresa, (codigo.value || "").trim());
        ultimoAuto = generada && generada === enlace.value ? generada : "";
      }
    }

    var inicial = construirUrl(empresaDe(nombreEmpresa()), (codigo.value || "").trim());
    if (enlace.value && inicial && enlace.value === inicial) {
      ultimoAuto = enlace.value;
    }
    if (!enlace.value) {
      actualizar();
    }
    mostrarTipoDeGuia();

    Array.prototype.forEach.call(radiosTipo, function (radio) {
      radio.addEventListener("change", mostrarTipoDeGuia);
    });
    select.addEventListener("change", actualizar);
    if (otra) {
      otra.addEventListener("input", actualizar);
      otra.addEventListener("change", actualizar);
    }
    codigo.addEventListener("input", actualizar);
    codigo.addEventListener("change", actualizar);
    enlace.addEventListener("input", function () {
      if (enlace.value !== ultimoAuto) {
        ultimoAuto = "";
      }
    });
    enlace.addEventListener("change", reconocerEnlace);
  });

  function pestanasPedido() {
    var caja = document.querySelector("[data-pedido-tabs]");
    if (!caja) {
      return;
    }
    var botones = caja.querySelectorAll("[data-pedido-tab]");
    var paneles = caja.querySelectorAll(".pedido-tab-panel");
    if (!botones.length || !paneles.length) {
      return;
    }
    caja.setAttribute("data-tabs-listas", "1");

    function activar(id) {
      Array.prototype.forEach.call(botones, function (boton) {
        var activo = boton.getAttribute("data-pedido-tab") === id;
        boton.classList.toggle("activa", activo);
        boton.setAttribute("aria-selected", activo ? "true" : "false");
      });
      Array.prototype.forEach.call(paneles, function (panel) {
        panel.classList.toggle("activa", panel.id === id);
      });
    }

    Array.prototype.forEach.call(botones, function (boton) {
      boton.addEventListener("click", function () {
        activar(boton.getAttribute("data-pedido-tab"));
      });
    });

    var mapa = {
      envio: "panel-envio",
      seguimiento: "panel-seguimiento",
      pedido: "panel-pedido",
    };

    function activarPorHash() {
      var hash = (window.location.hash || "").replace("#", "");
      if (!hash) {
        return false;
      }
      var id = mapa[hash] || "";
      if (!id && document.getElementById(hash) && caja.contains(document.getElementById(hash))) {
        id = hash;
      }
      if (id) {
        activar(id);
        return true;
      }
      return false;
    }

    if (!activarPorHash()) {
      var inicial = caja.getAttribute("data-pedido-tab-inicial");
      if (inicial && caja.querySelector("#" + inicial)) {
        activar(inicial);
      }
    }
    window.addEventListener("hashchange", activarPorHash);
  }

  pestanasPedido();
})();
