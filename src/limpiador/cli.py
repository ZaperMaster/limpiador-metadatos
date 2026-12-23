"""Interfaz de línea de comandos."""

import argparse
import sys

from limpiador import __version__
from limpiador.imagenes import ErrorLectura, leer_metadatos


def main(argumentos: list[str] | None = None) -> int:
    # Evita fallos en consolas de Windows que no admiten todos los caracteres.
    for salida in (sys.stdout, sys.stderr):
        if hasattr(salida, "reconfigure"):
            salida.reconfigure(errors="replace")

    parser = argparse.ArgumentParser(
        prog="limpiar",
        description="Muestra los metadatos sensibles de fotos JPEG, PNG y WebP.",
    )
    parser.add_argument("archivos", nargs="+", help="imágenes que se van a analizar")
    parser.add_argument(
        "--ver",
        action="store_true",
        required=True,
        help="muestra los metadatos sin modificar el archivo (única acción disponible por ahora)",
    )
    parser.add_argument("--version", action="version", version=__version__)
    opciones = parser.parse_args(argumentos)

    codigo = 0
    for archivo in opciones.archivos:
        try:
            datos = leer_metadatos(archivo)
        except ErrorLectura as error:
            print(f"Error: {error}", file=sys.stderr)
            codigo = 1
            continue

        print(archivo)
        if not datos:
            print("  No se han encontrado metadatos sensibles conocidos.")
        for nombre, valor in datos.items():
            print(f"  {nombre}: {valor}")
    return codigo


if __name__ == "__main__":
    sys.exit(main())
