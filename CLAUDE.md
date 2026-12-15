# RevMan Multijugador · instrucciones para Claude Code

Simulador de Revenue Management por turnos (Streamlit). Cuatro aerolíneas: UX (Air Europa), FR (Ryanair),
U2 (easyJet), VY (Vueling). 10 turnos por defecto. Idioma de trabajo: español.

## Orquestación (ahorro de tokens)
La sesión principal **orquesta**: planifica, decide y revisa. No lee archivos grandes ni escribe código largo.

1. **Leer** → subagente `lector` (Haiku). Pídele localizar archivos, funciones y contexto; empieza por `PROJECT_MAP.md`.
2. **Escribir** → subagente `escritor` (Sonnet). Dale un encargo concreto con la información del lector
   (archivos, funciones, líneas, criterio de aceptación). Él edita, ejecuta los tests y resume.
3. La sesión principal solo lee el resumen de cada agente. Para ver un diff usa `git diff --stat` antes que `git diff`.
4. Respuestas cortas; no repitas código que ya está en el repositorio.

No definas la variable `CLAUDE_CODE_SUBAGENT_MODEL`: forzaría el mismo modelo en los dos agentes y anularía esta división.

## Comandos
- Arrancar: `streamlit run app_multijugador.py`
- Tests: `python -m pytest -q`
- Regenerar el índice: `python tools/mapa_proyecto.py`

## Mapa rápido
- `engine/demand.py`: modelo de demanda v2 (segmentos ocio/negocio, curva de reservas, β por celda, opción exterior).
- `engine/costs_and_profit.py`: costes (reparto por turno) y beneficio.
- `engine/debrief.py`: informes finales (deterministas) y redacción opcional con IA.
- `run_game.py`: simulación de turnos, IA, modo local y `simular_partida_headless`.
- `app_multijugador.py`: app multijugador; el estado vive en `salida_multijugador/` (no se sube a git).
- `ui/themes.py`: colores corporativos y colas por aerolínea.

## Reglas del proyecto
- El estado de la sala contiene PINs: nunca versionarlo. Los PINs y claves van en secrets/variables de entorno.
- Los informes finales se calculan sin tokens; la IA solo redacta (1 llamada por sala).
- Toda lógica de motor debe tener test en `tests/`.
