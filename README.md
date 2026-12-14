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
3. La demanda de cada celda se reparte entre compañías según `calidad / precio^2,4`, respetando
   AU y plazas libres. La demanda que una compañía no puede absorber se **redistribuye** entre las demás.
4. Los **costes** de la partida (CASK × 1.200 km × 180 plazas × 17 slots) se imputan a partes iguales
   entre los turnos; el resumen y las tablas turno a turno suman siempre lo mismo.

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
- `engine/costs_and_profit.py` — costes y beneficio.
- `ui/local_html_turn_ui.py` — interfaz HTML del modo local.
- `tests/` — tests del motor.
