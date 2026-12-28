"""Mi voz académica — investiga con fuentes y escribe con la voz de su autora.

Flujo principal (pestaña Investigar):
  1. Links o textos → una ficha-resumen por fuente, con su referencia APA.
  2. Todas las fichas → una síntesis con la voz de la autora y citas (Autor, año).
Además: reescribir borradores, tarjetas de voz, historial y control de costos.

Streamlit + API de Claude (tu API key) + Supabase (PostgreSQL).
"""

import difflib
import hmac
import html
import json
import re
from datetime import datetime, timezone
from pathlib import Path

import altair as alt
import anthropic
import pandas as pd
import streamlit as st
from supabase import create_client

import fuentes
import prompts

st.set_page_config(page_title="Mi voz académica", page_icon="✍️", layout="wide")
st.html(Path(__file__).with_name("estilos.css"))      # un .css se inyecta como <style>, sin ocupar espacio
# Texto largo: key="lectura_…" en tarjetas con borde, key="texto_…" si ya está dentro de una celda. Panel violeta: key="panel_…".

# ---------------------------------------------------------------- configuración
MODELOS = {
    # nombre visible: (id del modelo, USD por millón de tokens de entrada, de salida)
    # Precios de la API de Anthropic a dic. 2026. Verifícalos en
    # https://platform.claude.com/docs/en/about-claude/pricing y ajústalos aquí si cambian.
    "Sonnet 5.5 (mejor calidad)": ("claude-sonnet-5-5", 2.00, 10.00),
    "Haiku 5.5 (más barato)": ("claude-haiku-5-5", 0.10, 0.50),
}
# Por tipo de uso: (max_tokens, esfuerzo de razonamiento).
# Los modelos 5.5 razonan antes de responder y ese razonamiento también gasta max_tokens,
# así que el tope debe cubrir razonamiento + texto. Solo se paga lo que se genera, no el tope.
LIMITES = {
    "resumen": (8_000, "low"),
    "tarjeta": (8_000, "medium"),
    "sintesis": (32_000, "high"),
    "pulido": (32_000, "medium"),
    "reescritura": (32_000, "medium"),
}
AVISO_VACIO = "Claude no devolvió texto, así que no se cambió lo que ya estaba guardado. Intenta de nuevo."
MAX_CARACTERES = 40_000          # ~10 páginas por reescritura
MAX_TEXTO_GUARDADO = 100_000     # texto extraído que se guarda por fuente
LIMITE_MENSUAL = float(st.secrets.get("LIMITE_MENSUAL_USD", 5.0))


# ---------------------------------------------------------------- acceso
def verificar_contrasena() -> bool:
    if st.session_state.get("ok"):
        return True
    with st.container(key="login"):
        st.title("Mi voz académica", anchor=False)
        st.caption("Tus fuentes y tu borrador, con tu propia voz.")
        formulario = st.form("login")
    with formulario:
        clave = st.text_input("Contraseña", type="password")
        if st.form_submit_button("Entrar", type="primary", width="stretch"):
            # En bytes: compare_digest falla si el texto lleva tildes o ñ.
            if hmac.compare_digest(clave.encode(), st.secrets["APP_PASSWORD"].encode()):
                st.session_state.ok = True
                st.rerun()
            st.error("Contraseña incorrecta.")
    return False


if not verificar_contrasena():
    st.stop()


# ---------------------------------------------------------------- clientes
@st.cache_resource
def claude():
    return anthropic.Anthropic(api_key=st.secrets["ANTHROPIC_API_KEY"])


@st.cache_resource
def db():
    return create_client(st.secrets["SUPABASE_URL"], st.secrets["SUPABASE_KEY"])


def costo(modelo: str, tin: int, tout: int) -> float:
    _, pin, pout = MODELOS[modelo]
    return tin / 1e6 * pin + tout / 1e6 * pout


def ahora() -> str:
    return datetime.now(timezone.utc).isoformat()


# ---------------------------------------------------------------- base de datos
def perfiles() -> list[dict]:
    return db().table("perfiles").select("*").order("nombre").execute().data


def guardar_perfil(pid, nombre, tarjeta, muestras, notas):
    fila = {"nombre": nombre, "tarjeta": tarjeta, "muestras": muestras, "notas": notas, "actualizado": ahora()}
    if pid:
        db().table("perfiles").update(fila).eq("id", pid).execute()
    else:
        db().table("perfiles").insert(fila).execute()


def investigaciones() -> list[dict]:
    return db().table("investigaciones").select("*").order("actualizado", desc=True).execute().data


def crear_investigacion(titulo, consigna):
    db().table("investigaciones").insert({"titulo": titulo, "consigna": consigna}).execute()


def actualizar_investigacion(iid, **campos):
    db().table("investigaciones").update({**campos, "actualizado": ahora()}).eq("id", iid).execute()


def fuentes_de(iid) -> list[dict]:
    return (db().table("fuentes").select("id,url,titulo,autor,anio,referencia,resumen")
            .eq("investigacion_id", iid).order("creado").execute().data)


def registrar_uso(perfil_id, tipo_uso, modelo, tin, tout, original="", resultado="", nivel=None, tipo=None):
    db().table("usos").insert({
        "perfil_id": perfil_id, "tipo_uso": tipo_uso, "modelo": MODELOS[modelo][0],
        "tokens_entrada": tin, "tokens_salida": tout, "costo_usd": round(costo(modelo, tin, tout), 6),
        "texto_original": original, "texto_resultado": resultado, "nivel": nivel, "tipo_trabajo": tipo,
    }).execute()


def gasto_del_mes() -> float:
    inicio = datetime.now(timezone.utc).replace(day=1, hour=0, minute=0, second=0, microsecond=0)
    filas = db().table("usos").select("costo_usd").gte("creado", inicio.isoformat()).execute().data
    return sum(float(f["costo_usd"] or 0) for f in filas)


def presupuesto_ok(mostrar=True) -> bool:
    if gasto_del_mes() >= LIMITE_MENSUAL:
        if mostrar:
            st.error(f"Se alcanzó el límite de este mes (US$ {LIMITE_MENSUAL:.2f}). "
                     "Se puede subir en los secrets con LIMITE_MENSUAL_USD.")
        return False
    return True


# ---------------------------------------------------------------- llamadas a Claude
def llamar(modelo: str, sistema: str, mensaje: str, tipo_uso: str, uso: dict):
    """Genera texto en streaming y deja en `uso` los tokens y si la respuesta se cortó."""
    max_tokens, esfuerzo = LIMITES[tipo_uso]
    with claude().messages.stream(
        model=MODELOS[modelo][0], max_tokens=max_tokens, system=sistema,
        output_config={"effort": esfuerzo},
        messages=[{"role": "user", "content": mensaje}],
    ) as stream:
        yield from stream.text_stream
        final = stream.get_final_message()
        uso["in"], uso["out"] = final.usage.input_tokens, final.usage.output_tokens
        uso["cortado"] = final.stop_reason == "max_tokens"


def llamar_json(modelo: str, sistema: str, mensaje: str, tipo_uso: str):
    """Llamada sin streaming que espera un objeto JSON. Devuelve (dict, tokens_in, tokens_out)."""
    max_tokens, esfuerzo = LIMITES[tipo_uso]
    r = claude().messages.create(
        model=MODELOS[modelo][0], max_tokens=max_tokens, system=sistema,
        output_config={"effort": esfuerzo},
        messages=[{"role": "user", "content": mensaje}],
    )
    if r.stop_reason == "max_tokens":
        return ({"error": "La respuesta se cortó por largo. Intenta de nuevo."},
                r.usage.input_tokens, r.usage.output_tokens)
    texto = "".join(b.text for b in r.content if b.type == "text")
    m = re.search(r"\{.*\}", texto, re.S)
    try:
        datos = json.loads(m.group(0)) if m else {}
    except json.JSONDecodeError:
        datos = {}
    if not datos:
        datos = {"error": "La respuesta no vino en el formato esperado. Intenta de nuevo."}
    return datos, r.usage.input_tokens, r.usage.output_tokens


def resumir_fuente(inv_id, doc: dict, modelo: str, perfil_id):
    """Resume una fuente, la guarda en la BD y registra el uso. Lanza fuentes.ErrorFuente."""
    datos, tin, tout = llamar_json(modelo, prompts.SISTEMA_RESUMEN, prompts.mensaje_resumen(doc), "resumen")
    resumen = (datos.get("resumen") or "").strip()
    registrar_uso(perfil_id, "resumen", modelo, tin, tout, doc.get("url") or doc.get("titulo", ""), resumen)
    if not resumen:
        raise fuentes.ErrorFuente(datos.get("error") or "No se pudo resumir.")
    ficha = {
        "investigacion_id": inv_id, "url": doc.get("url", ""),
        "titulo": datos.get("titulo") or doc.get("titulo", ""),
        "autor": datos.get("autor") or doc.get("autor", ""),
        "anio": datos.get("anio") or "s.f.",
        "referencia": datos.get("referencia_apa", ""), "resumen": resumen,
        "texto": doc["texto"][:MAX_TEXTO_GUARDADO],
    }
    db().table("fuentes").insert(ficha).execute()
    actualizar_investigacion(inv_id)
    return ficha


def diff_html(antes: str, despues: str) -> str:
    """HTML con lo eliminado tachado en granate y lo agregado subrayado en verde (a nivel de palabra)."""
    tok = lambda s: re.findall(r"\s+|\w+|[^\w\s]", s)
    a, b = tok(antes), tok(despues)
    partes = []
    for op, i1, i2, j1, j2 in difflib.SequenceMatcher(None, a, b, autojunk=False).get_opcodes():
        viejo, nuevo = html.escape("".join(a[i1:i2])), html.escape("".join(b[j1:j2]))
        if op == "equal":
            partes.append(viejo)
        if op in ("delete", "replace") and viejo.strip():
            partes.append(f'<del style="background:#f7eaf0;color:#5e0831">{viejo}</del>')
        if op in ("insert", "replace") and nuevo.strip():
            partes.append(f'<ins style="background:#e3eee5;color:#0c3b1a;text-decoration:underline">{nuevo}</ins>')
    # <br> en vez de saltos: una línea en blanco cortaría el bloque HTML dentro de st.markdown
    cuerpo = "".join(partes).replace("\n", "<br>")
    return f'<div style="white-space:pre-wrap;line-height:1.7">{cuerpo}</div>'


def animar_entrada(claves: list[str]):
    """Anima lo recién creado, solo en esta recarga. Va en un estilo aparte y no en la key: si la key cambia,
    Streamlit rehace el bloque y se pierden la pestaña o la ficha que ella tenía abierta."""
    st.html("<style>" + "".join(
        f".st-key-{c} {{ animation: var(--entrada); animation-delay: {min(n, 4) * 50}ms; }}" for n, c in enumerate(claves)
    ) + "</style>")


def titulo_paso(titulo: str, estado: str, listo: bool):
    """Encabezado de un paso de Investigar, con su estado al lado."""
    st.subheader(f"{titulo} :gray-badge[{'✓ ' if listo else ''}{estado}]", anchor=False)


def recorte(texto: str, largo: int) -> str:
    """Primeras palabras de un texto, en una sola línea, para títulos de desplegables."""
    texto = " ".join(texto.split())
    return texto if len(texto) <= largo else texto[:largo].rstrip() + "…"


def bloque_copiar(texto: str):
    with st.expander("Copiar texto"):
        st.code(texto, language=None, wrap_lines=True)


# ---------------------------------------------------------------- interfaz
lista = perfiles()
nombres = [p["nombre"] for p in lista]
if st.session_state.get("sel_voz") not in nombres:      # primera visita, o la tarjeta cambió de nombre
    st.session_state.pop("sel_voz", None)

cabecera = st.container(key="cabecera", horizontal=True, horizontal_alignment="distribute", vertical_alignment="center")
cabecera.title("Mi voz académica", anchor=False, width="content")
voz_en_uso = st.session_state.get("sel_voz", nombres[0] if nombres else "sin tarjeta")
modelo_en_uso = st.session_state.get("sel_modelo", next(iter(MODELOS))).split(" (")[0]
with cabecera.popover(f"Voz: {voz_en_uso} · {modelo_en_uso}", key="ajustes"):
    if nombres:
        elegido = st.selectbox("Usar la tarjeta de", nombres, key="sel_voz")
        perfil = next(p for p in lista if p["nombre"] == elegido)
    else:
        perfil = None
        st.info("Aún no hay tarjetas. Crea una en la pestaña «Tarjeta de voz».")
    modelo = st.radio("Modelo", list(MODELOS), key="sel_modelo")

perfil_id = perfil["id"] if perfil else None
tarjeta_activa = perfil["tarjeta"] if perfil else ""

t_inv, t_rew, t_card, t_hist, t_uso = st.tabs(
    ["Investigar", "Reescribir", "Tarjeta de voz", "Historial", "Uso y costos"])

# --- Investigar
with t_inv:
    invs = investigaciones()
    titulos = [i["titulo"] for i in invs]
    if "ir_a_inv" in st.session_state:            # tras crear una, seleccionarla
        st.session_state.sel_inv = st.session_state.pop("ir_a_inv")
    opciones_inv = ["+ Nueva investigación"] + titulos
    if st.session_state.get("sel_inv") not in opciones_inv:
        st.session_state.sel_inv = titulos[0] if titulos else opciones_inv[0]
    sel_inv = st.selectbox("Investigación", opciones_inv, key="sel_inv")
    inv = next((i for i in invs if i["titulo"] == sel_inv), None)

    if not inv:
        with st.container(key="nueva_intro" if invs else "panel_inicio"):
            st.subheader("Nueva investigación" if invs else "Empieza tu primera investigación", anchor=False)
            st.caption("Ponle un título y pega la consigna. Después agregas tus fuentes y escribes "
                       "tu borrador con ellas a la vista.")
        with st.form("nueva_inv", clear_on_submit=True):
            titulo = st.text_input("Título", placeholder="Ej.: Ansiedad académica en universitarios")
            consigna = st.text_area("Consigna o tema del trabajo", height=120,
                                    placeholder="Pega la consigna del profesor o describe qué tiene que responder el trabajo.")
            if st.form_submit_button("Crear investigación", type="primary"):
                if not titulo.strip():
                    st.warning("Ponle un título.")
                elif titulo.strip() in titulos:
                    st.warning("Ya existe una investigación con ese título.")
                else:
                    crear_investigacion(titulo.strip(), consigna.strip())
                    st.session_state.ir_a_inv = titulo.strip()
                    st.rerun()
    else:
        iid = inv["id"]
        with st.expander("Consigna" + (f" · {recorte(inv['consigna'], 90)}" if inv["consigna"] else ""),
                         expanded=not inv["consigna"], key=f"exp_cons_{iid}"):
            nueva_consigna = st.text_area("Consigna o tema", value=inv["consigna"], key=f"cons_{iid}",
                                          label_visibility="collapsed", height=100)
            if nueva_consigna != inv["consigna"] and st.button("Guardar consigna"):
                actualizar_investigacion(iid, consigna=nueva_consigna)
                st.rerun()

        fichas = fuentes_de(iid)

        # Mesa de trabajo: el material a la izquierda y su borrador a la derecha. En pantallas angostas
        # las columnas se apilan (estilos.css) y queda el orden 1, 2, 3.
        material, escritorio = st.container(key="mesa").columns([5, 7], gap="large")

        with material:
            # Paso 1: fuentes
            titulo_paso("1. Fuentes", {0: "Sin fichas", 1: "1 ficha"}.get(len(fichas), f"{len(fichas)} fichas"), bool(fichas))
            avisos_previos = st.session_state.pop("avisos", [])
            for tipo_aviso, texto_aviso in avisos_previos:
                (st.success if tipo_aviso == "ok" else st.warning)(texto_aviso)
            if any(t != "ok" for t, _ in avisos_previos):
                st.caption("Si un link no se puede leer, abre «Agregar fuentes» → «Pegar texto» y pega ahí su contenido.")
            lista_fichas = st.container(key="fichas", gap=None) if fichas else None
            nuevas = sum(t == "ok" for t, _ in avisos_previos)
            if nuevas:                                    # la lista va por fecha: las nuevas son las últimas
                animar_entrada([f"ficha_{f['id']}" for f in fichas[-nuevas:]])
            for f in fichas:
                with lista_fichas.container(key=f"ficha_{f['id']}").expander(
                        f"**{f['autor'] or 'Sin autor'} ({f['anio']})** · {f['titulo'] or f['url']}"):
                    with st.container(key=f"texto_ficha_{f['id']}"):
                        st.markdown(f["resumen"])
                    st.caption(f["referencia"])
                    with st.container(horizontal=True, vertical_alignment="center", gap="medium"):
                        if f["url"].startswith("http"):
                            st.link_button("Abrir fuente", f["url"], type="tertiary")
                        if st.button("Quitar esta fuente", key=f"del_{f['id']}", type="tertiary"):
                            db().table("fuentes").delete().eq("id", f["id"]).execute()
                            st.rerun()

            with st.expander("Agregar fuentes", expanded=not fichas, key=f"exp_fuentes_{iid}_{bool(fichas)}"):
                por_link, por_texto = st.tabs(["Con links", "Pegar texto"])
                with por_link:
                    links = st.text_area("Links de artículos, informes o PDFs (uno por línea)", key=f"links_{iid}", height=110)
                    if st.button("Resumir links", type="secondary" if fichas else "primary"):
                        ya = {f["url"] for f in fichas}
                        urls = list(dict.fromkeys(u.strip() for u in links.splitlines() if u.strip()))
                        pendientes = [u for u in urls if u not in ya]
                        avisos = [("aviso", f"Ya estaba resumido: {u}") for u in urls if u in ya]
                        if not pendientes and not avisos:
                            st.warning("Pega al menos un link.")
                        elif pendientes and presupuesto_ok():
                            barra = st.progress(0.0, text="Leyendo fuentes…")
                            for k, url in enumerate(pendientes):
                                barra.progress(k / len(pendientes), text=f"Resumiendo {k + 1} de {len(pendientes)}: {url[:80]}")
                                if not presupuesto_ok(mostrar=False):
                                    avisos.append(("aviso", "Se alcanzó el límite mensual; quedaron links sin resumir."))
                                    break
                                try:
                                    f = resumir_fuente(iid, fuentes.extraer(url), modelo, perfil_id)
                                    avisos.append(("ok", f"Resumido: {f['autor'] or f['titulo']} ({f['anio']})"))
                                except fuentes.ErrorFuente as e:
                                    avisos.append(("aviso", f"{url} — {e}"))
                                except anthropic.APIError as e:
                                    avisos.append(("aviso", f"{url} — error de la API de Claude: {e}"))
                            st.session_state.avisos = avisos
                            st.rerun()
                        else:
                            st.session_state.avisos = avisos
                            st.rerun()
                with por_texto:
                    st.caption("Para una fuente que la app no pudo leer desde su link.")
                    with st.form(f"manual_{iid}", clear_on_submit=True):
                        m_titulo = st.text_input("Título")
                        c1, c2 = st.columns([2, 1])
                        m_autor = c1.text_input("Autor(es)")
                        m_anio = c2.text_input("Año")
                        m_url = st.text_input("Link o datos de publicación (opcional)")
                        m_texto = st.text_area("Texto de la fuente", height=200)
                        if st.form_submit_button("Resumir texto"):
                            if len(m_texto.strip()) < fuentes.MIN_CARACTERES:
                                st.warning("Pega más texto de la fuente.")
                            elif presupuesto_ok():
                                doc = {"url": m_url.strip(), "titulo": m_titulo, "autor": m_autor,
                                       "fecha": m_anio, "texto": m_texto.strip()}
                                try:
                                    f = resumir_fuente(iid, doc, modelo, perfil_id)
                                    st.session_state.avisos = [("ok", f"Resumido: {f['autor'] or f['titulo']} ({f['anio']})")]
                                except (fuentes.ErrorFuente, anthropic.APIError) as e:
                                    st.session_state.avisos = [("aviso", f"No se pudo resumir: {e}")]
                                st.rerun()

            # Paso 2: síntesis (opcional, como referencia)
            titulo_paso("2. Síntesis", "Lista" if inv["sintesis"] else "Opcional", bool(inv["sintesis"]))
            st.caption("Úsala como guía para entender el tema. Lo ideal es que el texto final salga de tu borrador (paso 3).")
            lugar_sintesis = st.container()               # el texto va antes que las opciones para generarlo
            with st.expander("Volver a generar" if inv["sintesis"] else "Generar una síntesis", key=f"exp_sintesis_{iid}"):
                if not perfil:
                    st.info("Sin tarjeta de voz la síntesis sonará natural, pero no a ti.")
                palabras = st.slider("Extensión aproximada (palabras)", 300, 3000, 800, step=100)
                tipo_s = st.selectbox("Tipo de trabajo", prompts.TIPOS, key="tipo_sintesis")
                enfoque = st.text_input("Énfasis o estructura (opcional)",
                                        placeholder="Ej.: empezar por las causas, comparar enfoques")
                sintetizar = st.button("Sintetizar con mi voz", disabled=not fichas)
                if not fichas:
                    st.caption("Primero agrega al menos una fuente.")
            with lugar_sintesis:
                if sintetizar:
                    if presupuesto_ok():
                        uso = {}
                        msg = prompts.mensaje_sintesis(inv["consigna"], tarjeta_activa, tipo_s, palabras, enfoque, fichas)
                        try:
                            with st.container(border=True, key="lectura_sintesis_nueva"):
                                sintesis = st.write_stream(llamar(
                                    modelo, prompts.SISTEMA_SINTESIS, msg, "sintesis", uso))
                            registrar_uso(perfil_id, "sintesis", modelo, uso["in"], uso["out"],
                                          inv["consigna"] or inv["titulo"], sintesis, None, tipo_s)
                            st.caption(f"{uso['in'] + uso['out']:,} tokens · US$ {costo(modelo, uso['in'], uso['out']):.4f}")
                            if not sintesis.strip():
                                st.warning(AVISO_VACIO)
                            else:
                                actualizar_investigacion(iid, sintesis=sintesis)
                                if uso.get("cortado"):
                                    st.warning("La síntesis se cortó por largo. Baja la extensión o vuelve a generarla.")
                                bloque_copiar(sintesis)
                        except anthropic.APIError as e:
                            st.error(f"Error de la API de Claude: {e}")
                elif inv["sintesis"]:
                    with st.container(border=True, key="lectura_sintesis"):
                        st.markdown(inv["sintesis"])
                    bloque_copiar(inv["sintesis"])
                if sintetizar or inv["sintesis"]:
                    st.caption("Revisa que cada cita diga lo que la fuente realmente dice.")

        with escritorio:
            # Paso 3: borrador propio y pulido
            estado_borrador = "Pulido" if inv.get("pulido") else "En curso" if inv.get("borrador") else "Sin empezar"
            titulo_paso("3. Tu borrador", estado_borrador, bool(inv.get("pulido")))
            st.caption("Escribe con tus palabras a partir de las fichas. Puede estar desordenado, "
                       "con errores o en viñetas: la app lo pule sin cambiar tus ideas.")
            borrador = st.text_area("Tu borrador", value=inv.get("borrador") or "", key=f"borr_{iid}",
                                    height=420, label_visibility="collapsed",
                                    placeholder="Empieza aquí. Ej.: - la falta de sueño aumenta la ansiedad (Pérez 2021) ...")
            c1, c2 = st.columns(2)
            modo = c1.selectbox("Qué hacer con el borrador", list(prompts.MODOS_PULIDO), index=1, key=f"modo_{iid}")
            tipo_p = c2.selectbox("Tipo de trabajo", prompts.TIPOS, key=f"tipo_p_{iid}")
            fila = st.container(horizontal=True)
            if fila.button("Guardar borrador", key=f"save_b_{iid}"):
                actualizar_investigacion(iid, borrador=borrador)
                st.toast("Borrador guardado.")
            if fila.button("Pulir mi borrador", type="primary" if fichas or inv.get("borrador") else "secondary",
                           key=f"pulir_{iid}"):
                if len(borrador.strip()) < 40:
                    st.warning("Escribe un poco más antes de pulir.")
                elif len(borrador) > MAX_CARACTERES:
                    st.warning(f"El borrador es muy largo. Pule por secciones de hasta {MAX_CARACTERES:,} caracteres.")
                elif presupuesto_ok():
                    uso = {}
                    msg = prompts.mensaje_pulido(borrador, tarjeta_activa, tipo_p, modo, inv["consigna"], fichas)
                    try:
                        with st.container(border=True, key="lectura_pulido_nuevo"):
                            bruto = st.write_stream(llamar(modelo, prompts.SISTEMA_PULIDO, msg, "pulido", uso))
                        pulido, obs = prompts.separar_observaciones(bruto)
                        registrar_uso(perfil_id, "pulido", modelo, uso["in"], uso["out"], borrador, pulido, modo, tipo_p)
                        if not pulido:
                            actualizar_investigacion(iid, borrador=borrador)
                            st.session_state[f"aviso_pulido_{iid}"] = AVISO_VACIO
                        else:
                            actualizar_investigacion(iid, borrador=borrador, pulido=pulido,
                                                     pulido_base=borrador, observaciones=obs)
                            st.session_state.recien_pulido = True
                            if uso.get("cortado"):
                                st.session_state[f"aviso_pulido_{iid}"] = (
                                    "La respuesta se cortó por largo: puede faltar el final del texto o de las "
                                    "observaciones. Pule el borrador por secciones.")
                        st.rerun()
                    except anthropic.APIError as e:
                        st.error(f"Error de la API de Claude: {e}")

            if f"aviso_pulido_{iid}" in st.session_state:   # sobrevive al st.rerun() tras pulir
                st.warning(st.session_state.pop(f"aviso_pulido_{iid}"))
            if st.session_state.pop("recien_pulido", False):
                animar_entrada(["resultado"])
            if inv.get("pulido"):
                with st.container(key="resultado"):
                    st.markdown("#### Resultado")
                    r1, r2, r3 = st.tabs(["Texto pulido", "Ver cambios", "Para revisar"])
                    with r1:
                        with st.container(border=True, key="lectura_pulido"):
                            st.markdown(inv["pulido"])
                        bloque_copiar(inv["pulido"])
                    with r2:
                        st.caption("Tachado en granate: lo que se quitó. Subrayado en verde: lo que se agregó.")
                        with st.container(border=True, key="lectura_cambios"):
                            st.markdown(diff_html(inv.get("pulido_base") or "", inv["pulido"]), unsafe_allow_html=True)
                    with r3:
                        st.markdown(inv.get("observaciones") or "- Sin observaciones.")
                    if inv.get("pulido_base") and inv["pulido_base"] != borrador:
                        st.caption("Cambiaste el borrador después de pulirlo: vuelve a pulir para ver el resultado actualizado.")

# --- Reescribir
with t_rew:
    izq, der = st.columns(2, gap="large")
    with izq:
        texto = st.text_area("Tu borrador", height=380,
                             placeholder="Pega aquí el párrafo o la sección que quieres reescribir…")
        c1, c2 = st.columns(2)
        nivel = c1.selectbox("Cuánto cambiar", list(prompts.NIVELES), index=1)
        tipo = c2.selectbox("Tipo de trabajo", prompts.TIPOS)
        ir = st.button("Reescribir con mi voz", type="primary", width="stretch")
        st.caption("Conserva citas (Autor, año), cifras, referencias y términos técnicos. "
                   "Funciona mejor con borradores e ideas propias.")
    with der:
        st.markdown("#### Texto reescrito")
        if ir:
            if not texto.strip():
                st.warning("Pega primero tu borrador.")
            elif len(texto) > MAX_CARACTERES:
                st.warning(f"El texto es muy largo ({len(texto):,} caracteres). Divídelo en partes de hasta {MAX_CARACTERES:,}.")
            elif presupuesto_ok():
                uso = {}
                try:
                    with st.container(border=True, key="lectura_reescrito_nuevo"):
                        resultado = st.write_stream(llamar(
                            modelo, prompts.SISTEMA_REESCRITURA,
                            prompts.mensaje_reescritura(texto, tarjeta_activa, tipo, nivel), "reescritura", uso))
                    registrar_uso(perfil_id, "reescritura", modelo, uso["in"], uso["out"], texto, resultado, nivel, tipo)
                    if resultado.strip():
                        st.session_state.ultimo = resultado
                        st.session_state.ultimo_original = texto
                    else:
                        st.warning(AVISO_VACIO)
                    st.caption(f"{uso['in'] + uso['out']:,} tokens · US$ {costo(modelo, uso['in'], uso['out']):.4f}")
                    if resultado.strip() and uso.get("cortado"):
                        st.warning("El texto se cortó por largo. Reescribe la parte final por separado.")
                except anthropic.APIError as e:
                    st.error(f"Error de la API de Claude: {e}")
        elif st.session_state.get("ultimo"):
            with st.container(border=True, key="lectura_reescrito"):
                st.write(st.session_state.ultimo)
        else:
            st.info("Aquí aparecerá el texto con tu voz, junto a la vista de cambios.")
        if st.session_state.get("ultimo"):
            bloque_copiar(st.session_state.ultimo)
            if st.session_state.get("ultimo_original"):
                with st.expander("Ver cambios"), st.container(key="texto_cambios_reescrito"):
                    st.markdown(diff_html(st.session_state.ultimo_original, st.session_state.ultimo),
                                unsafe_allow_html=True)

# --- Tarjeta de voz
with t_card:
    opciones = ["+ Nueva tarjeta"] + nombres
    sel = st.selectbox("Editar", opciones, index=opciones.index(perfil["nombre"]) if perfil else 0)
    actual = next((p for p in lista if p["nombre"] == sel), None)
    izq, der = st.columns(2, gap="large")
    with izq:
        st.subheader("1. Tus textos", anchor=False)
        st.caption("Pega de 2 a 5 textos escritos por ti, sin ayuda de IA, separados con una línea `---`.")
        nombre = st.text_input("Nombre de la tarjeta", value=actual["nombre"] if actual else "")
        muestras = st.text_area("Tus textos de muestra", height=300, value=actual["muestras"] if actual else "")
        notas = st.text_input("Notas sobre tu estilo (opcional)", value=actual["notas"] if actual else "",
                              placeholder="Ej.: Psicología, APA 7, primera persona plural")
        # Se destaca un solo botón: generar mientras no haya tarjeta, guardar cuando ya la hay
        hay_tarjeta = bool(st.session_state.get(f"tarjeta_{sel}", actual["tarjeta"] if actual else ""))
        generar = st.button("Generar tarjeta con Claude", type="secondary" if hay_tarjeta else "primary")
    with der:
        st.subheader("2. Tu tarjeta", anchor=False)
        st.caption("Corrige lo que no te represente y guárdala.")
        if generar:
            if len(muestras.strip()) < 400:
                st.warning("Pega un poco más de texto (al menos un par de párrafos).")
            elif presupuesto_ok():
                uso = {}
                try:
                    with st.container(border=True, key="lectura_tarjeta_nueva"):
                        nueva = st.write_stream(llamar(
                            modelo, prompts.SISTEMA_TARJETA,
                            prompts.mensaje_tarjeta(muestras[:60_000], notas), "tarjeta", uso))
                    registrar_uso(actual["id"] if actual else None, "tarjeta", modelo, uso["in"], uso["out"])
                    if not nueva.strip():
                        st.session_state.aviso_tarjeta = AVISO_VACIO
                    else:
                        st.session_state[f"tarjeta_{sel}"] = nueva
                        if uso.get("cortado"):
                            st.session_state.aviso_tarjeta = "La tarjeta se cortó por largo: revisa el final o genérala otra vez."
                    st.rerun()
                except anthropic.APIError as e:
                    st.error(f"Error de la API de Claude: {e}")
        if "aviso_tarjeta" in st.session_state:        # sobrevive al st.rerun() tras generar
            st.warning(st.session_state.pop("aviso_tarjeta"))
        valor = st.session_state.get(f"tarjeta_{sel}", actual["tarjeta"] if actual else "")
        tarjeta = st.text_area("Tarjeta de voz (editable)", value=valor, height=460)
        if st.button("Guardar tarjeta", type="primary" if hay_tarjeta else "secondary"):
            if not nombre.strip():
                st.warning("Ponle un nombre a la tarjeta.")
            elif not actual and nombre.strip() in nombres:
                st.warning("Ya existe una tarjeta con ese nombre.")
            else:
                guardar_perfil(actual["id"] if actual else None, nombre.strip(), tarjeta, muestras, notas)
                st.session_state.pop(f"tarjeta_{sel}", None)
                st.success("Tarjeta guardada.")
                st.rerun()

# --- Historial
with t_hist:
    filas = (db().table("usos").select("creado,tipo_uso,tipo_trabajo,texto_original,texto_resultado,costo_usd")
             .in_("tipo_uso", ["reescritura", "sintesis", "pulido"]).order("creado", desc=True).limit(30).execute().data)
    if not filas:
        st.info("Todavía no hay nada aquí. Tus síntesis, borradores pulidos y reescrituras se guardan solos al generarlos.")
    lista_historial = st.container(key="historial", gap=None) if filas else None
    for n, f in enumerate(filas):
        fecha = pd.to_datetime(f["creado"]).tz_convert("America/Lima").strftime("%d/%m/%Y %H:%M")
        etiqueta = {"sintesis": "Síntesis", "pulido": "Borrador pulido"}.get(f["tipo_uso"], "Reescritura")
        detalle = " · ".join(filter(None, [fecha, f["tipo_trabajo"], recorte(f["texto_original"] or "", 60)]))
        with lista_historial.expander(f"**{etiqueta}** · {detalle}"):
            a, b = st.container(key=f"texto_historial_{n}").columns(2)
            a.markdown("**Consigna**" if f["tipo_uso"] == "sintesis" else "**Original**")
            a.write(f["texto_original"])
            b.markdown("**Resultado**")
            b.markdown(f["texto_resultado"])
            st.caption(f"US$ {float(f['costo_usd']):.4f}")

# --- Uso y costos
with t_uso:
    gastado = gasto_del_mes()
    with st.container(key="panel_gasto"):
        st.metric("Gasto de este mes", f"US$ {gastado:.2f} de {LIMITE_MENSUAL:.2f}")
        st.progress(min(gastado / LIMITE_MENSUAL, 1.0) if LIMITE_MENSUAL else 0.0)
        if gastado < LIMITE_MENSUAL:
            st.caption(f"Quedan US$ {LIMITE_MENSUAL - gastado:.2f}. Al llegar al límite, la app deja de "
                       "llamar a Claude hasta el mes siguiente.")
        else:
            st.caption("Se alcanzó el límite: la app no llamará a Claude hasta el mes siguiente. "
                       "Se puede subir en los secrets con LIMITE_MENSUAL_USD.")
    datos = db().table("usos").select("creado,tipo_uso,modelo,tokens_entrada,tokens_salida,costo_usd").execute().data
    if not datos:
        st.info("Aún no hay consumo registrado. Aquí verás cuánto cuesta cada tipo de uso.")
    else:
        df = pd.DataFrame(datos)
        # ISO8601: PostgreSQL omite los microsegundos cuando son cero y los formatos llegan mezclados
        df["creado"] = pd.to_datetime(df["creado"], format="ISO8601").dt.tz_convert("America/Lima")
        df["mes"] = df["creado"].dt.strftime("%Y-%m")
        df["costo_usd"] = df["costo_usd"].astype(float)
        mes = df[df["mes"] == datetime.now().strftime("%Y-%m")]
        st.subheader("Este mes", anchor=False)
        tipos_uso = {"resumen": "Fuentes resumidas", "sintesis": "Síntesis",
                     "pulido": "Borradores pulidos", "reescritura": "Reescrituras"}
        for columna, (clave_uso, nombre_uso) in zip(st.container(key="conteos").columns(4), tipos_uso.items()):
            columna.metric(nombre_uso, int((mes["tipo_uso"] == clave_uso).sum()))
        st.subheader("Gasto por mes (US$)", anchor=False)
        por_mes = df.pivot_table(index="mes", columns="tipo_uso", values="costo_usd", aggfunc="sum").fillna(0)
        nombres_uso = {**tipos_uso, "tarjeta": "Tarjetas de voz"}
        por_mes = por_mes.rename(columns=nombres_uso)
        # Altair y no st.bar_chart: la leyenda va en dos columnas para que quepa en el celular, y el
        # dominio fijo hace que cada tipo conserve su color aunque un mes no lo tenga.
        largo = por_mes.rename_axis("Mes").reset_index().melt("Mes", var_name="Tipo", value_name="US$")
        st.altair_chart(alt.Chart(largo[largo["US$"] > 0]).mark_bar(size=48, stroke="#FFFDF8", strokeWidth=2).encode(
            x=alt.X("Mes:N", title=None, axis=alt.Axis(labelAngle=0)),
            y=alt.Y("US$:Q", title=None),
            color=alt.Color("Tipo:N", title=None, scale=alt.Scale(domain=sorted(nombres_uso.values())),
                            legend=alt.Legend(orient="bottom", columns=2)),
            tooltip=["Mes", "Tipo", alt.Tooltip("US$:Q", format=".3f")],
        ))
        with st.expander("Ver los números"):
            st.dataframe(por_mes.rename_axis("Mes").style.format("{:.3f}"))
        st.caption("Calculado con los precios del diccionario MODELOS en app.py. "
                   "El cobro real lo ves en platform.claude.com.")
