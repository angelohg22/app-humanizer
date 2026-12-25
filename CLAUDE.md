# CLAUDE.md — Mi voz académica

Contexto para Claude Code. Responde y comenta el código en **español**.

## Al empezar cada sesión

1. Lee este archivo completo y revisa `git status` / `git log --oneline -5` para ver dónde quedó el trabajo. Si la carpeta todavía no es un repo, propón `git init` y un primer commit antes de tocar nada.
2. Mira la sección **Estado** y la **Hoja de ruta**: la siguiente tarea es la primera casilla sin marcar, salvo que Angelo pida otra.
3. Antes de cambiar código, di en dos o tres líneas qué vas a hacer y en qué archivos.

## Qué es

App web para trabajos académicos en español de la novia de Angelo (el dueño del proyecto). Flujo principal: **(1)** resumir fuentes a partir de links o textos pegados, una ficha por fuente con referencia APA 7; **(2)** opcionalmente, una síntesis de referencia de todas las fichas; **(3)** la autora escribe **su propio borrador** y la app lo corrige, lo pule o desarrolla sus notas sin cambiar sus ideas, mostrando los cambios y señalando citas por revisar. La voz se define con una **tarjeta de voz** generada de sus propios textos. La usa ella con frecuencia; Angelo paga el consumo con **su** API key de Anthropic (pago por uso, independiente de su suscripción de Claude).

Objetivo de producto: ayudarla a procesar fuentes y a mejorar lo que ella escribe, siempre trazable a las fuentes (citas verificables, sin datos inventados). El centro es su borrador: la app pule, no reemplaza. No agregar funciones pensadas para evadir detectores de IA.

## Stack

- **Streamlit** (UI, un solo `app.py`), desplegado en Streamlit Community Cloud desde un repo de GitHub.
- **API de Claude** (`anthropic` SDK, streaming con `client.messages.stream`).
  - `claude-sonnet-5-5` por defecto (US$ 2 / 10 por MTok de entrada/salida).
  - `claude-haiku-5-5` opción barata (US$ 0.10 / 0.50 por MTok, prompts ≤100k).
  - Precios en el dict `MODELOS` de `app.py`; verificar en https://platform.claude.com/docs/en/about-claude/pricing antes de cambiarlos.
- **Supabase** (PostgreSQL) con el cliente `supabase-py`, usando la clave **service_role** desde los secrets. RLS activado **sin políticas** en todas las tablas: la clave anon no debe poder leer nada. Mantener así.
- Lectura de links: `requests` + `trafilatura` (HTML → texto y metadatos, salida JSON) y `pypdf` (PDF, hasta 80 páginas, 20 MB máx.).
- Python 3.11+, `pandas` para la pestaña de costos.

## Archivos

| Archivo | Rol |
|---|---|
| `app.py` | Login, clientes (cacheados con `st.cache_resource`), acceso a BD, llamadas a Claude, 5 pestañas |
| `fuentes.py` | `extraer(url)` → `{url, titulo, autor, fecha, texto}`; lanza `ErrorFuente` con mensaje en español |
| `prompts.py` | Prompts de sistema y constructores de mensajes: `SISTEMA_RESUMEN` (devuelve JSON), `SISTEMA_SINTESIS`, `SISTEMA_PULIDO` + `MODOS_PULIDO` (responde texto, luego `===OBSERVACIONES===` y viñetas; `separar_observaciones()` lo divide), `SISTEMA_REESCRITURA`, `SISTEMA_TARJETA`, `NIVELES`, `TIPOS` |
| `schema.sql` | Tablas `perfiles`, `investigaciones` (consigna + última síntesis), `fuentes` (ficha + texto extraído, `on delete cascade`) y `usos` (historial, tokens, costo; `tipo_uso` ∈ reescritura, tarjeta, resumen, sintesis, pulido). `investigaciones` también guarda `borrador`, `pulido`, `pulido_base` (el borrador tal como estaba al pulirlo, para la vista de cambios) y `observaciones` |
| `migracion_001_investigacion.sql` | Agrega investigaciones y fuentes a una BD de la primera versión |
| `migracion_002_borrador.sql` | Agrega `borrador`, `pulido`, `pulido_base`, `observaciones` y el tipo de uso `pulido` |
| `tests/smoke_test.py` | Prueba de humo con Supabase y Claude simulados |
| `tests/demo_local.py` | Demo en localhost sin claves: carga el `app.py` real con Supabase (en memoria) y Claude simulados; la lectura de links es real |
| `.streamlit/secrets.toml.example` | Claves necesarias: `ANTHROPIC_API_KEY`, `SUPABASE_URL`, `SUPABASE_KEY`, `APP_PASSWORD`, `LIMITE_MENSUAL_USD` |
| `.streamlit/config.toml` | Tema único, solo claro, al estilo Opennote, y `toolbarMode = "minimal"` (sin menú ni botón «Deploy»). No agregar `[theme.light]` ni `[theme.dark]`: con más de un tema, Streamlit vuelve a mostrar el selector. La app requiere Streamlit 1.69+ |
| `estilos.css` | Lo que el tema no cubre: pestañas de texto con subrayado, botones, listas de fichas e historial, columnas de Investigar, papel rayado del borrador, panel violeta, dibujos (SVG como fondo), animaciones y accesibilidad. Claves: `lectura_…` (texto largo en tarjeta con borde), `texto_…` (texto largo dentro de otra celda) y `panel_…` (panel violeta). Se inyecta con `st.html`, que descarta la hoja si contiene `<`: los SVG van codificados con `%3C`. Probado con Streamlit 1.69 |
| `OpenNote Style/` | Guía de estilo de referencia (`DESIGN.md` y tokens), bajada de styles.refero.design. La app no la carga |
| `README.md` | Guía de puesta en marcha para humanos |

## Cómo funciona

1. Login con `APP_PASSWORD` (comparación con `hmac.compare_digest`).
   - No hay barra lateral: la tarjeta de voz y el modelo se eligen en el menú de la cabecera (`st.popover`, claves `sel_voz` y `sel_modelo`), cuyo botón muestra lo que está en uso. El gasto del mes está en Uso y costos.
2. **Investigar** (pestaña principal). Es una mesa de trabajo de dos columnas: fuentes y síntesis a la izquierda, su borrador a la derecha; en pantallas de hasta 960 px se apilan en orden 1, 2, 3. Los formularios de links y de síntesis se pliegan cuando ya hay fichas:
   - Crear investigación (título único + consigna). Tras crearla se selecciona con `st.session_state.ir_a_inv` → `sel_inv` antes de dibujar el selectbox.
   - Links (uno por línea, se ignoran duplicados y los ya resumidos) → `fuentes.extraer` → `resumir_fuente()` → `llamar_json()` con `SISTEMA_RESUMEN` → fila en `fuentes`. Fallback: formulario para pegar texto a mano. Los avisos sobreviven al `st.rerun()` vía `st.session_state.avisos`.
   - Síntesis (opcional): `mensaje_sintesis()` con consigna, tarjeta activa, tipo, extensión, énfasis y todas las fichas → streaming → se guarda en `investigaciones.sintesis` y en `usos`.
   - Tu borrador: texto de la autora + modo (corregir / pulir / desarrollar notas) + fichas (solo para revisar citas) → `mensaje_pulido()` → streaming → se separan texto y observaciones → se guardan y se hace `st.rerun()`. El resultado se muestra en pestañas: texto pulido, ver cambios (`diff_html()`, difflib a nivel de palabra, contenido escapado con `html.escape`) y para revisar.
3. **Tarjeta de voz**: la autora pega 2–5 textos propios → Claude genera la tarjeta con secciones fijas (`SISTEMA_TARJETA`) → editable → se guarda en `perfiles`. Puede haber varias; se elige en el menú de ajustes, arriba a la derecha.
4. **Reescribir**: borrador + nivel (ligero/medio/profundo) + tipo de trabajo → `SISTEMA_REESCRITURA` + tarjeta → streaming con `st.write_stream`. Cada llamada se registra en `usos` con tokens y costo.
5. **Tope mensual**: `presupuesto_ok()` suma `usos.costo_usd` del mes y bloquea las llamadas al llegar a `LIMITE_MENSUAL_USD`.
6. **Límites por llamada**: el dict `LIMITES` de `app.py` fija `max_tokens` y esfuerzo (`output_config.effort`) por tipo de uso. El razonamiento de los modelos 5.5 cuenta dentro de `max_tokens`: no ajustar el tope solo al largo del texto final. Si una respuesta se corta, se avisa; si llega vacía, se registra el uso pero no se pisa lo guardado.
7. **Historial** (últimas 30 síntesis, borradores pulidos y reescrituras) y **Uso y costos** (gasto del mes frente al límite, conteos y gráfico por mes, hora de Lima).

## Reglas que no se rompen

- El pulido **no agrega ideas, argumentos, datos ni fuentes**: solo mejora la forma de lo que ella escribió. Las citas faltantes se **sugieren** en observaciones, no se insertan solas.
- Todo texto que venga de usuarios o de Claude y se muestre con `unsafe_allow_html=True` debe pasar por `html.escape`.
- La síntesis usa **solo** las fichas: nada de datos, autores o fuentes externas; cada afirmación lleva (Autor, año); termina con Referencias APA 7. Si las fuentes no cubren la consigna, lo dice en vez de rellenar.
- La reescritura **conserva** significado, datos, cifras, nombres, términos técnicos, citas textuales y referencias (Autor, año); no agrega ni quita contenido. Cualquier cambio de prompts debe respetarlo.
- Secretos **solo** en `st.secrets` / `.streamlit/secrets.toml` (en `.gitignore`). Nunca en código, logs, la UI ni commits.
- Todo llamado a la API pasa por `presupuesto_ok()` y se registra con `registrar_uso()`. No añadir llamadas que se salten esto.
- No hardcodear datos de prueba en la BD de producción.

## Correr y probar

```bash
python -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt
cp .streamlit/secrets.toml.example .streamlit/secrets.toml   # rellenar
streamlit run app.py
```

Ver la app en el navegador sin claves ni gasto: `streamlit run tests/demo_local.py --server.address localhost` (la contraseña está en ese archivo).

Pruebas sin gastar tokens: `python tests/smoke_test.py`. Usa `streamlit.testing.v1.AppTest` con `supabase.create_client`, `anthropic.Anthropic` y `fuentes.extraer` reemplazados por dobles (fakes) antes de cargar la app, y `at.secrets[...]` con valores falsos. Al tocar la UI, busca widgets por `label` o `key`, no por índice (el orden de pestañas cambia). Antes de dar algo por terminado: `python -m py_compile *.py` y la prueba de humo; si se migra a pytest, conservar el patrón de fakes.

## Estado (dic. 2026)

- [x] App funcional con tarjetas de voz, reescritura, historial, costos y tope mensual.
- [x] Flujo Investigar: resúmenes de links/PDFs/texto pegado + síntesis con voz y citas APA.
- [x] Modo «Tu borrador»: corregir / pulir / desarrollar notas, vista de cambios y observaciones de citas. Vista de cambios también en Reescribir.
- [x] Probada con APIs simuladas (login, crear investigación, resumir, síntesis, pulir borrador, vista de cambios, quitar fuente, reescritura, costos).
- [ ] Puesta en marcha real (ver **Paso 0** de la hoja de ruta).

Tamaño actual: `app.py` ~670 líneas.

## Hoja de ruta

Trabajar **una tarea a la vez**, en orden: Paso 0 → Nivel 1 → Nivel 2. Al terminar cada una: `python -m py_compile *.py`, `python tests/smoke_test.py`, marcar la casilla aquí y sugerir un commit. Si una tarea cambia la arquitectura o el flujo, actualizar también las secciones de arriba.

### Paso 0 — Puesta en marcha real (meta: una hora)

Algunas tareas las hace Angelo en el navegador; Claude Code lo guía paso a paso y verifica lo que se puede verificar desde la terminal. Nunca pedir que pegue claves en el chat: van directo en `.streamlit/secrets.toml`.

- [x] **0.1 Repo:** repo privado en GitHub, `.gitignore` verificado (excluye `secrets.toml`), primer commit.
- [x] **0.2 Entorno local:** crear `.venv`, `pip install -r requirements.txt`, correr `python tests/smoke_test.py`. _(Verificado en la PC de Angelo con Python 3.14.)_
- [ ] **0.3 Claves (Angelo):** API key en console.anthropic.com con límite de gasto mensual; proyecto en Supabase; correr `schema.sql` en el SQL Editor; copiar la plantilla a `.streamlit/secrets.toml` y rellenarla.
- [ ] **0.4 Prueba real con Haiku** (barato): `streamlit run app.py`, crear una tarjeta de voz, una investigación con 2–3 links reales (incluir un PDF), una síntesis y un borrador pulido en cada modo. Anotar aquí qué links fallaron y qué ajustes de prompts hacen falta.
- [ ] **0.5 Desplegar:** repo privado en GitHub, app en share.streamlit.io, pegar los secrets en *Advanced settings*, probar el link desde el celular y pasárselo a ella con la contraseña.

### Nivel 1 — Diseño pulido en Streamlit (meta: una tarde)

Dirección visual (decidida por Angelo el 25 de diciembre de 2026): **estilo Opennote**, un cuaderno de papel marfil, según `OpenNote Style/DESIGN.md`. Reemplaza al estilo Apple anterior. **Solo modo claro**: ella no usa el oscuro. Reglas:

- Fondo y celdas marfil `#fffdf8`, nunca blanco puro. Se separa con líneas de 1px (`#e5e5e5`; controles `#d1d1d1`), sin sombras. Radio único de 10px.
- Títulos en serif (Iowan Old Style en equipos Apple, Source Serif en los demás), peso 400, nunca en negrita. Todo lo demás en letra sans, también los textos largos.
- Sepia `#512906` es el único color de botón lleno, y hay un solo botón lleno por pantalla: en Investigar lo es «Pulir mi borrador», y «Resumir links» mientras no haya fichas ni borrador guardado. En Tarjeta de voz, «Generar» si aún no hay tarjeta y «Guardar» si ya la hay. Los demás botones llevan solo contorno.
- Un solo panel violeta `#242d64` por pantalla: el gasto en Uso y costos, y la bienvenida cuando no hay investigaciones.
- Amarillo `#ffc934` solo detrás de dibujos. Avisos con tintes claros de las tintas. En la vista de cambios, granate tachado es lo quitado y verde subrayado lo agregado.
- El borrador de Investigar se escribe sobre papel rayado. Dibujos de línea en la entrada, en la bienvenida y al margen en pantallas de 1480 px o más.
- Dos desvíos de la guía a propósito: el gris de texto es `#6b6b6b` (el `#8c8c8c` original da 3.3:1) y el gráfico usa versiones más claras de las tintas, porque las originales no se distinguen entre sí.
- Contraste de texto de 4.5:1 o más; nada se comunica solo con color. Debe verse bien en un celular.
- Animaciones sutiles, solo con CSS y de 0.25 s o menos (los dos dibujos de bienvenida, hasta 0.7 s): el botón cede al pulsarlo, el menú de voz baja desde su botón, y entran con suavidad las fichas nuevas, el resultado recién pulido y los avisos. No se animan pestañas, texto en streaming, borrador ni gráficos. Con «movimiento reducido» en el sistema, lo nuevo solo aparece, sin moverse.
- Para animar algo recién creado, usar `animar_entrada(claves)` de `app.py`. No cambiar la `key` del bloque para eso: Streamlit lo rehace y se pierden la pestaña o la ficha abiertas. Tampoco poner una animación fija en contenido de una pestaña: se repetiría cada vez que ella vuelve.

- [x] **1.1 Tema:** `.streamlit/config.toml` con el tema claro, letras, radios de borde y colores del gráfico.
- [x] **1.2 CSS propio:** un archivo `estilos.css` inyectado con `st.html(ruta)`, limitado a lo que el tema no cubre: tarjetas, tipografía de lectura, espaciados. Usar selectores estables (`data-testid` y las clases `st-key-…` de los `key=`) y evitar clases internas generadas por Streamlit, que cambian entre versiones.
- [x] **1.3 Fichas** (como lista agrupada desplegable): autor (año) y título bien jerarquizados, resumen legible, referencia APA en letra más pequeña, acciones (abrir fuente, quitar) discretas.
- [x] **1.4 Pasos visibles en Investigar:** "1. Fuentes", "2. Síntesis (opcional)" y "3. Tu borrador", con un indicador de estado (cuántas fichas hay, si hay síntesis, si el borrador ya está pulido). El paso 3 es el protagonista.
- [ ] **1.5 Estados vacíos y mensajes:** cada pantalla sin datos explica qué hacer; los errores dicen qué pasó y cómo seguir, en español sencillo.
- [x] **1.6 Pantalla de login** con el nombre de la app y una línea de bienvenida.

Restricción: en el nivel 1 **no se toca la lógica** (BD, prompts, llamadas a Claude). Solo presentación.

### Nivel 2 — Experiencia más guiada (meta: un fin de semana)

- [ ] **2.1 Lectura con MarkItDown** en `fuentes.py`: trafilatura para páginas web (artículo limpio + autor + fecha); MarkItDown (`markitdown[pdf,docx,pptx]`) para PDF, Word y PowerPoint y como respaldo si trafilatura falla. Mantener la salida `{url, titulo, autor, fecha, texto}` y `ErrorFuente`. Probar con fakes.
- [ ] **2.2 Subir archivos** en Investigar con `st.file_uploader` (varios a la vez, PDF/DOCX/PPTX), leídos con `MarkItDown().convert_stream()` sin escribir en disco.
- [ ] **2.3 Exportar a .docx** el borrador pulido (y la síntesis) con `python-docx` y `st.download_button`, con referencias en sangría francesa.
- [x] **2.4 Vista de cambios** (`diff_html()`): hecha en «Tu borrador» y en Reescribir.
- [ ] **2.4b Guardado automático del borrador** mientras ella escribe (hoy se guarda con un botón o al pulir).
- [ ] **2.5 Revisión en celular:** ancho angosto, columnas que se apilan, botones fáciles de tocar.
- [ ] **2.6 (Opcional) Asistente paso a paso** en Investigar en lugar de una sola página larga, guardando el paso actual en `st.session_state`.

### Después

- [ ] **Verificar citas:** para cada (Autor, año) de la síntesis, comprobar contra `fuentes.texto` y marcar las dudosas.
- [ ] **Subir .docx y devolverlo reescrito** conservando el formato (párrafo por párrafo; no tocar tablas, referencias ni citas en bloque).
- [ ] **Prompt caching** del sistema + tarjeta de voz (`cache_control`) para abaratar textos largos.
- [ ] **Separar `app.py` en módulos** (`db.py`, `llm.py`, `ui/`), ya pasa de 400 líneas, y migrar las pruebas a pytest conservando los fakes.
- [ ] Usuarios separados con Supabase Auth, solo si más personas la usan.

### Nivel 3 — Interfaz a medida (decidir después de ~1 mes de uso real)

Rehacer el frontend en Next.js/React con la lógica de Python como API (FastAPI) y la misma Supabase. Solo si Streamlit limita algo concreto que ella necesita. No empezar sin que Angelo lo pida explícitamente.

### Prompts sugeridos para Angelo

```
Lee CLAUDE.md y guíame con el Paso 0 para poner la app en marcha.
```
```
Sigue la hoja de ruta de CLAUDE.md: haz la tarea 1.1 y muéstrame qué cambió.
```
```
Haz las tareas 1.2 a 1.4 del nivel 1. No cambies la lógica.
```
```
Implementa 2.1 y 2.2 (MarkItDown y subida de archivos). Actualiza requirements.txt, el smoke test y CLAUDE.md.
```
```
Revisa la app en ancho de celular (tarea 2.5) y ajusta lo que se rompa.
```
```
Probé el modo "Pulir" y cambia demasiado mi texto: ajusta MODOS_PULIDO en prompts.py para que sea más conservador.
```

Para pedir cambios de diseño, describir qué no gusta ("las fichas se ven apretadas", "el gris de las notas casi no se lee") funciona mejor que "que se vea mejor".
