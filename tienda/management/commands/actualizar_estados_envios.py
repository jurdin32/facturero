"""Consulta las transportadoras con API pública y actualiza los envíos abiertos."""

from __future__ import annotations

from django.core.management.base import BaseCommand

from tienda.envios import actualizar_estados_envios


class Command(BaseCommand):
    help = (
        "Consulta Servientrega, Laar Courier, Tramaco Express y SPE para actualizar "
        "el estado de los envíos que tienen número de guía."
    )

    def add_arguments(self, parser) -> None:
        parser.add_argument(
            "--todos",
            action="store_true",
            help="Incluye también envíos ya entregados, devueltos o cancelados.",
        )

    def handle(self, *args: object, **options: object) -> None:
        resultados, errores = actualizar_estados_envios(
            incluir_finalizados=bool(options.get("todos"))
        )
        self.stdout.write(
            self.style.SUCCESS(
                f"{len(resultados)} envíos consultados; {len(errores)} sin actualizar."
            )
        )
        for envio, resultado in resultados:
            if resultado.estado_texto:
                self.stdout.write(
                    f"{envio.pedido.numero}: {resultado.estado_texto}"
                )
        for envio, mensaje in errores:
            self.stdout.write(
                self.style.WARNING(f"{envio.pedido.numero}: {mensaje}")
            )
