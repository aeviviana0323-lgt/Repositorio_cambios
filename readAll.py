"""
leerDocumentos.py
=================
Lee documentos colombianos con Claude Vision:
  - Cedula de Ciudadania
  - Certificado de Defuncion
  - (extensible a otros tipos)

Instalacion:
    pip install pymupdf anthropic pillow

Uso:
    set ANTHROPIC_API_KEY=sk-ant-...
    python leerDocumentos.py --pdf cedulas.pdf
    python leerDocumentos.py --pdf certificadoDefuncion.pdf
    python leerDocumentos.py --pdf documentos.pdf --salida resultados.json
"""

import sys
import io
import os
import re
import json
import base64
import argparse
from pathlib import Path

import fitz
import anthropic
from PIL import Image


# ── Configuracion ─────────────────────────────────────────────────
PDF_PATH = "certificadoDefuncion.pdf"
DPI      = 250
MODEL    = "claude-haiku-4-5-20251001"
# ──────────────────────────────────────────────────────────────────


# ──────────────────────────────────────────────────────────────────
# PROMPTS POR TIPO DE DOCUMENTO
# ──────────────────────────────────────────────────────────────────

PROMPT_CLASIFICAR = """Mira esta imagen de un documento colombiano.
Responde UNICAMENTE con una de estas palabras segun el tipo de documento:
CEDULA
DEFUNCION
OTRO
"""

PROMPT_CEDULA = """Eres experto en cedulas de ciudadania colombianas.
Esta imagen tiene el FRENTE (arriba) y REVERSO (abajo) de una cedula.

Responde UNICAMENTE con este JSON, sin texto extra, sin markdown:

{
  "tipo_documento": "CEDULA",
  "numero_identificacion": "1082947363",
  "apellidos": "CASTELLANOS BLANCO",
  "nombres": "FABIO ALONSO",
  "fecha_nacimiento": "04-FEB-1992",
  "fecha_expedicion": "04-MAR-2010",
  "lugar_nacimiento": "BUCARAMANGA",
  "lugar_expedicion": "SANTA MARTA",
  "sexo": "M",
  "estatura": "1.79",
  "grupo_sanguineo": "A+"
}

Reglas:
- Numero SIN puntos ni espacios
- Si un campo no es legible usa null
- Fechas exactamente como aparecen
- Ignora marcas de agua y hologramas
"""

PROMPT_DEFUNCION = """Eres experto en certificados de defuncion colombianos.

Extrae TODOS los datos del certificado y responde UNICAMENTE con este JSON, sin texto extra, sin markdown:

{
  "tipo_documento": "DEFUNCION",

  "numero_certificado": "26018020002126",

  "fallecido": {
    "tipo_documento": "Cedula de ciudadania",
    "numero_documento": "21359708",
    "primer_apellido": "VELASQUEZ",
    "segundo_apellido": "VIUDA DE GAVIRIA",
    "primer_nombre": "ESTHER",
    "segundo_nombre": null,
    "sexo": "Femenino"
  },

  "defuncion": {
    "fecha": "2026-01-03",
    "hora": "08:27:00",
    "pais": "COLOMBIA",
    "departamento": "BOGOTA D.C.",
    "municipio": "BOGOTA D.C.",
    "area": "Cabecera Municipal",
    "tipo": "No fetal",
    "manera_muerte": "Natural",
    "pertenencia_etnica": "Ninguno de los anteriores"
  },

  "certificador": {
    "tipo_documento": "Cedula de ciudadania",
    "numero_documento": "1102809335",
    "primer_apellido": "CREVOISIER",
    "segundo_apellido": "ALVAREZ",
    "primer_nombre": "STEPHANIE",
    "segundo_nombre": null,
    "profesion": "Medico",
    "registro_profesional": "1102809335"
  },

  "certificado": {
    "fecha_expedicion": "2026-01-03",
    "departamento_expedicion": "BOGOTA D.C.",
    "municipio_expedicion": "BOGOTA D.C.",
    "codigo_verificacion": "B996-A80B-2B1A-F5E8"
  }
}

Reglas:
- Extrae exactamente lo que dice el documento
- Si un campo no es legible usa null
- Numeros SIN puntos ni espacios
- Fechas en formato YYYY-MM-DD tal como aparecen
- Si encuentras caracteres especiales por ejemplo Ñ debes considerarlos y tenerlos en cuenta no agregar tildes
"""

PROMPT_OTRO = """Extrae todos los datos de este documento colombiano.
Responde UNICAMENTE con un JSON estructurado con todos los campos que encuentres.
Sin texto extra, sin markdown.
Incluye: {"tipo_documento": "OTRO", ...todos los campos...}
"""


# ──────────────────────────────────────────────────────────────────
# CONVERSION PDF -> IMAGENES
# ──────────────────────────────────────────────────────────────────

def paginas_a_base64(pdf_path: str, dpi: int = 250) -> list[str]:
    doc     = fitz.open(pdf_path)
    paginas = []
    for i, page in enumerate(doc):
        pix = page.get_pixmap(dpi=dpi)
        img = Image.open(io.BytesIO(pix.tobytes("png"))).convert("RGB")
        buf = io.BytesIO()
        img.save(buf, format="JPEG", quality=90)
        b64 = base64.standard_b64encode(buf.getvalue()).decode("utf-8")
        paginas.append(b64)
        print(f"  Pagina {i + 1} convertida ({len(b64) // 1024} KB)")
    doc.close()
    return paginas


# ──────────────────────────────────────────────────────────────────
# LLAMADAS A CLAUDE
# ──────────────────────────────────────────────────────────────────

def llamar_claude(client: anthropic.Anthropic, imagen_b64: str, prompt: str) -> str:
    response = client.messages.create(
        model=MODEL,
        max_tokens=2048,
        messages=[{
            "role": "user",
            "content": [
                {
                    "type": "image",
                    "source": {
                        "type":       "base64",
                        "media_type": "image/jpeg",
                        "data":       imagen_b64,
                    },
                },
                {"type": "text", "text": prompt},
            ],
        }],
    )
    return response.content[0].text.strip()


def clasificar_documento(client: anthropic.Anthropic, imagen_b64: str) -> str:
    tipo = llamar_claude(client, imagen_b64, PROMPT_CLASIFICAR).upper().strip()
    for t in ["CEDULA", "DEFUNCION", "OTRO"]:
        if t in tipo:
            return t
    return "OTRO"


def extraer_datos(client: anthropic.Anthropic, imagen_b64: str, tipo: str, num_pagina: int) -> dict:
    prompts = {
        "CEDULA":    PROMPT_CEDULA,
        "DEFUNCION": PROMPT_DEFUNCION,
        "OTRO":      PROMPT_OTRO,
    }
    prompt = prompts.get(tipo, PROMPT_OTRO)

    print(f"  Extrayendo datos de pagina {num_pagina} (tipo: {tipo})...")
    texto = llamar_claude(client, imagen_b64, prompt)

    # Limpiar markdown si el modelo lo agrega
    texto = re.sub(r"```(?:json)?", "", texto).strip().strip("`").strip()

    try:
        return json.loads(texto)
    except json.JSONDecodeError:
        print(f"  AVISO: No se pudo parsear JSON de pagina {num_pagina}")
        print(f"  Respuesta raw: {texto[:300]}")
        return {"tipo_documento": tipo, "_error": texto[:300], "_pagina": num_pagina}


# ──────────────────────────────────────────────────────────────────
# DEDUPLICAR CEDULAS (por numero)
# ──────────────────────────────────────────────────────────────────

def deduplicar(documentos: list[dict]) -> list[dict]:
    vistas, resultado = set(), []
    for doc in documentos:
        num = doc.get("numero_identificacion") or doc.get("numero_certificado")
        if num and num in vistas:
            continue
        if num:
            vistas.add(num)
        resultado.append(doc)
    return resultado


# ──────────────────────────────────────────────────────────────────
# MAIN
# ──────────────────────────────────────────────────────────────────

def main():
    parser = argparse.ArgumentParser(description="Lee documentos colombianos con Claude Vision")
    parser.add_argument("--pdf",    default=PDF_PATH)
    parser.add_argument("--salida", default=None)
    parser.add_argument("--dpi",    default=DPI, type=int)
    args = parser.parse_args()

    api_key = os.environ.get("ANTHROPIC_API_KEY")
    if not api_key:
        print("ERROR: Falta ANTHROPIC_API_KEY")
        print("Ejecuta: set ANTHROPIC_API_KEY=sk-ant-...")
        sys.exit(1)

    pdf = Path(args.pdf)
    if not pdf.exists():
        print(f"ERROR: Archivo no encontrado: {args.pdf}")
        sys.exit(1)

    print(f"\nProcesando: {pdf}")
    print("=" * 50)

    client = anthropic.Anthropic(api_key=api_key)

    # 1. Convertir
    print("\nConvirtiendo paginas a imagen...")
    paginas_b64 = paginas_a_base64(args.pdf, dpi=args.dpi)

    # 2. Procesar cada pagina
    print("\nAnalizando con Claude Vision...")
    documentos = []

    for i, b64 in enumerate(paginas_b64):
        print(f"\nPagina {i + 1}:")
        tipo  = clasificar_documento(client, b64)
        print(f"  Tipo detectado: {tipo}")
        datos = extraer_datos(client, b64, tipo, i + 1)
        datos["_pagina"] = i + 1
        documentos.append(datos)

    # 3. Deduplicar y numerar
    documentos = deduplicar(documentos)
    for idx, d in enumerate(documentos):
        d["_numero"] = idx + 1

    # 4. Mostrar
    print("\n" + "=" * 50)
    print("RESULTADOS")
    print("=" * 50)
    print(json.dumps(documentos, indent=4, ensure_ascii=False))

    # 5. Guardar
    output = args.salida or (pdf.stem + "_datos.json")
    with open(output, "w", encoding="utf-8") as f:
        json.dump(documentos, f, indent=4, ensure_ascii=False)

    print(f"\nGuardado en: {output}")
    print(f"Documentos procesados: {len(documentos)}")
    n_llamadas = len(paginas_b64) * 2  # clasificacion + extraccion
    print(f"Costo estimado: ~${n_llamadas * 0.0004:.4f} USD")


if __name__ == "__main__":
    main()