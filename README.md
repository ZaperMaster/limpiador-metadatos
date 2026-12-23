# Limpiador de metadatos

<p>
  <a href="https://github.com/ZaperMaster/limpiador-metadatos/actions/workflows/tests.yml"><img alt="Tests" src="https://img.shields.io/github/actions/workflow/status/ZaperMaster/limpiador-metadatos/tests.yml?branch=main&style=flat-square&label=tests"></a>
  <a href="https://github.com/ZaperMaster/limpiador-metadatos/releases/latest"><img alt="Descargar" src="https://img.shields.io/github/v/release/ZaperMaster/limpiador-metadatos?style=flat-square&label=Descargar&color=0f766e"></a>
  <img alt="Python" src="https://img.shields.io/badge/Python-3776AB?style=flat-square&logo=python&logoColor=white">
  <img alt="pypdf" src="https://img.shields.io/badge/pypdf-B30B00?style=flat-square">
  <img alt="pytest" src="https://img.shields.io/badge/pytest-0A9EDC?style=flat-square&logo=pytest&logoColor=white">
  <img alt="Licencia MIT" src="https://img.shields.io/badge/licencia-MIT-green?style=flat-square">
</p>

Una foto puede revelar dónde vives; un documento, quién lo escribió y en qué carpeta lo guarda. Arrastra tus archivos a la
ventana y este programa te enseña esos datos ocultos y guarda una copia sin ellos, lista para compartir. Funciona en
tu equipo, sin enviar nada a internet, y también se puede usar desde la terminal.

Funciona con **JPEG, PNG, WebP, PDF, Word (`.docx`) y Excel (`.xlsx`)**.

![Ventana con los metadatos encontrados en dos archivos de ejemplo y sus copias limpias](docs/ventana.png)

## Cómo limpia

### Imágenes

- **Sin perder calidad:** quita los metadatos de la estructura del archivo, sin recomprimir la imagen.
- **Lista de lo permitido:** solo conserva los bloques necesarios para ver la foto. Todo lo demás se descarta,
  aunque sea desconocido: EXIF, XMP, IPTC, comentarios, miniaturas y datos añadidos al final, como el vídeo de
  las fotos en movimiento.
- **Verificación:** antes de guardar, comprueba que no quedan metadatos y que los píxeles son idénticos.

Se conservan la orientación, para que la foto no aparezca girada, y el perfil de color.

### PDF, Word y Excel

- **Propiedades fuera:** autor, empresa, fechas, aplicación, plantilla, carpeta del archivo, impresora e
  identificadores de edición.
- **Comentarios y cambios anónimos:** se conserva el texto, pero el autor pasa a ser «Autor» y se quitan las fechas.
- **Sin restos:** solo se copia lo que el documento utiliza. Desaparecen los datos huérfanos y el contenido de
  versiones anteriores de un PDF.
- **También por dentro:** limpia las fotos insertadas y los documentos de Office incrustados.
- **Verificación:** vuelve a leer la copia y comprueba que no quedan metadatos conocidos y que el contenido no ha
  cambiado: textos y fórmulas en Office, y páginas en los PDF.
- **Avisos:** señala lo que conviene revisar a mano, como hojas ocultas, control de cambios o archivos adjuntos.

**El original no se toca** y nunca se sobrescribe un archivo existente.

### ¿Por qué la copia pesa casi lo mismo?

Los metadatos suelen ocupar unos pocos KB y el resto es la propia imagen, que se conserva sin recomprimir. La
diferencia es mayor si el archivo llevaba una miniatura o un vídeo. Algún PDF puede crecer un poco, porque se vuelve
a escribir entero. La ventana muestra el peso de cada copia y la diferencia con el original.

## Qué muestra

En imágenes:

- Ubicación GPS, en grados decimales.
- Autor, propietario de la cámara, copyright y descripción.
- Fechas, fabricante, modelo, software y números de serie.
- Comentarios JPEG y textos incrustados en PNG.
- Presencia de bloques XMP e IPTC/Photoshop (avisa de que existen, sin interpretar su contenido).

## Instalación y uso

### Windows, sin instalar Python

1. Descarga el `.zip` de la [última versión](https://github.com/ZaperMaster/limpiador-metadatos/releases/latest) y
   descomprímelo.
2. Abre `Limpiador de metadatos.exe` y arrastra tus archivos a la ventana, o pulsa «Elegir archivos…».
3. Recoge las copias en la carpeta `limpias`, que se crea junto a cada original. Con «Cambiar carpeta…» puedes
   guardarlas todas en la que elijas.

Marca «Solo ver los metadatos, sin crear copias» si solo quieres saber qué esconde un archivo.

El `.zip` incluye también `limpiar.exe`, la versión para la terminal:

```powershell
.\limpiar.exe C:\fotos\playa.jpg C:\documentos\informe.docx
```

![Salida del comando con los metadatos de una foto de ejemplo](docs/captura.png)

Los ejecutables no están firmados, así que Windows puede mostrar un aviso de SmartScreen; en cada versión se publica el SHA-256 del `.zip` para comprobar la descarga.

### Con Python

Necesitas Python 3.10 o superior. En PowerShell:

```powershell
git clone https://github.com/ZaperMaster/limpiador-metadatos.git
cd limpiador-metadatos
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -e ".[dev]"
.\.venv\Scripts\Activate.ps1
```

```powershell
limpiador-ventana                     # abre la ventana
limpiar foto.jpg informe.docx         # guarda las copias en .\limpias
limpiar foto.jpg --salida C:\copias   # elige otra carpeta
limpiar --ver foto.jpg                # solo muestra los metadatos
limpiar (Get-ChildItem *.jpg)         # todas las fotos de la carpeta
```

La ventana usa Tkinter, que viene con Python en Windows. Arrastrar archivos solo funciona en Windows; en otros sistemas
se eligen con el botón.

El código de salida de `limpiar` es `1` si algún archivo no se ha podido procesar.

## Tests

```powershell
.\.venv\Scripts\python.exe -m pytest
```

Los archivos de prueba se generan durante los tests: el repositorio no contiene fotos ni documentos reales.

## Modelo de amenazas

**Qué tiene en cuenta**

- Fuga accidental de ubicación, identidad o equipo al compartir una foto o un documento.
- Archivos manipulados: los metadatos se tratan como datos no confiables y se les quitan los caracteres de
  control, para que no puedan inyectar secuencias de escape en la terminal. En Office se rechazan las DTD y las bombas ZIP.

**Qué no cubre**

- Lo que se ve en la propia imagen: caras, matrículas, carteles o documentos.
- Los datos personales escritos en el documento: texto, comentarios, texto alternativo de las imágenes, enlaces,
  hojas ocultas o texto borrado con el control de cambios.
- Los adjuntos de un PDF y los objetos incrustados que no son de Word o Excel. El programa avisa, pero los conserva.
- Marcas de agua, esteganografía o la identificación de la cámara por el ruido del sensor.
- El nombre del archivo, que se mantiene en la copia, y el perfil de color, que puede dar pistas del dispositivo.
- `--ver` no muestra las etiquetas propias de cada fabricante (*MakerNote*) ni otros campos poco comunes, aunque
  la limpieza sí los elimina. Para un análisis exhaustivo, usa [ExifTool](https://exiftool.org/).
- Documentos firmados digitalmente (se invalidaría la firma), cifrados o con macros: no crea la copia.
- Otros formatos, como HEIC (el habitual del iPhone), PowerPoint o los antiguos `.doc` y `.xls`.

## Hoja de ruta

- [x] Fase 1: leer metadatos de imágenes.
- [x] Fase 2: guardar una copia limpia de la imagen y verificar el resultado.
- [x] Fase 3: PDF y documentos de Office (`.docx`, `.xlsx`).
- [x] Fase 4: ventana para arrastrar los archivos.

## Licencia

[MIT](LICENSE)
