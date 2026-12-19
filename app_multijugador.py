# Idea original: Francesc Paloma · Edición y desarrollo: Javier Subirats
# Licencia: CC BY-NC-ND 4.0 (https://creativecommons.org/licenses/by-nc-nd/4.0/)
from __future__ import annotations

import hmac
import json
import os
import random
import threading
import time
from datetime import datetime
from pathlib import Path
from typing import Any

import pandas as pd
import streamlit as st

from domain.models import CeldaJugada, DiaSemana, Operador, SlotTarifario, Turno
from engine.costs_and_profit import CalculadorCostesYBeneficio, resumen_desde_historial
from engine.reloj import CSS_CRONOMETRO, avanzar_reloj, cargar_reloj, html_cronometro, reiniciar_reloj, reiniciar_turno
from engine.debrief import MODELO_LLM_DEFECTO, NOMBRES as NOMBRES_AEROLINEA, generar_informes, narrar_con_llm
from run_game import (
    BLOQUEADAS,
    CAPACIDAD_MAXIMA,
    DEMANDA_BASE_DEFAULT,
    RegistroSimple,
    construir_precios_competencia_t1,
    construir_tablas_operador,
    extraer_celdas_detalle,
    fmt_eur,
    generar_jugada_ia,
    obtener_estado_acumulado_previo,
    sanear_jugada_humana,
    simular_turno,
)
from ui.credits import linea_texto, pie_html_streamlit
from ui.instrucciones import instrucciones_gm_md, instrucciones_jugador_md, resumen_turno1_md
from ui.themes import COLOR_GRAFICO, PERFIL_TEXTO, TEMAS, cabecera_html, chip_html, css_matriz_jugada, css_tema
from ui.local_html_turn_ui import (
    BORDE_CELDA_OPERADOR,
    COLORES_OPERADOR,
    FONDO_CELDA_OPERADOR,
    TEXTO_SOBRE_COLOR,
    _render_bloque_competidor_t1,
    _render_matriz_3x7,
)

RAIZ = Path(__file__).resolve().parent
ESTADO_DIR = RAIZ / "salida_multijugador"
ESTADO_FILE = ESTADO_DIR / "estado_sala.json"
# RLock: permite agrupar leer-modificar-guardar en una sola transacción (cargar/guardar_estado
# vuelven a adquirir el mismo lock desde el mismo hilo sin bloquearse).
FILE_LOCK = threading.RLock()

PINS_POR_DEFECTO = {"GM": "admin123", "UX": "1111", "FR": "2222", "U2": "3333", "VY": "4444"}

OPERADORES_ORDEN = [Operador.UX, Operador.FR, Operador.U2, Operador.VY]
DIAS_LISTA = list(DiaSemana)
HORARIOS_LISTA = list(Turno)


def _leer_secreto_o_env(clave: str, default: str) -> str:
    val_env = os.environ.get(clave)
    if val_env:
        return str(val_env).strip()
    try:
        if clave in st.secrets:
            return str(st.secrets[clave]).strip()
    except Exception:
        pass
    return default


def pin_correcto(ingresado: str, esperado: str) -> bool:
    """Comparación en tiempo constante; un PIN vacío configurado nunca da acceso."""
    if not esperado:
        return False
    return hmac.compare_digest(str(ingresado).encode("utf-8"), str(esperado).encode("utf-8"))


def pins_por_defecto_en_uso(estado: dict[str, Any]) -> list[str]:
    en_uso = []
    if str(estado.get("gm_pin", "")) == PINS_POR_DEFECTO["GM"]:
        en_uso.append("Game Master")
    for op_code, pin in (estado.get("pins") or {}).items():
        if str(pin) == PINS_POR_DEFECTO.get(op_code):
            en_uso.append(op_code)
    return en_uso


def _estado_inicial() -> dict[str, Any]:
    return {
        "sala_nombre": "Clase Revenue Management",
        "gm_pin": _leer_secreto_o_env("REVMAN_GM_PIN", PINS_POR_DEFECTO["GM"]),
        "pins": {
            "UX": _leer_secreto_o_env("REVMAN_PIN_UX", PINS_POR_DEFECTO["UX"]),
            "FR": _leer_secreto_o_env("REVMAN_PIN_FR", PINS_POR_DEFECTO["FR"]),
            "U2": _leer_secreto_o_env("REVMAN_PIN_U2", PINS_POR_DEFECTO["U2"]),
            "VY": _leer_secreto_o_env("REVMAN_PIN_VY", PINS_POR_DEFECTO["VY"]),
        },
        "ia_operadores": {"UX": False, "FR": False, "U2": False, "VY": False},
        "total_turnos": 10,
        "demanda_base": float(DEMANDA_BASE_DEFAULT),
        "opciones": {"grafica_precios": True},
        "turno_actual": 1,
        "finalizada": False,
        "jugadas_pendientes": {},
        "historial": [],
        "ultima_actualizacion": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
    }


def validar_estructura_estado(data: Any) -> tuple[bool, str, dict[str, Any]]:
    if not isinstance(data, dict):
        return False, "El archivo JSON no contiene un objeto válido.", {}
    claves_req = {"turno_actual", "total_turnos", "historial", "pins"}
    if not claves_req.issubset(set(data.keys())):
        faltan = sorted(claves_req - set(data.keys()))
        return False, f"Faltan claves obligatorias en el backup: {', '.join(faltan)}.", {}
    base = _estado_inicial()
    base.update(data)
    return True, "OK", base


def cargar_estado() -> dict[str, Any]:
    ESTADO_DIR.mkdir(parents=True, exist_ok=True)
    with FILE_LOCK:
        if not ESTADO_FILE.exists():
            est = _estado_inicial()
            ESTADO_FILE.write_text(json.dumps(est, indent=2, ensure_ascii=False), encoding="utf-8")
            return est
        try:
            data = json.loads(ESTADO_FILE.read_text(encoding="utf-8"))
            ok, _, base = validar_estructura_estado(data)
            if ok:
                return base
        except (json.JSONDecodeError, OSError):
            pass
        est = _estado_inicial()
        ESTADO_FILE.write_text(json.dumps(est, indent=2, ensure_ascii=False), encoding="utf-8")
        return est


def guardar_estado(estado: dict[str, Any]) -> None:
    ESTADO_DIR.mkdir(parents=True, exist_ok=True)
    estado["ultima_actualizacion"] = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    with FILE_LOCK:
        tmp = ESTADO_FILE.with_suffix(".tmp")
        tmp.write_text(json.dumps(estado, indent=2, ensure_ascii=False), encoding="utf-8")
        tmp.replace(ESTADO_FILE)


def _ruta_reloj() -> Path:
    return ESTADO_FILE.parent / "reloj.json"


@st.fragment(run_every=1)
def _cronometro_vivo() -> None:
    st.markdown(html_cronometro(cargar_reloj(_ruta_reloj())), unsafe_allow_html=True)


@st.fragment
def _cronometro_congelado() -> None:
    st.markdown(html_cronometro(cargar_reloj(_ruta_reloj())), unsafe_allow_html=True)


def render_cronometro(estado: dict[str, Any]) -> None:
    """Cronómetro en la parte superior de todas las pantallas: tiempo del turno y de la partida."""
    st.markdown(CSS_CRONOMETRO, unsafe_allow_html=True)
    if estado.get("finalizada"):
        _cronometro_congelado()
    else:
        _cronometro_vivo()


def _jugada_default(op: Operador, turno: int) -> dict[str, Any]:
    entradas = []
    for h in HORARIOS_LISTA:
        for d_idx, _ in enumerate(DIAS_LISTA):
            if (h.value, d_idx) in BLOQUEADAS:
                continue
            entradas.append({
                "horario": h.value,
                "slot": SlotTarifario.UNICO.value,
                "dia_idx": d_idx,
                "precio": 75,
                "au": 120,
            })
    return {"operador": op.value, "turno": turno, "precio_asiento": 8.0, "entradas": entradas}


def obtener_ultima_jugada_operador(estado: dict[str, Any], op: Operador) -> dict[str, Any]:
    op_code = op.value
    pend = estado.get("jugadas_pendientes", {}).get(op_code)
    if isinstance(pend, dict) and pend.get("entradas"):
        return pend

    historial = estado.get("historial", [])
    for item in reversed(historial):
        jp = item.get("jugadas_por_operador", {}).get(op_code)
        if isinstance(jp, dict) and jp.get("entradas"):
            return jp

    return _jugada_default(op, estado.get("turno_actual", 1))


def calcular_metricas_turno_operador(
    jugada_op: dict[str, Any],
    asientos_turno: int,
    ingresos_turno: float,
    slots_activos: int,
) -> dict[str, float]:
    entradas = jugada_op.get("entradas", [])
    precios = [int(e["precio"]) for e in entradas] if entradas else [0]
    precio_medio_ofertado = round(sum(precios) / max(1, len(precios)), 2)
    precio_medio_realizado = round(ingresos_turno / asientos_turno, 2) if asientos_turno > 0 else float(precio_medio_ofertado)
    capacidad_vuelos = max(1, slots_activos * CAPACIDAD_MAXIMA)
    ocupacion_pct = min(100.0, round((asientos_turno / capacidad_vuelos) * 100.0, 2))
    return {
        "precio_medio_ofertado": precio_medio_ofertado,
        "precio_medio_realizado": precio_medio_realizado,
        "ocupacion_pct": ocupacion_pct,
    }


def ejecutar_turno_actual(estado: dict[str, Any], forzar_ia_faltantes: bool = False) -> tuple[bool, str]:
    """Ejecuta el turno actual sobre el estado MÁS RECIENTE del disco (no el de la sesión)."""
    with FILE_LOCK:
        fresco = cargar_estado()
        ok, msg = _ejecutar_turno_actual_locked(fresco, forzar_ia_faltantes)
        if ok:
            estado.clear()
            estado.update(fresco)
        return ok, msg


def _ejecutar_turno_actual_locked(estado: dict[str, Any], forzar_ia_faltantes: bool = False) -> tuple[bool, str]:
    if estado.get("finalizada"):
        return False, "La partida ya está finalizada."

    turno_actual = int(estado.get("turno_actual", 1))
    total_turnos = int(estado.get("total_turnos", 10))
    demanda_base = float(estado.get("demanda_base", DEMANDA_BASE_DEFAULT))
    historial = list(estado.get("historial", []))
    pendientes = dict(estado.get("jugadas_pendientes", {}))
    ia_ops = dict(estado.get("ia_operadores", {}))

    ocup_prev, rev_tiq_prev, rev_act_prev = obtener_estado_acumulado_previo(historial)
    random.seed(42 + turno_actual)

    jugadas_turno: dict[Operador, dict[str, Any]] = {}
    faltantes: list[str] = []

    for op in OPERADORES_ORDEN:
        op_code = op.value
        if ia_ops.get(op_code, False):
            jugadas_turno[op] = generar_jugada_ia(op, turno_actual, ocup_prev_op=ocup_prev.get(op_code), total_turnos=total_turnos)
        elif op_code in pendientes:
            jugadas_turno[op] = sanear_jugada_humana(pendientes[op_code])
        elif forzar_ia_faltantes:
            jugadas_turno[op] = generar_jugada_ia(op, turno_actual, ocup_prev_op=ocup_prev.get(op_code), total_turnos=total_turnos)
        else:
            faltantes.append(op_code)

    if faltantes:
        return False, f"Faltan jugadas por enviar de: {', '.join(faltantes)}."

    sim_estado = simular_turno(
        jugadas_turno,
        turno_actual,
        ocup_prev,
        total_turnos=total_turnos,
        demanda_base=demanda_base,
    )
    celdas_detalle = extraer_celdas_detalle(sim_estado)
    precios_comp_t1 = construir_precios_competencia_t1(sim_estado)

    tablas_por_op = {
        op.value: construir_tablas_operador(
            sim_estado,
            op,
            ocup_prev[op.value],
            rev_tiq_prev[op.value],
            rev_act_prev[op.value],
        )
        for op in OPERADORES_ORDEN
    }

    calc = CalculadorCostesYBeneficio(capacidad_vuelo=CAPACIDAD_MAXIMA, coste_por_asiento_disponible=True)
    cierre_turno = calc.evaluar_partida_completa([RegistroSimple(sim_estado)], {})
    costes_turno = calc.coste_turno(total_turnos)

    slots_operados = {
        op.value: sum(
            1
            for d in DIAS_LISTA
            for h in HORARIOS_LISTA
            if sim_estado.jugada_actual.get(op, {})
            .get(SlotTarifario.UNICO, {})
            .get(d, {})
            .get(h, CeldaJugada(disponible=False))
            .disponible
        )
        for op in OPERADORES_ORDEN
    }

    operadores_reg: dict[str, dict[str, Any]] = {}
    for op in OPERADORES_ORDEN:
        op_code = op.value
        det = cierre_turno.detalle_por_operador[op]
        asientos_t = int(det.asientos_totales)
        ingresos_t = round(float(det.rev_actual_total), 2)
        costes_t = float(costes_turno[op])
        beneficio_t = round(ingresos_t - costes_t, 2)

        asientos_acum_prev = sum(int(h["operadores"][op_code]["asientos"]) for h in historial)
        ingresos_acum_prev = sum(float(h["operadores"][op_code]["ingresos"]) for h in historial)
        asientos_acum = asientos_acum_prev + asientos_t
        ingresos_acum = round(ingresos_acum_prev + ingresos_t, 2)

        n_slots = slots_operados[op_code]
        cap_vuelos = max(1, n_slots * CAPACIDAD_MAXIMA)
        ocup_acum_pct = min(100.0, round((asientos_acum / cap_vuelos) * 100.0, 2))

        metricas = calcular_metricas_turno_operador(jugadas_turno[op], asientos_t, ingresos_t, n_slots)
        operadores_reg[op_code] = {
            "asientos": asientos_t,
            "ingresos": ingresos_t,
            "costes": costes_t,
            "beneficio": beneficio_t,
            "asientos_acum": asientos_acum,
            "ingresos_acum": ingresos_acum,
            "ocupacion_turno_pct": metricas["ocupacion_pct"],
            "ocupacion_acum_pct": ocup_acum_pct,
            "precio_medio_ofertado": metricas["precio_medio_ofertado"],
            "precio_medio_realizado": metricas["precio_medio_realizado"],
            "precio_asiento": float(jugadas_turno[op].get("precio_asiento", 0.0)),
        }

    registro_turno = {
        "turno": turno_actual,
        "slots_operados": slots_operados,
        "operadores": operadores_reg,
        "jugadas_por_operador": {op.value: jugadas_turno[op] for op in OPERADORES_ORDEN},
        "celdas_detalle": celdas_detalle,
        "tablas_por_operador": tablas_por_op,
        "precios_competencia_t1": precios_comp_t1,
    }

    historial.append(registro_turno)
    estado["historial"] = historial
    estado["jugadas_pendientes"] = {}

    if turno_actual >= total_turnos:
        estado["finalizada"] = True
    else:
        estado["turno_actual"] = turno_actual + 1

    guardar_estado(estado)
    avanzar_reloj(_ruta_reloj(), int(estado.get("turno_actual", turno_actual)), bool(estado.get("finalizada")))
    return True, f"Turno {turno_actual} ejecutado correctamente."


def construir_dataframes_evolucion(historial: list[dict[str, Any]]) -> dict[str, pd.DataFrame]:
    filas = []
    for item in historial:
        t_num = int(item["turno"])
        slots_item = item.get("slots_operados", {})
        for op in OPERADORES_ORDEN:
            op_code = op.value
            d = item["operadores"][op_code]
            n_slots = int(slots_item.get(op_code, 17))
            cap_vuelos = max(1, n_slots * CAPACIDAD_MAXIMA)
            asientos_acum = int(d.get("asientos_acum", 0))
            ocup_acum_corregida = min(100.0, round((asientos_acum / cap_vuelos) * 100.0, 2))
            filas.append({
                "Turno": t_num,
                "Compañía": op_code,
                "Precio Medio Ofertado (€)": float(d.get("precio_medio_ofertado", 0.0)),
                "Ingreso Medio Realizado (€)": float(d.get("precio_medio_realizado", 0.0)),
                "Asientos Capturados (Turno)": int(d.get("asientos", 0)),
                "Asientos Acumulados": asientos_acum,
                "Ingreso Turno (€)": float(d.get("ingresos", 0.0)),
                "Ingreso Total Acumulado (€)": float(d.get("ingresos_acum", 0.0)),
                "Ocupación Turno (%)": min(100.0, float(d.get("ocupacion_turno_pct", 0.0))),
                "Ocupación Acumulada (%)": ocup_acum_corregida,
                "Costes Acumulados (€)": round(
                    sum(float(h["operadores"][op_code]["costes"]) for h in historial if int(h["turno"]) <= t_num),
                    2,
                ),
                "Beneficio Acumulado (€)": round(
                    sum(float(h["operadores"][op_code]["beneficio"]) for h in historial if int(h["turno"]) <= t_num),
                    2,
                ),
            })

    df = pd.DataFrame(filas)
    if df.empty:
        return {}

    return {
        "completo": df,
        "precios_medios": df.pivot(index="Turno", columns="Compañía", values="Precio Medio Ofertado (€)"),
        "asientos_turno": df.pivot(index="Turno", columns="Compañía", values="Asientos Capturados (Turno)"),
        "asientos_acum": df.pivot(index="Turno", columns="Compañía", values="Asientos Acumulados"),
        "ingresos_acum": df.pivot(index="Turno", columns="Compañía", values="Ingreso Total Acumulado (€)"),
        "ocupacion_acum": df.pivot(index="Turno", columns="Compañía", values="Ocupación Acumulada (%)"),
    }


def _colores_columnas(df: pd.DataFrame) -> list[str]:
    return [COLOR_GRAFICO.get(str(c), "#888888") for c in df.columns]


def _estilo_columnas_operador(df: pd.DataFrame, formato: str):
    """Tabla con cada columna (compañía) teñida con su color corporativo."""
    def tinte(col: pd.Series) -> list[str]:
        t = TEMAS.get(str(col.name))
        if not t:
            return [""] * len(col)
        return [f"background-color:{t.fondo_suave};color:#1f2937;border-left:3px solid {t.primario}"] * len(col)
    return df.style.format(formato).apply(tinte, axis=0)


def _estilo_celda_compania(df: pd.DataFrame, columna: str = "Compañía"):
    """Resalta la columna con el código de compañía con su color de marca."""
    def pintar(v: Any) -> str:
        t = TEMAS.get(str(v))
        return f"background-color:{t.primario};color:{t.texto_sobre_primario};font-weight:800" if t else ""
    return df.style.map(pintar, subset=[columna])


def _lider_html(titulo: str, op_code: str, valor: str) -> str:
    return (
        f"<div style='margin:2px 0 8px 0;font-size:13px;opacity:.8'>{titulo}</div>"
        + chip_html(op_code, valor, 28)
    )


def render_resumen_evolucion(estado: dict[str, Any], mostrar_finanzas: bool = True) -> None:
    historial = estado.get("historial", [])
    if not historial:
        st.info("Aún no hay turnos ejecutados para mostrar evolución.")
        return

    dfs = construir_dataframes_evolucion(historial)
    df_full = dfs["completo"]
    ultimo_turno = int(historial[-1]["turno"])
    df_ultimo = df_full[df_full["Turno"] == ultimo_turno].copy()

    st.subheader(f"Resumen y Evolución de la Partida (hasta Turno {ultimo_turno} de {estado.get('total_turnos', 10)})")

    if mostrar_finanzas:
        cierre = resumen_desde_historial(historial, capacidad_vuelo=CAPACIDAD_MAXIMA)

        c1, c2 = st.columns(2)
        with c1:
            st.markdown(_lider_html("Líder en ingresos totales", cierre.ganador_rev_actual.value, fmt_eur(cierre.max_rev_actual_total)), unsafe_allow_html=True)
        with c2:
            st.markdown(_lider_html("Líder en beneficio neto", cierre.ganador_beneficio.value, fmt_eur(cierre.max_beneficio_neto)), unsafe_allow_html=True)

        filas_res = []
        for op in OPERADORES_ORDEN:
            op_code = op.value
            det = cierre.detalle_por_operador[op]
            ult = df_ultimo[df_ultimo["Compañía"] == op_code].iloc[0]
            filas_res.append({
                "Compañía": op_code,
                "Precio Medio Ofertado": fmt_eur(df_full[df_full["Compañía"] == op_code]["Precio Medio Ofertado (€)"].mean()),
                "Asientos Capturados": int(det.asientos_totales),
                "Ocupación Acumulada": f"{ult['Ocupación Acumulada (%)']:.2f} %",
                "Ingreso Total": fmt_eur(det.rev_actual_total),
                "Costes Totales": fmt_eur(det.coste_total),
                "Beneficio Neto": fmt_eur(det.beneficio_neto),
            })
        st.dataframe(_estilo_celda_compania(pd.DataFrame(filas_res)), width="stretch", hide_index=True)

    col_a, col_b = st.columns(2)
    with col_a:
        st.markdown("**Evolución de Precios Medios Ofertados (€)**")
        st.line_chart(dfs["precios_medios"], color=_colores_columnas(dfs["precios_medios"]), width="stretch")
        st.dataframe(_estilo_columnas_operador(dfs["precios_medios"], "{:.2f} €"), width="stretch")

        st.markdown("**Evolución de Ingreso Total Acumulado (€)**")
        st.line_chart(dfs["ingresos_acum"], color=_colores_columnas(dfs["ingresos_acum"]), width="stretch")
        st.dataframe(_estilo_columnas_operador(dfs["ingresos_acum"], "{:,.2f} €"), width="stretch")

    with col_b:
        st.markdown("**Evolución de Asientos Capturados por Turno (Pick Up)**")
        st.bar_chart(dfs["asientos_turno"], color=_colores_columnas(dfs["asientos_turno"]), width="stretch")
        st.dataframe(_estilo_columnas_operador(dfs["asientos_turno"], "{:d}"), width="stretch")

        st.markdown("**Evolución de Ocupación Acumulada (%)**")
        st.line_chart(dfs["ocupacion_acum"], color=_colores_columnas(dfs["ocupacion_acum"]), width="stretch")
        st.dataframe(_estilo_columnas_operador(dfs["ocupacion_acum"], "{:.2f} %"), width="stretch")

    with st.expander("Ver tabla completa turno a turno por compañía"):
        cols_ver = [
            "Turno",
            "Compañía",
            "Precio Medio Ofertado (€)",
            "Ingreso Medio Realizado (€)",
            "Asientos Capturados (Turno)",
            "Asientos Acumulados",
            "Ingreso Turno (€)",
            "Ingreso Total Acumulado (€)",
            "Ocupación Turno (%)",
            "Ocupación Acumulada (%)",
        ]
        if mostrar_finanzas:
            cols_ver += ["Costes Acumulados (€)", "Beneficio Acumulado (€)"]
        st.dataframe(_estilo_celda_compania(df_full[cols_ver]), width="stretch", hide_index=True)


def asegurar_informes(estado: dict[str, Any]) -> dict[str, Any] | None:
    """Genera (una sola vez) los informes finales cuando la partida termina. Coste de tokens: cero."""
    if not estado.get("finalizada") or not estado.get("historial"):
        return estado.get("informes")
    if estado.get("informes"):
        return estado["informes"]
    with FILE_LOCK:
        fresco = cargar_estado()
        if fresco.get("finalizada") and not fresco.get("informes"):
            fresco["informes"] = generar_informes(fresco["historial"], int(fresco.get("total_turnos", 10)))
            guardar_estado(fresco)
        estado["informes"] = fresco.get("informes")
    return estado.get("informes")


def render_informe_jugador(estado: dict[str, Any], op: Operador) -> None:
    informes = asegurar_informes(estado)
    if not informes:
        return
    st.markdown("## Tu informe final")
    narrativa = (informes.get("narrativa_ia") or {}).get(op.value)
    with st.container(border=True):
        st.markdown(informes["jugadores"][op.value])
    if narrativa:
        with st.expander("Resumen redactado por IA", expanded=True):
            st.markdown(narrativa)


def render_informes_admin(estado: dict[str, Any]) -> None:
    informes = asegurar_informes(estado)
    if not informes:
        return
    st.markdown("## Informes finales")
    ranking = sorted(OPERADORES_ORDEN, key=lambda o: -informes["kpis"][o.value]["beneficio"])
    cols_rk = st.columns(4)
    for pos, o in enumerate(ranking):
        with cols_rk[pos]:
            st.markdown(chip_html(o.value, f"#{pos + 1} · {fmt_eur(informes['kpis'][o.value]['beneficio'])}"), unsafe_allow_html=True)
    with st.container(border=True):
        st.markdown(informes["admin"])

    todo_md = "\n\n---\n\n".join([informes["admin"]] + [informes["jugadores"][o.value] for o in OPERADORES_ORDEN]) + "\n\n---\n" + linea_texto() + "\n"
    c1, c2 = st.columns([1, 2])
    with c1:
        st.download_button("Descargar todos los informes (.md)", data=todo_md, file_name="informes_revman.md", mime="text/markdown", width="stretch")
    with c2:
        api_key = _leer_secreto_o_env("REVMAN_ANTHROPIC_API_KEY", "") or _leer_secreto_o_env("ANTHROPIC_API_KEY", "")
        if api_key:
            if st.button("Redactar con IA (1 llamada para toda la sala)", width="stretch"):
                modelo = _leer_secreto_o_env("REVMAN_LLM_MODEL", MODELO_LLM_DEFECTO)
                with st.spinner("Redactando informes..."):
                    narrativa, msg = narrar_con_llm(informes, api_key, modelo)
                if narrativa:
                    with FILE_LOCK:
                        fresco = cargar_estado()
                        if fresco.get("informes"):
                            fresco["informes"]["narrativa_ia"] = narrativa
                            guardar_estado(fresco)
                    st.success(msg)
                    st.rerun()
                else:
                    st.warning(msg)
        else:
            st.caption("Opcional: define REVMAN_ANTHROPIC_API_KEY para que un modelo pequeño redacte los informes (1 llamada).")

    narr = informes.get("narrativa_ia") or {}
    if narr.get("admin"):
        with st.expander("Resumen del admin redactado por IA", expanded=True):
            st.markdown(narr["admin"])
    for op in OPERADORES_ORDEN:
        with st.expander(f"Informe de {NOMBRES_AEROLINEA[op.value]} ({op.value})"):
            st.markdown(chip_html(op.value), unsafe_allow_html=True)
            st.markdown(informes["jugadores"][op.value])
            if narr.get(op.value):
                st.markdown("**Redactado por IA:**")
                st.markdown(narr[op.value])


@st.dialog("Guía completa del Game Master", width="large")
def dialogo_guia_gm(total_turnos: int, demanda_base: float) -> None:
    st.markdown(instrucciones_gm_md(total_turnos, demanda_base))


@st.dialog("Cómo se juega", width="large")
def dialogo_guia_jugador(op_code: str, total_turnos: int, turno1: bool) -> None:
    st.markdown(instrucciones_jugador_md(op_code, total_turnos, turno1=turno1))


def render_vista_gamemaster(estado: dict[str, Any]) -> None:
    st.markdown("## Panel del Game Master (Ejecutor)")
    g1, g2, g3, g4 = st.columns([1.2, 1.2, 1.4, 2])
    with g1:
        if st.button("📖 Instrucciones completas", key="abrir_guia_gm", type="primary", width="stretch"):
            dialogo_guia_gm(int(estado.get("total_turnos", 10)), float(estado.get("demanda_base", DEMANDA_BASE_DEFAULT)))
    with g2:
        st.download_button(
            "Descargar guía (.md)",
            data=instrucciones_gm_md(int(estado.get("total_turnos", 10)), float(estado.get("demanda_base", DEMANDA_BASE_DEFAULT))),
            file_name="guia_game_master_revman.md",
            mime="text/markdown",
            width="stretch",
        )
    with g3:
        if st.button("⏱ Reiniciar cronómetro del turno", key="reiniciar_reloj_turno", width="stretch"):
            reiniciar_turno(_ruta_reloj(), int(estado.get("turno_actual", 1)))
            st.rerun()
    with g4:
        visible_actual = bool((estado.get("opciones") or {}).get("grafica_precios", True))
        visible_nuevo = st.toggle(
            "Gráfica de precios medios visible para los jugadores",
            value=visible_actual,
            key="toggle_grafica_precios",
        )
        if visible_nuevo != visible_actual:
            with FILE_LOCK:
                fresco = cargar_estado()
                fresco.setdefault("opciones", {})["grafica_precios"] = bool(visible_nuevo)
                guardar_estado(fresco)
            st.rerun()

    with st.expander("Backup y Restauración de Partida (Recomendado para pausas entre días)", expanded=False):
        st.caption(
            "En alojamientos gratuitos en la nube el disco puede reiniciarse si la app queda inactiva. "
            "Descarga el backup al cerrar la sesión y súbelo aquí cuando vuelvas a abrirla."
        )
        b_dl, b_up = st.columns(2)
        with b_dl:
            nombre_archivo = f"revman_backup_T{estado.get('turno_actual', 1)}_{datetime.now().strftime('%Y%m%d_%H%M')}.json"
            st.download_button(
                label="Descargar backup de partida (.json)",
                data=json.dumps(estado, indent=2, ensure_ascii=False),
                file_name=nombre_archivo,
                mime="application/json",
                width="stretch",
            )
        with b_up:
            archivo_subido = st.file_uploader("Cargar archivo de backup (.json)", type=["json"], key="uploader_backup_gm")
            if archivo_subido is not None:
                if st.button("Restaurar partida desde archivo", type="primary", width="stretch"):
                    try:
                        contenido = json.loads(archivo_subido.read().decode("utf-8"))
                        ok, msg, estado_restaurado = validar_estructura_estado(contenido)
                        if not ok:
                            st.error(msg)
                        else:
                            guardar_estado(estado_restaurado)
                            reiniciar_reloj(_ruta_reloj(), int(estado_restaurado.get("turno_actual", 1)))
                            st.success(f"Partida restaurada correctamente en el Turno {estado_restaurado.get('turno_actual', 1)}.")
                            time.sleep(0.4)
                            st.rerun()
                    except Exception as exc:
                        st.error(f"No se pudo leer el archivo JSON: {exc}")

    with st.expander("Configuración de sala, PINs y operadores IA", expanded=not bool(estado.get("historial"))):
        c1, c2, c3 = st.columns(3)
        with c1:
            nuevo_total = st.number_input("Total de turnos", min_value=1, max_value=30, value=int(estado.get("total_turnos", 10)), step=1)
        with c2:
            nueva_demanda = st.number_input("Demanda base por celda", min_value=200.0, max_value=20000.0, value=float(estado.get("demanda_base", DEMANDA_BASE_DEFAULT)), step=100.0)
        with c3:
            nueva_gm_pin = st.text_input("Clave Game Master", value=str(estado.get("gm_pin", PINS_POR_DEFECTO["GM"])))

        st.markdown("**PINs por compañía y control IA:**")
        cols_op = st.columns(4)
        nuevos_pins = dict(estado.get("pins", {}))
        nuevas_ias = dict(estado.get("ia_operadores", {}))
        for idx, op in enumerate(OPERADORES_ORDEN):
            op_c = op.value
            with cols_op[idx]:
                st.markdown(chip_html(op_c), unsafe_allow_html=True)
                nuevos_pins[op_c] = st.text_input(f"PIN {op_c}", value=str(nuevos_pins.get(op_c, "")), key=f"gm_pin_{op_c}")
                nuevas_ias[op_c] = st.checkbox(f"Controlado por IA ({op_c})", value=bool(nuevas_ias.get(op_c, False)), key=f"gm_ia_{op_c}")

        b_save, b_reset = st.columns(2)
        with b_save:
            if st.button("Guardar configuración de sala", width="stretch"):
                with FILE_LOCK:
                    estado = cargar_estado()
                    estado["total_turnos"] = int(nuevo_total)
                    estado["demanda_base"] = float(nueva_demanda)
                    estado["gm_pin"] = nueva_gm_pin.strip() or PINS_POR_DEFECTO["GM"]
                    estado["pins"] = nuevos_pins
                    estado["ia_operadores"] = nuevas_ias
                    guardar_estado(estado)
                st.success("Configuración guardada.")
                st.rerun()
        with b_reset:
            if st.button("Reiniciar partida desde Turno 1", type="secondary", width="stretch"):
                nuevo_est = _estado_inicial()
                nuevo_est["total_turnos"] = int(nuevo_total)
                nuevo_est["demanda_base"] = float(nueva_demanda)
                nuevo_est["gm_pin"] = nueva_gm_pin.strip() or PINS_POR_DEFECTO["GM"]
                nuevo_est["pins"] = nuevos_pins
                nuevo_est["ia_operadores"] = nuevas_ias
                guardar_estado(nuevo_est)
                reiniciar_reloj(_ruta_reloj(), 1)
                st.warning("Partida reiniciada al Turno 1.")
                st.rerun()

    turno_act = int(estado.get("turno_actual", 1))
    total_t = int(estado.get("total_turnos", 10))
    pendientes = estado.get("jugadas_pendientes", {})
    ia_ops = estado.get("ia_operadores", {})

    if not estado.get("finalizada"):
        st.markdown(f"### Estado de recepción — Turno {turno_act} de {total_t}")
        cols_st = st.columns(4)
        for idx, op in enumerate(OPERADORES_ORDEN):
            op_c = op.value
            es_ia = bool(ia_ops.get(op_c, False))
            enviado = op_c in pendientes
            with cols_st[idx]:
                st.markdown(chip_html(op_c), unsafe_allow_html=True)
                if es_ia:
                    st.info("Automático (IA)")
                elif enviado:
                    hora = pendientes[op_c].get("enviado_en", "Recibido")
                    st.success(f"Enviado ({hora})")
                    if st.button(f"Desbloquear {op_c}", key=f"unlock_{op_c}", width="stretch"):
                        with FILE_LOCK:
                            fresco = cargar_estado()
                            fresco.get("jugadas_pendientes", {}).pop(op_c, None)
                            guardar_estado(fresco)
                        st.rerun()
                else:
                    st.warning("Pendiente de envío")

        col_exec1, col_exec2, col_exec3 = st.columns([2, 2, 1])
        with col_exec1:
            forzar_ia = st.checkbox("Completar operadores pendientes con IA si faltan", value=False)
        with col_exec2:
            if st.button(f"Ejecutar Turno {turno_act}", type="primary", width="stretch"):
                ok, msg = ejecutar_turno_actual(estado, forzar_ia_faltantes=forzar_ia)
                if ok:
                    st.success(msg)
                    time.sleep(0.4)
                    st.rerun()
                else:
                    st.error(msg)
        with col_exec3:
            if st.button("Refrescar", width="stretch"):
                st.rerun()

    if estado.get("finalizada"):
        st.divider()
        render_informes_admin(estado)

    st.divider()
    render_resumen_evolucion(estado, mostrar_finanzas=True)


def render_vista_jugador(estado: dict[str, Any], op: Operador) -> None:
    op_code = op.value
    color_op = COLORES_OPERADOR[op_code]
    color_txt = TEXTO_SOBRE_COLOR[op_code]
    fondo_op = FONDO_CELDA_OPERADOR[op_code]
    borde_op = BORDE_CELDA_OPERADOR[op_code]

    turno_act = int(estado.get("turno_actual", 1))
    total_t = int(estado.get("total_turnos", 10))
    finalizada = bool(estado.get("finalizada", False))
    historial = estado.get("historial", [])

    titulo = f"Partida finalizada ({total_t} turnos)" if finalizada else f"Turno {turno_act} de {total_t}"
    st.markdown(css_tema(op_code) + cabecera_html(op_code, titulo, PERFIL_TEXTO[op_code]), unsafe_allow_html=True)

    if finalizada:
        st.success("El Game Master ha cerrado todos los turnos. Aquí tienes tu informe y la evolución completa de todas las compañías:")
        render_informe_jugador(estado, op)
        st.divider()
        render_resumen_evolucion(estado, mostrar_finanzas=True)
        return

    ya_enviada = op_code in estado.get("jugadas_pendientes", {})
    jugada_base = obtener_ultima_jugada_operador(estado, op)

    caja_turno = (
        f"<div style=\"background:{fondo_op};border:1px solid {borde_op};border-left:4px solid {color_op};padding:8px 14px;"
        f"border-radius:8px;font-size:13px;\"><b>Instrucciones Turno {turno_act}:</b> Ajusta tus <b>Precios</b> (enteros ≥ 0 €), "
        f"tu límite <b>AU</b> (1–{CAPACIDAD_MAXIMA}) y el <b>Precio de asiento</b> (0,00 € – 15,00 €). "
        "Las casillas sombreadas no operan.</div>"
    )
    if turno_act == 1 and not ya_enviada:
        st.info(resumen_turno1_md(op_code))
        with st.expander("📖 Instrucciones del Turno 1: cómo funciona el juego y qué debes hacer (léelas antes de jugar)", expanded=True):
            st.markdown(instrucciones_jugador_md(op_code, total_t, turno1=True))
        st.markdown(caja_turno, unsafe_allow_html=True)
    else:
        # botón de guía y recordatorio del turno en una sola fila (ahorra altura)
        cab1, cab2 = st.columns([1.9, 4.1], vertical_alignment="center")
        with cab1:
            if st.button("📖 Cómo se juega", key=f"guia_{op_code}_{turno_act}", width="stretch"):
                dialogo_guia_jugador(op_code, total_t, turno_act == 1)
        with cab2:
            if not ya_enviada:
                st.markdown(caja_turno, unsafe_allow_html=True)

    if historial:
        col_t1, col_main = st.columns([1, 1.15])
    else:
        col_t1, col_main = None, st.container()

    with col_main:
        with st.container(key="panel_jugada" if historial else "panel_jugada_libre", **({"height": 700, "border": False} if historial else {})):
            if ya_enviada:
                st.info(
                    f"Tu jugada para el **Turno {turno_act}** ya ha sido enviada al Game Master. "
                    "Cuando el Game Master ejecute el turno, pulsa **Actualizar estado** para pasar al siguiente."
                )
                if st.button("Actualizar estado", type="primary"):
                    st.rerun()
            else:

                with st.expander("Rellenar la matriz: precio y AU, solo precio o solo AU"):
                    cu1, cu2 = st.columns(2)
                    with cu1:
                        p_unico = st.number_input("Precio único (€)", min_value=0, step=1, value=75, key=f"pu_{op_code}_{turno_act}")
                    with cu2:
                        au_unico = st.number_input(f"AU único (1–{CAPACIDAD_MAXIMA})", min_value=1, max_value=CAPACIDAD_MAXIMA, step=1, value=120, key=f"auu_{op_code}_{turno_act}")

                    def _rellenar(con_precio: bool, con_au: bool) -> None:
                        for h in HORARIOS_LISTA:
                            for d_idx, _ in enumerate(DIAS_LISTA):
                                if (h.value, d_idx) not in BLOQUEADAS:
                                    if con_precio:
                                        st.session_state[f"p_{op_code}_{turno_act}_{h.value}_{d_idx}"] = int(p_unico)
                                    if con_au:
                                        st.session_state[f"au_{op_code}_{turno_act}_{h.value}_{d_idx}"] = int(au_unico)
                        st.rerun()

                    bf1, bf2, bf3 = st.columns(3)
                    with bf1:
                        if st.button("Rellenar precio y AU", key=f"fill_pau_{op_code}_{turno_act}", width="stretch"):
                            _rellenar(True, True)
                    with bf2:
                        if st.button("Rellenar solo precio", key=f"fill_p_{op_code}_{turno_act}", width="stretch"):
                            _rellenar(True, False)
                    with bf3:
                        if st.button("Rellenar solo AU", key=f"fill_au_{op_code}_{turno_act}", width="stretch"):
                            _rellenar(False, True)
                    st.caption("Cada opción solo cambia lo que indica; después puedes ajustar casilla a casilla.")

                valores_prev: dict[tuple[str, int], tuple[int, int]] = {}
                for ent in jugada_base.get("entradas", []):
                    valores_prev[(str(ent["horario"]), int(ent["dia_idx"]))] = (
                        max(0, int(round(float(ent["precio"])))),
                        min(CAPACIDAD_MAXIMA, max(1, int(ent["au"]))),
                    )

                with st.form(key=f"form_jugada_{op_code}_{turno_act}"):
                    seat_val = st.number_input(
                        "Precio asiento (€, máx. 15,00 €)",
                        min_value=0.0,
                        max_value=15.0,
                        step=0.5,
                        value=float(min(15.0, max(0.0, float(jugada_base.get("precio_asiento", 8.0))))),
                    )

                    st.markdown(css_matriz_jugada(), unsafe_allow_html=True)
                    ANCHOS = [1.0] + [1.0] * 7
                    entradas_form = []
                    with st.container(key="matriz_jugada"):
                        hdr_cols = st.columns(ANCHOS)
                        hdr_cols[0].markdown(
                            f"<div style='background:{color_op};color:{color_txt};padding:7px 4px;border-radius:6px;font-weight:800;text-align:center;font-size:.85rem;'>€ / AU</div>",
                            unsafe_allow_html=True,
                        )
                        for idx, d in enumerate(DIAS_LISTA):
                            hdr_cols[idx + 1].markdown(
                                f"<div style='background:{color_op};color:{color_txt};padding:7px 4px;border-radius:6px;font-weight:800;text-align:center;font-size:.85rem;'>{d.value}</div>",
                                unsafe_allow_html=True,
                            )

                        for f_idx, h in enumerate(HORARIOS_LISTA):
                            h_val = h.value
                            st.markdown(
                                f"<div class='rm-franja' style='background:{color_op};color:{color_txt};'>{h_val.capitalize()}</div>",
                                unsafe_allow_html=True,
                            )
                            row_cols = st.columns(ANCHOS)
                            with row_cols[0]:
                                st.text_input("Fila precio", value="Precio", disabled=True, label_visibility="collapsed", key=f"lblf_{op_code}_{turno_act}_{f_idx}")
                                st.text_input("Fila AU", value="AU", disabled=True, label_visibility="collapsed", key=f"lbld_{op_code}_{turno_act}_{f_idx}")
                            for d_idx, _ in enumerate(DIAS_LISTA):
                                with row_cols[d_idx + 1]:
                                    if (h_val, d_idx) in BLOQUEADAS:
                                        st.text_input("No opera (precio)", value="No opera", disabled=True, label_visibility="collapsed", key=f"blq1_{op_code}_{turno_act}_{f_idx}_{d_idx}")
                                        st.text_input("No opera (AU)", value="—", disabled=True, label_visibility="collapsed", key=f"blq2_{op_code}_{turno_act}_{f_idx}_{d_idx}")
                                    else:
                                        p_def, au_def = valores_prev.get((h_val, d_idx), (75, 120))
                                        p_in = st.number_input(
                                            "Precio €",
                                            min_value=0,
                                            step=1,
                                            value=int(p_def),
                                            label_visibility="collapsed",
                                            key=f"p_{op_code}_{turno_act}_{h_val}_{d_idx}",
                                        )
                                        au_in = st.number_input(
                                            "AU",
                                            min_value=1,
                                            max_value=CAPACIDAD_MAXIMA,
                                            step=1,
                                            value=int(au_def),
                                            label_visibility="collapsed",
                                            key=f"au_{op_code}_{turno_act}_{h_val}_{d_idx}",
                                        )
                                        entradas_form.append({
                                            "horario": h_val,
                                            "slot": SlotTarifario.UNICO.value,
                                            "dia_idx": d_idx,
                                            "precio": int(p_in),
                                            "au": int(au_in),
                                        })
                    st.caption("Cada franja tiene dos filas: la de arriba es el **precio** (€) y la de abajo el **AU** (asientos que autorizas vender en este turno).")

                    enviado_btn = st.form_submit_button(f"Enviar jugada Turno {turno_act}", type="primary", width="stretch")
                    if enviado_btn:
                        jugada_clean = sanear_jugada_humana({
                            "operador": op_code,
                            "turno": turno_act,
                            "precio_asiento": float(seat_val),
                            "entradas": entradas_form,
                        })
                        jugada_clean["enviado_en"] = datetime.now().strftime("%H:%M:%S")
                        turno_cambiado = False
                        with FILE_LOCK:  # leer-modificar-guardar atómico: dos envíos simultáneos no se pisan
                            estado_fresco = cargar_estado()
                            if int(estado_fresco.get("turno_actual", 1)) != turno_act or estado_fresco.get("finalizada"):
                                turno_cambiado = True
                            else:
                                estado_fresco.setdefault("jugadas_pendientes", {})[op_code] = jugada_clean
                                guardar_estado(estado_fresco)
                        if turno_cambiado:
                            st.warning("El turno ya cambió en el servidor. Recargando...")
                            st.rerun()
                        st.success(f"Jugada del Turno {turno_act} enviada correctamente.")
                        time.sleep(0.3)
                        st.rerun()
    if historial and col_t1 is not None:
        with col_t1:
            with st.container(key="panel_t1", height=700, border=False):
                ultimo_reg = historial[-1]
                prev_t = int(ultimo_reg["turno"])
                datos_op = ultimo_reg["operadores"][op_code]
                tablas_op = ultimo_reg["tablas_por_operador"][op_code]
                precios_comp = ultimo_reg["precios_competencia_t1"]

                st.markdown(f"#### Datos de T-1 · cierre del turno {prev_t}")
                ocup_pct = min(100.0, float(datos_op.get("ocupacion_acum_pct", 0.0)))
                tarjetas = [
                    ("Asientos T-1", f"{datos_op['asientos']}"),
                    ("Ingresos T-1", fmt_eur(datos_op["ingresos"])),
                    ("Ocupación acum.", f"{ocup_pct:.1f} %"),
                    ("Ingresos acum.", fmt_eur(datos_op["ingresos_acum"])),
                ]
                st.markdown(
                    "<style>.rm-kpis{display:grid;grid-template-columns:repeat(2,1fr);gap:8px;margin:2px 0 12px 0;}"
                    f".rm-kpi{{background:{fondo_op};border:1px solid {borde_op};border-left:4px solid {color_op};border-radius:8px;padding:6px 10px;}}"
                    ".rm-kpi small{display:block;font-size:11px;color:#64748b;line-height:1.2;}"
                    f".rm-kpi b{{font-size:17px;color:{color_op};line-height:1.25;white-space:nowrap;}}</style>"
                    "<div class='rm-kpis'>" + "".join(f"<div class='rm-kpi'><small>{t}</small><b>{v}</b></div>" for t, v in tarjetas) + "</div>",
                    unsafe_allow_html=True,
                )

                css_t1 = """
                <style>
                  table.matriz-3x7 { border-collapse: collapse; width: 100%; font-size: 12px; margin-bottom: 12px; }
                  table.matriz-3x7 th, table.matriz-3x7 td { border: 1px solid #cbd5e1; padding: 5px; text-align: center; }
                  td.celda-bloqueada { background: #cbd5e1 !important; }
                  table.matriz-3x7 th.th-titulo { text-align: left; font-size: 12px; font-weight: 800; padding: 5px 8px; }
                  table.matriz-alineada { table-layout: fixed; }
                  table.matriz-alineada th, table.matriz-alineada td { padding: 5px 3px; overflow: hidden; }
                  table.matriz-3x7 th, table.matriz-3x7 td { font-variant-numeric: tabular-nums; }
                  .comp-badge { display: inline-block; font-weight: 700; font-size: 12px; padding: 3px 10px; border-radius: 4px 4px 0 0; }
                </style>
                """

                def _tabla(titulo_m: str, clave_m: str) -> str:
                    return _render_matriz_3x7(
                        titulo_m, tablas_op[clave_m], BLOQUEADAS,
                        color_cabecera=color_op, color_etiqueta=color_op, color_texto=color_txt, fondo_celda=fondo_op,
                    )

                # Lo más importante para decidir, arriba: pick-up y ocupación
                st.markdown(css_t1 + _tabla("Pick Up (T-1)", "pickup") + _tabla("Ocup T-1", "ocupacion"), unsafe_allow_html=True)

                st.markdown("**Precios de competencia (T-1)**")
                html_comp = css_t1
                for code in ["FR", "UX", "VY", "U2"]:
                    if code in precios_comp:
                        html_comp += _render_bloque_competidor_t1(code, precios_comp[code], BLOQUEADAS, COLORES_OPERADOR[code])
                st.markdown(html_comp, unsafe_allow_html=True)

                st.markdown("**Más datos de tu operativa (T-1)**")
                st.markdown(
                    css_t1
                    + "".join(
                        _tabla(t, c)
                        for t, c in [
                            ("IM T-1", "im_actual"),
                            ("Precios (T-1)", "precios"),
                            ("AU (T-1)", "au"),
                            ("Rev tiquet T-1", "rev_tiquet"),
                            ("Rev Total T-1", "rev_actual"),
                        ]
                    ),
                    unsafe_allow_html=True,
                )

                if (estado.get("opciones") or {}).get("grafica_precios", True):
                    st.markdown("**Evolución de precios medios ofertados (todas las compañías)**")
                    df_pm = construir_dataframes_evolucion(historial).get("precios_medios")
                    if df_pm is not None and len(df_pm) >= 2:
                        st.line_chart(df_pm, color=_colores_columnas(df_pm), height=260)
                        st.caption("Precio medio de los 17 vuelos de cada compañía en cada turno, hasta T-1.")
                    else:
                        st.caption("La gráfica aparecerá cuando haya al menos dos turnos jugados.")

def main() -> None:
    st.set_page_config(page_title="RevMan Multijugador", layout="wide")
    st.markdown(pie_html_streamlit(), unsafe_allow_html=True)
    estado = cargar_estado()
    render_cronometro(estado)

    with st.sidebar:
        st.title("RevMan Multijugador")
        st.caption(f"Turno actual: {estado.get('turno_actual', 1)} / {estado.get('total_turnos', 10)} | Sync: {estado.get('ultima_actualizacion', '')}")
        rol_elegido = st.selectbox(
            "Selecciona tu rol",
            ["Game Master (Ejecutor)", "UX", "FR", "U2", "VY"],
        )
        pin_ingresado = st.text_input("PIN de acceso", type="password")
        if st.button("Actualizar vista", width="stretch"):
            st.rerun()

    if rol_elegido == "Game Master (Ejecutor)":
        if not pin_correcto(pin_ingresado, str(estado.get("gm_pin", ""))):
            st.warning("Introduce la clave del Game Master en la barra lateral.")
            return
        inseguros = pins_por_defecto_en_uso(estado)
        if inseguros:
            st.error(
                "Seguridad: se están usando PINs por defecto para: "
                + ", ".join(inseguros)
                + ". Cámbialos en «Configuración de sala» o define las variables/secrets "
                "REVMAN_GM_PIN y REVMAN_PIN_UX/FR/U2/VY antes de abrir la sala a los jugadores."
            )
        render_vista_gamemaster(estado)
    else:
        op = Operador(rol_elegido)
        st.markdown(css_tema(op.value), unsafe_allow_html=True)
        pin_esperado = str(estado.get("pins", {}).get(op.value, ""))
        if not pin_correcto(pin_ingresado, pin_esperado):
            st.warning(f"Introduce el PIN de **{op.value}** en la barra lateral para acceder a tu tablero.")
            return
        render_vista_jugador(estado, op)


if __name__ == "__main__":
    main()
