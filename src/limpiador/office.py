"""Eliminación de metadatos en documentos de Word (.docx) y Excel (.xlsx).

Son archivos ZIP con partes enlazadas entre sí. Solo se copian las partes a las
que se llega desde el documento principal, así que lo desconocido se descarta.
"""

import io
import posixpath
import re
import zipfile
import zlib
from urllib.parse import unquote
from xml.etree import ElementTree

from limpiador.imagenes import ErrorLectura, a_texto, leer_contenido
from limpiador.limpieza import (
    FIRMA_JPEG,
    FIRMA_PNG,
    MAX_BYTES,
    ErrorLimpieza,
    limpiar_contenido,
)
from limpiador.resultado import Resultado
from limpiador.xml_seguro import Atributos, Nombre, reescribir

FIRMA_ZIP = b"PK\x03\x04"
MAX_PARTES = 10_000
MAX_NIVEL = 3  # Documentos incrustados dentro de otros.
ANONIMO = "Autor"
TIPOS = "[Content_Types].xml"

PRINCIPALES = {
    "application/vnd.openxmlformats-officedocument.wordprocessingml.document.main+xml",
    "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet.main+xml",
}

WORD = "http://schemas.openxmlformats.org/wordprocessingml/2006/main"
EXCEL = "http://schemas.openxmlformats.org/spreadsheetml/2006/main"
RELACION = "http://schemas.openxmlformats.org/officeDocument/2006/relationships"
HILOS = "http://schemas.microsoft.com/office/spreadsheetml/2018/threadedcomments"
# Variante "strict" del formato, equivalente a la habitual.
EQUIVALENTES = {
    "http://purl.oclc.org/ooxml/wordprocessingml/main": WORD,
    "http://purl.oclc.org/ooxml/spreadsheetml/main": EXCEL,
    "http://purl.oclc.org/ooxml/officeDocument/relationships": RELACION,
}

# Tipos de relación (último tramo de su URL) que solo aportan metadatos.
RELACIONES_FUERA = {
    "people": "Datos de los colaboradores",
    "customXml": "Datos XML personalizados",
    "customProperty": "Datos de complementos",
    "printerSettings": "Configuración de la impresora",
    "attachedTemplate": "Plantilla",
    "mailMergeSource": "Origen de combinación de correspondencia",
    "mailMergeHeaderSource": "Origen de combinación de correspondencia",
    "recipientData": "Destinatarios de combinación de correspondencia",
    "revisionHeaders": "Historial de revisiones",
    "usernames": "Usuarios del libro compartido",
}

# Elementos que se eliminan. Los que no tienen nombre visible son dependencias.
ELEMENTOS_FUERA = {
    (WORD, "rsids"): "Identificadores de sesiones de edición",
    (WORD, "rsid"): "Identificadores de sesiones de edición",
    (WORD, "docVars"): "Variables del documento",
    (WORD, "attachedTemplate"): "",
    (WORD, "mailMerge"): "Origen de combinación de correspondencia",
    (WORD, "dataBinding"): "",
    ("http://schemas.microsoft.com/office/word/2012/wordml", "dataBinding"): "",
    ("http://schemas.microsoft.com/office/word/2010/wordml", "docId"): "Identificador del documento",
    ("http://schemas.microsoft.com/office/word/2012/wordml", "docId"): "Identificador del documento",
    (EXCEL, "customProperties"): "",
    (EXCEL, "customWorkbookViews"): "Vistas personales",
    (EXCEL, "customSheetViews"): "Vistas personales",
}

PROPIEDADES = {
    "creator": "Autor",
    "lastModifiedBy": "Última modificación por",
    "created": "Fecha de creación",
    "modified": "Fecha de modificación",
    "lastPrinted": "Última impresión",
    "title": "Título",
    "subject": "Asunto",
    "description": "Comentarios",
    "keywords": "Palabras clave",
    "category": "Categoría",
    "contentStatus": "Estado",
    "revision": "Número de revisión",
    "Company": "Empresa",
    "Manager": "Responsable",
    "Application": "Aplicación",
    "Template": "Plantilla",
    "TotalTime": "Minutos de edición",
    "HyperlinkBase": "Base de hipervínculos",
}

RUTA_LOCAL = re.compile(r"file:|\\\\|[a-z]:[\\/]", re.IGNORECASE)
TEXTO_VISIBLE = {"t", "delText", "instrText", "v", "f"}
OTRAS_IMAGENES = (b"GIF8", b"II*\x00", b"MM\x00*")


def procesar_office(contenido: bytes, nivel: int = 0) -> Resultado:
    """Analiza el documento y prepara su copia limpia, ya verificada."""
    try:
        partes = _leer_partes(contenido)
        resultado = _Documento(partes, nivel).procesar()
    except (ValueError, KeyError, RuntimeError, OSError, EOFError, zlib.error,
            NotImplementedError, zipfile.BadZipFile) as error:  # fmt: skip
        raise ErrorLectura(f"No es un documento de Office compatible: {error}") from error
    if not resultado.impedimento:
        try:
            _verificar(partes, resultado.limpio, nivel)
        except (ValueError, KeyError, zipfile.BadZipFile) as error:
            raise ErrorLimpieza(f"No se ha podido limpiar el documento: {error}") from error
    return resultado


def _leer_partes(contenido: bytes) -> dict[str, bytes]:
    with zipfile.ZipFile(io.BytesIO(contenido)) as archivo:
        entradas = [e for e in archivo.infolist() if not e.is_dir()]
        if len(entradas) > MAX_PARTES or sum(e.file_size for e in entradas) > MAX_BYTES:
            raise ValueError("ocupa demasiado al descomprimirse")
        if len({e.filename.lower() for e in entradas}) != len(entradas):
            raise ValueError("contiene partes duplicadas")
        return {e.filename: archivo.read(e) for e in entradas}


class _Documento:
    def __init__(self, partes: dict[str, bytes], nivel: int) -> None:
        self.partes = partes
        self.nombres = {nombre.lower(): nombre for nombre in partes}
        self.nivel = nivel
        self.resultado = Resultado()
        self.autores: dict[str, None] = {}
        self.imagenes = 0

    def procesar(self) -> Resultado:
        self._comprobar_tipo()
        salida: dict[str, bytes] = {}
        pendientes = [""]  # La raíz del paquete solo tiene relaciones.
        vistas = {""}
        while pendientes:
            parte = pendientes.pop()
            quitadas, destinos = self._procesar_relaciones(parte, salida)
            if parte:
                salida[parte] = self._limpiar_parte(parte, quitadas)
            nuevas = [d for d in destinos if d not in vistas]
            vistas.update(nuevas)
            pendientes += nuevas
        salida[TIPOS] = self._limpiar_tipos(salida)

        datos = self.resultado.datos
        if self.autores:
            datos["Autores de comentarios y cambios"] = a_texto(", ".join(self.autores))
        if self.imagenes:
            datos["Imágenes con metadatos"] = str(self.imagenes)
        self.resultado.limpio = _empaquetar(salida)
        return self.resultado

    def _comprobar_tipo(self) -> None:
        tipos = {e.get("ContentType") for e in _arbol(self.partes[TIPOS]).iter()}
        if not tipos & PRINCIPALES:
            raise ValueError("solo se admiten .docx y .xlsx sin macros")

    def _procesar_relaciones(
        self, parte: str, salida: dict[str, bytes]
    ) -> tuple[set[str], list[str]]:
        """Limpia los enlaces de una parte. Devuelve los quitados y los destinos."""
        carpeta, nombre = posixpath.split(parte)
        ruta = self.nombres.get(posixpath.join(carpeta, "_rels", f"{nombre}.rels").lower())
        quitadas: set[str] = set()
        destinos: list[str] = []
        if ruta is None:
            return quitadas, destinos

        def regla(elemento: Nombre, atributos: Atributos) -> bool:
            if elemento[1] != "Relationship":
                return True
            tipo = atributos.get(("", "Type"), "").rsplit("/", 1)[-1]
            destino = atributos.get(("", "Target"), "")
            externo = atributos.get(("", "TargetMode")) == "External"
            interno = None if externo else self._resolver(carpeta, destino)

            if not parte and tipo != "officeDocument":
                self._leer_propiedades(tipo, interno)
                return False
            if tipo in RELACIONES_FUERA:
                quitadas.add(atributos.get(("", "Id"), ""))
                valor = a_texto(destino) if externo else "Presente"
                self.resultado.datos[RELACIONES_FUERA[tipo]] = valor
                return False

            if externo and RUTA_LOCAL.match(destino):
                self.resultado.avisar("contiene enlaces a rutas de tu equipo o de tu red")
            if tipo in ("comments", "threadedComment"):
                self.resultado.avisar("conserva el texto de los comentarios, ya sin autor")
            if tipo == "pivotCacheDefinition":
                self.resultado.avisar("las tablas dinámicas guardan una copia de sus datos")
            if interno:
                destinos.append(interno)
            return True

        salida[ruta] = reescribir(self.partes[ruta], regla)
        return quitadas, destinos

    def _resolver(self, carpeta: str, destino: str) -> str | None:
        ruta = posixpath.normpath(posixpath.join("/", carpeta, unquote(destino.split("#")[0])))
        return self.nombres.get(ruta.lstrip("/").lower())

    def _leer_propiedades(self, tipo: str, parte: str | None) -> None:
        datos = self.resultado.datos
        if tipo == "origin":
            self.resultado.impedimento = "está firmado digitalmente y la firma dejaría de ser válida"
        elif tipo in ("core-properties", "extended-properties") and parte:
            for elemento in _arbol(self.partes[parte]).iter():
                nombre = PROPIEDADES.get(elemento.tag.rsplit("}", 1)[-1])
                valor = a_texto(elemento.text)
                if nombre and valor:
                    datos[nombre] = valor
        elif tipo == "custom-properties" and parte:
            for elemento in _arbol(self.partes[parte]):
                valor = a_texto(" ".join(elemento.itertext()))
                datos[f"Propiedad ({a_texto(elemento.get('name'))})"] = valor
        elif tipo == "thumbnail":
            datos["Miniatura"] = "Presente"
        else:
            datos[f"Otros datos ({a_texto(tipo)})"] = "Presente"

    def _limpiar_parte(self, parte: str, quitadas: set[str]) -> bytes:
        contenido = self.partes[parte]
        if parte.lower().endswith(".xml"):
            return self._limpiar_xml(contenido, quitadas)

        es_webp = contenido.startswith(b"RIFF") and contenido[8:12] == b"WEBP"
        if contenido.startswith((FIRMA_JPEG, FIRMA_PNG)) or es_webp:
            self.imagenes += bool(leer_contenido(contenido))
            return limpiar_contenido(contenido)
        if contenido.startswith(OTRAS_IMAGENES):
            self.resultado.avisar("contiene imágenes GIF o TIFF, que no se limpian")
        elif "embeddings/" in parte.lower():
            return self._limpiar_incrustado(contenido)
        return contenido

    def _limpiar_incrustado(self, contenido: bytes) -> bytes:
        if contenido.startswith(FIRMA_ZIP) and self.nivel < MAX_NIVEL:
            try:
                interno = procesar_office(contenido, self.nivel + 1)
            except ErrorLectura:
                interno = None
            if interno and not interno.impedimento:
                if interno.datos:
                    self.resultado.datos["Documentos incrustados con metadatos"] = "Presentes"
                for aviso in interno.avisos:
                    self.resultado.avisar(aviso)
                return interno.limpio
        self.resultado.avisar("contiene archivos incrustados que no se han podido limpiar")
        return contenido

    def _limpiar_xml(self, contenido: bytes, quitadas: set[str]) -> bytes:
        datos = self.resultado.datos

        def regla(crudo: Nombre, atributos: Atributos) -> bool:
            espacio, local = EQUIVALENTES.get(crudo[0], crudo[0]), crudo[1]
            if (espacio, local) in ELEMENTOS_FUERA:
                if ELEMENTOS_FUERA[espacio, local]:
                    datos[ELEMENTOS_FUERA[espacio, local]] = "Presente"
                return False
            if local == "absPath":
                datos["Carpeta del archivo"] = a_texto(atributos.get(("", "url")))
                return False
            if local == "revisionPtr":
                datos["Identificador del documento"] = "Presente"
                return False

            if espacio == WORD and local in ("ins", "del", "moveFrom", "moveTo"):
                self.resultado.avisar("conserva el control de cambios, incluido el texto borrado")
            if espacio == EXCEL and local == "sheet" and "idden" in atributos.get(("", "state"), ""):
                self.resultado.avisar("contiene hojas ocultas")

            for clave in list(atributos):
                self._limpiar_atributo((espacio, local), clave, atributos, quitadas)
            return True

        def texto(crudo: Nombre, valor: str) -> str:
            # "tc=" enlaza la nota con su hilo de comentarios; no es un nombre.
            es_autor = (EQUIVALENTES.get(crudo[0], crudo[0]), crudo[1]) == (EXCEL, "author")
            return self._anonimizar(valor) if es_autor and not valor.startswith("tc=") else valor

        return reescribir(contenido, regla, texto)

    def _limpiar_atributo(
        self, elemento: Nombre, clave: Nombre, atributos: Atributos, quitadas: set[str]
    ) -> None:
        espacio, local = EQUIVALENTES.get(clave[0], clave[0]), clave[1]
        datos = self.resultado.datos

        if espacio == RELACION and atributos[clave] in quitadas:
            del atributos[clave]
        elif espacio == WORD and local.startswith("rsid"):
            datos["Identificadores de sesiones de edición"] = "Presente"
            del atributos[clave]
        elif (espacio, local) == (WORD, "date") or local == "dateUtc" or (
            elemento == (HILOS, "threadedComment") and local == "dT"
        ):
            datos["Fechas de comentarios y cambios"] = "Presentes"
            del atributos[clave]
        elif (espacio, local) == (WORD, "author"):
            atributos[clave] = self._anonimizar(atributos[clave])
        elif (espacio, local) == (WORD, "initials"):
            atributos[clave] = ANONIMO[0]
        elif elemento == (HILOS, "person"):
            if local == "displayName":
                atributos[clave] = self._anonimizar(atributos[clave])
            elif local == "userId":
                atributos[clave] = ANONIMO
            elif local == "providerId":
                atributos[clave] = "None"
        elif (elemento, local) == ((EXCEL, "fileSharing"), "userName") or (
            elemento == (EXCEL, "pivotCacheDefinition") and local == "refreshedBy"
        ):
            self._anonimizar(atributos.pop(clave))
        elif elemento == (EXCEL, "pivotCacheDefinition") and local.startswith("refreshedDate"):
            datos["Fecha de actualización de tablas dinámicas"] = "Presente"
            del atributos[clave]

    def _anonimizar(self, autor: str) -> str:
        if autor.strip() and autor != ANONIMO:
            self.autores[a_texto(autor)] = None
        return ANONIMO

    def _limpiar_tipos(self, salida: dict[str, bytes]) -> bytes:
        conservadas = {f"/{parte}".lower() for parte in salida}

        def regla(elemento: Nombre, atributos: Atributos) -> bool:
            return (
                elemento[1] != "Override"
                or atributos.get(("", "PartName"), "").lower() in conservadas
            )

        return reescribir(self.partes[TIPOS], regla)


def _arbol(xml: bytes) -> ElementTree.Element:
    # La reescritura previa rechaza las DTD antes de construir el árbol.
    return ElementTree.fromstring(reescribir(xml, lambda *_: True))


def _empaquetar(partes: dict[str, bytes]) -> bytes:
    memoria = io.BytesIO()
    with zipfile.ZipFile(memoria, "w", zipfile.ZIP_DEFLATED) as archivo:
        for nombre in sorted(partes, key=lambda n: (n != TIPOS, n)):
            # ZipInfo pone una fecha fija (1980) en lugar de la original.
            entrada = zipfile.ZipInfo(nombre)
            entrada.compress_type = zipfile.ZIP_DEFLATED
            archivo.writestr(entrada, partes[nombre])
    return memoria.getvalue()


def _verificar(originales: dict[str, bytes], limpio: bytes, nivel: int) -> None:
    """Comprueba que no quedan metadatos y que el contenido es el mismo."""
    limpias = _leer_partes(limpio)
    segunda = _Documento(limpias, nivel).procesar()
    if segunda.datos:
        raise ValueError(f"quedan metadatos: {', '.join(segunda.datos)}")
    if segunda.limpio != limpio:
        raise ValueError("quedan datos no permitidos tras la limpieza")
    for nombre, contenido in limpias.items():
        if nombre.lower().endswith(".xml") and _textos(originales[nombre]) != _textos(contenido):
            raise ValueError(f"ha cambiado el contenido de {nombre}")


def _textos(xml: bytes) -> list[tuple[str, str | None]]:
    textos = []
    for _, elemento in ElementTree.iterparse(io.BytesIO(xml)):
        local = elemento.tag.rsplit("}", 1)[-1]
        if local in TEXTO_VISIBLE:
            textos.append((local, elemento.text))
    return textos
