"""Extrae el texto y los metadatos de un link (página web o PDF)."""

import io
import json

import requests
import trafilatura
from pypdf import PdfReader

UA = ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
      "(KHTML, like Gecko) Chrome/130.0 Safari/537.36")
MAX_BYTES = 20 * 1024 * 1024      # 20 MB
MAX_PAGINAS_PDF = 80
MIN_CARACTERES = 300
# Páginas de control antibots (Anubis, Cloudflare…): responden 200 con texto propio y,
# sin esto, se resumirían como si fueran el artículo.
TITULOS_ANTIBOTS = ("making sure you're not a bot", "just a moment", "attention required",
                    "verifying you are human", "un momento")


AVISO_BLOQUEO = ("El sitio bloquea la lectura automática. Abre el link en tu navegador, "
                 "copia el texto y pégalo en «Pegar texto».")


class ErrorFuente(Exception):
    """Error con un mensaje en español, listo para mostrar."""


def extraer(url: str, timeout: int = 25) -> dict:
    """Devuelve {url, titulo, autor, fecha, texto}. Lanza ErrorFuente si no se puede."""
    url = url.strip()
    if not url.lower().startswith(("http://", "https://")):
        raise ErrorFuente("El link debe empezar con http:// o https://")
    try:
        r = requests.get(url, headers={"User-Agent": UA}, timeout=timeout, stream=True)
        r.raise_for_status()
        contenido = r.raw.read(MAX_BYTES + 1, decode_content=True)
    except requests.HTTPError as e:
        codigo = e.response.status_code
        if codigo in (401, 403, 429):
            raise ErrorFuente(AVISO_BLOQUEO) from e
        if codigo in (404, 410):
            raise ErrorFuente("La página no existe o cambió de dirección. Revisa el link.") from e
        raise ErrorFuente(f"El sitio respondió con un error ({codigo}). Intenta más tarde o "
                          "pega el texto a mano.") from e
    except requests.RequestException as e:
        raise ErrorFuente(f"No se pudo abrir el link ({type(e).__name__}).") from e
    if len(contenido) > MAX_BYTES:
        raise ErrorFuente("El archivo pesa más de 20 MB.")

    tipo = r.headers.get("content-type", "").lower()
    if "pdf" in tipo or url.lower().split("?")[0].endswith(".pdf") or contenido[:4] == b"%PDF":
        doc = _pdf(contenido)
    else:
        doc = html_a_doc(contenido.decode(r.encoding or "utf-8", errors="replace"), url)
        # El largo evita rechazar un artículo real que se titule parecido.
        titulo = doc["titulo"].lower().replace("’", "'")
        if len(doc["texto"]) < 3000 and titulo.startswith(TITULOS_ANTIBOTS):
            raise ErrorFuente(AVISO_BLOQUEO)
    doc["url"] = url
    if len(doc["texto"]) < MIN_CARACTERES:
        raise ErrorFuente("No se encontró texto suficiente (¿muro de pago, página que exige "
                          "iniciar sesión o PDF escaneado?). Pega el texto a mano.")
    return doc


def html_a_doc(html: str, url: str = "") -> dict:
    datos = trafilatura.extract(html, url=url or None, output_format="json",
                                with_metadata=True, include_comments=False, favor_precision=True)
    if not datos:
        return {"titulo": "", "autor": "", "fecha": "", "texto": ""}
    d = json.loads(datos)
    return {"titulo": d.get("title") or "", "autor": d.get("author") or "",
            "fecha": d.get("date") or "", "texto": d.get("text") or ""}


def _pdf(contenido: bytes) -> dict:
    try:
        lector = PdfReader(io.BytesIO(contenido))
        paginas = [p.extract_text() or "" for p in lector.pages[:MAX_PAGINAS_PDF]]
        meta = lector.metadata or {}
    except Exception as e:  # pypdf lanza varios tipos
        raise ErrorFuente("No se pudo leer el PDF.") from e
    return {"titulo": str(meta.get("/Title") or ""), "autor": str(meta.get("/Author") or ""),
            "fecha": "", "texto": "\n".join(paginas).strip()}
