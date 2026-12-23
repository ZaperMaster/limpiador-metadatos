"""Tests de la ventana. Los que necesitan pantalla se omiten si no la hay."""

import sys
import time

import pytest
from PIL import Image

tk = pytest.importorskip("tkinter")

from limpiador import ventana  # noqa: E402
from limpiador.archivos import analizar_archivo  # noqa: E402


@pytest.fixture
def foto(tmp_path):
    exif = Image.Exif()
    exif[0x013B] = "SECRETO"
    ruta = tmp_path / "foto con espacios {1}.jpg"
    Image.new("RGB", (20, 10), "red").save(ruta, exif=exif)
    return ruta


@pytest.fixture
def app():
    try:
        raiz = ventana.crear_raiz()
    except tk.TclError:
        pytest.skip("No hay pantalla")
    raiz.withdraw()
    app = ventana.Ventana(raiz)
    yield app
    if not app.cerrando.is_set():
        app.cerrar()
    app.hilo.join(10)
    assert not app.hilo.is_alive()


def esperar(app):
    limite = time.monotonic() + 10
    while app.pendientes and time.monotonic() < limite:
        app.raiz.update()
        time.sleep(0.01)
    assert not app.pendientes


def test_procesar_guarda_la_copia_junto_al_original(foto):
    original = foto.read_bytes()
    fila = ventana.procesar(str(foto), solo_ver=False)
    assert fila.copia == foto.parent / "limpias" / foto.name
    assert "Autor: SECRETO" in fila.detalles
    assert analizar_archivo(fila.copia).datos == {}
    assert foto.read_bytes() == original


def test_procesar_solo_ver_no_crea_copias(foto):
    fila = ventana.procesar(str(foto), solo_ver=True)
    assert fila.copia is None and "Autor: SECRETO" in fila.detalles
    assert list(foto.parent.iterdir()) == [foto]


def test_procesar_no_sobrescribe(foto):
    copia = ventana.procesar(str(foto), solo_ver=False).copia
    contenido = copia.read_bytes()
    fila = ventana.procesar(str(foto), solo_ver=False)
    assert fila.error and "Ya existe" in fila.estado
    assert copia.read_bytes() == contenido


def test_procesar_carpeta_y_archivo_no_compatible(tmp_path):
    assert "carpeta" in ventana.procesar(str(tmp_path), solo_ver=False).estado
    texto = tmp_path / "notas.txt"
    texto.write_text("hola", encoding="utf-8")
    assert ventana.procesar(str(texto), solo_ver=False).error
    assert not (tmp_path / "limpias").exists()


def test_procesar_error_inesperado(foto, monkeypatch):
    def fallar(*_):
        raise ZeroDivisionError

    monkeypatch.setattr(ventana, "limpiar_archivo", fallar)
    assert ventana.procesar(str(foto), solo_ver=False).error


def soltar(ventana, rutas):
    """Entrega archivos a la ventana con el mismo mensaje que envía el Explorador."""
    import ctypes
    import struct
    from ctypes import wintypes

    # Estructura DROPFILES (con rutas Unicode) seguida de las rutas acabadas en nulo.
    datos = struct.pack("<IiiII", 20, 0, 0, 0, 1)
    datos += ("\0".join(map(str, rutas)) + "\0\0").encode("utf-16-le")
    kernel32, user32 = ctypes.WinDLL("kernel32"), ctypes.WinDLL("user32")
    kernel32.GlobalAlloc.argtypes = [wintypes.UINT, ctypes.c_size_t]
    kernel32.GlobalAlloc.restype = ctypes.c_void_p
    kernel32.GlobalLock.argtypes = kernel32.GlobalUnlock.argtypes = [ctypes.c_void_p]
    kernel32.GlobalLock.restype = ctypes.c_void_p
    user32.PostMessageW.argtypes = [
        wintypes.HWND, wintypes.UINT, wintypes.WPARAM, wintypes.LPARAM
    ]
    memoria = kernel32.GlobalAlloc(0x42, len(datos))
    ctypes.memmove(kernel32.GlobalLock(memoria), datos, len(datos))
    kernel32.GlobalUnlock(memoria)
    assert user32.PostMessageW(ventana, 0x0233, memoria, 0)


@pytest.mark.skipif(sys.platform != "win32", reason="El arrastre solo está disponible en Windows")
def test_soltar_archivos_en_windows(app, foto):
    otra = foto.with_name("año ñandú 日本.jpg")
    otra.write_bytes(foto.read_bytes())
    soltar(app.raiz.winfo_id(), [foto, otra])
    limite = time.monotonic() + 10
    while len(app.tabla.get_children()) < 2 and time.monotonic() < limite:
        app.raiz.update()
        time.sleep(0.01)
    filas = [app.tabla.item(fila) for fila in app.tabla.get_children()]
    assert [fila["text"] for fila in filas] == [foto.name, otra.name]
    assert (foto.parent / "limpias" / otra.name).exists()


def test_anadir_archivos_muestra_los_resultados(app, foto):
    malo = foto.with_name("malo.jpg")
    malo.write_bytes(b"nada")
    app.anadir([str(foto), str(malo)])
    esperar(app)
    filas = [app.tabla.item(fila) for fila in app.tabla.get_children()]
    assert [fila["text"] for fila in filas] == [foto.name, malo.name]
    assert filas[0]["values"] == ["Copia limpia y verificada"]
    assert "error" in filas[1]["tags"]
    assert (foto.parent / "limpias" / foto.name).exists()


def test_cerrar_descarta_lo_pendiente(app, foto, monkeypatch):
    app.cerrando.set()
    app.anadir([str(foto)])
    app.cerrar()
    app.hilo.join(10)
    assert not (foto.parent / "limpias").exists()
