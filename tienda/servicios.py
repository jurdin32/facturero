"""Las cuentas de la tienda: del carrito al pedido y del pedido a la factura.

La tienda no emite nada por su cuenta: deja el pedido con lo que se compró y con los
precios de ese momento. La factura sale después, desde la aplicación, revisando lo
que se va a emitir.
"""

from __future__ import annotations

from decimal import Decimal
from typing import Any, Optional

from django.core.exceptions import ValidationError
from django.db import transaction
from django.db.models import Q
from factec.catalogos import PORCENTAJE_IVA
from factec.django.documentos import (
    IVA_POR_OMISION,
    Cliente,
    Factura,
    FacturaDetalle,
)

from .models import LineaPedido, Pedido, Resena

__all__ = [
    "cliente_para",
    "compras_sin_resenar",
    "crear_pedido",
    "datos_de_comprador",
    "factura_del_pedido",
    "guardar_datos_de_comprador",
    "puede_resenar",
]

CAMPOS_DE_FACTURACION = (
    "facturacion_nombre",
    "facturacion_identificacion",
    "facturacion_email",
    "facturacion_direccion",
    "facturacion_telefono",
)


def datos_de_comprador(usuario: Any) -> dict:
    """Lo que ya se sabe del comprador para completar un pedido o su perfil.

    Primero mira su perfil guardado; si todavía no lo tiene, recupera los datos
    del último pedido hecho con su cuenta o el correo de su cuenta.
    """
    from .models import PerfilComprador

    if not getattr(usuario, "is_authenticated", False):
        return {}
    datos: dict = {}
    nombre = (usuario.get_full_name() or usuario.first_name or "").strip()
    if nombre:
        datos["nombre"] = nombre
    if usuario.email:
        datos["email"] = usuario.email.strip().lower()
    perfil = PerfilComprador.objects.filter(usuario=usuario).first()
    if perfil is not None:
        for campo in ("identificacion", "telefono"):
            valor = (getattr(perfil, campo) or "").strip()
            if valor:
                datos[campo] = valor
        datos["mismos_datos_facturacion"] = perfil.mismos_datos_facturacion
        for campo in CAMPOS_DE_FACTURACION:
            valor = (getattr(perfil, campo) or "").strip()
            if valor:
                datos[campo] = valor
    faltan = [
        campo for campo in ("identificacion", "telefono", "direccion", "ciudad")
        if not datos.get(campo)
    ]
    if faltan:
        consulta = Pedido.objects.filter(usuario=usuario)
        if usuario.email:
            consulta = Pedido.objects.filter(
                Q(usuario=usuario) | Q(email__iexact=usuario.email)
            )
        ultimo = consulta.order_by("-creado", "-pk").first()
        if ultimo is not None:
            if not datos.get("nombre") and ultimo.nombre:
                datos["nombre"] = ultimo.nombre
            if not datos.get("email") and ultimo.email:
                datos["email"] = ultimo.email
            for campo in faltan:
                valor = (getattr(ultimo, campo, "") or "").strip()
                if valor:
                    datos[campo] = valor
            if perfil is None:
                datos["mismos_datos_facturacion"] = ultimo.mismos_datos_facturacion
                for campo in CAMPOS_DE_FACTURACION:
                    valor = (getattr(ultimo, campo) or "").strip()
                    if valor:
                        datos[campo] = valor
    return datos


def guardar_datos_de_comprador(usuario: Any, datos: dict) -> Any:
    """Guarda en el perfil los datos que se usaron al confirmar un pedido."""
    from .models import PerfilComprador

    if not getattr(usuario, "is_authenticated", False):
        return None
    perfil, _creado = PerfilComprador.objects.get_or_create(usuario=usuario)
    for campo in ("identificacion", "telefono"):
        valor = (datos.get(campo) or "").strip()
        if valor:
            setattr(perfil, campo, valor)
    if "mismos_datos_facturacion" in datos:
        perfil.mismos_datos_facturacion = bool(datos.get("mismos_datos_facturacion"))
    for campo in CAMPOS_DE_FACTURACION:
        if campo in datos:
            setattr(perfil, campo, (datos.get(campo) or "").strip())
    perfil.save()
    cambios = []
    nombre = (datos.get("nombre") or "").strip()
    if not usuario.first_name and nombre:
        usuario.first_name = nombre[:150]
        cambios.append("first_name")
    if not usuario.email and datos.get("email"):
        usuario.email = (datos.get("email") or "").strip().lower()[:254]
        cambios.append("email")
    if cambios:
        usuario.save(update_fields=cambios)
    return perfil


def cliente_para(datos: dict, tienda: Any = None) -> Cliente:
    """El cliente al que se le factura: se busca por la identificación o se crea.

    Sin identificación se usa el consumidor final, que es lo que el SRI permite a
    quien no quiere dar sus datos. La ficha pertenece a la tienda: cada tienda lleva
    sus propios clientes y no ve los de otra.
    """
    from multitienda.tenencia import asignar, filtrar_clientes

    identificacion = (datos.get("identificacion") or "").strip()
    nombre = (datos.get("nombre") or "").strip() or "Consumidor Final"
    if not identificacion:
        base = filtrar_clientes(
            Cliente.objects.filter(identificacion=Cliente.CONSUMIDOR_FINAL), tienda
        )
        cliente = base.order_by("pk").first()
        if cliente is None:
            cliente = Cliente.objects.create(
                identificacion=Cliente.CONSUMIDOR_FINAL,
                razon_social="CONSUMIDOR FINAL",
                tipo_identificacion="07",
            )
            asignar(cliente, "cliente", tienda)
        return cliente

    base = filtrar_clientes(
        Cliente.objects.filter(identificacion=identificacion), tienda
    )
    cliente = base.order_by("pk").first()
    creado = cliente is None
    if creado:
        try:
            cliente = Cliente.objects.create(
                identificacion=identificacion,
                razon_social=nombre,
                tipo_identificacion="04" if len(identificacion) == 13 else "05",
                direccion=datos.get("direccion") or "",
                email=datos.get("email") or "",
                telefono=datos.get("telefono") or "",
            )
            asignar(cliente, "cliente", tienda)
        except Exception:
            cliente = (
                filtrar_clientes(
                    Cliente.objects.filter(identificacion=identificacion), tienda
                )
                .order_by("pk")
                .first()
            )
            creado = False
    if creado:
        return cliente

    # Al que ya estaba se le completan los datos que falten, sin pisarle los suyos.
    cambios = []
    for campo in ("direccion", "email", "telefono"):
        if not getattr(cliente, campo) and datos.get(campo):
            setattr(cliente, campo, datos[campo])
            cambios.append(campo)
    if cambios:
        cambios.append("actualizado")
        cliente.save(update_fields=cambios)
    return cliente


def crear_pedido(
    carrito: Any,
    datos: dict,
    *,
    tienda: Any = None,
    usuario: Any = None,
) -> Pedido:
    """Copia el carrito a un pedido con los precios de ahora y lo deja vacío.

    El pedido guarda una copia de la descripción, el precio y el IVA de cada línea:
    lo que se cobró no cambia porque mañana cambie la ficha. No reserva stock: el
    inventario se mueve cuando la factura se emite, como siempre.

    Todo va en una transacción: un pedido a medias —sin sus líneas o sin totales—
    no puede quedarse en la base.
    """
    lineas = carrito.lineas()
    if not lineas:
        raise ValidationError("El carrito está vacío.")
    if any(not linea.producto.publicado_en_la_web for linea in lineas):
        raise ValidationError("Algún producto del carrito ya no está a la venta.")

    with transaction.atomic():
        if tienda is None:
            try:
                from multitienda.models import Tienda

                tienda = Tienda.principal()
            except Exception:  # noqa: BLE001
                tienda = None
        direccion_comprador = ", ".join(
            parte
            for parte in (
                (datos.get("direccion") or "").strip(),
                (datos.get("ciudad") or "").strip(),
            )
            if parte
        )
        mismos = datos.get("mismos_datos_facturacion", True)
        if mismos:
            facturacion = {
                "nombre": datos.get("nombre") or "",
                "identificacion": datos.get("identificacion") or "",
                "email": datos.get("email") or "",
                "direccion": direccion_comprador,
                "telefono": datos.get("telefono") or "",
            }
        else:
            facturacion = {
                "nombre": datos.get("facturacion_nombre")
                or datos.get("nombre")
                or "",
                "identificacion": datos.get("facturacion_identificacion") or "",
                "email": datos.get("facturacion_email") or "",
                "direccion": datos.get("facturacion_direccion") or "",
                "telefono": datos.get("facturacion_telefono") or "",
            }
        pedido = Pedido.objects.create(
            tienda=tienda,
            nombre=datos.get("nombre") or "Consumidor Final",
            identificacion=datos.get("identificacion") or "",
            email=datos.get("email") or "",
            telefono=datos.get("telefono") or "",
            direccion=datos.get("direccion") or "",
            ciudad=datos.get("ciudad") or "",
            observaciones_entrega=datos.get("observaciones_entrega") or "",
            nota=datos.get("nota") or "",
            mismos_datos_facturacion=mismos,
            facturacion_nombre=facturacion["nombre"],
            facturacion_identificacion=facturacion["identificacion"],
            facturacion_email=facturacion["email"],
            facturacion_direccion=facturacion["direccion"],
            facturacion_telefono=facturacion["telefono"],
            cliente=cliente_para(facturacion, tienda=tienda),
            usuario=usuario if getattr(usuario, "pk", None) else None,
        )
        for linea in lineas:
            producto = linea.producto
            LineaPedido.objects.create(
                pedido=pedido,
                producto=producto,
                codigo=producto.codigo_principal,
                descripcion=producto.nombre,
                cantidad=linea.cantidad,
                precio_unitario=producto.precio_sin_iva,
                tarifa_iva=producto.tarifa_iva,
            )
        pedido.calcular_totales()
        pedido.save(update_fields=["subtotal", "iva", "total"])
        from .envios import crear_envio_para_pedido

        crear_envio_para_pedido(pedido, usuario)
        try:
            from multitienda.servicios import registrar_venta_de_pedido

            registrar_venta_de_pedido(pedido, usuario)
        except Exception:  # noqa: BLE001 - el control monetario no tumba la tienda
            pass
    carrito.vaciar()
    return pedido


def compras_sin_resenar(usuario: Any, producto: Any) -> Any:
    """Las compras del usuario de este producto que todavía no tienen opinión.

    Cada pedido confirmado de un producto da derecho a una opinión de ese producto.
    Los pedidos anulados no cuentan. Si una compra ya se usó para una reseña, no se
    vuelve a ofrecer. También cuenta el pedido hecho como invitado con el mismo
    correo de la cuenta, igual que en «Mi cuenta».
    """
    if not getattr(usuario, "is_authenticated", False) or producto is None:
        return Pedido.objects.none()
    ya_usados = Resena.objects.filter(
        producto=producto,
        usuario=usuario,
        pedido__isnull=False,
    ).values_list("pedido_id", flat=True)
    filtro = Q(usuario=usuario)
    correo = (getattr(usuario, "email", "") or "").strip()
    if correo:
        filtro |= Q(usuario__isnull=True, email__iexact=correo)
    return (
        Pedido.objects.filter(
            filtro,
            anulado=False,
            lineas__producto=producto,
        )
        .exclude(pk__in=ya_usados)
        .distinct()
        .order_by("creado", "pk")
    )


def puede_resenar(usuario: Any, producto: Any) -> bool:
    """¿Puede dejar una opinión de este producto?

    Solo puede opinar quien compró el producto. Cada compra da derecho a una
    opinión; si ya la usó, necesita una compra nueva para volver a opinar.
    """
    return bool(
        getattr(usuario, "is_authenticated", False)
        and producto is not None
        and compras_sin_resenar(usuario, producto).exists()
    )


def factura_del_pedido(pedido: Pedido, usuario: Any = None) -> Factura:
    """Arma la factura en borrador para revisarla y emitirla desde la aplicación.

    No emite: deja la factura con el cliente y las líneas del pedido, lista para
    abrirla en la pantalla de facturar. Si el pedido ya tenía factura, la devuelve.
    """
    from facturacion import auditoria

    if pedido.factura_id:
        auditoria.registrar_para_tienda(pedido.factura, pedido.tienda, usuario)
        return pedido.factura
    if pedido.anulado:
        raise ValidationError("Un pedido anulado no se factura.")

    cliente = pedido.cliente or cliente_para(
        pedido.datos_de_facturacion,
        tienda=pedido.tienda,
    )
    factura = Factura.objects.create(
        receptor=cliente,
        observaciones=f"Pedido {pedido.numero} de la tienda",
    )
    for linea in pedido.lineas.select_related("producto"):
        producto = linea.producto
        FacturaDetalle.objects.create(
            factura=factura,
            producto=producto,
            descripcion=linea.descripcion,
            cantidad=linea.cantidad,
            precio_unitario=linea.precio_unitario,
            codigo_principal=linea.codigo,
            unidad_medida=producto.unidad_medida if producto else "UNIDAD",
            codigo_porcentaje_iva=(
                producto.codigo_porcentaje_iva
                if producto
                else _codigo_del_iva(linea.tarifa_iva)
            ),
        )
    pedido.factura = factura
    pedido.save(update_fields=["factura"])
    auditoria.registrar_para_tienda(factura, pedido.tienda, usuario)
    return factura


def _codigo_del_iva(porcentaje: Optional[Decimal]) -> str:
    """El código del SRI para una tarifa, para cuando el producto ya no existe."""
    if porcentaje is not None:
        for codigo, valor in PORCENTAJE_IVA.items():
            if valor == porcentaje:
                return codigo
    return IVA_POR_OMISION
