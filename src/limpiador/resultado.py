"""Resultado común de analizar y limpiar un archivo."""

from dataclasses import dataclass, field


@dataclass
class Resultado:
    limpio: bytes = b""
    # Metadatos encontrados, que la copia limpia ya no contiene.
    datos: dict[str, str] = field(default_factory=dict)
    # Contenido que se conserva y conviene revisar antes de compartir.
    avisos: list[str] = field(default_factory=list)
    # Motivo por el que se puede leer el archivo, pero no limpiarlo.
    impedimento: str = ""

    def avisar(self, texto: str) -> None:
        if texto not in self.avisos:
            self.avisos.append(texto)
