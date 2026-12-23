"""Lectura de metadatos sensibles en imágenes JPEG, PNG y WebP."""

import io
import math
from pathlib import Path

from PIL import Image

FORMATOS = ("JPEG", "PNG", "WEBP")
MAX_CARACTERES = 200

IFD_EXIF = 0x8769
IFD_GPS = 0x8825

ETIQUETAS = {
    0x010E: "Descripción",
    0x010F: "Fabricante",
    0x0110: "Modelo",
    0x0131: "Software",
    0x0132: "Fecha de modificación",
    0x013B: "Autor",
    0x8298: "Copyright",
    0x9003: "Fecha de captura",
    0xA430: "Propietario de la cámara",
    0xA431: "Número de serie",
    0xA435: "Número de serie del objetivo",
}

# Bloques que se detectan, pero cuyo contenido no se interpreta.
BLOQUES = {
    "xmp": "Bloque XMP",
    "XML:com.adobe.xmp": "Bloque XMP",
    "photoshop": "Bloque IPTC/Photoshop",
}


class ErrorLectura(Exception):
    """El archivo no se puede leer como imagen compatible."""


def leer_metadatos(ruta: str | Path) -> dict[str, str]:
    """Devuelve los metadatos sensibles de la imagen, sin modificarla."""
    ruta = Path(ruta)
    if not ruta.is_file():
        raise ErrorLectura(f"No existe el archivo: {ruta}")

    return _leer(ruta)


def leer_contenido(contenido: bytes) -> dict[str, str]:
    """Igual que `leer_metadatos`, con la imagen ya cargada en memoria."""
    return _leer(io.BytesIO(contenido))


def _leer(origen: Path | io.BytesIO) -> dict[str, str]:
    try:
        with Image.open(origen, formats=FORMATOS) as imagen:
            return _extraer(imagen)
    except (
        OSError,
        SyntaxError,
        ValueError,
        Image.DecompressionBombError,
    ) as error:
        raise ErrorLectura("No es una imagen compatible o está dañada") from error


def _extraer(imagen: Image.Image) -> dict[str, str]:
    datos: dict[str, str] = {}
    exif = imagen.getexif()

    for origen in (exif, exif.get_ifd(IFD_EXIF)):
        for etiqueta, nombre in ETIQUETAS.items():
            texto = _a_texto(origen.get(etiqueta))
            if texto:
                datos[nombre] = texto

    gps = exif.get_ifd(IFD_GPS)
    if gps:
        datos["Ubicación GPS"] = _coordenadas(gps) or "Presente, sin coordenadas legibles"

    # Los PNG guardan textos libres (Author, Comment...) fuera del EXIF.
    for clave, valor in getattr(imagen, "text", {}).items():
        if clave not in BLOQUES:
            datos[f"Texto PNG ({_a_texto(clave)})"] = _a_texto(valor)

    comentario = _a_texto(imagen.info.get("comment"))
    if comentario:
        datos["Comentario"] = comentario

    for clave, nombre in BLOQUES.items():
        if imagen.info.get(clave):
            datos[nombre] = "Presente (contenido no interpretado)"

    return datos


def _coordenadas(gps: dict) -> str | None:
    """Convierte grados, minutos y segundos a grados decimales."""
    try:
        latitud = _a_decimal(gps[2], gps.get(1), "S")
        longitud = _a_decimal(gps[4], gps.get(3), "W")
    except (KeyError, TypeError, ValueError, ZeroDivisionError):
        return None
    if not (math.isfinite(latitud) and math.isfinite(longitud)):
        return None
    return f"{latitud:.6f}, {longitud:.6f}"


def _a_decimal(valores, referencia, negativa: str) -> float:
    grados, minutos, segundos = (float(valor) for valor in valores)
    decimal = grados + minutos / 60 + segundos / 3600
    return -decimal if _a_texto(referencia).upper() == negativa else decimal


def _a_texto(valor) -> str:
    """Normaliza un valor y quita caracteres de control.

    Los metadatos no son de confianza: sin este filtro, una imagen podría
    inyectar secuencias de escape en la terminal.
    """
    if valor is None:
        return ""
    if isinstance(valor, bytes):
        valor = valor.decode("utf-8", errors="replace")
    limpio = "".join(c if c.isprintable() else " " for c in str(valor))
    limpio = " ".join(limpio.split())
    if len(limpio) > MAX_CARACTERES:
        limpio = limpio[:MAX_CARACTERES] + "…"
    return limpio
