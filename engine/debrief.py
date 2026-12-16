# Idea original: Francesc Paloma · Edición y desarrollo: Javier Subirats
# Licencia: CC BY-NC-ND 4.0 (https://creativecommons.org/licenses/by-nc-nd/4.0/)
"""Informes finales de la partida (sin Streamlit).

Diseño orientado a **consumir pocos tokens**: todo el análisis es determinista y se calcula en
Python a partir del historial (métricas, comparación con el mercado y detección de patrones).
El texto de cada informe se genera con plantillas, sin coste. Opcionalmente, un único modelo
pequeño puede *redactar* mejor esos mismos hallazgos con una sola llamada para toda la sala
(ver ``construir_carga_llm`` / ``narrar_con_llm``); si no hay clave o falla, se usan las plantillas.
"""
from __future__ import annotations

import json
import math
import urllib.error
import urllib.request
from datetime import datetime
from typing import Any, Optional

CAPACIDAD = 180
OPS = ["UX", "FR", "U2", "VY"]
NOMBRES = {"UX": "Air Europa", "FR": "Ryanair", "U2": "easyJet", "VY": "Vueling"}
DIAS = ["Lun", "Mar", "Mié", "Jue", "Vie", "Sáb", "Dom"]
FRANJAS = ["Mañana", "medio dia", "tarde"]

MODELO_LLM_DEFECTO = "claude-haiku-5-5"


# ------------------------------------------------------------------ utilidades
def _media(xs: list[float]) -> float:
    return sum(xs) / len(xs) if xs else 0.0


def _cv(xs: list[float]) -> float:
    m = _media(xs)
    if m <= 0 or len(xs) < 2:
        return 0.0
    return math.sqrt(sum((x - m) ** 2 for x in xs) / len(xs)) / m


def _eur(x: float) -> str:
    return f"{int(round(x)):,}".replace(",", ".") + " €"


def _pct(x: float) -> str:
    return f"{x:.0f} %"


def _precios_turno(reg: dict, op: str) -> list[float]:
    ent = reg.get("jugadas_por_operador", {}).get(op, {}).get("entradas", [])
    return [float(e["precio"]) for e in ent]


def _acumulado_celdas(historial: list[dict], op: str) -> dict[tuple[str, int], list[int]]:
    """Ocupación acumulada por celda al final de cada turno."""
    cum: dict[tuple[str, int], list[int]] = {}
    corriente: dict[tuple[str, int], int] = {}
    for reg in historial:
        det = reg.get("celdas_detalle", {}).get(op, {})
        for h in FRANJAS:
            for d, info in enumerate(det.get(h, [])):
                if not info:
                    continue
                k = (h, d)
                corriente[k] = min(CAPACIDAD, corriente.get(k, 0) + int(info.get("pickup", 0) or 0))
                cum.setdefault(k, []).append(corriente[k])
    return cum


# ------------------------------------------------------------------ métricas por compañía
def calcular_metricas(historial: list[dict], total_turnos: int) -> dict[str, dict[str, Any]]:
    """KPIs de cada compañía y comparación con el mercado."""
    m: dict[str, dict[str, Any]] = {}
    for op in OPS:
        rev = coste = 0.0
        pax = 0
        anc = 0.0
        perdida = 0
        slots = 0
        for reg in historial:
            o = reg["operadores"][op]
            rev += float(o["ingresos"])
            coste += float(o["costes"])
            pax += int(o["asientos"])
            slots = max(slots, int(reg.get("slots_operados", {}).get(op, 0)))
            for h, fila in reg.get("celdas_detalle", {}).get(op, {}).items():
                for info in fila:
                    if info:
                        anc += float(info.get("rev_actual", 0.0)) - float(info.get("rev_tiquet", 0.0))
                        perdida += int(info.get("perdida", 0) or 0)
        slots = slots or 17
        cap = slots * CAPACIDAD
        yield_pax = rev / pax if pax else 0.0
        m[op] = {
            "ingresos": round(rev, 2),
            "costes": round(coste, 2),
            "beneficio": round(rev - coste, 2),
            "pax": pax,
            "lf": 100.0 * pax / cap if cap else 0.0,
            "yield": yield_pax,
            "lf_equilibrio": (100.0 * coste / (yield_pax * cap)) if yield_pax else 100.0,
            "ancillaries": round(anc, 2),
            "perdida_pax": perdida,
            "slots": slots,
        }

    # series temporales de precio medio y comparación con el resto del mercado
    for op in OPS:
        idx, propios = [], []
        for reg in historial:
            own = _media(_precios_turno(reg, op))
            otros = _media([_media(_precios_turno(reg, o)) for o in OPS if o != op])
            propios.append(own)
            idx.append(own / otros if otros else 1.0)
        n = len(propios)
        mitad = max(1, int(round(0.5 * n)))
        m[op]["indice_precio"] = _media(idx)
        m[op]["precio_inicial"] = _media(propios[:mitad])
        m[op]["precio_final"] = _media(propios[mitad:]) if propios[mitad:] else propios[-1]
        m[op]["ratio_tardio"] = (m[op]["precio_final"] / m[op]["precio_inicial"]) if m[op]["precio_inicial"] else 1.0
        cvs = [_cv(_precios_turno(reg, op)) for reg in historial]
        m[op]["dispersion_precio"] = _media(cvs)
        asientos = [float(reg["jugadas_por_operador"][op].get("precio_asiento", 0.0)) for reg in historial]
        m[op]["precio_asiento"] = _media(asientos)

    cap_ref = {op: m[op]["slots"] * CAPACIDAD for op in OPS}
    for clave, orden_desc in (("beneficio", True), ("ingresos", True), ("lf", True), ("yield", True)):
        ranking = sorted(OPS, key=lambda o: m[o][clave], reverse=orden_desc)
        for pos, o in enumerate(ranking, 1):
            m[o][f"rank_{clave}"] = pos
    m["_mercado"] = {  # type: ignore[assignment]
        "yield": _media([m[o]["yield"] for o in OPS]),
        "lf": _media([m[o]["lf"] for o in OPS]),
        "precio_asiento": _media([m[o]["precio_asiento"] for o in OPS]),
    }
    return m


# ------------------------------------------------------------------ hallazgos
def _hallazgos_operador(historial: list[dict], op: str, total_turnos: int, m: dict[str, dict[str, Any]]) -> list[dict]:
    k = m[op]
    mercado = m["_mercado"]  # type: ignore[index]
    T = max(1, total_turnos)
    res: list[dict] = []

    def add(tipo: str, codigo: str, prioridad: int, texto: str, accion: str = "") -> None:
        res.append({"tipo": tipo, "codigo": codigo, "prioridad": prioridad, "texto": texto, "accion": accion})

    cum = _acumulado_celdas(historial, op)
    precios_idx = k["indice_precio"]

    # --- fallos ---
    if k["lf"] < 65:
        add("fallo", "ocupacion_baja", 90,
            f"Volaste con solo el {_pct(k['lf'])} de ocupación (la media del mercado fue {_pct(mercado['lf'])}).",
            "Revisa las celdas con menos ocupación y baja precio o sube el AU antes de que se acerque la fecha de vuelo.")
    if k["beneficio"] < 0:
        add("fallo", "bajo_equilibrio", 95,
            f"Cerraste en pérdidas ({_eur(k['beneficio'])}): "
            + (f"con tu yield ni al 100 % de ocupación habrías cubierto costes (lograste {_pct(k['lf'])})."
               if k["lf_equilibrio"] > 100 else
               f"necesitabas un {_pct(k['lf_equilibrio'])} de ocupación para equilibrar y lograste {_pct(k['lf'])}."),
            "Sube el yield en las celdas de negocio (mañanas entre semana y tardes de jueves/viernes) en lugar de competir solo en precio.")

    cell_sold = {kk: next((i + 1 for i, v in enumerate(vs) if v >= CAPACIDAD - 2), None) for kk, vs in cum.items()}
    tempranas = [kk for kk, t in cell_sold.items() if t is not None and t <= max(2, int(round(0.6 * T)))]
    if len(tempranas) >= 3 and precios_idx <= 1.05:
        add("fallo", "dilucion_temprana", 85,
            f"Llenaste {len(tempranas)} vuelos antes del turno {int(round(0.6 * T)) + 1} con precios por debajo o en línea con el mercado "
            "(venta barata demasiado pronto, que desplaza a pasajeros de negocio que pagan más tarde).",
            "Limita el AU en los primeros turnos (p. ej. 60-100) y reserva plazas para los turnos finales con precio más alto.")
    agotados_antes_final = [kk for kk, t in cell_sold.items() if t is not None and t <= T - 3]
    if len(agotados_antes_final) >= 4 and len(tempranas) < 3:
        add("fallo", "sin_inventario_tardio", 70,
            f"{len(agotados_antes_final)} vuelos quedaron agotados antes de los últimos 3 turnos, justo cuando la demanda de negocio paga más.",
            "Protege inventario: sube el precio al acercarse al 100 % o baja el AU de las celdas que se llenan primero.")
    if k["pax"] and k["perdida_pax"] / k["pax"] >= 0.04:
        perdido = k["perdida_pax"] * (k["yield"] or 0)
        add("fallo", "demanda_perdida", 75,
            f"Rechazaste unos {k['perdida_pax']} pasajeros por AU agotado o avión lleno (≈ {_eur(perdido)} de ingresos posibles).",
            "Si una celda se agota, sube el precio o amplía el AU: tenías demanda dispuesta a pagar más.")
    if k["ratio_tardio"] < 1.12:
        add("fallo", "precio_estatico", 80,
            f"Tus precios apenas cambiaron entre la primera y la segunda mitad de la partida (+{(k['ratio_tardio'] - 1) * 100:.0f} %).",
            "La demanda tardía es menos sensible al precio: planifica una subida progresiva de precio a medida que se acerca el vuelo.")
    if k["dispersion_precio"] < 0.07:
        add("fallo", "precio_plano", 72,
            "Aplicaste prácticamente el mismo precio en todas las franjas y días (sin segmentar).",
            "Diferencia precios: más altos en mañanas laborables y viernes/domingos tarde; más bajos en medio día y fines de semana flojos.")
    if k["precio_asiento"] < 3:
        add("fallo", "ancillaries_bajo", 55,
            f"Cobraste muy poco por el asiento (media {k['precio_asiento']:.1f} €), renunciando a ingresos auxiliares.",
            "Prueba con 8-12 € de precio de asiento; el efecto sobre la demanda es pequeño frente al ingreso extra.")
    elif k["precio_asiento"] > 13.5 and k["lf"] < 75:
        add("fallo", "ancillaries_alto", 50,
            f"Tu precio de asiento ({k['precio_asiento']:.1f} €) encarece el billete efectivo y pudo restar demanda.",
            "Reduce el precio de asiento si tu ocupación no acompaña.")
    flojas = sorted(((v[-1], kk) for kk, v in cum.items() if v and v[-1] < 0.5 * CAPACIDAD))
    if len(flojas) >= 3:
        peor = ", ".join(f"{h} {DIAS[d]} ({v / CAPACIDAD * 100:.0f} %)" for v, (h, d) in flojas[:3])
        add("fallo", "celdas_flojas", 60,
            f"{len(flojas)} vuelos acabaron por debajo del 50 % de ocupación; los peores: {peor}.",
            "En esas celdas baja el precio de forma selectiva en los primeros turnos para asegurar una base de reservas.")
    if precios_idx > 1.15 and k["lf"] < 70:
        add("fallo", "caro_vs_mercado", 78,
            f"Tu precio medio fue un {(precios_idx - 1) * 100:.0f} % superior al del resto y no lo compensó la ocupación.",
            "Acerca tu precio al mercado salvo en las celdas donde tu producto aporta valor (negocio).")
    if precios_idx < 0.9 and k["lf"] > 92:
        add("fallo", "barato_vs_mercado", 74,
            f"Vendiste casi todo ({_pct(k['lf'])}) con precios un {(1 - precios_idx) * 100:.0f} % por debajo del mercado: dejaste dinero sobre la mesa.",
            "Cuando llenas con facilidad es señal de que puedes subir precio sin perder volumen.")

    # --- aciertos ---
    if k["rank_beneficio"] <= 2:
        add("acierto", "beneficio_top", 50, f"Terminaste en el puesto {k['rank_beneficio']} de 4 en beneficio ({_eur(k['beneficio'])}).")
    if k["ratio_tardio"] >= 1.2:
        add("acierto", "precio_dinamico", 45, f"Subiste el precio un {(k['ratio_tardio'] - 1) * 100:.0f} % en la segunda mitad: buena lectura de la curva de reservas.")
    if k["dispersion_precio"] >= 0.12:
        add("acierto", "segmentacion", 40, "Segmentaste bien los precios por franja y día.")
    if k["lf"] >= 80 and k["yield"] >= mercado["yield"]:
        add("acierto", "lf_y_yield", 42, f"Combinaste alta ocupación ({_pct(k['lf'])}) con un yield por encima de la media del mercado.")
    if k["lf"] - k["lf_equilibrio"] >= 10 and k["beneficio"] > 0:
        add("acierto", "margen_seguridad", 38, f"Tu ocupación superó en {k['lf'] - k['lf_equilibrio']:.0f} puntos la de equilibrio.")

    res.sort(key=lambda x: -x["prioridad"])
    return res


# ------------------------------------------------------------------ informes en texto
def _texto_jugador(op: str, m: dict[str, dict[str, Any]], hallazgos: list[dict], total_turnos: int) -> str:
    k = m[op]
    fallos = [h for h in hallazgos if h["tipo"] == "fallo"][:3]
    aciertos = [h for h in hallazgos if h["tipo"] == "acierto"][:2]
    mercado_yield = m["_mercado"]["yield"]  # type: ignore[index]
    if k["lf_equilibrio"] > 100:
        equilibrio = (
            f"Con ese yield ni llenando el 100 % de los asientos habrías cubierto costes "
            f"(necesitabas {_pct(k['lf_equilibrio'])})."
        )
    elif k["beneficio"] >= 0:
        equilibrio = f"Tu ocupación de equilibrio era del {_pct(k['lf_equilibrio'])}, así que superaste el umbral de rentabilidad."
    else:
        equilibrio = f"Tu ocupación de equilibrio era del {_pct(k['lf_equilibrio'])} y no llegaste a ella."
    lineas = [
        f"### Informe final · {NOMBRES[op]} ({op})",
        f"**Resultado:** puesto **{k['rank_beneficio']}/4** en beneficio ({_eur(k['beneficio'])}), "
        f"**{k['rank_ingresos']}/4** en ingresos ({_eur(k['ingresos'])}).",
        f"**Qué ocurrió:** ocupaste el {_pct(k['lf'])} de tus asientos con un yield de {k['yield']:.0f} €/pasajero "
        f"(mercado: {mercado_yield:.0f} €). {equilibrio} "
        f"Tu precio medio fue un {abs(k['indice_precio'] - 1) * 100:.0f} % "
        f"{'superior' if k['indice_precio'] >= 1 else 'inferior'} al del resto.",
    ]
    if aciertos:
        lineas.append("**Lo que hiciste bien:**\n" + "\n".join(f"- {a['texto']}" for a in aciertos))
    if fallos:
        lineas.append("**Posibles fallos:**\n" + "\n".join(f"- {f['texto']}" for f in fallos))
        lineas.append("**Puntos de mejora:**\n" + "\n".join(f"- {f['accion']}" for f in fallos if f["accion"]))
    else:
        lineas.append("**Posibles fallos:** no se detectan errores relevantes. Prueba a ajustar precios por celda para exprimir el margen.")
    return "\n\n".join(lineas)


def _texto_admin(m: dict[str, dict[str, Any]], hallazgos: dict[str, list[dict]], total_turnos: int) -> str:
    orden = sorted(OPS, key=lambda o: -m[o]["beneficio"])
    filas = ["| Pos. | Compañía | Beneficio | Ingresos | Ocupación | Yield | Eq. ocup. |", "|---|---|---|---|---|---|---|"]
    for pos, o in enumerate(orden, 1):
        k = m[o]
        filas.append(
            f"| {pos} | {NOMBRES[o]} ({o}) | {_eur(k['beneficio'])} | {_eur(k['ingresos'])} | "
            f"{_pct(k['lf'])} | {k['yield']:.0f} € | {_pct(k['lf_equilibrio'])} |"
        )
    lineas = [f"### Informe del Game Master · partida de {total_turnos} turnos", "\n".join(filas)]

    por_jugador = []
    for o in orden:
        fallos = [h for h in hallazgos[o] if h["tipo"] == "fallo"]
        aciertos = [h for h in hallazgos[o] if h["tipo"] == "acierto"]
        top_f = fallos[0]["texto"] if fallos else "sin fallos relevantes"
        top_m = fallos[0]["accion"] if fallos and fallos[0]["accion"] else "mantener la estrategia"
        top_a = aciertos[0]["texto"] if aciertos else "—"
        por_jugador.append(f"- **{NOMBRES[o]} ({o}):** {top_a} · Fallo principal: {top_f} · Mejora: {top_m}")
    lineas.append("**Resumen por jugador**\n" + "\n".join(por_jugador))

    # patrones comunes (aparecen en 2 o más jugadores)
    cuenta: dict[str, list[str]] = {}
    texto_cod: dict[str, str] = {}
    for o in OPS:
        for h in hallazgos[o]:
            if h["tipo"] == "fallo":
                cuenta.setdefault(h["codigo"], []).append(o)
                texto_cod[h["codigo"]] = h["accion"]
    comunes = sorted(((len(v), c, v) for c, v in cuenta.items() if len(v) >= 2), reverse=True)
    if comunes:
        lineas.append(
            "**Errores comunes para comentar en clase**\n"
            + "\n".join(f"- {c.replace('_', ' ')} ({', '.join(v)}): {texto_cod[c]}" for _, c, v in comunes[:4])
        )
    return "\n\n".join(lineas)


def generar_informes(historial: list[dict], total_turnos: int) -> dict[str, Any]:
    """Informes deterministas (coste de tokens: cero) para cada jugador y para el admin."""
    m = calcular_metricas(historial, total_turnos)
    hall = {op: _hallazgos_operador(historial, op, total_turnos, m) for op in OPS}
    kpis = {
        op: {k: (round(v, 2) if isinstance(v, float) else v) for k, v in m[op].items()}
        for op in OPS
    }
    return {
        "generado_en": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
        "total_turnos": total_turnos,
        "kpis": kpis,
        "hallazgos": hall,
        "jugadores": {op: _texto_jugador(op, m, hall[op], total_turnos) for op in OPS},
        "admin": _texto_admin(m, hall, total_turnos),
        "narrativa_ia": None,
    }


# ------------------------------------------------------------------ redacción opcional con un modelo pequeño
def construir_carga_llm(informes: dict[str, Any]) -> dict[str, Any]:
    """Datos mínimos para que el modelo redacte: KPIs clave y códigos de hallazgo (sin textos largos)."""
    claves = ("beneficio", "ingresos", "lf", "yield", "lf_equilibrio", "indice_precio", "ratio_tardio",
              "rank_beneficio", "perdida_pax", "precio_asiento")
    carga: dict[str, Any] = {}
    for op in OPS:
        k = informes["kpis"][op]
        carga[op] = {
            "nombre": NOMBRES[op],
            **{c: round(float(k[c]), 2) if isinstance(k[c], (int, float)) else k[c] for c in claves},
            "fallos": [h["codigo"] for h in informes["hallazgos"][op] if h["tipo"] == "fallo"][:3],
            "aciertos": [h["codigo"] for h in informes["hallazgos"][op] if h["tipo"] == "acierto"][:2],
        }
    return carga


PROMPT_SISTEMA = (
    "Eres profesor de Revenue Management. Recibes KPIs y códigos de hallazgo de 4 aerolíneas que jugaron un "
    "simulador de 10 turnos (ocio reserva pronto y es sensible al precio; negocio reserva tarde y paga más). "
    "Redacta en español, tono claro y constructivo: para cada compañía un resumen de máximo 90 palabras "
    "(qué ocurrió, posibles fallos, 2 mejoras concretas) y para el admin un resumen comparativo de máximo "
    "140 palabras con lecciones comunes. Usa solo los datos recibidos. Responde ÚNICAMENTE con JSON: "
    '{"UX":"...","FR":"...","U2":"...","VY":"...","admin":"..."}'
)


def narrar_con_llm(
    informes: dict[str, Any],
    api_key: str,
    modelo: str = MODELO_LLM_DEFECTO,
    timeout: int = 40,
) -> tuple[Optional[dict[str, str]], str]:
    """Una única llamada para toda la sala. Devuelve (narrativa | None, mensaje)."""
    if not api_key:
        return None, "No hay clave de API configurada."
    cuerpo = {
        "model": modelo,
        "max_tokens": 900,
        "system": PROMPT_SISTEMA,
        "messages": [{"role": "user", "content": json.dumps(construir_carga_llm(informes), ensure_ascii=False)}],
    }
    req = urllib.request.Request(
        "https://api.anthropic.com/v1/messages",
        data=json.dumps(cuerpo).encode("utf-8"),
        headers={"content-type": "application/json", "x-api-key": api_key, "anthropic-version": "2023-06-01"},
        method="POST",
    )
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            data = json.loads(resp.read().decode("utf-8"))
        texto = "".join(b.get("text", "") for b in data.get("content", []) if b.get("type") == "text")
        texto = texto.strip().removeprefix("```json").removesuffix("```").strip()
        out = json.loads(texto)
        if not all(k in out for k in OPS + ["admin"]):
            return None, "La respuesta del modelo no tenía el formato esperado."
        uso = data.get("usage", {})
        return {k: str(out[k]) for k in OPS + ["admin"]}, (
            f"Narrativa generada ({uso.get('input_tokens', '?')} tokens de entrada, {uso.get('output_tokens', '?')} de salida)."
        )
    except (urllib.error.URLError, TimeoutError, json.JSONDecodeError, KeyError, ValueError) as exc:
        return None, f"No se pudo generar la narrativa con IA ({type(exc).__name__}). Se mantienen los informes estándar."
