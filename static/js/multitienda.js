/* La ventana de usuarios de la tienda: alta y edición sin salir de la lista. */
(function () {
  "use strict";

  var modal = document.getElementById("modal-usuario");
  if (!modal) {
    return;
  }
  var formulario = modal.querySelector("[data-formulario-usuario]");
  if (!formulario) {
    return;
  }
  var titulo = modal.querySelector("[data-modal-usuario-titulo]");
  var ocultoId = formulario.querySelector('input[name="usuario_id"]');
  var botonGuardar = formulario.querySelector('button[type="submit"]');

  function campo(nombre) {
    return formulario.elements[nombre];
  }

  function poner(nombre, valor) {
    var elemento = campo(nombre);
    if (!elemento) {
      return;
    }
    if (elemento.type === "checkbox") {
      elemento.checked = Boolean(valor);
    } else {
      elemento.value = valor || "";
    }
  }

  function marcarRoles(lista) {
    var elegidos = String(lista || "")
      .split(",")
      .map(function (valor) { return valor.trim(); })
      .filter(Boolean);
    var elegido = elegidos.length ? elegidos[0] : "";
    Array.prototype.forEach.call(formulario.querySelectorAll('input[name="roles"]'), function (casilla) {
      casilla.checked = casilla.value === elegido;
    });
  }

  function textoBoton(html) {
    if (botonGuardar) {
      botonGuardar.innerHTML = '<span class="mif-checkmark" aria-hidden="true"></span> ' + html;
    }
  }

  function prepararNuevo() {
    ["username", "first_name", "last_name", "email", "clave", "clave2"].forEach(function (nombre) {
      poner(nombre, "");
    });
    if (ocultoId) {
      ocultoId.value = "";
    }
    poner("is_active", true);
    poner("rol", "vendedor");
    marcarRoles("");
    if (titulo) {
      titulo.textContent = "Nuevo usuario";
    }
    textoBoton("Guardar usuario");
  }

  function prepararEdicion(boton) {
    if (ocultoId) {
      ocultoId.value = boton.dataset.usuarioId || "";
    }
    poner("username", boton.dataset.usuarioUsername);
    poner("first_name", boton.dataset.usuarioFirstName);
    poner("last_name", boton.dataset.usuarioLastName);
    poner("email", boton.dataset.usuarioEmail);
    poner("is_active", boton.dataset.usuarioActivo === "1");
    poner("rol", boton.dataset.usuarioRol);
    marcarRoles(boton.dataset.usuarioRoles);
    poner("clave", "");
    poner("clave2", "");
    if (titulo) {
      titulo.textContent = "Editar " + (boton.dataset.usuarioUsername || "usuario");
    }
    textoBoton("Guardar cambios");
  }

  document.addEventListener("click", function (evento) {
    var boton = evento.target.closest('[data-abrir-modal="modal-usuario"]');
    if (!boton) {
      return;
    }
    if (boton.dataset.usuarioId) {
      prepararEdicion(boton);
    } else {
      prepararNuevo();
    }
    var primero = formulario.querySelector('input:not([type="hidden"]), select, textarea');
    if (primero) {
      primero.focus();
    }
  });

  function cerrarModal() {
    modal.hidden = true;
    document.body.classList.remove("con-modal");
  }

  document.addEventListener("click", function (evento) {
    if (modal.hidden) {
      return;
    }
    if (evento.target.closest("[data-cerrar-modal]") && modal.contains(evento.target)) {
      evento.preventDefault();
      cerrarModal();
      return;
    }
    if (evento.target === modal) {
      cerrarModal();
    }
  });

  document.addEventListener("keydown", function (evento) {
    if (evento.key === "Escape" && !modal.hidden) {
      cerrarModal();
    }
  });

  if (!modal.hidden) {
    document.body.classList.add("con-modal");
  }
})();
