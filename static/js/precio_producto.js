/* Muestra el valor final del producto sumando el IVA al precio sin IVA. */
(function () {
  "use strict";

  var TASAS_IVA = {
    "0": 0,
    "2": 12,
    "3": 14,
    "4": 15,
    "5": 5,
    "6": 0,
    "7": 0,
    "8": 0,
  };

  var formatoDinero = new Intl.NumberFormat("es-EC", {
    minimumFractionDigits: 2,
    maximumFractionDigits: 2,
  });

  function numero(valor) {
    if (valor === null || valor === undefined) {
      return null;
    }
    var texto = String(valor).trim().replace(/\s/g, "").replace(/\$/g, "");
    if (!texto) {
      return null;
    }
    if (texto.indexOf(",") !== -1) {
      texto = texto.replace(/\./g, "").replace(",", ".");
    }
    var numeroValor = Number(texto);
    return isFinite(numeroValor) ? numeroValor : null;
  }

  function redondear(valor) {
    return Math.round((valor + Number.EPSILON) * 100) / 100;
  }

  function dinero(valor) {
    return valor === null ? "—" : "$ " + formatoDinero.format(valor);
  }

  function montar(formulario) {
    if (!formulario || formulario.dataset.precioListo === "1") {
      return;
    }
    var precio = formulario.querySelector('[name="precio_unitario"]');
    var porcentaje = formulario.querySelector('[name="porcentaje_ganancia"]');
    var iva = formulario.querySelector('[name="codigo_porcentaje_iva"]');
    var caja = formulario.querySelector("[data-precio-final]");
    if (!precio || !porcentaje || !iva || !caja) {
      return;
    }
    formulario.dataset.precioListo = "1";

    var gananciaTexto = caja.querySelector("[data-precio-ganancia]");
    var sinIvaTexto = caja.querySelector("[data-precio-sin-iva]");
    var conIvaTexto = caja.querySelector("[data-precio-con-iva]");

    function pintar() {
      var costo = numero(precio.value);
      var tasaGanancia = numero(porcentaje.value);
      var base =
        costo === null
          ? null
          : tasaGanancia === null
            ? costo
            : redondear(costo * (1 + tasaGanancia / 100));
      var tasa = TASAS_IVA[String(iva.value)];
      if (tasa === undefined) {
        tasa = 0;
      }
      var conIva = base === null ? null : redondear(base * (1 + tasa / 100));
      var ganancia = base === null || costo === null ? null : redondear(base - costo);
      if (gananciaTexto) {
        gananciaTexto.textContent = dinero(ganancia);
      }
      if (sinIvaTexto) {
        sinIvaTexto.textContent = dinero(base);
      }
      if (conIvaTexto) {
        conIvaTexto.textContent = dinero(conIva);
      }
    }

    precio.addEventListener("input", pintar);
    porcentaje.addEventListener("input", pintar);
    iva.addEventListener("change", pintar);
    pintar();
  }

  function arrancar() {
    Array.prototype.forEach.call(
      document.querySelectorAll("[data-precio-producto]"),
      montar
    );
  }

  if (document.readyState === "loading") {
    document.addEventListener("DOMContentLoaded", arrancar);
  } else {
    arrancar();
  }

  window.PrecioProducto = { arrancar: arrancar, montar: montar };
})();
