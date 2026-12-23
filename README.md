# Limpiador de metadatos

<p>
  <a href="https://github.com/ZaperMaster/limpiador-metadatos/actions/workflows/tests.yml"><img alt="Tests" src="https://img.shields.io/github/actions/workflow/status/ZaperMaster/limpiador-metadatos/tests.yml?branch=main&style=flat-square&label=tests"></a>
  <img alt="Python" src="https://img.shields.io/badge/Python-3776AB?style=flat-square&logo=python&logoColor=white">
  <img alt="pytest" src="https://img.shields.io/badge/pytest-0A9EDC?style=flat-square&logo=pytest&logoColor=white">
  <img alt="Licencia MIT" src="https://img.shields.io/badge/licencia-MIT-green?style=flat-square">
</p>

Una foto puede revelar dónde vives, quién la hizo y con qué cámara. Esta herramienta de línea de comandos
enseña esos datos ocultos y guarda una copia sin ellos, lista para compartir. Funciona en tu equipo, sin enviar
nada a internet.

> **En desarrollo.** De momento funciona con imágenes; faltan los PDF y los documentos de Office.

![Salida del comando con los metadatos de una foto de ejemplo](docs/captura.png)

## Cómo limpia

- **Sin perder calidad:** quita los metadatos de la estructura del archivo, sin recomprimir la imagen.
- **Lista de lo permitido:** solo conserva los bloques necesarios para ver la foto. Todo lo demás se descarta,
  aunque sea desconocido: EXIF, XMP, IPTC, comentarios, miniaturas y datos añadidos al final, como el vídeo de
  las fotos en movimiento.
- **Verificación:** antes de guardar, comprueba que no quedan metadatos y que los píxeles son idénticos.
- **El original no se toca** y nunca se sobrescribe un archivo existente.

Se conservan la orientación, para que la foto no aparezca girada, y el perfil de color.

## Qué muestra

En imágenes JPEG, PNG y WebP:

- Ubicación GPS, en grados decimales.
- Autor, propietario de la cámara, copyright y descripción.
- Fechas, fabricante, modelo, software y números de serie.
- Comentarios JPEG y textos incrustados en PNG.
- Presencia de bloques XMP e IPTC/Photoshop (avisa de que existen, sin interpretar su contenido).

## Instalación y uso

Necesitas Python 3.10 o superior. En PowerShell:

```powershell
git clone https://github.com/ZaperMaster/limpiador-metadatos.git
cd limpiador-metadatos
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -e ".[dev]"
.\.venv\Scripts\Activate.ps1
```

```powershell
limpiar foto.jpg                      # guarda la copia en .\limpias
limpiar foto.jpg --salida C:\copias   # elige otra carpeta
limpiar --ver foto.jpg                # solo muestra los metadatos
limpiar (Get-ChildItem *.jpg)         # todas las fotos de la carpeta
```

El código de salida es `1` si algún archivo no se ha podido procesar.

## Tests

```powershell
.\.venv\Scripts\python.exe -m pytest
```

Las imágenes de prueba se generan durante los tests: el repositorio no contiene fotos reales.

## Modelo de amenazas

**Qué tiene en cuenta**

- Fuga accidental de ubicación, identidad o equipo al compartir una foto.
- Archivos manipulados: los metadatos se tratan como datos no confiables y se les quitan los caracteres de
  control, para que no puedan inyectar secuencias de escape en la terminal.

**Qué no cubre**

- Lo que se ve en la propia imagen: caras, matrículas, carteles o documentos.
- Marcas de agua, esteganografía o la identificación de la cámara por el ruido del sensor.
- El nombre del archivo, que se mantiene en la copia, y el perfil de color, que puede dar pistas del dispositivo.
- `--ver` no muestra las etiquetas propias de cada fabricante (*MakerNote*) ni otros campos poco comunes, aunque
  la limpieza sí los elimina. Para un análisis exhaustivo, usa [ExifTool](https://exiftool.org/).
- Formatos distintos de JPEG, PNG y WebP. HEIC, el habitual del iPhone, no es compatible.

## Hoja de ruta

- [x] Fase 1: leer metadatos de imágenes.
- [x] Fase 2: guardar una copia limpia de la imagen y verificar el resultado.
- [ ] Fase 3: PDF y documentos de Office (`.docx`, `.xlsx`).

## Licencia

[MIT](LICENSE)
