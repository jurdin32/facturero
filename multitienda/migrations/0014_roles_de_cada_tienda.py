from __future__ import annotations

from django.db import migrations

_SOLO_PLATAFORMA = {
    "control_monetario",
    "tiendas",
    "enlaces_registro",
    "roles",
    "usuarios",
    "opciones",
    "ajustes",
}


def _clonar(apps, tienda, original, claves, usados):
    Rol = apps.get_model("personalize_options", "Rol")
    Permiso = apps.get_model("personalize_options", "Permiso")
    RolTienda = apps.get_model("multitienda", "RolTienda")

    visible = original.nombre[:80]
    existente = RolTienda.objects.filter(
        tienda_id=tienda.pk, nombre__iexact=visible
    ).select_related("rol").first()
    if existente is not None:
        return existente

    base = f"{visible} · {tienda.nombre}"[:80].strip()
    candidato = base
    numero = 2
    while Rol.objects.filter(nombre__iexact=candidato).exists() or candidato in usados:
        sufijo = f" ({numero})"
        candidato = (base[: 80 - len(sufijo)] + sufijo).strip()
        numero += 1
    usados.add(candidato)

    nuevo = Rol.objects.create(
        nombre=candidato,
        descripcion=original.descripcion,
        activo=original.activo,
    )
    for permiso in Permiso.objects.filter(rol_id=original.pk, opcion__in=claves):
        Permiso.objects.update_or_create(
            rol=nuevo, opcion=permiso.opcion, defaults={"nivel": permiso.nivel}
        )
    return RolTienda.objects.create(
        tienda_id=tienda.pk, rol=nuevo, nombre=visible
    )


def copiar(apps, schema_editor):
    Tienda = apps.get_model("multitienda", "Tienda")
    MiembroTienda = apps.get_model("multitienda", "MiembroTienda")
    Rol = apps.get_model("personalize_options", "Rol")
    Opcion = apps.get_model("personalize_options", "Opcion")

    claves = {
        clave
        for clave, grupo in Opcion.objects.values_list("clave", "grupo")
        if clave not in _SOLO_PLATAFORMA and (grupo or "") != "Plataforma"
    }
    through = Rol._meta.get_field("usuarios").remote_field.through
    usados = set()

    for tienda in Tienda.objects.all().order_by("pk"):
        usuarios = set(
            MiembroTienda.objects.filter(tienda_id=tienda.pk, activo=True)
            .values_list("usuario_id", flat=True)
        )
        if tienda.administrador_id:
            usuarios.add(tienda.administrador_id)
        if not usuarios:
            continue

        roles_usados = list(
            Rol.objects.filter(
                usuarios__id__in=usuarios
            ).distinct().order_by("pk")
        )
        if not roles_usados:
            plantilla = Rol.objects.filter(nombre="Administrador de tienda").first()
            if plantilla is not None:
                roles_usados = [plantilla]
                vinculos = list(through.objects.filter(user_id__in=usuarios))
            else:
                vinculos = []
        else:
            vinculos = list(through.objects.filter(user_id__in=usuarios))

        mapa = {}
        for original in roles_usados:
            mapa[original.pk] = _clonar(
                apps, tienda, original, claves, usados
            )

        for usuario_id in usuarios:
            actuales = [
                vinculo.rol_id
                for vinculo in vinculos
                if vinculo.user_id == usuario_id
            ]
            objetivo = []
            for rol_id in actuales:
                clon = mapa.get(rol_id)
                objetivo.append(clon.rol_id if clon is not None else rol_id)
            if not objetivo and mapa:
                objetivo = [next(iter(mapa.values())).rol_id]
            objetivo = list(dict.fromkeys(objetivo))
            through.objects.filter(user_id=usuario_id).delete()
            for rol_id in objetivo:
                through.objects.create(rol_id=rol_id, user_id=usuario_id)


def deshacer(apps, schema_editor):
    pass


class Migration(migrations.Migration):
    dependencies = [
        ("multitienda", "0013_opcion_roles_tienda"),
        ("personalize_options", "0007_alter_ajuste_options_ajuste_origen_and_more"),
    ]

    operations = [migrations.RunPython(copiar, deshacer)]
