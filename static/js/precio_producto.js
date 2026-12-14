/* El precio de venta del producto a partir del costo y el porcentaje de ganancia.
 *
 * Mientras se escribe el costo o la ganancia se actualiza el precio de venta sin
 * IVA y se muestra el valor final (sin IVA y con el IVA elegido). Si se cambia el
 * precio de venta a mano, se recalcula el porcentaje para que las cuentas cuadren.
 */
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

  function entradaNumero(valor) {
    return valor.toFixed(2).replace(".", ",");
  }

  function porcentajeTexto(valor) {
    return String(redondear(valor)).replace(".", ",");
  }

  function montar(formulario) {
    if (!formulario || formulario.dataset.precioListo === "1") {
      return;
    }
    var costo = formulario.querySelector('[name="precio_costo"]');
    var porcentaje = formulario.querySelector('[name="porcentaje_ganancia"]');
    var precio = formulario.querySelector('[name="precio_unitario"]');
    var iva = formulario.querySelector('[name="codigo_porcentaje_iva"]');
    var caja = formulario.querySelector("[data-precio-final]");
    if (!costo || !porcentaje || !precio || !iva || !caja) {
      return;
    }
    formulario.dataset.precioListo = "1";

    var gananciaTexto = caja.querySelector("[data-precio-ganancia]");
    var sinIvaTexto = caja.querySelector("[data-precio-sin-iva]");
    var conIvaTexto = caja.querySelector("[data-precio-con-iva]");
    var actualizando = false;

    function valorBase() {
      var valorCosto = numero(costo.value);
      var valorPorcentaje = numero(porcentaje.value);
      var valorPrecio = numero(precio.value);
      if (valorCosto !== null && valorPorcentaje !== null) {
        return {
          costo: valorCosto,
          porcentaje: valorPorcentaje,
          base: redondear(valorCosto * (1 + valorPorcentaje / 100)),
        };
      }
      return {
        costo: valorCosto,
        porcentaje: valorPorcentaje,
        base: valorPrecio,
      };
    }

    function pintar() {
      var datos = valorBase();
      var tasa = TASAS_IVA[String(iva.value)];
      if (tasa === undefined) {
        tasa = 0;
      }
      var conIva = datos.base === null ? null : redondear(datos.base * (1 + tasa / 100));
      var ganancia =
        datos.base !== null && datos.costo !== null
          ? redondear(datos.base - datos.costo)
          : null;

      var textoGanancia = "—";
      if (ganancia !== null) {
        textoGanancia = dinero(ganancia);
        if (datos.costo > 0 && datos.porcentaje !== null) {
          textoGanancia += " (" + porcentajeTexto(datos.porcentaje) + " %)";
        }
      }
      if (gananciaTexto) {
        gananciaTexto.textContent = textoGanancia;
      }
      if (sinIvaTexto) {
        sinIvaTexto.textContent = dinero(datos.base);
      }
      if (conIvaTexto) {
        conIvaTexto.textContent = dinero(conIva);
      }
    }

    function desdeCosto() {
      if (actualizando) {
        return;
      }
      var valorCosto = numero(costo.value);
      var valorPorcentaje = numero(porcentaje.value);
      if (valorCosto !== null && valorPorcentaje !== null) {
        actualizando = true;
        precio.value = entradaNumero(
          redondear(valorCosto * (1 + valorPorcentaje / 100))
        );
        actualizando = false;
      }
      pintar();
    }

    function desdePrecio() {
      if (actualizando) {
        return;
      }
      var valorCosto = numero(costo.value);
      var valorPrecio = numero(precio.value);
      if (valorCosto !== null && valorCosto > 0 && valorPrecio !== null) {
        actualizando = true;
        porcentaje.value = porcentajeTexto((valorPrecio / valorCosto - 1) * 100);
        actualizando = false;
      }
      pintar();
    }

    costo.addEventListener("input", desdeCosto);
    porcentaje.addEventListener("input", desdeCosto);
    precio.addEventListener("input", desdePrecio);
    iva.addEventListener("change", pintar);

    var inicial = valorBase();
    if (
      inicial.costo !== null &&
      inicial.porcentaje !== null &&
      numero(precio.value) === null
    ) {
      precio.value = entradaNumero(inicial.base);
    }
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
