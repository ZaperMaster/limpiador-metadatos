"""Reescritura de XML que conserva los prefijos de los espacios de nombres.

ElementTree los renombra, y Office considera dañados los documentos en los que
`mc:Ignorable` menciona prefijos que ya no existen.
"""

from collections.abc import Callable
from xml.parsers import expat
from xml.sax.saxutils import escape, quoteattr

# Nombre con su espacio de nombres: ("http://...", "author").
Nombre = tuple[str, str]
Atributos = dict[Nombre, str]
# Recibe un elemento y sus atributos, que puede modificar. False lo elimina entero.
Regla = Callable[[Nombre, Atributos], bool]
ReglaTexto = Callable[[Nombre, str], str]


def reescribir(xml: bytes, regla: Regla, texto: ReglaTexto | None = None) -> bytes:
    """Aplica las reglas a cada elemento. Descarta comentarios e instrucciones."""
    salida = ['<?xml version="1.0" encoding="UTF-8" standalone="yes"?>\n']
    pila: list[tuple[Nombre, dict[str, str]]] = []
    acumulado: list[str] = []
    descartando = 0

    def volcar_texto() -> None:
        if acumulado:
            valor = "".join(acumulado)
            acumulado.clear()
            if texto and pila:
                valor = texto(pila[-1][0], valor)
            salida.append(escape(valor, {"\r": "&#13;"}))

    def abrir(crudo: str, lista: list[str]) -> None:
        nonlocal descartando
        if descartando:
            descartando += 1
            return
        volcar_texto()

        pares = list(zip(lista[::2], lista[1::2]))
        espacios = dict(pila[-1][1]) if pila else {"xml": "xml"}
        for clave, valor in pares:
            if clave == "xmlns":
                espacios[""] = valor
            elif clave.startswith("xmlns:"):
                espacios[clave[6:]] = valor

        def resolver(nombre: str, es_atributo: bool = False) -> Nombre:
            prefijo, _, local = nombre.rpartition(":")
            if es_atributo and not prefijo:
                return "", local
            return espacios.get(prefijo, ""), local

        nombre = resolver(crudo)
        claves = {c: resolver(c, True) for c, _ in pares if c.split(":")[0] != "xmlns"}
        atributos = {claves[c]: v for c, v in pares if c in claves}
        if not regla(nombre, atributos):
            descartando = 1
            return

        salida.append(f"<{crudo}")
        for clave, valor in pares:
            if clave in claves:
                if claves[clave] not in atributos:
                    continue
                valor = atributos[claves[clave]]
            salida.append(f" {clave}={quoteattr(valor)}")
        salida.append(">")
        pila.append((nombre, espacios))

    def cerrar(crudo: str) -> None:
        nonlocal descartando
        if descartando:
            descartando -= 1
            return
        volcar_texto()
        pila.pop()
        salida.append(f"</{crudo}>")

    def recibir_texto(valor: str) -> None:
        if not descartando:
            acumulado.append(valor)

    def rechazar_dtd(*_) -> None:
        # Office no usa DTD: solo servirían para atacar al analizador con entidades.
        raise ValueError("el XML contiene una DTD")

    analizador = expat.ParserCreate()
    analizador.ordered_attributes = True
    analizador.StartElementHandler = abrir
    analizador.EndElementHandler = cerrar
    analizador.CharacterDataHandler = recibir_texto
    analizador.StartDoctypeDeclHandler = rechazar_dtd
    try:
        analizador.Parse(xml, True)
    except expat.ExpatError as error:
        raise ValueError(f"XML no válido: {error}") from error
    return "".join(salida).encode("utf-8")
