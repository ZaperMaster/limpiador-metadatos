"""Tests de limpieza, con imágenes generadas al vuelo."""

import io
import struct
import zlib

import pytest
from PIL import Image, ImageCms
from PIL.PngImagePlugin import PngInfo

from limpiador.archivos import limpiar_archivo
from limpiador.cli import main
from limpiador.imagenes import ErrorLectura, leer_contenido, leer_metadatos
from limpiador.limpieza import ErrorLimpieza, limpiar_contenido

FORMATOS = ["JPEG", "PNG", "WEBP"]
SECRETO = b"SECRETO"
ICC = ImageCms.ImageCmsProfile(ImageCms.createProfile("sRGB")).tobytes()


def degradado(modo="RGB"):
    return Image.linear_gradient("L").resize((40, 24)).convert(modo)


def crear(formato, orientacion=None, modo="RGB", **opciones):
    exif = Image.Exif()
    exif[0x013B] = "SECRETO"
    exif[0x8769] = {0x9003: "2026:01:02 03:04:05", 0x927C: SECRETO}
    exif[0x8825] = {1: "N", 2: (40.0, 25.0, 0.0), 3: "W", 4: (3.0, 42.0, 0.0)}
    if orientacion:
        exif[0x0112] = orientacion
    memoria = io.BytesIO()
    degradado(modo).save(memoria, formato, exif=exif, **opciones)
    return memoria.getvalue()


def abrir(contenido):
    return Image.open(io.BytesIO(contenido))


@pytest.mark.parametrize("formato", FORMATOS)
def test_elimina_todo_y_conserva_los_pixeles(formato):
    original = crear(formato, xmp=b"<x>SECRETO</x>")
    assert "Ubicación GPS" in leer_contenido(original)
    limpio = limpiar_contenido(original)
    assert leer_contenido(limpio) == {}
    assert SECRETO not in limpio
    assert dict(abrir(limpio).getexif()) == {}
    assert abrir(limpio).tobytes() == abrir(original).tobytes()


@pytest.mark.parametrize("formato", FORMATOS)
def test_conserva_solo_la_orientacion(formato):
    limpio = limpiar_contenido(crear(formato, orientacion=6))
    assert dict(abrir(limpio).getexif()) == {0x0112: 6}
    assert SECRETO not in limpio


@pytest.mark.parametrize("formato", FORMATOS)
def test_conserva_el_perfil_de_color(formato):
    limpio = limpiar_contenido(crear(formato, icc_profile=ICC))
    assert abrir(limpio).info["icc_profile"] == ICC


@pytest.mark.parametrize(
    ("modo", "opciones"),
    [("RGB", {"progressive": True}), ("CMYK", {}), ("L", {}), ("RGB", {"restart_marker_rows": 1})],
)
def test_variantes_jpeg(modo, opciones):
    original = crear("JPEG", modo=modo, comment="SECRETO", **opciones)
    limpio = limpiar_contenido(original)
    assert SECRETO not in limpio
    assert abrir(limpio).tobytes() == abrir(original).tobytes()


@pytest.mark.parametrize("modo", ["1", "L", "LA", "P", "RGBA", "I;16"])
def test_variantes_png(modo):
    memoria = io.BytesIO()
    imagen = Image.new("I;16", (8, 8), 5000) if modo == "I;16" else degradado(modo)
    imagen.save(memoria, "PNG")
    limpio = limpiar_contenido(memoria.getvalue())
    assert abrir(limpio).tobytes() == abrir(memoria.getvalue()).tobytes()


@pytest.mark.parametrize("formato", FORMATOS)
def test_descarta_datos_tras_la_imagen(formato):
    # Así guardan algunos móviles el vídeo de las "fotos en movimiento".
    assert SECRETO not in limpiar_contenido(crear(formato) + SECRETO)


def test_descarta_segunda_imagen_de_un_mpo():
    memoria = io.BytesIO()
    degradado().save(
        memoria, "MPO", save_all=True, append_images=[Image.new("RGB", (40, 24), "red")]
    )
    assert abrir(memoria.getvalue()).n_frames == 2
    limpio = abrir(limpiar_contenido(memoria.getvalue()))
    assert limpio.format == "JPEG"
    assert getattr(limpio, "n_frames", 1) == 1


def test_descarta_miniatura_jfif():
    original = crear("JPEG")
    inicio = original.index(b"JFIF\x00")
    longitud = struct.unpack_from(">H", original, inicio - 2)[0]
    cuerpo = original[inicio : inicio + 12] + b"\x03\x01" + b"SECRETO!!"
    con_miniatura = (
        original[: inicio - 2]
        + struct.pack(">H", len(cuerpo) + 2)
        + cuerpo
        + original[inicio - 2 + longitud :]
    )
    assert SECRETO not in limpiar_contenido(con_miniatura)


def test_png_descarta_textos_y_bloques_desconocidos():
    info = PngInfo()
    info.add_text("Author", "SECRETO")
    info.add_itxt("Comment", "SECRETO")
    original = crear("PNG", pnginfo=info)
    bloque = b"prVt" + SECRETO
    extra = struct.pack(">I", len(SECRETO)) + bloque + struct.pack(">I", zlib.crc32(bloque))
    original = original[:33] + extra + original[33:]  # Justo después de IHDR.
    assert SECRETO not in limpiar_contenido(original)


@pytest.mark.parametrize("formato", ["PNG", "WEBP"])
def test_conserva_las_animaciones(formato):
    otras = [Image.new("RGB", (40, 24), color) for color in ("red", "green")]
    limpio = abrir(limpiar_contenido(crear(formato, save_all=True, append_images=otras)))
    assert limpio.n_frames == 3
    limpio.seek(1)
    rojo = limpio.convert("RGB").getpixel((5, 5))
    assert rojo[0] > 200 and rojo[1] < 50


@pytest.mark.parametrize("formato", FORMATOS)
def test_imagen_truncada_da_un_error_controlado(formato):
    original = crear(formato)
    for corte in range(0, len(original) - 1, 7):
        with pytest.raises((ErrorLectura, ErrorLimpieza)):
            limpiar_contenido(original[:corte])


def test_no_toca_el_original_ni_sobrescribe(tmp_path):
    foto = tmp_path / "foto.jpg"
    foto.write_bytes(crear("JPEG"))
    antes = foto.read_bytes()

    copia, _ = limpiar_archivo(foto, tmp_path / "limpias")
    assert leer_metadatos(copia) == {}
    for carpeta in (tmp_path / "limpias", tmp_path):
        with pytest.raises(ErrorLimpieza, match="Ya existe"):
            limpiar_archivo(foto, carpeta)
    assert foto.read_bytes() == antes


def test_archivo_demasiado_grande(tmp_path, monkeypatch):
    monkeypatch.setattr("limpiador.archivos.MAX_BYTES", 10)
    foto = tmp_path / "foto.jpg"
    foto.write_bytes(crear("JPEG"))
    with pytest.raises(ErrorLimpieza, match="supera"):
        limpiar_archivo(foto, tmp_path / "limpias")


def test_cli_limpia_y_ver_no_crea_copias(tmp_path, monkeypatch, capsys):
    monkeypatch.chdir(tmp_path)
    (tmp_path / "foto.jpg").write_bytes(crear("JPEG"))
    assert main(["--ver", "foto.jpg"]) == 0
    assert not (tmp_path / "limpias").exists()
    assert main(["foto.jpg"]) == 0
    assert leer_metadatos(tmp_path / "limpias" / "foto.jpg") == {}
    assert "Copia limpia" in capsys.readouterr().out
