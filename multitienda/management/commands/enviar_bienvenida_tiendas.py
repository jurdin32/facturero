"""Envía el correo de bienvenida a todas las tiendas con correo de contacto."""

from __future__ import annotations

from django.core.management.base import BaseCommand

from facturero.correos import enviar_bienvenida_a_tiendas


class Command(BaseCommand):
    help = "Envía el correo de bienvenida de Factiz a todas las tiendas."

    def handle(self, *args, **options):
        resultado = enviar_bienvenida_a_tiendas()
        for tienda in resultado["omitidas"]:
            self.stdout.write(f"Sin correo de contacto: {tienda.nombre}")
        for tienda, error in resultado["errores"]:
            self.stderr.write(f"Error con {tienda.nombre}: {error}")
        self.stdout.write(
            self.style.SUCCESS(
                f"Bienvenida enviada a {resultado['enviados']} tienda(s)."
            )
        )
