# RevMan Multijugador

Simulador de **Revenue Management** por turnos para clase. Cuatro aerolíneas (UX, FR, U2, VY)
compiten en una matriz de 3 franjas × 7 días (17 slots operativos por compañía) fijando
**precio** y **límite AU** por celda, además de un **precio de asiento** (ancillaries, 0–15 €).

## Ejecución

```bash
pip install -r requirements.txt
streamlit run app_multijugador.py        # sala multijugador (Game Master + 4 jugadores)
python run_game.py --operador UX         # modo local de un solo jugador (HTML + JSON)
```

En Codespaces / devcontainer la app arranca automáticamente (`app_multijugador.py`).

## PINs (importante)

Define los PINs antes de abrir la sala, como variables de entorno o en `.streamlit/secrets.toml`:

```toml
REVMAN_GM_PIN = "..."
REVMAN_PIN_UX = "..."
REVMAN_PIN_FR = "..."
REVMAN_PIN_U2 = "..."
REVMAN_PIN_VY = "..."
```

Si no se definen, se usan PINs por defecto (`admin123`, `1111`–`4444`) y el panel del Game Master
muestra un aviso. El estado de la sala (que incluye los PINs) se guarda en `salida_multijugador/`,
que está en `.gitignore`.

## Cómo funciona un turno

1. Cada jugador envía su jugada (las compañías controladas por IA se generan solas).
2. El Game Master pulsa **Ejecutar turno**.
3. La demanda de cada celda (franja × día) se calcula con el **modelo v2** (`engine/demand.py`):
   - Dos segmentos: **ocio** (sensible al precio, reserva pronto) y **negocio** (poco sensible, reserva tarde,
     valora la calidad; pesa más en mañanas laborables y vuelos de jueves/viernes).
   - La **franja y el día de la semana** modulan cada segmento: en las celdas pico (p. ej. viernes tarde, lunes mañana
     para negocio) la demanda es menos sensible al precio y reserva antes; en las flojas es más elástica y reserva más tarde.
   - Atractivo de cada compañía = calidad por segmento × `exp(-β·(precio efectivo / precio de referencia − 1))`.
     El precio efectivo incluye el precio de asiento (ancillaries).
   - **Opción exterior** (tren, coche, no viajar): si todos suben precios, el mercado se contrae.
   - La demanda que una compañía no puede atender (AU o avión lleno) solo se **recaptura en parte** (45 %).
   - Ruido de demanda reproducible (±7 %) con la semilla de la partida.
4. Los **costes** de la partida (CASK × 1.200 km × 180 plazas × 17 slots) se imputan a partes iguales
   entre los turnos; el resumen y las tablas turno a turno suman siempre lo mismo.

Lección que debe emerger: segmentar precios por celda, limitar el AU al principio, proteger inventario
para el negocio tardío y subir precio al acercarse la salida supera a un precio plano.

## Instrucciones dentro de la app

- **Game Master:** botón *Instrucciones completas* (guía de uso, conceptos, configuración, qué explicar a los jugadores y
  problemas frecuentes) y descarga de la guía en `.md`.
- **Jugadores:** en el turno 1 aparece desplegada una guía específica (qué hacer, cómo funciona el juego y qué esperar);
  en los turnos siguientes queda disponible con el botón *Cómo se juega*.
- Los textos están en `ui/instrucciones.py` y un test comprueba que las etiquetas citadas existen en la app.

## Configuración de la red (rama `red-multiruta`)

Rutas, aerolíneas, alianzas, mercados y todos los parámetros del modelo de demanda, los costes (CASK) y los perfiles de la IA se leen de `config/red_actual.json` (`engine/red.py`), que reproduce exactamente el juego actual (una ruta PAR–MAD con UX, FR, U2 y VY). La misma estructura admite varias rutas y alianzas; el archivo se valida al cargarlo y `tests/test_regresion_ruta_actual.py` garantiza que los resultados del juego actual no cambian.

## Identidad visual por aerolínea

Cada jugador ve su pantalla con los **colores corporativos** y una **cola de avión** estilizada
(`ui/themes.py`): Air Europa (azul marino y celeste), Ryanair (azul y amarillo), easyJet (naranja) y
Vueling (amarillo y gris). Las colas son dibujos propios inspirados en la librea, no logotipos oficiales.

## Informes finales

Al terminar el último turno (10 por defecto) se generan automáticamente:

- **Un informe por jugador:** resultado y posición, qué ocurrió, posibles fallos y puntos de mejora.
- **Un informe para el Game Master:** ranking, resumen por jugador y errores comunes para comentar en clase.

El análisis es **determinista y no consume tokens** (`engine/debrief.py`): métricas, comparación con el
mercado y detección de patrones (venta barata demasiado pronto, precio estático o plano, demanda rechazada
por AU, celdas flojas, ancillaries, etc.).

**Redacción opcional con IA (muy barata):** si defines `REVMAN_ANTHROPIC_API_KEY`, el Game Master verá el
botón *Redactar con IA*. Hace **una sola llamada para toda la sala** (modelo pequeño, ≈1.000 tokens de entrada y
≈700 de salida, solo KPIs y códigos de hallazgo) y guarda el resultado; no se vuelve a llamar. Modelo
configurable con `REVMAN_LLM_MODEL` (por defecto `claude-haiku-5-5`).

## Backups

En Streamlit Cloud el disco puede reiniciarse: descarga el backup desde el panel del Game Master
y restáuralo al volver.

## Tests

```bash
pip install -r requirements-dev.txt
python -m pytest
```

## Estructura

- `app_multijugador.py` — app Streamlit multijugador.
- `run_game.py` — motor de simulación y modo local.
- `domain/models.py` — modelos de datos.
- `engine/red.py` — configuración de la red (rutas, aerolíneas, alianzas, mercados) y su validación.
- `config/red_actual.json` — configuración del juego actual.
- `engine/costs_and_profit.py` — costes y beneficio.
- `engine/demand.py` — modelo de demanda v2 (segmentos, opción exterior, recaptura).
- `engine/debrief.py` — informes finales (y redacción opcional con IA).
- `ui/themes.py` — colores corporativos y colas por aerolínea.
- `ui/instrucciones.py` — guías para el Game Master y para los jugadores.
- `ui/credits.py` — créditos y licencia (pie de página).
- `ui/local_html_turn_ui.py` — interfaz HTML del modo local.
- `tests/` — tests del motor.

## Autoría y licencia

- **Idea original:** Francesc Paloma.
- **Edición y desarrollo:** Javier Subirats.
- **Licencia:** [CC BY-NC-ND 4.0](https://creativecommons.org/licenses/by-nc-nd/4.0/) (reconocimiento,
  sin uso comercial y sin obra derivada). Consulta el archivo `LICENSE`.

Los créditos aparecen en el pie de todas las pantallas (`ui/credits.py`) y en la cabecera de cada archivo de código.


## RevMan Red (rama `red-multiruta`): red PAR-MAD + MAD-EZE + PAR-EZE

Segunda aplicación, independiente del juego de una sola ruta: `streamlit run app_red.py`.

- 4 alianzas (UX-UX, VY-IB, FR-SL, U2-AR) con 3 analistas cada una: uno por mercado (PAR-MAD, MAD-EZE y PAR-EZE vía MAD) → 12 jugadores + Game Master.
- Cada mercado tiene su demanda, su precio y sus AU. La capacidad es del tramo; si lo aceptado supera las plazas, se reparte de forma proporcional y el conectante se limita por el tramo más escaso.
- Resultados por alianza (ingresos − costes), RASK y CASK, ingreso desplazado por analista y premios intermedios.
- Configuración: `config/red_completa.json` (se regenera con `python scripts/generar_red_completa.py`). Motor: `engine/red_juego.py`.
- PINs: se generan al crear la partida (los ve el Game Master) o se fijan con `REVMAN_GM_PIN` y `REVMAN_PIN_<alianza>_<mercado>` (por ejemplo `REVMAN_PIN_A2_PAREZE`). El estado se guarda en `salida_red/` (no se sube a git).

**Costes y clasificación (RevMan Red):** los costes de los vuelos se cargan el día de la salida, después del último turno de venta; durante la partida solo hay ingresos. La clasificación y los resultados solo se muestran al final.

### RevMan Red: interfaz completa
- Cronómetro de turno y de partida visible para todos (`reloj.json` junto al estado); el Game Master puede reiniciar el del turno.
- Guías integradas (Game Master y analista, con descarga) en `ui/instrucciones_red.py`.
- Rellenado de matriz (precio y AU / solo precio / solo AU) en la vista del analista.
- T-1: «completo» cuando todos los vuelos competidores de la casilla están llenos.
- Informes finales de texto (analista, alianza y Game Master) en `engine/debrief_red.py`; desempate del premio de gestor de capacidad por ingresos.

### RevMan Red 2x2 (rama `red-multiruta-2x2`)
- Red por defecto (`config/red_2x2.json`, generada con `python3 scripts/generar_red_completa.py`): cortos PAR-MAD y ROM-MAD, largos MAD-EZE y MAD-BOG, los cuatro conectantes posibles: PAR-EZE, PAR-BOG, ROM-EZE y ROM-BOG (corto + largo, cada uno con demanda propia: la `demanda_base` de su mercado, 750 en PAR-EZE y ROM-EZE y 700 en PAR-BOG y ROM-BOG, independiente de la de su largo).
- 4 alianzas × 8 analistas = 32 roles + Game Master. Cada alianza usa la misma aerolínea en sus dos cortos y en sus dos largos.
- El motor lee `conexion.cortos`, `conexion.largos` y `conexion.conectores` del JSON; sin ellas funciona la red original de 3 mercados (`REVMAN_RED_CONFIG=config/red_completa.json`).
- PIN por variable: `REVMAN_PIN_<alianza>_<od sin guión>`, por ejemplo `REVMAN_PIN_A2_PARBOG`.
- El GM puede cambiar en la UI la demanda de cada mercado (10 %–300 %, 100 % = normal) para introducir crisis o crecimientos; se aplica desde el siguiente turno ejecutado y se guarda en la copia de seguridad (`escala_demanda`, `eventos_demanda`).
- Formato numérico español en toda la interfaz y los informes (punto de miles, coma decimal; `engine/formato.py`). Las matrices editables aceptan `1.242`, `1242` y `1,5`.
- T-1 del analista: mi precio, pick-up, ocupación acumulada y una tabla de precios por cada competidor (con «completo» si su vuelo se llenó). El ingreso desplazado solo se ve en el resumen final. De la alianza (opción del GM) solo se ve la ocupación acumulada de los vuelos punto a punto, sin los conectantes.
- Debrief del GM ampliado: resumen, clasificación con RASK/CASK, tablas por ruta física y por mercado, spill/spoilage por alianza, dinámica de la venta por turno, escenario de demanda aplicado, lecturas automáticas y preguntas para el debrief.
- Informe del analista: sección «Spill y spoilage» (spill = demanda no atendida por AU/plazas agotadas o vuelo lleno; spoilage = asientos que despegan vacíos, valorados al yield medio de sus rutas).
