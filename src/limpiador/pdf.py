"""Eliminación de metadatos en documentos PDF."""

import io
import logging

from pypdf import PdfReader, PdfWriter
from pypdf.generic import (
    ArrayObject,
    DictionaryObject,
    IndirectObject,
    NameObject,
    StreamObject,
)

from limpiador.imagenes import ErrorLectura, a_texto, leer_contenido
from limpiador.limpieza import FIRMA_JPEG, ErrorLimpieza, limpiar_jpeg_incrustado
from limpiador.resultado import Resultado

# Los avisos internos de pypdf no ayudan a quien usa el programa.
logging.getLogger("pypdf").addHandler(logging.NullHandler())

FIRMA_PDF = b"%PDF-"

PROPIEDADES = {
    "/Title": "Título",
    "/Author": "Autor",
    "/Subject": "Asunto",
    "/Keywords": "Palabras clave",
    "/Creator": "Aplicación",
    "/Producer": "Generador del PDF",
    "/CreationDate": "Fecha de creación",
    "/ModDate": "Fecha de modificación",
}

# Claves que solo aportan metadatos, en cualquier objeto del documento.
CLAVES_FUERA = {
    "/Metadata": "Bloque XMP",
    "/PieceInfo": "Datos privados de aplicaciones",
    "/LastModified": "Fechas internas",
    "/Thumb": "Miniaturas",
    "/SpiderInfo": "Datos de captura web",
    "/CreatorInfo": "Aplicación de las capas",
}


def procesar_pdf(contenido: bytes) -> Resultado:
    """Analiza el PDF y prepara su copia limpia, ya verificada."""
    try:
        lector = PdfReader(io.BytesIO(contenido))
        if lector.is_encrypted:
            raise ErrorLectura("El PDF está cifrado o protegido con contraseña")
        resultado = _limpiar(lector)
    except (ErrorLectura, ErrorLimpieza):
        raise
    except Exception as error:
        # Ante un PDF manipulado, pypdf puede lanzar casi cualquier excepción.
        raise ErrorLectura(f"No es un PDF compatible o está dañado: {error}") from error

    if not resultado.impedimento:
        try:
            _verificar(lector, resultado.limpio)
        except Exception as error:
            raise ErrorLimpieza(f"No se ha podido limpiar el PDF: {error}") from error
    return resultado


def _limpiar(lector: PdfReader) -> Resultado:
    resultado = Resultado()
    datos = resultado.datos
    for clave, valor in (lector.metadata or {}).items():
        texto = a_texto(valor.get_object())
        if texto:
            datos[PROPIEDADES.get(clave, f"Propiedad ({a_texto(clave[1:])})")] = texto

    escritor = PdfWriter(clone_from=lector, keep_initial_header=True)
    autores: dict[str, None] = {}
    imagenes = 0
    for objeto in _recorrer(escritor.root_object):
        for clave, nombre in CLAVES_FUERA.items():
            if clave in objeto:
                datos[nombre] = "Presente"
                del objeto[clave]

        tipo, subtipo = objeto.get("/Type"), objeto.get("/Subtype")
        if tipo == "/Sig" or "/ByteRange" in objeto:
            resultado.impedimento = "está firmado digitalmente y la firma dejaría de ser válida"
        if "/EF" in objeto:
            resultado.avisar("contiene archivos adjuntos, que no se limpian")
        if tipo == "/EmbeddedFile" and "/Params" in objeto:
            datos["Datos de los adjuntos"] = "Presentes"
            del objeto["/Params"]
        # En los campos de formulario (Widget), /T es el nombre del campo.
        if "/Rect" in objeto and subtipo not in (None, "/Widget"):
            _limpiar_anotacion(objeto, resultado, autores)
        if isinstance(objeto, StreamObject) and subtipo == "/Image":
            imagenes += _limpiar_imagen(objeto, resultado)

    if autores:
        datos["Autores de anotaciones"] = a_texto(", ".join(autores))
    if imagenes:
        datos["Imágenes con metadatos"] = str(imagenes)

    escritor.metadata = None
    escritor._file_identifiers = None  # Identificador único; _verificar comprueba que no está.
    # Descarta lo que ya no se usa, como el contenido de versiones anteriores.
    escritor.compress_identical_objects(remove_duplicates=False, remove_unreferenced=True)
    memoria = io.BytesIO()
    escritor.write(memoria)
    resultado.limpio = memoria.getvalue()
    return resultado


def _recorrer(raiz: DictionaryObject):
    """Recorre una vez cada diccionario al que se llega desde la raíz."""
    pendientes = [raiz]
    vistos: set[int] = set()
    while pendientes:
        objeto = pendientes.pop()
        if isinstance(objeto, IndirectObject):
            if objeto.idnum in vistos:
                continue
            vistos.add(objeto.idnum)
            objeto = objeto.get_object()
        if isinstance(objeto, DictionaryObject):
            yield objeto
            # Después de limpiarlo: no hace falta entrar en lo eliminado.
            pendientes += objeto.values()
        elif isinstance(objeto, ArrayObject):
            pendientes += objeto


def _limpiar_anotacion(
    objeto: DictionaryObject, resultado: Resultado, autores: dict[str, None]
) -> None:
    if "/T" in objeto:
        autores[a_texto(objeto["/T"])] = None
        del objeto["/T"]
    for clave in ("/M", "/CreationDate"):
        if clave in objeto:
            resultado.datos["Fechas de anotaciones"] = "Presentes"
            del objeto[clave]
    if objeto["/Subtype"] not in ("/Link", "/Popup"):
        resultado.avisar("conserva las anotaciones, ya sin autor")


def _limpiar_imagen(objeto: StreamObject, resultado: Resultado) -> bool:
    filtros = objeto.get("/Filter")
    filtros = list(filtros) if isinstance(filtros, ArrayObject) else [filtros]
    if "/JPXDecode" in filtros:
        resultado.avisar("contiene imágenes JPEG 2000, que no se limpian")
    if filtros[-1] != "/DCTDecode":
        return False

    original = objeto._data if len(filtros) == 1 else objeto.get_data()
    if not original.startswith(FIRMA_JPEG):
        raise ErrorLimpieza("Una imagen del PDF no es un JPEG válido")
    limpia = limpiar_jpeg_incrustado(original)
    if limpia != original:
        objeto._data = limpia
        objeto[NameObject("/Filter")] = NameObject("/DCTDecode")
        parametros = objeto.get("/DecodeParms")
        if isinstance(parametros, ArrayObject):
            objeto[NameObject("/DecodeParms")] = parametros[-1]
    return bool(leer_contenido(original))


def _verificar(original: PdfReader, limpio: bytes) -> None:
    """Comprueba que no quedan metadatos y que las páginas son las mismas."""
    copia = PdfReader(io.BytesIO(limpio))
    if "/Info" in copia.trailer or "/ID" in copia.trailer:
        raise ValueError("quedan metadatos en la cabecera")
    restos = _limpiar(copia).datos
    if restos:
        raise ValueError(f"quedan metadatos: {', '.join(restos)}")

    if len(original.pages) != len(copia.pages):
        raise ValueError("ha cambiado el número de páginas")
    for antes, despues in zip(original.pages, copia.pages):
        if _pagina(antes) != _pagina(despues):
            raise ValueError("ha cambiado el contenido de una página")


def _pagina(pagina) -> tuple:
    contenido = pagina.get_contents()
    return (
        contenido.get_data() if contenido else b"",
        list(pagina.mediabox),
        list(pagina.cropbox),
        pagina.rotation,
    )
