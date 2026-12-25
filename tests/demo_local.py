"""Demo en localhost SIN claves ni gasto: carga el app.py real con dobles.

Uso (desde la raíz del proyecto):
    .venv/bin/streamlit run tests/demo_local.py --server.address localhost

- Claude está simulado: responde textos de ejemplo marcados con [DEMO].
- Supabase está simulado: los datos viven en memoria y se borran al cerrar.
- La lectura de links (fuentes.py) es la real y necesita internet.
"""
import json
import re
import sys
import time
import types
from datetime import datetime, timezone
from pathlib import Path

import anthropic
import streamlit as st
import supabase

RAIZ = Path(__file__).resolve().parents[1]
if str(RAIZ) not in sys.path:
    sys.path.insert(0, str(RAIZ))

# Valores falsos: solo sirven dentro de esta demo.
st.secrets = {
    "APP_PASSWORD": "demo", "ANTHROPIC_API_KEY": "falsa",
    "SUPABASE_URL": "http://falsa.test", "SUPABASE_KEY": "falsa", "LIMITE_MENSUAL_USD": 5.0,
}


def ahora():
    return datetime.now(timezone.utc).isoformat(timespec="microseconds")


# ---------------------------------------------------------------- Supabase simulado
@st.cache_resource
def almacen():
    """Tablas en memoria: sobreviven a los reruns, no al cierre del servidor."""
    return {
        "perfiles": [{"id": 1, "nombre": "Ejemplo", "muestras": "", "notas": "", "actualizado": ahora(),
                      "tarjeta": "TONO Y REGISTRO\n- Sobrio y directo.\n\nORACIONES\n- Cortas, con pocas subordinadas."}],
        "investigaciones": [], "fuentes": [], "usos": [],
    }


POR_DEFECTO = {
    "perfiles": {"tarjeta": "", "muestras": "", "notas": ""},
    "investigaciones": {"consigna": "", "sintesis": "", "borrador": "", "pulido": "",
                        "pulido_base": "", "observaciones": ""},
    "fuentes": {"url": "", "titulo": "", "autor": "", "anio": "s.f.", "referencia": "", "resumen": "", "texto": ""},
    "usos": {"texto_original": "", "texto_resultado": "", "nivel": None, "tipo_trabajo": None},
}


class Consulta:
    def __init__(self, tabla):
        self.tabla, self.op, self.datos = tabla, "select", None
        self.filtros, self.orden, self.tope = [], None, None

    def select(self, *_): return self
    def insert(self, d): self.op, self.datos = "insert", d; return self
    def update(self, d): self.op, self.datos = "update", d; return self
    def delete(self): self.op = "delete"; return self
    def eq(self, c, v): self.filtros.append(lambda f: f.get(c) == v); return self
    def in_(self, c, v): self.filtros.append(lambda f: f.get(c) in v); return self
    def gte(self, c, v): self.filtros.append(lambda f: f.get(c) >= v); return self
    def order(self, c, desc=False): self.orden = (c, desc); return self
    def limit(self, n): self.tope = n; return self

    def execute(self):
        filas = almacen()[self.tabla]
        if self.op == "insert":
            nueva = {"id": max((f["id"] for f in filas), default=0) + 1, "creado": ahora(),
                     "actualizado": ahora(), **POR_DEFECTO[self.tabla], **self.datos}
            filas.append(nueva)
            return types.SimpleNamespace(data=[dict(nueva)])
        hallados = [f for f in filas if all(p(f) for p in self.filtros)]
        if self.op == "update":
            for f in hallados:
                f.update(self.datos)
        elif self.op == "delete":
            filas[:] = [f for f in filas if f not in hallados]
        if self.orden:
            hallados.sort(key=lambda f: f[self.orden[0]], reverse=self.orden[1])
        return types.SimpleNamespace(data=[dict(f) for f in hallados[:self.tope]])


supabase.create_client = lambda *_: types.SimpleNamespace(table=Consulta)


# ---------------------------------------------------------------- Claude simulado
def entre_comillas(mensaje):
    m = re.search(r'"""\n(.*)\n"""', mensaje, re.S)
    return m.group(1).strip() if m else ""


def responder(sistema, mensaje):
    if "SÍNTESIS" in sistema:
        citas = re.findall(r"^Cita: (\(.*\))$", mensaje, re.M)
        refs = re.findall(r"^Referencia: (.*)$", mensaje, re.M)
        return ("[DEMO] Síntesis de ejemplo que recorre las fuentes cargadas.\n\n"
                + "\n\n".join(f"Aquí iría una idea respaldada por esta fuente {c}." for c in citas)
                + "\n\n**Referencias**\n\n" + "\n\n".join(sorted(refs)))
    if "TARJETA DE VOZ: una descripción" in sistema:
        return "[DEMO]\nTONO Y REGISTRO\n- Sobrio y cercano.\n\nORACIONES\n- De largo medio, con comas frecuentes."
    # Pulir y reescribir: cambio mecánico y visible, para probar la vista de cambios.
    texto = re.sub(r"^\s*-\s*", "", entre_comillas(mensaje), flags=re.M)
    texto = re.sub(r"\bosea\b|\bo sea\b", "es decir", texto, flags=re.I)
    texto = texto[:1].upper() + texto[1:]
    if texto and texto[-1] not in ".!?":
        texto += "."
    if "pule el BORRADOR" in sistema:
        return texto + "\n===OBSERVACIONES===\n- [DEMO] Aquí aparecerían las citas por revisar."
    return texto


def respuesta(mensaje, texto):
    return types.SimpleNamespace(
        content=[types.SimpleNamespace(type="text", text=texto)], stop_reason="end_turn",
        usage=types.SimpleNamespace(input_tokens=len(mensaje) // 4, output_tokens=len(texto) // 4))


class Flujo:
    def __init__(self, mensaje, texto):
        self.mensaje, self.texto = mensaje, texto

    def __enter__(self): return self
    def __exit__(self, *_): return False

    @property
    def text_stream(self):
        for trozo in re.findall(r"\S+\s*|\s+", self.texto):
            time.sleep(0.01)
            yield trozo

    def get_final_message(self):
        return respuesta(self.mensaje, self.texto)


class Mensajes:
    def stream(self, *, system, messages, **_):
        m = messages[0]["content"]
        return Flujo(m, responder(system, m))

    def create(self, *, messages, **_):        # solo la usa el resumen de fuentes
        m = messages[0]["content"]
        dato = lambda k: (re.search(rf"^- {k}: (.*)$", m, re.M) or [None, ""])[1].strip()
        autor, titulo = dato("Autor") or "Autor de ejemplo", dato("Título") or "Fuente sin título"
        anio = (re.search(r"\d{4}", dato("Fecha")) or ["s.f."])[0]
        extracto = " ".join(entre_comillas(m).split())[:400]
        return respuesta(m, json.dumps({
            "titulo": titulo, "autor": autor, "anio": anio,
            "referencia_apa": f"{autor} ({anio}). {titulo}. {dato('URL')}".strip(),
            "resumen": f"**[DEMO] Inicio del texto extraído:** {extracto}…",
        }, ensure_ascii=False))


anthropic.Anthropic = lambda **_: types.SimpleNamespace(messages=Mensajes())

# ---------------------------------------------------------------- la app real, sin cambios
ruta = RAIZ / "app.py"
exec(compile(ruta.read_text(encoding="utf-8"), str(ruta), "exec"), {"__name__": "__main__", "__file__": str(ruta)})
