"""La preparación del envío, la guía de remisión y sus estados."""

from __future__ import annotations

import re
from typing import Any, Optional

from django.core.exceptions import ValidationError
from django.db import transaction
from django.utils import timezone
from factec.django.documentos import (
    GuiaDestinatario,
    GuiaDetalle,
    GuiaRemision,
)

from .models import CambioEnvio, EnvioPedido

__all__ = [
    "actualizar_estados_envios",
    "cambiar_estado",
    "consultar_estado_transportadora",
    "crear_envio_para_pedido",
    "emitir_guia",
    "sincronizar_documento_sustento",
    "sincronizar_guia",
]


def _contexto_de_tienda(tienda: Any):
    from configuracion.tienda_contexto import fijar_tienda, soltar_tienda

    return fijar_tienda(tienda) if tienda is not None else None


def _soltar_contexto(token: Any) -> None:
    if token is None:
        return
    from configuracion.tienda_contexto import soltar_tienda

    soltar_tienda(token)


def _limpiar_conf() -> None:
    try:
        from factec.django import conf

        conf.limpiar_cache()
    except Exception:  # noqa: BLE001
        pass


def _direccion_del_emisor(tienda: Any) -> str:
    from factec.django import conf

    token = _contexto_de_tienda(tienda)
    try:
        _limpiar_conf()
        emisor = conf.configuracion_activa()
        return (getattr(emisor, "dir_matriz", "") or "").strip()[:300]
    except Exception:  # noqa: BLE001
        return ""
    finally:
        _soltar_contexto(token)


def _registrar_guia(guia: GuiaRemision, tienda: Any, usuario: Any = None) -> None:
    from facturacion import auditoria

    auditoria.registrar_para_tienda(guia, tienda, usuario)


def _tipo_identificacion(identificacion: str) -> str:
    if len(identificacion) == 13:
        return "04"
    if len(identificacion) == 10:
        return "05"
    return "07"


def _direccion_de_entrega(pedido: Any) -> str:
    return (getattr(pedido, "direccion_completa", "") or pedido.direccion or "")[:300]


def _crear_guia_borrador(envio: EnvioPedido) -> GuiaRemision:
    pedido = envio.pedido
    hoy = timezone.localdate()
    guia = GuiaRemision.objects.create(
        fecha_emision=hoy,
        dir_partida=(envio.direccion_partida or "")[:300],
        fecha_ini_transporte=envio.fecha_ini_transporte or hoy,
        fecha_fin_transporte=envio.fecha_fin_transporte or hoy,
        observaciones=(envio.observaciones or "")[:300],
    )
    identificacion = (pedido.identificacion or "").strip() or "9999999999999"
    destinatario = GuiaDestinatario.objects.create(
        guia=guia,
        razon_social=(pedido.nombre or "CONSUMIDOR FINAL").strip()[:300],
        identificacion=identificacion[:20],
        tipo_identificacion=_tipo_identificacion(identificacion),
        direccion=(
            envio.direccion_entrega or _direccion_de_entrega(pedido) or "Sin dirección"
        ).strip()[:300],
        motivo_traslado=envio.motivo_traslado or "01",
        ruta=(envio.ruta or "")[:300],
    )
    for linea in pedido.lineas.all():
        GuiaDetalle.objects.create(
            destinatario=destinatario,
            descripcion=(linea.descripcion or "")[:300],
            cantidad=linea.cantidad,
            codigo_principal=(linea.codigo or "")[:25],
        )
    envio.guia = guia
    envio.save(update_fields=["guia", "actualizado"])
    _registrar_guia(guia, pedido.tienda)
    return guia


def crear_envio_para_pedido(pedido: Any, usuario: Any = None) -> EnvioPedido:
    """Crea el envío y su guía de remisión en borrador al confirmarse el pedido."""
    hoy = timezone.localdate()
    envio, creado = EnvioPedido.objects.get_or_create(
        pedido=pedido,
        defaults={
            "direccion_entrega": _direccion_de_entrega(pedido),
            "observaciones": (pedido.observaciones_entrega or "")[:300],
            "fecha_ini_transporte": hoy,
            "fecha_fin_transporte": hoy,
        },
    )
    if creado:
        CambioEnvio.objects.create(
            envio=envio,
            estado=envio.estado,
            nota="Pedido confirmado: guía de remisión generada en borrador.",
            usuario=usuario if getattr(usuario, "is_authenticated", False) else None,
        )
    if not (envio.direccion_partida or "").strip():
        direccion = _direccion_del_emisor(pedido.tienda)
        if direccion:
            envio.direccion_partida = direccion
            envio.save(update_fields=["direccion_partida", "actualizado"])
    if not envio.guia_id:
        _crear_guia_borrador(envio)
    return envio


def _actualizar_documento_sustento(
    guia: GuiaRemision, pedido: Any, usuario: Any = None
) -> bool:
    """Pone en la guía el número y la fecha de la factura que ampara el traslado."""
    if not pedido.factura_id:
        return False
    factura = pedido.factura
    comprobante = getattr(factura, "comprobante", None)
    if comprobante is None or not comprobante.secuencial:
        return False
    destinatario = guia.destinatarios.first()
    if destinatario is None:
        return False
    secuencial = str(comprobante.secuencial or "")
    if secuencial.isdigit():
        secuencial = f"{int(secuencial):09d}"
    numero = f"{comprobante.estab}-{comprobante.pto_emi}-{secuencial}"
    fecha = getattr(factura, "fecha_emision", None)
    cambios = []
    if destinatario.cod_doc_sustento != "01":
        destinatario.cod_doc_sustento = "01"
        cambios.append("cod_doc_sustento")
    if destinatario.num_doc_sustento != numero:
        destinatario.num_doc_sustento = numero[:17]
        cambios.append("num_doc_sustento")
    if fecha and destinatario.fecha_emision_doc_sustento != fecha:
        destinatario.fecha_emision_doc_sustento = fecha
        cambios.append("fecha_emision_doc_sustento")
    if cambios:
        destinatario.save(update_fields=cambios)
    if cambios:
        _registrar_guia(guia, pedido.tienda, usuario)
    return bool(cambios)


def sincronizar_documento_sustento(pedido: Any, usuario: Any = None) -> bool:
    """Actualiza la guía del pedido con la factura ya autorizada."""
    envio = (
        EnvioPedido.objects.filter(pedido=pedido).select_related("guia").first()
    )
    if envio is None or envio.guia is None:
        return False
    guia = envio.guia
    if guia.comprobante_id:
        return False
    return _actualizar_documento_sustento(guia, pedido, usuario)


def sincronizar_guia(envio: EnvioPedido, usuario: Any = None) -> Optional[GuiaRemision]:
    """Lleva al borrador de la guía los datos de envío que preparó el vendedor."""
    guia = envio.guia
    if guia is None:
        return None
    pedido = envio.pedido
    guia.dir_partida = (envio.direccion_partida or guia.dir_partida or "")[:300]
    guia.observaciones = (envio.observaciones or "")[:300]
    if envio.fecha_ini_transporte:
        guia.fecha_ini_transporte = envio.fecha_ini_transporte
    if envio.fecha_fin_transporte:
        guia.fecha_fin_transporte = envio.fecha_fin_transporte
    guia.conductor = envio.conductor
    guia.vehiculo = envio.vehiculo
    guia.save()
    destinatario = guia.destinatarios.first()
    if destinatario is not None:
        destinatario.direccion = (
            envio.direccion_entrega
            or _direccion_de_entrega(pedido)
            or destinatario.direccion
            or "Sin dirección"
        )[:300]
        destinatario.motivo_traslado = envio.motivo_traslado or "01"
        destinatario.ruta = (envio.ruta or "")[:300]
        destinatario.save()
        _actualizar_documento_sustento(guia, pedido, usuario)
    _registrar_guia(guia, pedido.tienda, usuario)
    return guia


def datos_incompletos(envio: EnvioPedido) -> list[str]:
    guia = envio.guia
    faltan: list[str] = []
    if not (envio.direccion_partida or (guia and guia.dir_partida) or "").strip():
        faltan.append("dirección de partida")
    if not (
        envio.direccion_entrega or _direccion_de_entrega(envio.pedido) or ""
    ).strip():
        faltan.append("dirección de entrega")
    if not envio.conductor_id and not (guia and guia.razon_social_transportista):
        faltan.append("transportista")
    conductor = envio.conductor
    if conductor is not None:
        digitos = re.sub(r"\D+", "", conductor.identificacion or "")
        if len(digitos) != 13:
            faltan.append("RUC del transportista de 13 dígitos")
    if not envio.vehiculo_id and not (guia and guia.placa):
        faltan.append("vehículo")
    if not envio.fecha_ini_transporte and not (guia and guia.fecha_ini_transporte):
        faltan.append("fecha de inicio del transporte")
    if not envio.fecha_fin_transporte and not (guia and guia.fecha_fin_transporte):
        faltan.append("fecha de fin del transporte")
    return faltan


def emitir_guia(envio: EnvioPedido, usuario: Any = None) -> Any:
    """Emite al SRI la guía de remisión con los datos de envío ya preparados."""
    faltan = datos_incompletos(envio)
    if faltan:
        raise ValidationError(
            "Complete los datos de envío antes de emitir la guía: "
            + ", ".join(faltan)
            + "."
        )
    guia = sincronizar_guia(envio, usuario)
    if guia is None:
        raise ValidationError("El pedido todavía no tiene guía de remisión.")
    from factec.django import conf, facturacion

    token = _contexto_de_tienda(envio.pedido.tienda)
    try:
        _limpiar_conf()
        registro = facturacion.emitir(guia, encolar=False)
    finally:
        _soltar_contexto(token)
    _registrar_guia(guia, envio.pedido.tienda, usuario)
    return registro


def cambiar_estado(
    envio: EnvioPedido,
    estado: str,
    nota: str = "",
    usuario: Any = None,
    estado_transportadora: Optional[str] = None,
) -> EnvioPedido:
    """Anota un nuevo estado de entrega y lo guarda en el historial."""
    if estado not in EnvioPedido.Estado.values:
        raise ValidationError("Ese estado de envío no existe.")
    with transaction.atomic():
        envio.estado = estado
        campos = ["estado", "actualizado"]
        if estado_transportadora is not None and estado_transportadora.strip():
            envio.estado_transportadora = estado_transportadora.strip()[:120]
            campos.append("estado_transportadora")
        envio.save(update_fields=campos)
        CambioEnvio.objects.create(
            envio=envio,
            estado=estado,
            nota=(nota or "").strip()[:300],
            usuario=usuario if getattr(usuario, "is_authenticated", False) else None,
        )
    from . import notificaciones

    notificaciones.notificar_estado_envio(envio, nota=nota)
    return envio


def _nota_de_consulta(empresa: str, resultado: Any) -> str:
    partes = [f"Transportadora {empresa}: {resultado.estado_texto}".strip()]
    if resultado.detalle:
        partes.append(resultado.detalle)
    return " · ".join(partes)[:300]


def consultar_estado_transportadora(
    envio: EnvioPedido, usuario: Any = None
) -> tuple[EnvioPedido, Any]:
    """Consulta la transportadora y actualiza el estado del envío si cambió."""
    from .mensajerias import (
        consultar_transportadora,
        detectar_desde_url,
        estado_interno_desde_texto,
    )

    empresa = (envio.empresa_transporte or "").strip()
    codigo = (envio.codigo_seguimiento or "").strip()
    if (not empresa or not codigo) and envio.url_seguimiento:
        detectada, codigo_detectado = detectar_desde_url(envio.url_seguimiento)
        empresa = empresa or detectada
        codigo = codigo or codigo_detectado
    if not empresa:
        raise ValidationError(
            "Elija la empresa de mensajería antes de consultar el estado."
        )
    if not codigo:
        raise ValidationError(
            "Escriba el número de guía de la transportadora antes de consultar."
        )
    resultado = consultar_transportadora(empresa, codigo)
    anterior = envio.estado_transportadora
    envio.estado_transportadora = (resultado.estado_texto or "")[:120]
    envio.detalle_transportadora = (resultado.detalle or "")[:500]
    envio.ultima_consulta_transportadora = timezone.now()
    envio.save(
        update_fields=[
            "estado_transportadora",
            "detalle_transportadora",
            "ultima_consulta_transportadora",
            "actualizado",
        ]
    )
    nuevo = resultado.estado_interno or estado_interno_desde_texto(
        f"{resultado.estado_texto} {resultado.detalle}"
    )
    orden = {
        EnvioPedido.Estado.PENDIENTE.value: 0,
        EnvioPedido.Estado.PREPARANDO.value: 1,
        EnvioPedido.Estado.EN_TRANSITO.value: 2,
        EnvioPedido.Estado.ENTREGADO.value: 3,
    }
    if nuevo:
        if (
            nuevo in orden
            and envio.estado in orden
            and orden[nuevo] < orden[envio.estado]
        ):
            nuevo = envio.estado
        if nuevo != envio.estado:
            envio = cambiar_estado(
                envio,
                nuevo,
                nota=_nota_de_consulta(empresa, resultado),
                usuario=usuario,
            )
            return envio, resultado
    if envio.estado_transportadora != anterior:
        CambioEnvio.objects.create(
            envio=envio,
            estado=envio.estado,
            nota=_nota_de_consulta(empresa, resultado),
            usuario=usuario if getattr(usuario, "is_authenticated", False) else None,
        )
        from . import notificaciones

        notificaciones.notificar_estado_envio(
            envio, nota=_nota_de_consulta(empresa, resultado)
        )
    return envio, resultado


def actualizar_estados_envios(
    usuario: Any = None, incluir_finalizados: bool = False
) -> tuple[list[tuple[EnvioPedido, Any]], list[tuple[EnvioPedido, str]]]:
    """Consulta las empresas con API pública y actualiza los envíos abiertos."""
    from .mensajerias import (
        EMPRESAS_MENSAJERIA,
        ConsultaTransportadoraError,
        empresa_por_nombre,
    )

    nombres = [empresa.nombre for empresa in EMPRESAS_MENSAJERIA if empresa.consulta]
    consulta = (
        EnvioPedido.objects.filter(
            empresa_transporte__in=nombres,
        )
        .exclude(codigo_seguimiento="")
        .select_related("pedido")
    )
    if not incluir_finalizados:
        consulta = consulta.exclude(
            estado__in=[
                EnvioPedido.Estado.ENTREGADO.value,
                EnvioPedido.Estado.DEVUELTO.value,
                EnvioPedido.Estado.CANCELADO.value,
            ]
        )
    resultados: list[tuple[EnvioPedido, Any]] = []
    errores: list[tuple[EnvioPedido, str]] = []
    for envio in consulta:
        if not empresa_por_nombre(envio.empresa_transporte):
            continue
        try:
            envio_actualizado, resultado = consultar_estado_transportadora(envio, usuario)
        except (ValidationError, ConsultaTransportadoraError) as error:
            mensaje = error.messages[0] if getattr(error, "messages", None) else str(error)
            errores.append((envio, mensaje))
        else:
            resultados.append((envio_actualizado, resultado))
    return resultados, errores
