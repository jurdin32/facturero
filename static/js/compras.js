/* Cálculo en vivo de la factura de compra y ayuda al elegir un producto.
 *
 * La tabla de líneas la maneja comprobantes.js (añadir, editar en ventana y
 * quitar); aquí solo se suman las líneas que van quedando y, al elegir un
 * producto del catálogo, se proponen la descripción, el costo y el IVA.
 */
(function () {
  "use strict";

  var PORCENTAJES = { "0": 0, "2": 12, "3": 14, "4": 15, "5": 5, "6": 0, "7": 0, "8": 0 };

  function numero(valor) {
    var n = parseFloat(String(valor === null || valor === undefined ? "" : valor).replace(",", "."));
    return isNaN(n) ? 0 : n;
  }

  function moneda(valor) {
    return (isFinite(valor) ? valor : 0).toFixed(2).replace(".", ",");
  }

  function tarifa(campo) {
    if (!campo) return 0;
    if (campo.tagName === "SELECT") return PORCENTAJES[campo.value] || 0;
    return numero(campo.value);
  }

  function calcularLinea(fila) {
    var cantidad = numero((fila.querySelector('[name$="-cantidad"]') || {}).value);
    var precio = numero((fila.querySelector('[name$="-precio_unitario"]') || {}).value);
    var descuento = numero((fila.querySelector('[name$="-descuento"]') || {}).value);
    var iva = (fila.querySelector('[name$="-codigo_porcentaje_iva"]') || {}).value;
    var base = Math.max(0, cantidad * precio - descuento);
    var porcentaje = PORCENTAJES[iva] !== undefined ? PORCENTAJES[iva] : tarifa(fila.querySelector('[name$="-codigo_porcentaje_iva"]'));
    return { base: base, iva: base * porcentaje / 100, total: base + base * porcentaje / 100 };
  }

  function recalcular() {
    var formulario = document.getElementById("formulario-compra");
    if (!formulario) return;
    var base = 0, iva = 0;
    formulario.querySelectorAll("tr.linea").forEach(function (fila) {
      var borrar = fila.querySelector('input[name$="-DELETE"]');
      if (borrar && borrar.checked) return;
      var valores = calcularLinea(fila);
      base += valores.base;
      iva += valores.iva;
    });
    var propina = numero((formulario.querySelector('[name="propina"]') || {}).value);
    var total = base + iva + propina;
    var salidaBase = formulario.querySelector("[data-total-base]");
    var salidaIva = formulario.querySelector("[data-total-iva]");
    var salidaTotal = formulario.querySelector("[data-total-compra]");
    if (salidaBase) salidaBase.textContent = moneda(base);
    if (salidaIva) salidaIva.textContent = moneda(iva);
    if (salidaTotal) salidaTotal.textContent = moneda(total);
  }

  function aplicarProducto(select) {
    var opcion = select.options[select.selectedIndex];
    if (!opcion || !opcion.dataset || !opcion.dataset.descripcion) return;
    var contenedor = select.closest("tr.linea") || select.closest(".ventana-fila") || select.closest("form");
    if (!contenedor) return;

    var descripcion = contenedor.querySelector('[name$="-descripcion"]');
    if (descripcion && !descripcion.value.trim()) descripcion.value = opcion.dataset.descripcion;

    var precio = contenedor.querySelector('[name$="-precio_unitario"]');
    if (precio && (!precio.value || numero(precio.value) === 0) && opcion.dataset.costo) {
      precio.value = opcion.dataset.costo;
    }

    var iva = contenedor.querySelector('[name$="-codigo_porcentaje_iva"]');
    if (iva && opcion.dataset.iva) iva.value = opcion.dataset.iva;

    var inventario = contenedor.querySelector('input[name$="-ingresa_inventario"]');
    if (inventario && opcion.dataset.servicio === "1") inventario.checked = false;

    recalcular();
  }

  document.addEventListener("change", function (evento) {
    if (evento.target.matches && evento.target.matches('select[name$="-producto"]')) {
      aplicarProducto(evento.target);
    }
    recalcular();
  });

  document.addEventListener("input", recalcular);

  document.addEventListener("click", function (evento) {
    if (evento.target.closest("[data-aceptar-fila], [data-quitar]")) {
      window.setTimeout(recalcular, 0);
    }
  });

  document.addEventListener("DOMContentLoaded", recalcular);
  if (document.readyState !== "loading") recalcular();
})();
