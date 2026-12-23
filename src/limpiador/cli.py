"""Interfaz de línea de comandos."""

import argparse
import sys

from limpiador import __version__
from limpiador.archivos import analizar_archivo, limpiar_archivo
from limpiador.imagenes import ErrorLectura
from limpiador.limpieza import ErrorLimpieza


def main(argumentos: list[str] | None = None) -> int:
    # Evita fallos en consolas de Windows que no admiten todos los caracteres.
    for salida in (sys.stdout, sys.stderr):
        if hasattr(salida, "reconfigure"):
            salida.reconfigure(errors="replace")

    parser = argparse.ArgumentParser(
        prog="limpiar",
        description="Guarda copias sin metadatos de fotos (JPEG, PNG, WebP), PDF, Word y Excel.",
    )
    parser.add_argument("archivos", nargs="+", help="archivos que se van a procesar")
    accion = parser.add_mutually_exclusive_group()
    accion.add_argument(
        "--ver", action="store_true", help="solo muestra los metadatos, sin crear copias"
    )
    accion.add_argument(
        "--salida",
        default="limpias",
        metavar="CARPETA",
        help="carpeta para las copias limpias (por defecto: %(default)s)",
    )
    parser.add_argument("--version", action="version", version=__version__)
    opciones = parser.parse_args(argumentos)

    codigo = 0
    for archivo in opciones.archivos:
        try:
            if opciones.ver:
                copia, resultado = None, analizar_archivo(archivo)
            else:
                copia, resultado = limpiar_archivo(archivo, opciones.salida)
        except (ErrorLectura, ErrorLimpieza, OSError) as error:
            print(f"Error en {archivo}: {error}", file=sys.stderr)
            codigo = 1
            continue

        print(archivo)
        if not resultado.datos:
            print("  No se han encontrado metadatos sensibles conocidos.")
        for nombre, valor in resultado.datos.items():
            print(f"  {nombre}: {valor}")
        for aviso in resultado.avisos:
            print(f"  Aviso: {aviso}")
        if copia:
            print(f"  -> Copia limpia y verificada: {copia}")
    return codigo


if __name__ == "__main__":
    sys.exit(main())
