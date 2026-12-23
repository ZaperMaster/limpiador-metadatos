"""Eliminación de metadatos en imágenes JPEG, PNG y WebP.

Se trabaja sobre la estructura del archivo, sin recomprimir la imagen, y con
listas de lo permitido: todo bloque que no haga falta para verla se descarta,
aunque sea desconocido.
"""

import io
import re
import struct
import zlib
from pathlib import Path

from PIL import Image, ImageChops, ImageSequence

from limpiador.imagenes import FORMATOS, ErrorLectura, leer_contenido

MAX_BYTES = 200 * 1024 * 1024
ORIENTACION = 0x0112

FIRMA_JPEG = b"\xff\xd8\xff"
FIRMA_PNG = b"\x89PNG\r\n\x1a\n"

# Tablas, cabeceras de imagen y datos comprimidos: SOFn, DHT, DAC, SOS, DQT, DNL, DRI...
MARCADORES_JPEG = {*range(0xC0, 0xD0), *range(0xDA, 0xE0)}
# Primer marcador real tras los datos: ignora FF00, los RSTn y los bytes de relleno.
FIN_DE_DATOS = re.compile(rb"\xff[^\x00\xd0-\xd7\xff]")

BLOQUES_PNG = {
    b"IHDR", b"PLTE", b"IDAT", b"IEND", b"tRNS",
    b"cHRM", b"gAMA", b"iCCP", b"sBIT", b"sRGB", b"cICP", b"bKGD", b"pHYs",
    b"acTL", b"fcTL", b"fdAT",
}  # fmt: skip
BLOQUES_WEBP = {b"VP8 ", b"VP8L", b"VP8X", b"ALPH", b"ANIM", b"ANMF", b"ICCP"}
WEBP_EXIF, WEBP_XMP = 0x08, 0x04


class ErrorLimpieza(Exception):
    """No se ha podido crear una copia limpia y verificada."""


def limpiar_archivo(ruta: str | Path, carpeta: str | Path) -> Path:
    """Guarda en `carpeta` una copia sin metadatos y devuelve su ruta.

    Nunca modifica el original ni sobrescribe archivos existentes.
    """
    ruta = Path(ruta)
    if not ruta.is_file():
        raise ErrorLectura(f"No existe el archivo: {ruta}")
    if ruta.stat().st_size > MAX_BYTES:
        raise ErrorLimpieza(f"El archivo supera el máximo de {MAX_BYTES // 1024**2} MB: {ruta}")

    limpio = limpiar_contenido(ruta.read_bytes())

    destino = Path(carpeta) / ruta.name
    destino.parent.mkdir(parents=True, exist_ok=True)
    try:
        # "x" falla si el destino existe, también si es el propio original.
        archivo = destino.open("xb")
    except FileExistsError as error:
        raise ErrorLimpieza(f"Ya existe, no se sobrescribe: {destino}") from error
    try:
        with archivo:
            archivo.write(limpio)
    except OSError:
        destino.unlink(missing_ok=True)
        raise
    return destino


def limpiar_contenido(contenido: bytes) -> bytes:
    """Devuelve la imagen sin metadatos, ya verificada."""
    leer_contenido(contenido)  # Rechaza lo que no sea una imagen compatible.
    try:
        limpio = _filtrar(contenido)
        _verificar(contenido, limpio)
    except (
        OSError,
        SyntaxError,
        ValueError,
        IndexError,
        struct.error,
        ErrorLectura,
        Image.DecompressionBombError,
    ) as error:
        raise ErrorLimpieza(f"No se ha podido limpiar la imagen: {error}") from error
    return limpio


def _filtrar(contenido: bytes) -> bytes:
    with _abrir(contenido) as imagen:
        orientacion = imagen.getexif().get(ORIENTACION)
    # Sin la orientación, muchas fotos de móvil se verían giradas.
    exif = _exif_orientacion(orientacion) if orientacion in range(2, 9) else b""

    if contenido.startswith(FIRMA_JPEG):
        return _filtrar_jpeg(contenido, exif)
    if contenido.startswith(FIRMA_PNG):
        return _filtrar_png(contenido, exif)
    return _filtrar_webp(contenido, exif)


def _verificar(original: bytes, limpio: bytes) -> None:
    """Comprueba que no quedan metadatos y que la imagen se ve igual."""
    if leer_contenido(limpio):
        raise ValueError("quedan metadatos tras la limpieza")
    # Si una segunda pasada cambia algo, había un bloque no permitido.
    if _filtrar(limpio) != limpio:
        raise ValueError("quedan bloques no permitidos tras la limpieza")

    with _abrir(original) as antes, _abrir(limpio) as despues:
        # Un JPEG puede llevar otras imágenes detrás (MPO); solo se conserva la principal.
        if not original.startswith(FIRMA_JPEG):
            if getattr(antes, "n_frames", 1) != getattr(despues, "n_frames", 1):
                raise ValueError("ha cambiado el número de fotogramas")
        for uno, otro in zip(ImageSequence.Iterator(antes), ImageSequence.Iterator(despues)):
            if (uno.mode, uno.size) != (otro.mode, otro.size) or not _iguales(uno, otro):
                raise ValueError("la imagen ha cambiado")


def _iguales(uno: Image.Image, otro: Image.Image) -> bool:
    if uno.mode == "P" and uno.getpalette() != otro.getpalette():
        return False
    if uno.mode in ("L", "RGB", "RGBA", "CMYK"):
        # alpha_only=False: también cuentan los cambios de color en píxeles transparentes.
        return ImageChops.difference(uno, otro).getbbox(alpha_only=False) is None
    return uno.tobytes() == otro.tobytes()


def _abrir(contenido: bytes) -> Image.Image:
    return Image.open(io.BytesIO(contenido), formats=FORMATOS)


def _exif_orientacion(valor: int) -> bytes:
    """Crea un EXIF mínimo cuyo único dato es la orientación."""
    return (
        b"II*\x00\x08\x00\x00\x00"
        + struct.pack("<HHHIHH", 1, ORIENTACION, 3, 1, valor, 0)
        + b"\x00\x00\x00\x00"
    )


def _filtrar_jpeg(datos: bytes, exif: bytes) -> bytes:
    jfif = b""
    resto = bytearray()
    posicion = 2

    while True:
        if datos[posicion] != 0xFF:
            raise ValueError("estructura JPEG no válida")
        while datos[posicion] == 0xFF:
            posicion += 1
        marcador = datos[posicion]
        posicion += 1
        if marcador == 0xD9:
            break  # Lo que haya detrás (vídeos, otras imágenes...) se descarta.

        longitud = struct.unpack_from(">H", datos, posicion)[0]
        cuerpo = datos[posicion + 2 : posicion + longitud]
        if longitud < 2 or len(cuerpo) != longitud - 2:
            raise ValueError("segmento JPEG incompleto")
        posicion += longitud

        if marcador == 0xE0 and cuerpo.startswith(b"JFIF\x00") and len(cuerpo) >= 14:
            # Sin miniatura: podría mostrar la foto antes de recortarla.
            jfif = _segmento(0xE0, cuerpo[:12] + b"\x00\x00")
        elif (
            marcador in MARCADORES_JPEG
            or (marcador == 0xE2 and cuerpo.startswith(b"ICC_PROFILE\x00"))
            or (marcador == 0xEE and cuerpo.startswith(b"Adobe") and len(cuerpo) >= 12)
        ):
            # El segmento Adobe indica cómo interpretar el color y mide 12 bytes.
            resto += _segmento(marcador, cuerpo[:12] if marcador == 0xEE else cuerpo)

        if marcador == 0xDA:
            fin = FIN_DE_DATOS.search(datos, posicion)
            if fin is None:
                raise ValueError("JPEG incompleto")
            resto += datos[posicion : fin.start()]
            posicion = fin.start()

    orientacion = _segmento(0xE1, b"Exif\x00\x00" + exif) if exif else b""
    return b"\xff\xd8" + jfif + orientacion + bytes(resto) + b"\xff\xd9"


def _segmento(marcador: int, cuerpo: bytes) -> bytes:
    return bytes((0xFF, marcador)) + struct.pack(">H", len(cuerpo) + 2) + cuerpo


def _filtrar_png(datos: bytes, exif: bytes) -> bytes:
    salida = bytearray(FIRMA_PNG)
    posicion = len(FIRMA_PNG)

    while True:
        longitud, tipo = struct.unpack_from(">I4s", datos, posicion)
        fin = posicion + 12 + longitud
        if fin > len(datos):
            raise ValueError("bloque PNG incompleto")
        if tipo in BLOQUES_PNG:
            salida += datos[posicion:fin]
        if tipo == b"IHDR" and exif:
            suma = zlib.crc32(b"eXIf" + exif)
            salida += struct.pack(">I4s", len(exif), b"eXIf") + exif + struct.pack(">I", suma)
        if tipo == b"IEND":
            return bytes(salida)
        posicion = fin


def _filtrar_webp(datos: bytes, exif: bytes) -> bytes:
    tamano = struct.unpack_from("<I", datos, 4)[0]
    if 8 + tamano > len(datos):
        raise ValueError("WebP incompleto")

    cuerpo = bytearray()
    for tipo, bloque in _bloques_webp(datos[12 : 8 + tamano]):
        if tipo not in BLOQUES_WEBP:
            continue
        if tipo == b"VP8X":
            opciones = bloque[0] & ~(WEBP_EXIF | WEBP_XMP)
            bloque = bytes([opciones | (WEBP_EXIF if exif else 0)]) + bloque[1:]
        elif tipo == b"ANMF":
            # Cada fotograma contiene a su vez otros bloques.
            internos = (
                _bloque_webp(t, b) for t, b in _bloques_webp(bloque[16:]) if t in BLOQUES_WEBP
            )
            bloque = bloque[:16] + b"".join(internos)
        cuerpo += _bloque_webp(tipo, bloque)

    if exif:
        cuerpo += _bloque_webp(b"EXIF", exif)
    return b"RIFF" + struct.pack("<I", len(cuerpo) + 4) + b"WEBP" + bytes(cuerpo)


def _bloques_webp(datos: bytes):
    posicion = 0
    while posicion < len(datos):
        tipo, longitud = struct.unpack_from("<4sI", datos, posicion)
        bloque = datos[posicion + 8 : posicion + 8 + longitud]
        if len(bloque) != longitud:
            raise ValueError("bloque WebP incompleto")
        yield tipo, bloque
        posicion += 8 + longitud + longitud % 2


def _bloque_webp(tipo: bytes, bloque: bytes) -> bytes:
    return tipo + struct.pack("<I", len(bloque)) + bloque + b"\x00" * (len(bloque) % 2)
