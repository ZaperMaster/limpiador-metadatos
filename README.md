# Limpiador de metadatos

<p>
  <a href="https://github.com/ZaperMaster/limpiador-metadatos/actions/workflows/tests.yml"><img alt="Tests" src="https://img.shields.io/github/actions/workflow/status/ZaperMaster/limpiador-metadatos/tests.yml?branch=main&style=flat-square&label=tests"></a>
  <img alt="Python" src="https://img.shields.io/badge/Python-3776AB?style=flat-square&logo=python&logoColor=white">
  <img alt="pytest" src="https://img.shields.io/badge/pytest-0A9EDC?style=flat-square&logo=pytest&logoColor=white">
  <img alt="Licencia MIT" src="https://img.shields.io/badge/licencia-MIT-green?style=flat-square">
</p>

Una foto puede revelar dónde vives, quién la hizo y con qué cámara. Esta herramienta de línea de comandos
enseña esos datos ocultos antes de que compartas el archivo. Funciona en tu equipo, sin enviar nada a internet.

> **En desarrollo.** Esta primera fase **solo muestra** los metadatos de imágenes; **todavía no los elimina**.

![Salida del comando con los metadatos de una foto de ejemplo](docs/captura.png)

## Qué detecta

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
.\.venv\Scripts\limpiar.exe --ver foto.jpg
```

Puedes pasar varios archivos a la vez. El código de salida es `1` si alguno no se ha podido leer.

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
- Etiquetas propias de cada fabricante (*MakerNote*) y otros campos poco comunes. Que no aparezca nada
  **no garantiza** que el archivo esté limpio. Para un análisis exhaustivo, usa [ExifTool](https://exiftool.org/).

## Hoja de ruta

- [x] Fase 1: leer metadatos de imágenes.
- [ ] Fase 2: guardar una copia limpia de la imagen y verificar el resultado.
- [ ] Fase 3: PDF y documentos de Office (`.docx`, `.xlsx`).

## Licencia

[MIT](LICENSE)
