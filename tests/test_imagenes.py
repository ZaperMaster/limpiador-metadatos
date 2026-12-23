"""Tests de lectura. Todas las imágenes se generan al vuelo: no hay fotos reales."""

import pytest
from PIL import Image
from PIL.PngImagePlugin import PngInfo

from limpiador.cli import main
from limpiador.imagenes import ErrorLectura, leer_metadatos

GPS_MADRID = {1: "N", 2: (40.0, 25.0, 0.0), 3: "W", 4: (3.0, 42.0, 0.0)}


def crear_imagen(ruta, etiquetas=None, gps=None, exif_interno=None, **opciones):
    exif = Image.Exif()
    for etiqueta, valor in (etiquetas or {}).items():
        exif[etiqueta] = valor
    if gps:
        exif[0x8825] = gps
    if exif_interno:
        exif[0x8769] = exif_interno
    Image.new("RGB", (8, 8), "blue").save(ruta, exif=exif, **opciones)
    return ruta


@pytest.mark.parametrize("extension", ["jpg", "png", "webp"])
def test_lee_autor_modelo_y_gps(tmp_path, extension):
    ruta = crear_imagen(
        tmp_path / f"foto.{extension}", {0x013B: "Ana", 0x0110: "Camara X"}, GPS_MADRID
    )
    assert leer_metadatos(ruta) == {
        "Autor": "Ana",
        "Modelo": "Camara X",
        "Ubicación GPS": "40.416667, -3.700000",
    }


def test_lee_fecha_y_numero_de_serie(tmp_path):
    ruta = crear_imagen(
        tmp_path / "foto.jpg", exif_interno={0x9003: "2026:01:02 03:04:05", 0xA431: "SN123"}
    )
    datos = leer_metadatos(ruta)
    assert datos["Fecha de captura"] == "2026:01:02 03:04:05"
    assert datos["Número de serie"] == "SN123"


def test_gps_incompleto_no_se_oculta(tmp_path):
    ruta = crear_imagen(tmp_path / "foto.jpg", gps={1: "N"})
    assert "Presente" in leer_metadatos(ruta)["Ubicación GPS"]


def test_imagen_sin_metadatos(tmp_path):
    assert leer_metadatos(crear_imagen(tmp_path / "foto.jpg")) == {}


def test_lee_textos_png(tmp_path):
    info = PngInfo()
    info.add_text("Author", "Ana")
    ruta = tmp_path / "foto.png"
    Image.new("RGB", (8, 8)).save(ruta, pnginfo=info)
    assert leer_metadatos(ruta) == {"Texto PNG (Author)": "Ana"}


def test_detecta_xmp_y_comentario(tmp_path):
    ruta = crear_imagen(tmp_path / "foto.jpg", xmp=b"<x:xmpmeta/>", comment="hola")
    datos = leer_metadatos(ruta)
    assert datos["Comentario"] == "hola"
    assert "Bloque XMP" in datos


def test_quita_secuencias_de_escape(tmp_path):
    ruta = crear_imagen(tmp_path / "foto.jpg", {0x013B: "Ana\x1b[31m\nfalso"})
    assert leer_metadatos(ruta)["Autor"] == "Ana [31m falso"


def test_no_modifica_el_original(tmp_path):
    ruta = crear_imagen(tmp_path / "foto.jpg", {0x013B: "Ana"}, GPS_MADRID)
    antes = ruta.read_bytes()
    leer_metadatos(ruta)
    assert ruta.read_bytes() == antes


@pytest.mark.parametrize("contenido", [None, b"", b"esto no es una imagen"])
def test_archivo_no_valido(tmp_path, contenido):
    ruta = tmp_path / "foto.jpg"
    if contenido is not None:
        ruta.write_bytes(contenido)
    with pytest.raises(ErrorLectura):
        leer_metadatos(ruta)


def test_cli_sigue_tras_un_error(tmp_path, capsys):
    buena = crear_imagen(tmp_path / "foto.jpg", {0x013B: "Ana"})
    codigo = main(["--ver", str(tmp_path / "no.jpg"), str(buena)])
    salida = capsys.readouterr()
    assert codigo == 1
    assert "Autor: Ana" in salida.out
    assert "No existe el archivo" in salida.err


def test_cli_exige_ver(tmp_path):
    with pytest.raises(SystemExit) as error:
        main([str(tmp_path / "foto.jpg")])
    assert error.value.code == 2
