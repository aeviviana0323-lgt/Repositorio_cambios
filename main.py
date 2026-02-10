from pathlib import Path
from pdf2image import convert_from_path
import easyocr

# 📁 Ruta donde está el archivo main.py
BASE_DIR = Path(__file__).resolve().parent

# Ruta de poppler (ajústala según tu instalación)
POPPLER_PATH = BASE_DIR / "poppler-25.07.0" / "Library" / "bin"

# Ruta del PDF escaneado
pdf_path = "PRUEBA01.pdf"

# Convertir cada página del PDF a imágenes
pages = convert_from_path(pdf_path, dpi=300, poppler_path=POPPLER_PATH)

# Crear el lector OCR (español e inglés)
reader = easyocr.Reader(['es', 'en'])

texto_total = ""

for i, page in enumerate(pages):
    # --- 🔁 Asegurar orientación vertical ---
    width, height = page.size
    if width > height:
        # Si es horizontal, rotar 90 grados a la izquierda
        page = page.rotate(270, expand=True)
    
    # Guardar temporalmente cada página
    image_path = f"pagina_{i+1}.png"
    page.save(image_path, "PNG")

    # Leer texto con EasyOCR
    result = reader.readtext(image_path, detail=0, paragraph=True)
    texto_pagina = "\n".join(result)

    # --- 🔍 Filtrar páginas que contengan la frase ---
    if "CERTIFICADO DE DEFUNCIÓN" in texto_pagina.upper():
        texto_total += f"\n\n--- Página {i+1} ---\n{texto_pagina}"
        print(f"\n✅ Página {i+1} contiene 'CERTIFICADO DE DEFUNCIÓN'")
    else:
        print(f"❌ Página {i+1} no contiene la palabra clave.")

# Mostrar o guardar resultado filtrado
if texto_total.strip():
    print("\n\n📄 Texto filtrado:")
    print(texto_total)
    with open("resultado_easyocr.txt", "w", encoding="utf-8") as f:
        f.write(texto_total)
else:
    print("\n⚠️ No se encontró ninguna página con 'CERTIFICADO DE DEFUNCIÓN'.")
