"""Prueba de humo SIN gastar tokens: simula Supabase y la API de Claude.
Uso: python tests/smoke_test.py  (desde la raíz del proyecto)
"""
import sys, types, json, io
from pathlib import Path
RAIZ = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(RAIZ))
import fuentes

# --- extracción HTML
html = "<html><head><title>Ansiedad y sueño</title><meta name='author' content='María Pérez'></head><body><nav>Menú</nav><article><h1>Ansiedad y sueño</h1>" + "".join(f"<p>Párrafo {i}: los estudiantes universitarios que duermen menos de seis horas reportan más ansiedad académica según la encuesta aplicada a 1200 personas.</p>" for i in range(8)) + "</article></body></html>"
d = fuentes.html_a_doc(html, "https://ejemplo.org/a")
print("HTML:", d["titulo"], "|", d["autor"], "|", len(d["texto"]), "chars")

# --- extracción PDF
from pypdf import PdfWriter
from pypdf.generic import NameObject
w = PdfWriter(); w.add_blank_page(200,200); w.add_metadata({"/Title":"Informe X","/Author":"OMS"})
b = io.BytesIO(); w.write(b)
p = fuentes._pdf(b.getvalue()); print("PDF meta:", p["titulo"], p["autor"], "texto:", len(p["texto"]))
try: fuentes.extraer("ftp://x")
except fuentes.ErrorFuente as e: print("Validación:", e)

# --- una página antibots no debe pasar por artículo; un artículo largo con título parecido, sí
def pagina(titulo, parrafos):
    cuerpo = "".join(f"<p>Línea {i}: este texto de relleno explica por qué el sitio muestra esta página antes de continuar.</p>" for i in range(parrafos))
    r = types.SimpleNamespace(headers={"content-type": "text/html"}, encoding="utf-8", raise_for_status=lambda: None)
    datos = f"<html><head><title>{titulo}</title></head><body><article><h1>{titulo}</h1>{cuerpo}</article></body></html>".encode()
    r.raw = types.SimpleNamespace(read=lambda n, decode_content=True: datos[:n])
    return r
get_real = fuentes.requests.get
fuentes.requests.get = lambda url, **k: pagina("Making sure you&#39;re not a bot!", 8) if "bot" in url else pagina("Un momento histórico", 60)
try: fuentes.extraer("https://revista.org/bot"); raise AssertionError("aceptó una página antibots")
except fuentes.ErrorFuente as e: assert "bloquea" in str(e), e
assert fuentes.extraer("https://revista.org/articulo")["titulo"] == "Un momento histórico"
for codigo, esperado in {429: "bloquea", 404: "no existe", 500: "(500)"}.items():
    r = fuentes.requests.Response(); r.status_code = codigo
    fuentes.requests.get = lambda url, **k: r
    try: fuentes.extraer("https://revista.org/x"); raise AssertionError(codigo)
    except fuentes.ErrorFuente as e: assert esperado in str(e), e
fuentes.requests.get = get_real
print("antibots: OK")

# --- fakes BD
class Q:
    store={"perfiles":[{"id":1,"nombre":"Ana","tarjeta":"TONO: sobrio","muestras":"x","notas":""}],
           "usos":[],"investigaciones":[],"fuentes":[]}
    ids={}
    def __init__(s,t): s.t=t; s.op="select"; s.payload=None; s.f=[]
    def select(s,*a): return s
    def order(s,*a,**k): return s
    def eq(s,c,v): s.f.append((c,v)); return s
    def in_(s,c,v): s.f.append((c,tuple(v))); return s
    def gte(s,*a): return s
    def limit(s,*a): return s
    def insert(s,p): s.op="insert"; s.payload=p; return s
    def update(s,p): s.op="update"; s.payload=p; return s
    def delete(s): s.op="delete"; return s
    def match(s,r): return all((r.get(c) in v) if isinstance(v,tuple) else r.get(c)==v for c,v in s.f)
    def execute(s):
        rows=Q.store[s.t]
        if s.op=="insert":
            Q.ids[s.t]=Q.ids.get(s.t,10)+1
            base={"id":Q.ids[s.t],"creado":"2026-12-20T17:00:00+00:00"}
            if s.t=="investigaciones": base.update(sintesis="",actualizado="")
            rows.append({**base,**s.payload})
        elif s.op=="update":
            for r in rows:
                if s.match(r): r.update(s.payload)
        elif s.op=="delete":
            Q.store[s.t]=[r for r in rows if not s.match(r)]
        return types.SimpleNamespace(data=[r for r in Q.store[s.t] if s.match(r)])
class C:
    def table(s,t): return Q(t)
import supabase; supabase.create_client=lambda *a: C()

# --- fakes Claude
import anthropic
calls=[]; kw=[]
sim={"stop":"end_turn","vacio":False}      # para simular respuestas cortadas o vacías
class S:
    def __init__(s,parts): s.text_stream=iter(parts)
    def __enter__(s): return s
    def __exit__(s,*a): pass
    def get_final_message(s):
        return types.SimpleNamespace(usage=types.SimpleNamespace(input_tokens=3000,output_tokens=900),stop_reason=sim["stop"])
class M:
    def stream(s,**k):
        calls.append(("stream",k["messages"][0]["content"])); kw.append(k)
        if sim["vacio"]: return S([])
        if "pule el BORRADOR" in k["system"]:
            return S(["La falta de sueño aumenta la ansiedad.", "\n===OBSERVACIONES===\n", "- Falta citar (Pérez, 2021)."])
        return S(["La ansiedad ", "(Pérez, 2021)."])
    def create(s,**k):
        calls.append(("create",k["messages"][0]["content"])); kw.append(k)
        txt='```json\n'+json.dumps({"titulo":"Ansiedad y sueño","autor":"Pérez","anio":"2021","referencia_apa":"Pérez, M. (2021). Ansiedad y sueño. https://ejemplo.org/a","resumen":"**Idea principal:** dormir poco aumenta la ansiedad."})+'\n```'
        return types.SimpleNamespace(content=[types.SimpleNamespace(type="text",text=txt)],usage=types.SimpleNamespace(input_tokens=4000,output_tokens=400),stop_reason=sim["stop"])
anthropic.Anthropic=lambda **k: types.SimpleNamespace(messages=M())

def fake_extraer(url):
    if "malo" in url: raise fuentes.ErrorFuente("muro de pago")
    return {"url":url,"titulo":"","autor":"","fecha":"","texto":"x"*500}
fuentes.extraer=fake_extraer

from streamlit.testing.v1 import AppTest
at=AppTest.from_file(str(RAIZ / "app.py"), default_timeout=30)
for k,v in {"APP_PASSWORD":"clave-ñandú","ANTHROPIC_API_KEY":"x","SUPABASE_URL":"u","SUPABASE_KEY":"k"}.items(): at.secrets[k]=v
at.run(); at.text_input[0].input("contraseña"); at.button[0].click(); at.run()
assert not at.exception and at.error[0].value == "Contraseña incorrecta.", "login con tildes o ñ"
at.text_input[0].input("clave-ñandú"); at.button[0].click(); at.run()
assert any("st-key-lectura" in h.proto.body for h in at.get("html")), "falta estilos.css"
def btn(label): return [b for b in at.button if b.label==label][0]
# un solo tema: con theme.light o theme.dark, Streamlit volvería a ofrecer el modo oscuro
import tomllib
tema=tomllib.loads((RAIZ / ".streamlit/config.toml").read_text(encoding="utf-8"))["theme"]
assert tema["base"]=="light" and not {"light","dark"} & set(tema)
assert "<" not in (RAIZ / "estilos.css").read_text(encoding="utf-8"), "st.html descarta un CSS que contenga <"
# crear investigación
ti=[t for t in at.text_input if t.label=="Título"][0]; ti.input("Ansiedad académica")
[t for t in at.text_area if t.label.startswith("Consigna o tema del")][0].input("Explica la relación entre sueño y ansiedad.")
[b for b in at.button if b.label=="Crear investigación"][0].click(); at.run()
print("exc crear:", at.exception, "| sel:", at.selectbox(key="sel_inv").value)
# resumir links
iid=Q.store["investigaciones"][0]["id"]
at.text_area(key=f"links_{iid}").input("https://ejemplo.org/a\nhttps://malo.org/b\nhttps://ejemplo.org/a"); at.run()
def animados(): return " ".join(str(h.proto.body) for h in at.get("html") if "animation: var(--entrada)" in str(h.proto.body))
assert not animados()
btn("Resumir links").click(); at.run()
assert ".st-key-ficha_" in animados(), "la ficha nueva entra con animación"
print("exc resumir:", at.exception)
print("avisos:", [w.value for w in at.success]+[w.value for w in at.warning])
print("fuentes:", len(Q.store["fuentes"]), Q.store["fuentes"][0]["autor"], Q.store["fuentes"][0]["anio"])
# sintetizar
btn("Sintetizar con mi voz").click(); at.run()
print("exc sintesis:", at.exception)
print("sintesis guardada:", Q.store["investigaciones"][0]["sintesis"])
print("prompt síntesis incluye cita y tarjeta:", "(Pérez, 2021)" in calls[-1][1], "TONO: sobrio" in calls[-1][1])
print("usos:", [u["tipo_uso"] for u in Q.store["usos"]], "costo total:", round(sum(u["costo_usd"] for u in Q.store["usos"]),4))
# historial y uso tabs render
print("métricas:", [m.value for m in at.metric])
# sin barra lateral: el gasto está en «Uso y costos» y la voz y el modelo, en el menú de ajustes
assert not len(at.sidebar) and [m.label for m in at.metric][0]=="Gasto de este mes"
at.radio(key="sel_modelo").set_value("Haiku 5.5 (más barato)"); at.run()
assert not at.exception and at.selectbox(key="sel_voz").value=="Ana"
# fechas con y sin microsegundos, como las devuelve PostgreSQL
Q.store["usos"][0]["creado"]="2026-12-20T17:00:00.123456+00:00"; at.run()
assert not at.exception
# pulir borrador propio
at.text_area(key=f"borr_{iid}").input("- la falta de sueño aumenta la ansiedad, eso dice el estudio"); at.run()
at.button(key=f"pulir_{iid}").click(); at.run()
assert ".st-key-resultado" in animados() and ".st-key-ficha_" not in animados()
at.run(); assert not animados(), "la animación dura una sola recarga"
inv0=Q.store["investigaciones"][0]
print("exc pulido:", at.exception)
assert kw[-1]["model"]=="claude-haiku-5-5", "el modelo elegido en los ajustes no llegó a la llamada"
print("pulido:", inv0["pulido"], "| obs:", inv0["observaciones"], "| base guardada:", inv0["pulido_base"][:20])
print("prompt pulido incluye fichas y modo:", "(Pérez, 2021)" in calls[-1][1], "Además de corregir" in calls[-1][1])
r2_html=[m.value for m in at.markdown if "<del" in m.value or "<ins" in m.value]
print("vista de cambios renderizada:", bool(r2_html))
# quitar fuente
[b for b in at.button if b.label=="Quitar esta fuente"][0].click(); at.run()
print("tras quitar:", len(Q.store["fuentes"]), "exc:", at.exception)

assert not at.exception and [u["tipo_uso"] for u in Q.store["usos"]] == ["resumen", "sintesis", "pulido"]
assert Q.store["investigaciones"][0]["observaciones"].startswith("- Falta citar")

# --- respuestas cortadas o vacías: se avisa, se registra el uso y no se pierde lo guardado
def avisos(): return " ".join(w.value for w in at.warning)
def nuevo_uso(antes, tipo): return [u["tipo_uso"] for u in Q.store["usos"][antes:]]==[tipo]
inv0=Q.store["investigaciones"][0]
pulido_previo=inv0["pulido"]

n=len(Q.store["usos"]); sim.update(stop="max_tokens",vacio=False)
at.text_area(key=f"links_{iid}").input("https://ejemplo.org/c"); btn("Resumir links").click(); at.run()
assert not at.exception and "se cortó" in avisos() and not Q.store["fuentes"] and nuevo_uso(n,"resumen")

n=len(Q.store["usos"]); at.button(key=f"pulir_{iid}").click(); at.run()
assert not at.exception and "se cortó" in avisos() and inv0["pulido"]==pulido_previo and nuevo_uso(n,"pulido")

n=len(Q.store["usos"]); sim.update(vacio=True)
at.text_area(key=f"borr_{iid}").input("otro borrador, con texto suficiente para que se pueda pulir")
at.button(key=f"pulir_{iid}").click(); at.run()
assert not at.exception and "no devolvió texto" in avisos() and nuevo_uso(n,"pulido")
assert inv0["pulido"]==pulido_previo and inv0["borrador"].startswith("otro borrador")

at.text_area[[t.label for t in at.text_area].index("Tus textos de muestra")].input("Texto propio de muestra. "*40)
n=len(Q.store["usos"]); btn("Generar tarjeta con Claude").click(); at.run()
def tarjeta(): return [t for t in at.text_area if t.label=="Tarjeta de voz (editable)"][0].value
assert not at.exception and "no devolvió texto" in avisos() and tarjeta()=="TONO: sobrio" and nuevo_uso(n,"tarjeta")
sim.update(vacio=False); btn("Generar tarjeta con Claude").click(); at.run()
assert not at.exception and "La tarjeta se cortó" in avisos() and tarjeta().startswith("La ansiedad")

[t for t in at.text_area if t.placeholder.startswith("Pega aquí el párrafo")][0].input("Un párrafo para reescribir.")
btn("Reescribir con mi voz").click(); at.run()
assert not at.exception and "El texto se cortó" in avisos()
sim.update(vacio=True); btn("Reescribir con mi voz").click(); at.run()
assert not at.exception and "no devolvió texto" in avisos() and at.session_state["ultimo"].startswith("La ansiedad")

# síntesis: necesita una ficha
sim.update(stop="end_turn",vacio=False)
at.text_area(key=f"links_{iid}").input("https://ejemplo.org/c"); btn("Resumir links").click(); at.run()
previa=inv0["sintesis"]; sim.update(vacio=True); n=len(Q.store["usos"])
btn("Sintetizar con mi voz").click(); at.run()
assert not at.exception and "no devolvió texto" in avisos() and inv0["sintesis"]==previa and nuevo_uso(n,"sintesis")
sim.update(stop="max_tokens",vacio=False); btn("Sintetizar con mi voz").click(); at.run()
assert not at.exception and "La síntesis se cortó" in avisos()

# toda llamada deja espacio para razonar y fija el esfuerzo
assert all(k["max_tokens"]>=8000 and k["output_config"]["effort"] in ("low","medium","high") for k in kw)
print("respuestas cortadas y vacías: OK")
print("\nOK: todas las pruebas pasaron")
