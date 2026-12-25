# DISENO.md — Guía visual de Mi voz académica

Cómo se ve la app y por qué. Leer antes de tocar `estilos.css`, `.streamlit/config.toml` o la interfaz de `app.py`. El reparto de tareas entre sesiones está en `CLAUDE.md`.

## Dirección

Decidida por Angelo el 25 de diciembre de 2026: **estilo Opennote**, un cuaderno de papel marfil, según `OpenNote Style/DESIGN.md`. **Solo modo claro**: ella no usa el oscuro. El protagonista de la app es su borrador.

- **Papel:** fondo y celdas marfil `#fffdf8`, nunca blanco puro. Se separa con líneas de 1px (`#e5e5e5`; controles `#d1d1d1`), sin sombras. Radio único de 10px.
- **Letra:** títulos en serif (Iowan Old Style en equipos Apple, Source Serif en los demás), peso 400, nunca en negrita. Todo lo demás en sans, también los textos largos.
- **Sepia `#512906`:** único color de botón lleno, y un solo botón lleno a la vista. En Investigar es «Pulir mi borrador», o «Resumir links» mientras no haya fichas ni borrador guardado. En Tarjeta de voz es «Generar» si aún no hay tarjeta y «Guardar» si ya la hay. Los demás botones llevan solo contorno.
- **Violeta `#242d64`:** un solo panel por pantalla: el gasto en Uso y costos, y la bienvenida cuando no hay investigaciones.
- **Amarillo `#ffc934`:** solo detrás de dibujos.
- **Avisos:** tintes claros de las tintas. En la vista de cambios, granate tachado es lo quitado y verde subrayado lo agregado.
- **Dibujos y papel rayado:** el borrador de Investigar se escribe sobre renglones. Hay dibujos de línea en la entrada, en la bienvenida y al margen en pantallas de 1480 px o más.
- **Accesibilidad:** contraste de texto de 4.5:1 o más, nada se comunica solo con color, y botones de 44 px en pantallas táctiles.

Dos desvíos de la guía, a propósito: el gris de texto es `#6b6b6b` (el `#8c8c8c` original da 3.3:1), y el gráfico usa versiones más claras de las tintas, porque las originales no se distinguen entre sí. Como el amarillo del gráfico contrasta poco, debajo va la tabla «Ver los números».

## Animaciones

Sutiles, solo con CSS y de 0.25 s o menos (los dos dibujos de bienvenida, hasta 0.7 s).

- **Se anima:** el botón al pulsarlo, el menú de voz al abrirse, las fichas nuevas, el resultado recién pulido, los avisos de éxito, advertencia o error, y los dibujos de bienvenida.
- **No se anima:** pestañas, listas de opciones, texto en streaming, borrador ni gráficos. Los desplegables y los avisos flotantes ya traen la animación de Streamlit.
- Con «movimiento reducido» en el sistema, lo nuevo solo aparece, sin moverse.

## Dónde se cambia cada cosa

| Lugar | Qué controla |
|---|---|
| `.streamlit/config.toml` | Colores, letras, tamaños, radios y colores del gráfico |
| `estilos.css` | Lo que el tema no cubre. Se inyecta con `st.html(ruta)` |
| Claves (`key=`) de `app.py` | Cada una se vuelve una clase `st-key-…` para `estilos.css` |

Claves con significado:

- `lectura_…`: texto largo en tarjeta con borde.
- `texto_…`: texto largo dentro de otra celda.
- `panel_…`: panel violeta.
- `fichas`, `historial`: listas agrupadas con líneas entre filas.
- `borr_…`: papel rayado.

## Trampas de Streamlit (probado con 1.69)

- **Selectores:** usar solo `data-testid`, roles ARIA y clases `st-key-…`. Las clases `st-emotion-cache-…` cambian entre versiones.
- **Un solo tema:** no agregar `[theme.light]` ni `[theme.dark]`. Con más de un tema, Streamlit vuelve a mostrar el selector.
- **CSS con `<`:** `st.html` descarta la hoja entera si contiene ese signo. Los SVG van codificados con `%3C`.
- **No cambiar la `key` de un bloque para darle estilo:** Streamlit lo rehace y se pierden la pestaña o la ficha que ella tenía abierta. Para animar algo recién creado, usar `animar_entrada(claves)` de `app.py`.
- **Animaciones fijas dentro de una pestaña:** se repiten cada vez que ella vuelve, porque Streamlit oculta las pestañas con `display: none`.
- **Menús:** se dibujan fuera de `.stApp`. Las variables CSS que usen deben estar en `:root`.

## Antes de dar un cambio por terminado

1. `python tests/smoke_test.py` (comprueba el tema único, que el CSS no tenga `<` y que la animación dure una sola recarga).
2. Mirarlo con la demo: `streamlit run tests/demo_local.py --server.address localhost`, en 1280 px y en 375 px, sin desplazamiento horizontal.
3. Si cambia una regla de esta guía, actualizarla aquí.

## Pendiente

Las tareas de diseño están en la hoja de ruta de `CLAUDE.md`: 1.5 (pantallas vacías y mensajes) y lo que falta de 2.5 (celular real).
