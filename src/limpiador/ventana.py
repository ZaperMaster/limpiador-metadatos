"""Ventana para limpiar archivos arrastrándolos."""

import os
import queue
import sys
import threading
import tkinter as tk
from dataclasses import dataclass, field
from pathlib import Path
from tkinter import filedialog, font, ttk

from limpiador import __version__
from limpiador.archivos import analizar_archivo, limpiar_archivo
from limpiador.imagenes import ErrorLectura
from limpiador.limpieza import ErrorLimpieza

if sys.platform == "win32":
    from limpiador.arrastre import ReceptorArchivos
else:  # En otros sistemas, los archivos se eligen con el botón.
    ReceptorArchivos = None

CARPETA = "limpias"
ICONO = Path(__file__).with_name("icono.ico")
VERDE = "#0f766e"
FONDO_ZONA = "#e6f4f1"


@dataclass
class Fila:
    """Lo que se muestra de cada archivo."""

    nombre: str
    estado: str
    detalles: list[str] = field(default_factory=list)
    copia: Path | None = None
    peso: str = ""
    error: bool = False


def _tamano(cantidad: int) -> str:
    valor, unidad = float(cantidad), "B"
    for siguiente in ("KB", "MB"):
        if valor < 1024:
            break
        valor, unidad = valor / 1024, siguiente
    return f"{cantidad} B" if unidad == "B" else f"{valor:.1f} {unidad}".replace(".", ",")


def comparar_peso(antes: int, despues: int) -> str:
    """Peso de la copia y diferencia con el original, p. ej. «1,2 MB (−14,0 KB)»."""
    if antes == despues:
        return f"{_tamano(despues)} (igual)"
    signo = "−" if despues < antes else "+"
    return f"{_tamano(despues)} ({signo}{_tamano(abs(antes - despues))})"


def procesar(ruta: str, solo_ver: bool, carpeta: Path | None = None) -> Fila:
    """Limpia o analiza un archivo.

    La copia va a `carpeta` o, si no se indica, a `limpias`, junto al original.
    """
    archivo = Path(ruta)
    if archivo.is_dir():
        return Fila(archivo.name, "Es una carpeta: arrastra los archivos", error=True)
    try:
        if solo_ver:
            copia, peso, resultado = None, "", analizar_archivo(archivo)
        else:
            # En una carpeta común pueden coincidir nombres de archivos distintos.
            copia, resultado = limpiar_archivo(
                archivo, carpeta or archivo.parent / CARPETA, numerar=carpeta is not None
            )
            peso = comparar_peso(archivo.stat().st_size, copia.stat().st_size)
    except (ErrorLectura, ErrorLimpieza, OSError) as error:
        return Fila(archivo.name, str(error), error=True)
    except Exception as error:  # Un archivo dañado no debe detener a los demás.
        return Fila(archivo.name, f"Error inesperado: {type(error).__name__}", error=True)

    detalles = [f"{nombre}: {valor}" for nombre, valor in resultado.datos.items()]
    detalles += [f"Aviso: {aviso}" for aviso in resultado.avisos]
    if copia:
        estado = "Copia limpia y verificada"
    elif resultado.datos:
        estado = "Contiene metadatos"
    else:
        estado = "Sin metadatos sensibles conocidos"
    return Fila(archivo.name, estado, detalles, copia, peso)


class Ventana:
    def __init__(self, raiz: tk.Tk):
        self.raiz = raiz
        self.tareas: queue.Queue = queue.Queue()
        self.resultados: queue.Queue = queue.Queue()
        self.soltados: queue.Queue = queue.Queue()
        self.receptor = None
        self.cerrando = threading.Event()
        self.pendientes = 0
        self.ultima_carpeta: Path | None = None
        self.carpeta: Path | None = None  # Sin elegir, cada copia va junto a su original.

        self._construir()
        raiz.protocol("WM_DELETE_WINDOW", self.cerrar)
        # El hilo no es "daemon": al cerrar, termina de guardar la copia que tenga a medias.
        self.hilo = threading.Thread(target=self._trabajar)
        self.hilo.start()
        self._consulta = raiz.after(100, self._recoger)

    def _construir(self) -> None:
        raiz = self.raiz
        raiz.title(f"Limpiador de metadatos {__version__}")
        if sys.platform == "win32" and ICONO.exists():
            raiz.iconbitmap(default=str(ICONO))
        escala = raiz.winfo_fpixels("1i") / 96
        raiz.geometry(f"{int(760 * escala)}x{int(560 * escala)}")
        raiz.minsize(int(600 * escala), int(400 * escala))

        normal = font.nametofont("TkDefaultFont")
        grande = normal.copy()
        grande.configure(size=14, weight="bold")
        self._fuente_grande = grande
        ttk.Style(raiz).configure("Treeview", rowheight=int(normal.metrics("linespace") * 1.5))

        marco = ttk.Frame(raiz, padding=16)
        marco.pack(fill="both", expand=True)

        self.zona = tk.Label(
            marco,
            text="Arrastra aquí tus fotos y documentos" if ReceptorArchivos
            else "Haz clic para elegir tus fotos y documentos",
            font=grande,
            fg=VERDE,
            bg=FONDO_ZONA,
            height=4,
            cursor="hand2",
            highlightthickness=2,
            highlightbackground=VERDE,
        )
        self.zona.pack(fill="x")
        self.zona.bind("<Button-1>", lambda _: self.elegir())
        ayuda = ttk.Label(
            marco,
            text="JPEG, PNG, WebP, PDF, Word (.docx) y Excel (.xlsx). El original no se toca.",
        )
        ayuda.pack(fill="x", pady=(8, 8))
        ayuda.bind("<Configure>", lambda evento: ayuda.configure(wraplength=evento.width))

        fila_destino = ttk.Frame(marco)
        fila_destino.pack(fill="x", pady=(0, 12))
        self.boton_junto = ttk.Button(
            fila_destino, text="Junto al original", command=self.guardar_junto, state="disabled"
        )
        self.boton_junto.pack(side="right", padx=(8, 0))
        ttk.Button(
            fila_destino, text="Cambiar carpeta…", command=self.elegir_carpeta
        ).pack(side="right", padx=(8, 0))
        self.destino = ttk.Label(fila_destino)
        self.destino.pack(side="left", fill="x", expand=True)
        self.destino.bind(
            "<Configure>", lambda evento: self.destino.configure(wraplength=evento.width)
        )

        # Los botones se colocan antes que la lista para que no desaparezcan en ventanas pequeñas.
        barra = ttk.Frame(marco)
        barra.pack(side="bottom", fill="x", pady=(12, 0))
        ttk.Button(barra, text="Elegir archivos…", command=self.elegir).pack(side="left")
        self.solo_ver = tk.BooleanVar(raiz, value=False)
        ttk.Checkbutton(
            barra, text="Solo ver los metadatos, sin crear copias", variable=self.solo_ver
        ).pack(side="left", padx=12)
        self.boton_abrir = ttk.Button(
            barra, text="Abrir carpeta", command=self.abrir_carpeta, state="disabled"
        )
        self.boton_abrir.pack(side="right")

        self.estado = ttk.Label(marco, text="Todo se procesa en tu equipo, sin enviar nada a internet.")
        self.estado.pack(side="bottom", fill="x", pady=(8, 0))

        lista = ttk.Frame(marco)
        lista.pack(fill="both", expand=True)
        self.tabla = ttk.Treeview(lista, columns=("estado", "peso"), selectmode="browse")
        self.tabla.heading("#0", text="Archivo", anchor="w")
        self.tabla.heading("estado", text="Resultado", anchor="w")
        self.tabla.heading("peso", text="Peso de la copia", anchor="w")
        self.tabla.column("#0", width=int(310 * escala))
        self.tabla.column("estado", width=int(250 * escala))
        self.tabla.column("peso", width=int(150 * escala), stretch=False)
        self.tabla.tag_configure("error", foreground="#b3261e")
        barra_lateral = ttk.Scrollbar(lista, command=self.tabla.yview)
        self.tabla.configure(yscrollcommand=barra_lateral.set)
        barra_lateral.pack(side="right", fill="y")
        self.tabla.pack(side="left", fill="both", expand=True)

        if ReceptorArchivos:
            self.receptor = ReceptorArchivos(raiz.winfo_id(), self.soltados.put)
        self.usar_carpeta(None)

    def elegir_carpeta(self) -> None:
        elegida = filedialog.askdirectory(
            parent=self.raiz, title="Carpeta para todas las copias", initialdir=self.carpeta
        )
        if elegida:
            self.usar_carpeta(Path(elegida))

    def guardar_junto(self) -> None:
        self.usar_carpeta(None)

    def usar_carpeta(self, carpeta: Path | None) -> None:
        """Guarda las próximas copias en `carpeta` o, con None, junto a cada original."""
        self.carpeta = carpeta
        lugar = carpeta or f"carpeta «{CARPETA}», junto a cada original"
        self.destino.configure(text=f"Guardar copias en: {lugar}")
        self.boton_junto.configure(state="normal" if carpeta else "disabled")

    def elegir(self) -> None:
        self.anadir(
            filedialog.askopenfilenames(
                parent=self.raiz,
                title="Elegir archivos",
                filetypes=[
                    ("Fotos y documentos", "*.jpg *.jpeg *.png *.webp *.pdf *.docx *.xlsx"),
                    ("Todos los archivos", "*.*"),
                ],
            )
        )

    def anadir(self, rutas) -> None:
        for ruta in rutas:
            self.pendientes += 1
            self.tareas.put((ruta, self.solo_ver.get(), self.carpeta))
        self._actualizar_estado()

    def abrir_carpeta(self) -> None:
        if self.ultima_carpeta and self.ultima_carpeta.is_dir():
            os.startfile(self.ultima_carpeta)

    def cerrar(self) -> None:
        self.cerrando.set()
        self.tareas.put(None)
        self.raiz.after_cancel(self._consulta)
        if self.receptor:
            self.receptor.quitar()
        self.raiz.destroy()

    def _trabajar(self) -> None:
        # Este hilo no toca la ventana: Tkinter solo admite cambios desde el principal.
        for tarea in iter(self.tareas.get, None):
            if self.cerrando.is_set():
                continue
            self.resultados.put(procesar(*tarea))

    def _recoger(self) -> None:
        while not self.soltados.empty():
            self.anadir(self.soltados.get())
        while not self.resultados.empty():
            self._mostrar(self.resultados.get())
        self._consulta = self.raiz.after(100, self._recoger)

    def _mostrar(self, fila: Fila) -> None:
        self.pendientes -= 1
        padre = self.tabla.insert(
            "", "end", text=fila.nombre, values=(fila.estado, fila.peso), open=True,
            tags=("error",) if fila.error else (),
        )
        for detalle in fila.detalles:
            self.tabla.insert(padre, "end", text=detalle)
        self.tabla.see(padre)
        if fila.copia and hasattr(os, "startfile"):
            self.ultima_carpeta = fila.copia.parent
            self.boton_abrir.configure(state="normal")
        self._actualizar_estado()

    def _actualizar_estado(self) -> None:
        if self.pendientes:
            texto = f"Procesando… Archivos pendientes: {self.pendientes}"
        else:
            texto = "Listo."
        self.estado.configure(text=texto)


def crear_raiz() -> tk.Tk:
    if sys.platform == "win32":
        import ctypes

        # Evita que la ventana se vea borrosa en pantallas con escalado.
        ctypes.windll.shcore.SetProcessDpiAwareness(1)
    return tk.Tk()


def main() -> int:
    raiz = crear_raiz()
    ventana = Ventana(raiz)
    try:
        raiz.mainloop()
    finally:
        ventana.tareas.put(None)  # El hilo debe acabar aunque la ventana falle.
    return 0


if __name__ == "__main__":
    sys.exit(main())
