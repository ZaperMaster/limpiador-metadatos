"""Punto de entrada: reconoce el tipo de archivo y guarda la copia limpia."""

from itertools import count
from pathlib import Path

from limpiador.imagenes import ErrorLectura, leer_contenido
from limpiador.limpieza import MAX_BYTES, ErrorLimpieza, limpiar_contenido
from limpiador.office import FIRMA_ZIP, procesar_office
from limpiador.pdf import FIRMA_PDF, procesar_pdf
from limpiador.resultado import Resultado

FIRMA_OFFICE_ANTIGUO = b"\xd0\xcf\x11\xe0\xa1\xb1\x1a\xe1"


def analizar_archivo(ruta: str | Path) -> Resultado:
    """Lee el archivo, sin modificarlo, y devuelve sus metadatos y avisos."""
    return _procesar(_leer(ruta), limpiar=False)


def limpiar_archivo(
    ruta: str | Path, carpeta: str | Path, numerar: bool = False
) -> tuple[Path, Resultado]:
    """Guarda en `carpeta` una copia sin metadatos y devuelve su ruta.

    Nunca modifica el original ni sobrescribe archivos existentes. Si el nombre está
    ocupado, da un error o, con `numerar`, guarda la copia como «nombre (2)».
    """
    resultado = _procesar(_leer(ruta), limpiar=True)
    if resultado.impedimento:
        raise ErrorLimpieza(f"No se limpia porque {resultado.impedimento}")

    destino = Path(carpeta) / Path(ruta).name
    destino.parent.mkdir(parents=True, exist_ok=True)
    nombre = destino
    for numero in count(2):
        try:
            # "x" falla si el destino existe, también si es el propio original.
            archivo = destino.open("xb")
            break
        except FileExistsError as error:
            if not numerar:
                raise ErrorLimpieza(f"Ya existe, no se sobrescribe: {destino}") from error
            destino = nombre.with_name(f"{nombre.stem} ({numero}){nombre.suffix}")
    try:
        with archivo:
            archivo.write(resultado.limpio)
    except OSError:
        destino.unlink(missing_ok=True)
        raise
    return destino, resultado


def _leer(ruta: str | Path) -> bytes:
    ruta = Path(ruta)
    if not ruta.is_file():
        raise ErrorLectura(f"No existe el archivo: {ruta}")
    if ruta.stat().st_size > MAX_BYTES:
        raise ErrorLimpieza(f"El archivo supera el máximo de {MAX_BYTES // 1024**2} MB: {ruta}")
    return ruta.read_bytes()


def _procesar(contenido: bytes, limpiar: bool) -> Resultado:
    # Se mira el contenido, no la extensión, que puede ser falsa.
    if contenido.startswith(FIRMA_ZIP):
        return procesar_office(contenido)
    if FIRMA_PDF in contenido[:1024]:
        return procesar_pdf(contenido)
    if contenido.startswith(FIRMA_OFFICE_ANTIGUO):
        raise ErrorLectura("Es un documento de Office antiguo (.doc, .xls) o con contraseña")
    datos = leer_contenido(contenido)
    return Resultado(limpiar_contenido(contenido) if limpiar else b"", datos)
