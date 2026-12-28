# Mi voz académica

App para investigar con fuentes y escribir textos académicos con la voz de su autora. Usa **tu** API key de Claude (pagas tú, por uso), guarda todo en **Supabase** (PostgreSQL gratis) y se publica gratis en **Streamlit Community Cloud**.

## Qué hace

**Flujo principal: Investigar**
1. Creas una investigación con la consigna del trabajo.
2. Pegas **links** (artículos, páginas, PDFs), uno por línea. La app lee cada uno y Claude arma una **ficha-resumen** con la idea principal, los puntos clave, los datos, la postura y la **referencia APA 7**. Si un link no se puede leer (muro de pago, login, PDF escaneado), pegas el texto a mano.
3. **Síntesis de las fuentes (opcional):** todas las fichas se condensan en un texto de referencia organizado por ideas, con citas (Autor, año) y referencias. Sirve para entender el tema.
4. **Tu borrador:** ella escribe con sus palabras (aunque sea desordenado o en viñetas) y elige qué hacer:
   - *Corregir:* solo ortografía, gramática y puntuación.
   - *Pulir:* además claridad y fluidez, sin tocar sus ideas ni su orden.
   - *Desarrollar mis notas:* convierte sus viñetas en párrafos usando solo sus ideas.

   El resultado se ve en tres pestañas: el **texto pulido**, **ver cambios** (lo quitado tachado en granate, lo agregado subrayado en verde) y **para revisar** (citas que faltan, citas que no coinciden con ninguna ficha, afirmaciones sin respaldo).

**Además**
- **Tarjeta de voz:** a partir de textos de muestra, Claude describe cómo escribe ella. Se guarda en la BD, es editable y puede haber varias. La voz y el modelo en uso se eligen en el menú de arriba a la derecha.
- **Reescribir:** pega cualquier texto suelto, elige nivel de cambio y tipo de trabajo, y sale con su voz. Conserva citas, cifras y términos técnicos, y muestra los cambios.
- **Historial:** las últimas 30 síntesis, borradores pulidos y reescrituras.
- **Uso y costos:** tokens y dólares por mes. Tiene un **tope mensual** (`LIMITE_MENSUAL_USD`): al llegar a él, la app deja de llamar a la API.
- **Acceso con contraseña.**

```
Navegador ─► Streamlit Cloud (app.py) ─► API de Claude   (tu API key, en secrets)
                     │
                     ├──────────────────► Supabase        (perfiles, investigaciones, fuentes, usos)
                     └──────────────────► Links / PDFs    (requests + trafilatura + pypdf)
```

## Archivos

| Archivo | Para qué |
|---|---|
| `app.py` | La app (interfaz, llamadas a Claude y a la BD) |
| `fuentes.py` | Lee links: extrae texto y metadatos de páginas web y PDFs |
| `prompts.py` | Los prompts (resumen, síntesis, pulido, reescritura, tarjeta); edítalos para ajustar el estilo |
| `schema.sql` | Tablas de la BD; se ejecuta una vez en Supabase |
| `migracion_001_investigacion.sql` | Solo si creaste la BD antes de la pestaña Investigar |
| `migracion_002_borrador.sql` | Solo si creaste la BD antes del modo «Tu borrador» (córrela después de la 001) |
| `tests/smoke_test.py` | Prueba todo el flujo sin gastar tokens (`python tests/smoke_test.py`) |
| `tests/demo_local.py` | Demo en tu PC, sin claves ni gasto |
| `requirements.txt` | Dependencias |
| `estilos.css` y `.streamlit/config.toml` | El diseño de la app |
| `.streamlit/secrets.toml.example` | Plantilla de claves |
| `DISENO.md` | Guía visual: colores, letras, animaciones |
| `CLAUDE.md` | Contexto y hoja de ruta para Claude Code |

## Puesta en marcha (unos 20 minutos)

### 1. API key de Claude
1. Entra a **platform.claude.com** (la consola de Claude) y crea tu cuenta.
2. *Billing*: agrega una tarjeta y carga saldo (con US$ 5 alcanza para muchísimas reescrituras).
3. *Spend limits*: pon un límite de gasto mensual. Es una segunda barrera además del tope de la app.
4. *API keys* → **Create key** (si ofrece otras formas de conectar, elige *Somewhere else*). En *Scope* elige un solo workspace, no *Organization*. En *Expires* fíjate cuánto dura: no se puede cambiar después, y al vencer la app deja de funcionar hasta que pongas otra. Cópiala (empieza con `sk-ant-`): solo se muestra una vez.

### 2. Base de datos en Supabase
1. Entra a **supabase.com** → *New project* (plan Free). En *Region* deja *Americas*: quien consulta la base es el servidor de Streamlit, que está en Estados Unidos. Deja activada la *Data API*, que es la que usa la app; no hace falta exponer las tablas nuevas automáticamente, porque `schema.sql` da los permisos necesarios.
2. Abre **SQL Editor** → *New query*, pega el contenido de `schema.sql` y dale **Run**.
3. Copia la **Project URL** (botón **Connect**, arriba; es `https://….supabase.co`, sin nada detrás) y una clave **secreta** (**Settings → API Keys**, empieza con `sb_secret_`). La antigua `service_role` todavía sirve, pero Supabase la retira a inicios de 2027. No uses la *publishable* ni la `anon`: no pueden leer las tablas, y así debe quedar.

> Los proyectos gratis de Supabase se pausan tras una semana sin uso. Si pasa, entra al panel y dale *Restore*.

### 3. Probar en tu PC (opcional, recomendado)
```bash
python -m venv .venv
source .venv/bin/activate        # Windows: .venv\Scripts\activate
pip install -r requirements.txt
cp .streamlit/secrets.toml.example .streamlit/secrets.toml   # y rellénalo
streamlit run app.py
```

Para ver la app sin claves ni gasto, con respuestas de ejemplo:

```bash
streamlit run tests/demo_local.py --server.address localhost
```

La contraseña de la demo está en ese archivo. Los datos se borran al cerrarla.

### 4. Publicar
1. Sube la carpeta a un repositorio de **GitHub** (privado está bien). Revisa que `secrets.toml` **no** se suba; el `.gitignore` ya lo excluye.
2. Entra a **share.streamlit.io** → *Create app* → elige el repo, la rama `main` y `app.py`.
3. En *Advanced settings → Secrets* pega el contenido de tu `secrets.toml`.
4. *Deploy*. Te da un link `https://<nombre>.streamlit.app`.

### 5. Compartir
Pásale a tu novia el link y la `APP_PASSWORD`. En la app ella crea su tarjeta de voz y ya puede reescribir.

## Costos

Precios de la API a diciembre de 2026, en USD por millón de tokens:

| Modelo | Entrada | Salida |
|---|---|---|
| Sonnet 5.5 (por defecto) | 2.00 | 10.00 |
| Haiku 5.5 (prompts ≤100k tokens) | 0.10 | 0.50 |

Referencias aproximadas con Sonnet 5.5: resumir un artículo de 10 páginas cuesta unos 2–4 centavos; una síntesis de 800 palabras a partir de 6 fichas, unos 2 centavos; una reescritura de 3 páginas, unos pocos centavos. Con Haiku 5.5 todo cuesta unas 20 veces menos. Truco: resume las fuentes con Haiku y haz la síntesis con Sonnet. Si los precios cambian, actualiza el diccionario `MODELOS` en `app.py`. El cobro real siempre está en la Console.

## Seguridad: lo importante

- La API key y la clave de Supabase **solo** van en los secrets, nunca en el código ni en GitHub.
- Si crees que una clave se filtró, **revócala** en la Console o en Supabase, genera otra y actualiza los secrets.
- Usa una contraseña de app larga. Cualquiera con el link y la contraseña gasta tu saldo.
- La app descarga los links desde el servidor de Streamlit. Algunos sitios bloquean ese acceso; para esos está la opción de pegar el texto.
- La síntesis es un **borrador**: conviene revisar que cada cita diga lo que la fuente dice (cada ficha tiene el botón «Abrir fuente»).
- La BD guarda los textos que se reescriben (historial). Si ella prefiere que no, quita `texto_original` y `texto_resultado` de `registrar_uso` en `app.py`.

## Lo que sigue

Las tareas pendientes y las ideas (subir archivos, exportar a Word, verificar citas y otras) están en la hoja de ruta de `CLAUDE.md`.
