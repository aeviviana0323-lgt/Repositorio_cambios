import os
import subprocess
import json
import sys

import cv2
import pytesseract

# ==============================
# CONFIGURACIÓN
# ==============================

PDF = "DOCUMENTOS_CREMACION.pdf"
OUT_DIR = "out_imgs"
TEMPLATE_JSON = "template.json"
DPI = 300

# ✅ Ruta a Tesseract (Windows)
TESSERACT_EXE = r"C:\Program Files\Tesseract-OCR\tesseract.exe"

# Idioma OCR
OCR_LANG = "spa"


# ==============================
# BUSCAR PDFTOPPM (Poppler local)
# ==============================

def find_pdftoppm(base_dir: str) -> str:
    """
    Busca pdftoppm.exe dentro de cualquier carpeta poppler-* del proyecto.
    Soporta:
      poppler-xx/Library/bin/pdftoppm.exe
      poppler-xx/bin/pdftoppm.exe
    """
    for name in os.listdir(base_dir):
        if name.lower().startswith("poppler"):
            candidate = os.path.join(base_dir, name, "Library", "bin", "pdftoppm.exe")
            if os.path.exists(candidate):
                return candidate

            candidate_alt = os.path.join(base_dir, name, "bin", "pdftoppm.exe")
            if os.path.exists(candidate_alt):
                return candidate_alt

    raise FileNotFoundError("❌ No encontré pdftoppm.exe dentro de una carpeta poppler-* en el proyecto.")


# ==============================
# PDF → IMÁGENES
# ==============================

def pdf_to_images(pdf_path: str, out_dir: str, dpi: int = 300):
    if not os.path.exists(pdf_path):
        raise FileNotFoundError(f"❌ No existe el PDF: {pdf_path}")

    os.makedirs(out_dir, exist_ok=True)
    prefix = os.path.join(out_dir, "page")

    base_dir = os.path.dirname(os.path.abspath(__file__))
    pdftoppm = find_pdftoppm(base_dir)

    print(f"✅ Usando Poppler:\n{pdftoppm}\n")

    cmd = [pdftoppm, "-r", str(dpi), "-png", pdf_path, prefix]
    subprocess.run(cmd, check=True)


# ==============================
# TEMPLATE
# ==============================

def load_template(path: str):
    if not os.path.exists(path):
        raise FileNotFoundError(f"❌ No existe template: {path}")

    with open(path, "r", encoding="utf-8") as f:
        return json.load(f)


# ==============================
# CROP REGIÓN (por porcentaje)
# ==============================

def crop_region(img, region):
    h, w = img.shape[:2]

    x1 = int(region["x1"] * w)
    y1 = int(region["y1"] * h)
    x2 = int(region["x2"] * w)
    y2 = int(region["y2"] * h)

    # protección límites
    x1 = max(0, min(w, x1))
    x2 = max(0, min(w, x2))
    y1 = max(0, min(h, y1))
    y2 = max(0, min(h, y2))

    if x2 <= x1 or y2 <= y1:
        return None

    return img[y1:y2, x1:x2]


# ==============================
# PREPROCESADO + OCR (Tesseract)
# ==============================

def configure_tesseract():
    if not os.path.exists(TESSERACT_EXE):
        raise FileNotFoundError(f"❌ No encuentro tesseract.exe en: {TESSERACT_EXE}")

    pytesseract.pytesseract.tesseract_cmd = TESSERACT_EXE


def preprocess_for_ocr(crop):
    gray = cv2.cvtColor(crop, cv2.COLOR_BGR2GRAY)
    gray = cv2.GaussianBlur(gray, (3, 3), 0)

    # Otsu binarización
    _, th = cv2.threshold(gray, 0, 255, cv2.THRESH_BINARY + cv2.THRESH_OTSU)

    return th


def ocr_image(img_bin, psm=6):
    config = f"--oem 3 --psm {psm}"
    text = pytesseract.image_to_string(img_bin, lang=OCR_LANG, config=config)
    return " ".join(text.split())


# ==============================
# PROCESO: OCR POR SECCIONES
# ==============================

def process_sections(template):
    results = []

    for file in sorted(os.listdir(OUT_DIR)):
        if not file.lower().endswith(".png"):
            continue

        path = os.path.join(OUT_DIR, file)
        img = cv2.imread(path)

        if img is None:
            print(f"⚠️ No pude leer la imagen: {path}")
            continue

        page_data = {"page": file, "fields": {}}

        for region in template.get("regions", []):
            key = region["key"]
            psm = region.get("psm", 6)

            crop = crop_region(img, region)
            if crop is None:
                page_data["fields"][key] = ""
                continue

            img_bin = preprocess_for_ocr(crop)
            text = ocr_image(img_bin, psm=psm)
            page_data["fields"][key] = text

        results.append(page_data)

    return results


# ==============================
# MAIN
# ==============================

def run():
    print("\n=== CONFIGURANDO TESSERACT ===")
    configure_tesseract()
    print(f"✅ Tesseract:\n{TESSERACT_EXE}\n")

    print("=== PDF → IMÁGENES ===")
    pdf_to_images(PDF, OUT_DIR, DPI)

    print("=== CARGANDO TEMPLATE ===")
    template = load_template(TEMPLATE_JSON)

    print("=== OCR POR SECCIONES ===")
    data = process_sections(template)

    with open("resultado.json", "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, indent=2)

    print("\n✅ Extracción completada → resultado.json")


if __name__ == "__main__":
    try:
        run()
    except Exception as e:
        print("\n🚨 ERROR:")
        print(e)
        sys.exit(1)
