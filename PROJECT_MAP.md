# Mapa del proyecto (autogenerado: `python tools/mapa_proyecto.py`)

## `app_multijugador.py` (947 líneas)
- `_leer_secreto_o_env(clave, default)` L57
- `pin_correcto(ingresado, esperado)` L69 — Comparación en tiempo constante; un PIN vacío configurado nunca da acceso.
- `pins_por_defecto_en_uso(estado)` L76
- `_estado_inicial()` L86
- `validar_estructura_estado(data)` L107
- `cargar_estado()` L119
- `guardar_estado(estado)` L138
- `_jugada_default(op, turno)` L147
- `obtener_ultima_jugada_operador(estado, op)` L163
- `calcular_metricas_turno_operador(jugada_op, asientos_turno, ingresos_turno, slots_activos)` L178
- `ejecutar_turno_actual(estado, forzar_ia_faltantes)` L197 — Ejecuta el turno actual sobre el estado MÁS RECIENTE del disco (no el de la sesión).
- `_ejecutar_turno_actual_locked(estado, forzar_ia_faltantes)` L208
- `construir_dataframes_evolucion(historial)` L334
- `render_resumen_evolucion(estado, mostrar_finanzas)` L381
- `asegurar_informes(estado)` L456 — Genera (una sola vez) los informes finales cuando la partida termina. Coste de tokens: cero.
- `render_informe_jugador(estado, op)` L471
- `render_informes_admin(estado)` L484
- `render_vista_gamemaster(estado)` L528
- `render_vista_jugador(estado, op)` L666
- `main()` L908

## `domain/models.py` (59 líneas)
- clase `Operador` L8
- clase `Turno` L15
- clase `DiaSemana` L21
- clase `SlotTarifario` L31
- clase `CeldaJugada` L36
- clase `ResultadoCelda` L43
- clase `EstadoTurno` L52

## `engine/costs_and_profit.py` (201 líneas)
- clase `ResumenFinancieroOperador` L10
- clase `CierrePartidaFinanciero` L20
- `calcular_costes_base_por_operador(capacidad_vuelo, distance, usar_ex_fuel, cask_por_operador)` L44
- clase `CalculadorCostesYBeneficio` L56
- `resumen_desde_historial(historial, costes_fijos_partida, capacidad_vuelo, slots_partida)` L161 — Acumula ingresos, costes y beneficio sumando los registros por turno del historial.

## `engine/debrief.py` (379 líneas) — Informes finales de la partida (sin Streamlit).
- `_media(xs)` L28
- `_cv(xs)` L32
- `_eur(x)` L39
- `_pct(x)` L43
- `_precios_turno(reg, op)` L47
- `_acumulado_celdas(historial, op)` L52 — Ocupación acumulada por celda al final de cada turno.
- `calcular_metricas(historial, total_turnos)` L69 — KPIs de cada compañía y comparación con el mercado.
- `_hallazgos_operador(historial, op, total_turnos, m)` L138
- `_texto_jugador(op, m, hallazgos, total_turnos)` L228
- `_texto_admin(m, hallazgos, total_turnos)` L261
- `generar_informes(historial, total_turnos)` L299 — Informes deterministas (coste de tokens: cero) para cada jugador y para el admin.
- `construir_carga_llm(informes)` L319 — Datos mínimos para que el modelo redacte: KPIs clave y códigos de hallazgo (sin textos largos).
- `narrar_con_llm(informes, api_key, modelo, timeout)` L345 — Una única llamada para toda la sala. Devuelve (narrativa | None, mensaje).

## `engine/demand.py` (263 líneas) — Modelo de demanda v2 (sin dependencias de Streamlit).
- `peso_celda(h_val, d_idx)` L72
- `_factor_segmento(seg, h_val, d_idx)` L78
- `_normalizacion(seg)` L84 — Hace que el volumen total de cada segmento no dependa de sus factores de celda.
- `_intensidad_bruta(seg, h_val, d_idx)` L106
- `_media_intensidad(seg)` L110
- `intensidad_celda(seg, h_val, d_idx)` L118 — Intensidad relativa de la celda para el segmento (1,0 = celda media).
- `beta_celda(seg, h_val, d_idx)` L125
- `centro_celda(seg, h_val, d_idx)` L131
- `precio_referencia(h_val, d_idx)` L137
- `curva_acumulada(turno, total_turnos, centro, k)` L141 — Fracción acumulada de reservas del segmento al final del ``turno`` (0..1).
- `demanda_potencial_segmento(seg, h_val, d_idx, turno, total_turnos, demanda_base)` L151 — Demanda incremental del segmento en la celda y turno, a precio de referencia.
- `precio_efectivo(precio, precio_asiento)` L168
- `repartir_demanda(demanda, pesos, capacidades)` L172 — Reparte ``demanda`` según ``pesos`` respetando ``capacidades`` (redistribuye lo saturado,
- `asignar_demanda_celda(h_val, d_idx, turno, total_turnos, demanda_base, precios, precios_asiento, capacidades, semilla)` L211 — Devuelve (capturados, perdidos_por_capacidad, demanda_total_mercado) para una celda.

## `run_game.py` (662 líneas)
- `fmt_es(valor)` L29
- `fmt_eur(valor)` L33
- `fmt_precio_entero_eur(valor)` L37
- `generar_jugada_ia(op, turno, ocup_prev_op, total_turnos)` L53 — Jugada de la IA: precio de referencia × personalidad × curva de reservas × ocupación acumulada.
- `sanear_jugada_humana(jugada_humana)` L97
- `obtener_estado_acumulado_previo(historial)` L122
- `simular_turno(jugadas, numero_turno, ocup_prev, total_turnos, demanda_base, semilla)` L170
- `extraer_celdas_detalle(estado)` L250
- `construir_tablas_operador(estado, op, ocup_prev_op, rev_tiquet_prev_op, rev_actual_prev_op)` L273
- `construir_precios_competencia_t1(estado)` L341
- clase `RegistroSimple` L360
- `reconstruir_snapshots(historial, factor_coste)` L365
- `simular_partida_headless(total_turnos, demanda_base, semilla, estrategias)` L397 — Simula una partida completa sin interfaz y devuelve un historial con el mismo formato que la app.
- `resolver_ruta_jugada(jugada_arg, op_code)` L447
- `main()` L461

## `tests/__init__.py` (0 líneas)

## `tests/test_engine.py` (304 líneas)
- `_pesos(valor)` L26
- `test_reparto_conserva_demanda_si_hay_capacidad()` L30
- `test_reparto_respeta_capacidad_y_redistribuye()` L37
- `test_reparto_demanda_mayor_que_capacidad_total()` L45
- `test_reparto_sin_sesgo_de_orden()` L51
- `test_reparto_es_determinista()` L58
- `test_simulacion_no_supera_capacidad_ni_au()` L64
- `test_costes_por_turno_suman_el_coste_total()` L74
- `test_resumen_historial_coincide_con_costes_totales_al_final()` L82
- `_mercado(mult, seat, h, d, turno, caps)` L108
- `test_mercado_se_contrae_si_suben_todos_los_precios()` L116
- `test_bajar_precio_gana_cuota()` L121
- `test_precio_de_asiento_alto_resta_demanda()` L131
- `test_negocio_reserva_mas_tarde_que_ocio()` L137
- `test_desborde_se_recaptura_solo_en_parte()` L145
- `test_demanda_reproducible_con_semilla()` L155
- `test_estrategia_segmentada_supera_a_precio_plano()` L159 — El juego debe premiar el revenue management: precio por segmento + AU creciente.
- `_historial_partida(estrategias, turnos)` L198
- `test_informes_cubren_a_todos_los_jugadores_y_al_admin()` L203
- `test_informe_detecta_estrategia_mala()` L214
- `test_carga_llm_es_compacta()` L231
- `test_narrar_con_llm_sin_clave_o_con_error_no_rompe(monkeypatch)` L239
- `test_temas_corporativos_completos()` L263
- `test_celdas_pico_son_menos_sensibles_y_reservan_antes()` L273
- `test_modulacion_por_celda_esta_acotada()` L284
- `test_subida_de_precio_penaliza_mas_en_celda_floja()` L295

## `ui/local_html_turn_ui.py` (498 líneas)
- `_fmt_num(valor)` L17
- `_fmt_eur(valor)` L21
- `_fmt_precio_entero_eur(valor)` L25
- `_render_matriz_3x7(titulo, matriz_valores, bloqueadas, color_cabecera, color_etiqueta, color_texto, fondo_celda)` L30
- `_render_bloque_competidor_t1(op_code, precios_3x7, bloqueadas, color_badge)` L72
- clase `GeneradorInterfazTurnoLocal` L88

## `ui/themes.py` (132 líneas) — Identidad visual de cada aerolínea: colores corporativos aproximados y cola (tail fin) en SVG.
- clase `TemaAerolinea` L12
- `tema(op_code)` L42
- `svg_cola(op_code, ancho)` L46 — Cola de avión estilizada con la librea (colores y motivo) de la compañía.
- `cabecera_html(op_code, titulo, subtitulo)` L73
- `css_tema(op_code)` L88 — CSS que recolorea la interfaz de Streamlit con la identidad de la compañía.
