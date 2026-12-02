"""Servicio local de detección de PII: openai/privacy-filter + regex españolas. No guarda ni registra textos."""
import re
import threading
from pathlib import Path

from fastapi import FastAPI, HTTPException
from fastapi.responses import FileResponse
from pydantic import BaseModel
from transformers import pipeline

import pii_es

MAX_CHARS = 50_000  # ~25 páginas, ~1,5 min en CPU; deja margen bajo los 300 s de timeout del proxy

TYPES = {
    "private_person": "PERSONA",
    "private_email": "EMAIL",
    "private_phone": "TELEFONO",
    "private_address": "DIRECCION",
    "private_url": "URL",
    "private_date": "FECHA",
    "account_number": "CUENTA",
    "secret": "SECRETO",
}

# Una petición al modelo cada vez (~1-2 s); suficiente para un equipo pequeño; con más carga, varios workers
model_lock = threading.Lock()
classifier = pipeline("token-classification", model="openai/privacy-filter", aggregation_strategy="simple", dtype="auto")
app = FastAPI()


class Req(BaseModel):
    text: str


# Número de referencia rotulado justo delante ("pedido nº 4500012345", "Factura FAC-...") → no es PII
REFERENCE = re.compile(r"\b(pedido|factura|albar[aá]n|ticket|incidencia|expediente|presupuesto|referencia|ref|orden|"
                       r"producto|c[oó]digo|lote|serie)\b\W*(n[º°o]\.?|n[uú]m(ero|\.)?)?\W*(es\W+)?$", re.I)


# Cantidad con unidad ("3-5 días", "48 horas", "20 %"): nunca es PII. El modelo duda en estos casos y el
# resultado cambia entre máquinas (Windows/Linux redondean distinto), así que se fija con una regla
QUANTITY = re.compile(r"\d+(?:[.,\-–]\d+)*\s*(?:d[ií]as?|horas?|h|semanas?|mes(?:es)?|años?|minutos?|min|segundos?|"
                      r"%|€|euros?|unidades?|uds?\.?|kg|km|cm|mm|m|l|litros?)", re.I)


def keep(text, e):
    if QUANTITY.fullmatch(e["text"]):
        return False
    if e["type"] in ("CUENTA", "TELEFONO") and (REFERENCE.search(text[max(0, e["start"] - 30):e["start"]])
                                                or REFERENCE.match(e["text"].split()[0] + " ")):
        return False
    # Siglas cortas en mayúscula (PD, CEO, RRHH) no son nombres
    if e["type"] == "PERSONA" and e["text"].isupper() and len(e["text"]) <= 4:
        return False
    # Cifras sueltas cortas ("85" de "85 %") no son direcciones ni cuentas
    return not (e["text"].isdigit() and len(e["text"]) < 4)


def trim_person(text, e):
    # El modelo a veces se come la palabra siguiente ("Marta Gil llame"): fuera las palabras en minúscula de los
    # extremos, salvo que todo el nombre esté en minúscula
    words = list(re.finditer(r"\S+", e["text"]))
    if not any(w.group()[0].isupper() for w in words):
        return
    while words and not words[-1].group()[0].isupper():
        words.pop()
    while words and not words[0].group()[0].isupper():
        words.pop(0)
    base = e["start"]
    e["start"], e["end"] = base + words[0].start(), base + words[-1].end()
    e["text"] = text[e["start"]:e["end"]]


# La atención del modelo (modo eager) gasta memoria al cuadrado de la longitud: 30.000 caracteres pasan de 8 GB.
# Pero el modelo solo mira ~128 tokens a cada lado (sliding_window), así que analizar por trozos solapados da el
# mismo resultado con memoria fija y tiempo lineal.
CHUNK = 2000    # caracteres por trozo
OVERLAP = 400   # solape entre trozos: más que la ventana del modelo (~128 tokens ≈ 400-500 caracteres de contexto)


def chunks(text):
    """(inicio, trozo, desde, hasta): cada trozo solo aporta lo que empieza en [desde, hasta), sin huecos ni duplicados."""
    start, own_start = 0, 0
    while True:
        end = min(start + CHUNK, len(text))
        if end < len(text):  # cortar en un espacio para no partir palabras
            cut = text.rfind(" ", start + CHUNK - OVERLAP, end)
            end = cut if cut > start else end
        own_end = len(text) if end == len(text) else end - OVERLAP // 2
        yield start, text[start:end], own_start, own_end
        if end == len(text):
            return
        start, own_start = end - OVERLAP, own_end


def model_entities(text):
    # Solo el texto original: una copia sin tildes recuperaba algún nombre ("Lucía"), pero tomaba por nombres
    # palabras como "Nacio" o "Movil"; esos nombres ya los cubre la lista de pii_es
    found = []
    with model_lock:
        for offset, piece, own_start, own_end in chunks(text):
            for e in classifier(piece):
                e["start"] += offset
                e["end"] += offset
                if own_start <= e["start"] < own_end:
                    found.append(e)
    spans = []
    for e in found:
        # Por debajo del 50 % el propio modelo cree que no es PII; ampliado a palabra completa sería un falso positivo
        if e["score"] < 0.5:
            continue
        start, end = e["start"], e["end"]
        while start < end and text[start].isspace():  # el tokenizador incluye el espacio inicial
            start += 1
        raw = end - start  # Lo que el modelo marcó de verdad, antes de ampliar
        # Entidad cortada a mitad de palabra ("Bego" + "ña"): se amplía a la palabra completa
        while start > 0 and text[start - 1].isalnum():
            start -= 1
        while end < len(text) and text[end].isalnum():
            end += 1
        typ = TYPES.get(e["entity_group"], e["entity_group"].upper())
        # Trozos contiguos del mismo tipo en la misma línea ("María García" + " López") se unen
        gap = text[spans[-1]["end"]:start] if spans else ""
        if spans and spans[-1]["type"] == typ and not gap.strip() and "\n" not in gap:
            spans[-1]["end"] = max(end, spans[-1]["end"])
            spans[-1]["score"] = min(spans[-1]["score"], round(float(e["score"]), 3))
            spans[-1]["raw"] += raw
        elif start < end:
            spans.append({"start": start, "end": end, "type": typ, "score": round(float(e["score"]), 3), "source": "model", "raw": raw})
    # Una letra suelta ("N" de "Nació") ampliada a palabra completa es un falso positivo; "J" + "avi" ya se unió arriba
    spans = [s for s in spans if s.pop("raw") > 1]
    for s in spans:
        s["text"] = text[s["start"]:s["end"]]
        if s["type"] == "PERSONA":
            trim_person(text, s)
    return [s for s in spans if keep(text, s)]


PRIORITY = {"regex": 0, "model": 1, "lista": 2}


def merge(entities):
    # En solapamiento gana el regex validado, luego el modelo, luego la lista de nombres; a igualdad, el más largo
    entities.sort(key=lambda e: (PRIORITY[e["source"]], -(e["end"] - e["start"])))
    kept = []
    for e in entities:
        if all(e["end"] <= k["start"] or e["start"] >= k["end"] for k in kept):
            kept.append(e)
    return sorted(kept, key=lambda e: e["start"])


@app.post("/api/detect")
def detect(req: Req):
    if len(req.text) > MAX_CHARS:
        raise HTTPException(413, f"Texto demasiado largo (máx. {MAX_CHARS} caracteres)")
    if not req.text.strip():
        return {"entities": []}
    return {"entities": merge(model_entities(req.text) + pii_es.detect(req.text))}


@app.get("/")
def index():
    return FileResponse(Path(__file__).parent / "static" / "index.html", headers={"Cache-Control": "no-cache"})
