"""Tests de limpieza de PDF, Word y Excel, con documentos generados al vuelo."""

import io
import zipfile

import pytest
from PIL import Image
from pypdf import PdfReader, PdfWriter
from pypdf.generic import (
    ArrayObject,
    DecodedStreamObject,
    DictionaryObject,
    NameObject,
    NumberObject,
    StreamObject,
    TextStringObject,
)

from limpiador.archivos import analizar_archivo, limpiar_archivo
from limpiador.cli import main
from limpiador.imagenes import ErrorLectura
from limpiador.limpieza import ErrorLimpieza
from limpiador.office import EXCEL, HILOS, RELACION, WORD, procesar_office
from limpiador.pdf import procesar_pdf

PAQUETE = "http://schemas.openxmlformats.org/package/2006"
CP = f"{PAQUETE}/metadata/core-properties"
DC = "http://purl.org/dc/elements/1.1/"
MIME = "application/vnd.openxmlformats-officedocument."


def jpeg(autor="SECRETO"):
    exif = Image.Exif()
    exif[0x013B] = autor
    memoria = io.BytesIO()
    Image.linear_gradient("L").resize((40, 24)).convert("RGB").save(memoria, "JPEG", exif=exif)
    return memoria.getvalue()


def relaciones(*lista):
    filas = "".join(
        f'<Relationship Id="rId{i}" Type="{RELACION}/{tipo}" Target="{destino}"'
        + (' TargetMode="External"/>' if externo else "/>")
        for i, (tipo, destino, externo) in enumerate(lista, 1)
    )
    return f'<Relationships xmlns="{PAQUETE}/relationships">{filas}</Relationships>'


def empaquetar(partes, principal, tipo):
    base = {
        "[Content_Types].xml": f'<Types xmlns="{PAQUETE}/content-types">'
        '<Default Extension="xml" ContentType="application/xml"/>'
        f'<Override PartName="/{principal}" ContentType="{MIME}{tipo}.main+xml"/>'
        '<Override PartName="/docProps/core.xml" ContentType="application/xml"/></Types>',
        "_rels/.rels": relaciones(
            ("officeDocument", principal, False),
            ("metadata/core-properties", "docProps/core.xml", False),
            ("metadata/thumbnail", "docProps/thumbnail.jpeg", False),
        ),
        "docProps/core.xml": f'<c:coreProperties xmlns:c="{CP}" xmlns:dc="{DC}">'
        "<dc:creator>SECRETO</dc:creator></c:coreProperties>",
        "docProps/thumbnail.jpeg": b"SECRETO",
        "oculto/desconocido.bin": b"SECRETO",
    }
    memoria = io.BytesIO()
    with zipfile.ZipFile(memoria, "w") as archivo:
        archivo.comment = b"SECRETO"
        for nombre, contenido in {**base, **partes}.items():
            if contenido is not None:
                archivo.writestr(nombre, contenido)
    return memoria.getvalue()


def docx(cuerpo="", **partes):
    documento = (
        f'<w:document xmlns:w="{WORD}" xmlns:r="{RELACION}" '
        'xmlns:mc="http://schemas.openxmlformats.org/markup-compatibility/2006" '
        'xmlns:w14="http://schemas.microsoft.com/office/word/2010/wordml" mc:Ignorable="w14">'
        "<!-- SECRETO --><w:body>"
        '<w:p w:rsidR="00SECRETO"><w:r><w:t xml:space="preserve"> Hola &amp; adiós </w:t></w:r></w:p>'
        '<w:ins w:id="1" w:author="SECRETO" w:date="2026-01-02T03:04:05Z"><w:r><w:t>nuevo</w:t>'
        f"</w:r></w:ins>{cuerpo}</w:body></w:document>"
    )
    return empaquetar(
        {
            "word/document.xml": documento,
            "word/_rels/document.xml.rels": relaciones(
                ("settings", "settings.xml", False),
                ("image", "/word/media/image1.jpg", False),
                ("people", "people.xml", False),
                ("customXml", "../customXml/item1.xml", False),
            ),
            "word/settings.xml": f'<w:settings xmlns:w="{WORD}" xmlns:r="{RELACION}">'
            '<w:attachedTemplate r:id="rId1"/><w:rsids><w:rsid w:val="SECRETO"/></w:rsids>'
            '<w:zoom w:percent="100"/></w:settings>',
            "word/_rels/settings.xml.rels": relaciones(
                ("attachedTemplate", "file:///C:/Users/SECRETO/n.dotm", True)
            ),
            "word/people.xml": "<p>SECRETO</p>",
            "customXml/item1.xml": "<x>SECRETO</x>",
            "word/media/image1.jpg": jpeg(),
            **partes,
        },
        "word/document.xml",
        "wordprocessingml.document",
    )


def xlsx():
    return empaquetar(
        {
            "xl/workbook.xml": f'<workbook xmlns="{EXCEL}" xmlns:r="{RELACION}" xmlns:a="urn:a">'
            '<fileSharing userName="SECRETO"/><a:absPath url="C:\\Users\\SECRETO\\"/><sheets>'
            '<sheet name="Uno" sheetId="1" r:id="rId1"/>'
            '<sheet name="Dos" sheetId="2" state="hidden" r:id="rId1"/></sheets></workbook>',
            "xl/_rels/workbook.xml.rels": relaciones(
                ("worksheet", "worksheets/sheet1.xml", False),
                ("person", "persons/person.xml", False),
            ),
            "xl/persons/person.xml": f'<personList xmlns="{HILOS}"><person displayName="SECRETO" '
            'id="{1}" userId="SECRETO" providerId="AD"/></personList>',
            "xl/worksheets/sheet1.xml": f'<worksheet xmlns="{EXCEL}" xmlns:r="{RELACION}">'
            '<sheetData><row r="1"><c r="A1"><f>1+1</f><v>2</v></c></row></sheetData>'
            '<pageSetup orientation="portrait" r:id="rId1"/></worksheet>',
            "xl/worksheets/_rels/sheet1.xml.rels": relaciones(
                ("printerSettings", "../printerSettings/p.bin", False),
                ("comments", "../comments1.xml", False),
                ("threadedComment", "../threadedComments/t.xml", False),
            ),
            "xl/printerSettings/p.bin": b"SECRETO",
            "xl/comments1.xml": f'<comments xmlns="{EXCEL}"><authors><author>SECRETO</author>'
            "<author>tc={1}</author></authors><commentList/></comments>",
            "xl/threadedComments/t.xml": f'<ThreadedComments xmlns="{HILOS}"><threadedComment '
            'ref="A1" dT="2026-01-02T03:04:05" personId="{1}" id="{2}"><text>nota</text>'
            "</threadedComment></ThreadedComments>",
        },
        "xl/workbook.xml",
        "spreadsheetml.sheet",
    )


def partes_de(contenido):
    with zipfile.ZipFile(io.BytesIO(contenido)) as archivo:
        return {e.filename: archivo.read(e) for e in archivo.infolist()}


def sin_secretos(contenido):
    assert b"SECRETO" not in contenido
    for nombre, parte in partes_de(contenido).items():
        assert b"SECRETO" not in parte, nombre


def test_docx():
    resultado = procesar_office(docx())
    sin_secretos(resultado.limpio)
    partes = partes_de(resultado.limpio)
    documento = partes["word/document.xml"].decode()
    assert " Hola &amp; adiós " in documento
    # Office considera dañado el documento si desaparecen estos prefijos.
    assert "xmlns:w14=" in documento and 'mc:Ignorable="w14"' in documento
    assert 'w:author="Autor"' in documento and "w:date" not in documento
    assert b"w:zoom" in partes["word/settings.xml"]
    assert "docProps/core.xml" not in partes and b"docProps" not in partes["[Content_Types].xml"]
    assert resultado.datos["Autor"] == "SECRETO"
    assert resultado.datos["Autores de comentarios y cambios"] == "SECRETO"
    assert resultado.datos["Imágenes con metadatos"] == "1"
    assert any("control de cambios" in aviso for aviso in resultado.avisos)
    assert procesar_office(resultado.limpio).datos == {}


def test_xlsx():
    resultado = procesar_office(xlsx())
    sin_secretos(resultado.limpio)
    partes = partes_de(resultado.limpio)
    assert b"<f>1+1</f><v>2</v>" in partes["xl/worksheets/sheet1.xml"]
    assert b'<pageSetup orientation="portrait">' in partes["xl/worksheets/sheet1.xml"]
    assert b"tc={1}" in partes["xl/comments1.xml"]
    assert b"nota" in partes["xl/threadedComments/t.xml"]
    assert b"dT=" not in partes["xl/threadedComments/t.xml"]
    assert "contiene hojas ocultas" in resultado.avisos
    assert "SECRETO" in resultado.datos["Carpeta del archivo"]


def test_office_no_conserva_fechas_ni_comentario_del_zip():
    with zipfile.ZipFile(io.BytesIO(procesar_office(docx()).limpio)) as archivo:
        assert archivo.comment == b""
        assert {e.date_time for e in archivo.infolist()} == {(1980, 1, 1, 0, 0, 0)}


def test_office_limpia_documentos_incrustados():
    relacion = relaciones(("package", "embeddings/libro.xlsx", False))
    partes = {"word/_rels/document.xml.rels": relacion, "word/embeddings/libro.xlsx": xlsx()}
    limpio = procesar_office(docx(**partes)).limpio
    sin_secretos(partes_de(limpio)["word/embeddings/libro.xlsx"])


def test_office_avisa_de_incrustados_que_no_puede_limpiar():
    relacion = relaciones(("oleObject", "embeddings/objeto.bin", False))
    partes = {"word/_rels/document.xml.rels": relacion, "word/embeddings/objeto.bin": b"OLE"}
    assert any("incrustados" in aviso for aviso in procesar_office(docx(**partes)).avisos)


def test_office_rechaza_dtd():
    bomba = '<!DOCTYPE a [<!ENTITY b "bbb">]><a>&b;</a>'
    with pytest.raises(ErrorLectura, match="DTD"):
        procesar_office(docx(**{"word/settings.xml": bomba}))


def test_office_rechaza_bombas_zip(monkeypatch):
    monkeypatch.setattr("limpiador.office.MAX_BYTES", 100)
    with pytest.raises(ErrorLectura, match="demasiado"):
        procesar_office(docx())


def test_office_firmado_se_lee_pero_no_se_limpia(tmp_path):
    firma = relaciones(
        ("officeDocument", "word/document.xml", False), ("digital-signature/origin", "f", False)
    )
    ruta = tmp_path / "firmado.docx"
    ruta.write_bytes(docx(**{"_rels/.rels": firma}))
    assert analizar_archivo(ruta).datos
    with pytest.raises(ErrorLimpieza, match="firmado"):
        limpiar_archivo(ruta, tmp_path / "limpias")
    assert not (tmp_path / "limpias").exists()


@pytest.mark.parametrize("contenido", [b"PK\x03\x04roto", b"%PDF-1.7 roto", b"\xd0\xcf\x11\xe0\xa1\xb1\x1a\xe1"])
def test_documentos_no_validos(tmp_path, contenido):
    ruta = tmp_path / "archivo"
    ruta.write_bytes(contenido)
    with pytest.raises(ErrorLectura):
        analizar_archivo(ruta)


def flujo(contenido, **claves):
    objeto = DecodedStreamObject()
    objeto.set_data(contenido)
    objeto.update({NameObject(f"/{c}"): v for c, v in claves.items()})
    return objeto


def pdf(imagen=None, anotacion=None):
    escritor = PdfWriter()
    pagina = escritor.add_blank_page(200, 100)
    pagina[NameObject("/Contents")] = escritor._add_object(flujo(b"q /Im0 Do Q"))
    crudo = StreamObject()
    crudo._data = imagen or jpeg()
    crudo.update(
        {
            NameObject("/Type"): NameObject("/XObject"),
            NameObject("/Subtype"): NameObject("/Image"),
            NameObject("/Width"): NumberObject(40),
            NameObject("/Height"): NumberObject(24),
            NameObject("/ColorSpace"): NameObject("/DeviceRGB"),
            NameObject("/BitsPerComponent"): NumberObject(8),
            NameObject("/Filter"): NameObject("/DCTDecode"),
        }
    )
    objetos = DictionaryObject({NameObject("/Im0"): escritor._add_object(crudo)})
    pagina[NameObject("/Resources")] = DictionaryObject({NameObject("/XObject"): objetos})
    pagina[NameObject("/PieceInfo")] = DictionaryObject()
    nota = DictionaryObject(
        {
            NameObject("/Type"): NameObject("/Annot"),
            NameObject("/Subtype"): NameObject("/Text"),
            NameObject("/Rect"): ArrayObject([NumberObject(n) for n in (0, 0, 9, 9)]),
            NameObject("/T"): TextStringObject("SECRETO"),
            NameObject("/M"): TextStringObject("D:20260102"),
            NameObject("/Contents"): TextStringObject("nota"),
        }
    )
    nota.update(anotacion or {})
    pagina[NameObject("/Annots")] = ArrayObject([escritor._add_object(nota)])
    escritor.root_object[NameObject("/Metadata")] = escritor._add_object(flujo(b"SECRETO"))
    escritor.add_metadata({"/Author": "SECRETO", "/Raro": "SECRETO"})
    escritor.generate_file_identifiers()
    return guardar(escritor)


def guardar(escritor):
    memoria = io.BytesIO()
    escritor.write(memoria)
    return memoria.getvalue()


def test_pdf():
    resultado = procesar_pdf(pdf())
    assert b"SECRETO" not in resultado.limpio
    lector = PdfReader(io.BytesIO(resultado.limpio))
    assert lector.metadata is None and "/ID" not in lector.trailer
    pagina = lector.pages[0]
    assert pagina.get_contents().get_data() == b"q /Im0 Do Q"
    assert pagina["/Annots"][0].get_object()["/Contents"] == "nota"
    assert pagina.images[0].image.size == (40, 24)
    assert resultado.datos["Autor"] == resultado.datos["Autores de anotaciones"] == "SECRETO"
    assert {"Propiedad (Raro)", "Bloque XMP", "Imágenes con metadatos"} <= set(resultado.datos)
    assert procesar_pdf(resultado.limpio).datos == {}


def test_pdf_elimina_versiones_anteriores():
    original = pdf()
    escritor = PdfWriter(io.BytesIO(original), incremental=True)
    escritor.pages[0][NameObject("/Contents")] = escritor._add_object(flujo(b"q Q"))
    actualizado = guardar(escritor)
    assert b"/Im0 Do" in actualizado
    limpio = procesar_pdf(actualizado).limpio
    assert b"/Im0 Do" not in limpio and b"SECRETO" not in limpio


def test_pdf_conserva_el_nombre_de_los_campos_de_formulario():
    campo = {NameObject("/Subtype"): NameObject("/Widget"), NameObject("/T"): TextStringObject("dni")}
    limpio = procesar_pdf(pdf(anotacion=campo)).limpio
    assert PdfReader(io.BytesIO(limpio)).pages[0]["/Annots"][0].get_object()["/T"] == "dni"


def test_pdf_cifrado():
    escritor = PdfWriter(clone_from=io.BytesIO(pdf()))
    escritor.encrypt("clave", algorithm="RC4-128")
    with pytest.raises(ErrorLectura, match="contraseña"):
        procesar_pdf(guardar(escritor))


def test_pdf_firmado():
    firma = {NameObject("/V"): DictionaryObject({NameObject("/Type"): NameObject("/Sig")})}
    resultado = procesar_pdf(pdf(anotacion=firma))
    assert resultado.datos and "firmado" in resultado.impedimento


def test_pdf_con_adjuntos_avisa():
    escritor = PdfWriter(clone_from=io.BytesIO(pdf()))
    escritor.add_attachment("a.txt", b"dato")
    resultado = procesar_pdf(guardar(escritor))
    assert any("adjuntos" in aviso for aviso in resultado.avisos)


def test_cli_documentos(tmp_path, monkeypatch, capsys):
    monkeypatch.chdir(tmp_path)
    (tmp_path / "a.docx").write_bytes(docx())
    (tmp_path / "b.pdf").write_bytes(pdf())
    assert main(["a.docx", "b.pdf"]) == 0
    salida = capsys.readouterr().out
    assert "Aviso: conserva el control de cambios" in salida
    assert salida.count("Copia limpia") == 2
    assert analizar_archivo("limpias/b.pdf").datos == {}
