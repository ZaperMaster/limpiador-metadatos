"""Recepción de archivos arrastrados desde el Explorador de Windows."""

import ctypes
from ctypes import wintypes

GWLP_WNDPROC = -4
WM_DROPFILES = 0x0233

LRESULT = ctypes.c_ssize_t
PROCEDIMIENTO = ctypes.WINFUNCTYPE(
    LRESULT, wintypes.HWND, wintypes.UINT, wintypes.WPARAM, wintypes.LPARAM
)

_user32 = ctypes.WinDLL("user32", use_last_error=True)
_shell32 = ctypes.WinDLL("shell32")

# En Windows de 32 bits no existe la variante "Ptr".
_cambiar = getattr(_user32, "SetWindowLongPtrW", _user32.SetWindowLongW)
_cambiar.argtypes = [wintypes.HWND, ctypes.c_int, ctypes.c_void_p]
_cambiar.restype = ctypes.c_void_p
_user32.CallWindowProcW.argtypes = [
    ctypes.c_void_p, wintypes.HWND, wintypes.UINT, wintypes.WPARAM, wintypes.LPARAM
]
_user32.CallWindowProcW.restype = LRESULT
_shell32.DragAcceptFiles.argtypes = [wintypes.HWND, wintypes.BOOL]
_shell32.DragAcceptFiles.restype = None
_shell32.DragQueryFileW.argtypes = [
    ctypes.c_void_p, wintypes.UINT, wintypes.LPWSTR, wintypes.UINT
]
_shell32.DragQueryFileW.restype = wintypes.UINT
_shell32.DragFinish.argtypes = [ctypes.c_void_p]
_shell32.DragFinish.restype = None


def _leer_rutas(soltado: int) -> list[str]:
    rutas = []
    for indice in range(_shell32.DragQueryFileW(soltado, 0xFFFFFFFF, None, 0)):
        longitud = _shell32.DragQueryFileW(soltado, indice, None, 0) + 1
        texto = ctypes.create_unicode_buffer(longitud)
        _shell32.DragQueryFileW(soltado, indice, texto, longitud)
        rutas.append(texto.value)
    return rutas


class ReceptorArchivos:
    """Avisa con `al_soltar(rutas)` cuando se sueltan archivos en una ventana.

    `al_soltar` se ejecuta mientras Windows entrega el mensaje, así que no debe
    usar Tkinter: lo seguro es guardar las rutas en una cola.
    """

    def __init__(self, ventana: int, al_soltar):
        self._ventana = ventana
        self._al_soltar = al_soltar
        # Hay que conservar la referencia: Windows la usa mientras exista la ventana.
        self._procedimiento = PROCEDIMIENTO(self._atender)
        self._anterior = _cambiar(
            ventana, GWLP_WNDPROC, ctypes.cast(self._procedimiento, ctypes.c_void_p)
        )
        if not self._anterior:
            raise ctypes.WinError(ctypes.get_last_error())
        _shell32.DragAcceptFiles(ventana, True)

    def _atender(self, ventana, mensaje, wparam, lparam):
        if mensaje != WM_DROPFILES:
            return _user32.CallWindowProcW(self._anterior, ventana, mensaje, wparam, lparam)
        try:
            self._al_soltar(_leer_rutas(wparam))
        finally:
            _shell32.DragFinish(wparam)
        return 0

    def quitar(self) -> None:
        """Deja la ventana como estaba. Debe llamarse antes de destruirla."""
        _shell32.DragAcceptFiles(self._ventana, False)
        _cambiar(self._ventana, GWLP_WNDPROC, self._anterior)
