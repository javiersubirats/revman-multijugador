# Idea original: Francesc Paloma · Edición y desarrollo: Javier Subirats
# Licencia: CC BY-NC-ND 4.0 (https://creativecommons.org/licenses/by-nc-nd/4.0/)
"""RevMan Red: simulador multijugador de la red (por defecto 2x2: 2 cortos, 2 largos y 2 conectantes; 4 alianzas × 6 analistas)."""
from __future__ import annotations

import hmac
import json
import os
import secrets
import threading
from datetime import datetime
from pathlib import Path
from typing import Any

import altair as alt
import pandas as pd
import streamlit as st

from engine.formato import leer as _leer, num as _num, pct as _pct
from engine.red_juego import (
    RedJuego, ck, jugada_ia, resumen_final, simular_turno_red, sk,
)
from engine.debrief_red import informe_alianza, informe_analista, informe_gm, spoilage_rol
from engine.reloj import CSS_CRONOMETRO, avanzar_reloj, cargar_reloj, html_cronometro, reiniciar_reloj, reiniciar_turno
from ui.credits import pie_html_streamlit
from ui.instrucciones_red import instrucciones_analista_md, instrucciones_gm_md
from ui.themes import COLOR_GRAFICO, cola_html, tema

RAIZ = Path(__file__).resolve().parent
ESTADO_DIR = Path(os.environ.get("REVMAN_RED_DIR") or RAIZ / "salida_red")
ESTADO_FILE = ESTADO_DIR / "estado_red.json"
FILE_LOCK = threading.RLock()
RED = RedJuego(Path(os.environ.get("REVMAN_RED_CONFIG") or RAIZ / "config" / "red_2x2.json"))
TOTAL_TURNOS_DEFECTO = 10


# ----------------------------------------------------------------------------- estado
def _secreto(clave: str, defecto: str) -> str:
    try:
        v = st.secrets.get(clave)
        if v:
            return str(v)
    except Exception:
        pass
    return os.environ.get(clave, defecto)


def _estado_inicial(total_turnos: int = TOTAL_TURNOS_DEFECTO, semilla: int = 2024) -> dict[str, Any]:
    pins = {"GM": _secreto("REVMAN_GM_PIN", "admin123")}
    for r in RED.roles():
        pins[r] = _secreto("REVMAN_PIN_" + r.replace(":", "_").replace("-", ""), f"{secrets.randbelow(9000) + 1000}")
    return {
        "version": 1, "total_turnos": total_turnos, "turno": 1, "semilla": semilla, "fase": "jugando",
        "pins": pins, "jugadas": {}, "historial": [], "acum": RED.acum_vacio(),
        "opciones": {"ver_alianza": False}, "escala_demanda": {}, "eventos_demanda": [], "informe": None, "ultima_actualizacion": "",
    }


def cargar() -> dict[str, Any]:
    with FILE_LOCK:
        try:
            est = json.loads(ESTADO_FILE.read_text(encoding="utf-8"))
            if isinstance(est, dict) and est.get("version") == 1 and "acum" in est:
                return est
        except Exception:
            pass
        est = _estado_inicial()
        guardar(est)
        return est


def guardar(estado: dict[str, Any]) -> None:
    with FILE_LOCK:
        ESTADO_DIR.mkdir(parents=True, exist_ok=True)
        estado["ultima_actualizacion"] = datetime.now().strftime("%H:%M:%S")
        tmp = ESTADO_FILE.with_suffix(".tmp")
        tmp.write_text(json.dumps(estado, ensure_ascii=False), encoding="utf-8")
        tmp.replace(ESTADO_FILE)


def pin_ok(ingresado: str, esperado: str) -> bool:
    return bool(esperado) and hmac.compare_digest(str(ingresado).encode(), str(esperado).encode())


def _split(rol: str) -> tuple[str, str]:
    aid, od = rol.split(":", 1)
    return aid, od


def comp_de_rol(rol: str) -> str:
    aid, od = _split(rol)
    return RED.comp_de(aid, od)


def etiqueta_rol(rol: str) -> str:
    aid, od = _split(rol)
    return f"{RED.nombre_alianza(aid)} · {RED.nombre_od(od)}"


# ----------------------------------------------------------------------------- cronómetro
def _ruta_reloj() -> Path:
    return ESTADO_FILE.parent / "reloj.json"


@st.fragment(run_every=1)
def _cronometro_vivo() -> None:
    st.markdown(html_cronometro(cargar_reloj(_ruta_reloj())), unsafe_allow_html=True)


@st.fragment
def _cronometro_congelado() -> None:
    st.markdown(html_cronometro(cargar_reloj(_ruta_reloj())), unsafe_allow_html=True)


def render_cronometro(estado: dict[str, Any]) -> None:
    st.markdown(CSS_CRONOMETRO, unsafe_allow_html=True)
    if estado["fase"] == "final":
        _cronometro_congelado()
    else:
        _cronometro_vivo()


# ----------------------------------------------------------------------------- lógica de turno
def ejecutar_turno(estado: dict[str, Any], completar_ia: bool) -> tuple[bool, str]:
    with FILE_LOCK:
        if estado["fase"] != "jugando":
            return False, "La partida ya ha terminado."
        t, total = estado["turno"], estado["total_turnos"]
        faltan = [r for r in RED.roles() if r not in estado["jugadas"]]
        if faltan and not completar_ia:
            return False, f"Faltan {len(faltan)} jugadas: " + ", ".join(etiqueta_rol(r) for r in faltan)
        jugadas: dict[str, dict] = {od: {} for od in RED.ods}
        for r in RED.roles():
            aid, od = _split(r)
            comp = comp_de_rol(r)
            j = estado["jugadas"].get(r) or jugada_ia(RED, od, comp, t, total, estado["acum"], estado["semilla"])
            jugadas[od][comp] = RED.sanear(od, j, comp, estado["acum"])
        res = simular_turno_red(RED, jugadas, t, total, estado["acum"], estado["semilla"], estado.get("escala_demanda") or {})
        estado["historial"].append(res)
        estado["jugadas"] = {}
        estado["turno"] = t + 1
        if t >= total:
            estado["fase"] = "final"
            estado["informe"] = resumen_final(RED, estado["historial"], total)
        guardar(estado)
        avanzar_reloj(_ruta_reloj(), estado["turno"], estado["fase"] == "final")
        return True, f"Turno {t} ejecutado" + (f" (IA completó {len(faltan)} jugadas)" if faltan else "")


# ----------------------------------------------------------------------------- tablas
def _df(od: str, valores: dict[str, float | None]) -> pd.DataFrame:
    ruta = RED.ruta_de(od)
    filas = {h: [valores.get(ck(h, d)) for d in range(7)] for h in ruta.franjas
             if any((h, d) in set(RED.celdas(od)) for d in range(7))}
    return pd.DataFrame.from_dict(filas, orient="index", columns=list(ruta.dias))


def _ultimo(estado: dict[str, Any], od: str, comp: str) -> dict[str, dict]:
    return estado["historial"][-1]["od"][od][comp] if estado["historial"] else {}


def tabla_ultimo(estado: dict[str, Any], od: str, comp: str, campo: str) -> pd.DataFrame:
    u = _ultimo(estado, od, comp)
    return _df(od, {k: v[campo] for k, v in u.items()})


def tabla_ocupacion(estado: dict[str, Any], od: str, comp: str) -> pd.DataFrame:
    vals = {}
    for h, d in RED.celdas(od):
        legs = RED.legs(od, comp, h, d)
        g = legs[0]
        vals[ck(h, d)] = round(100 * RED.vendidos_leg(g, estado["acum"]) / RED.capacidad_leg(g), 0)
    return _df(od, vals)


def tabla_ocupacion_largo(estado: dict[str, Any], od: str, comp: str) -> pd.DataFrame:
    vals = {}
    for h, d in RED.celdas(od):
        g = RED.legs(od, comp, h, d)[1]
        vals[ck(h, d)] = round(100 * RED.vendidos_leg(g, estado["acum"]) / RED.capacidad_leg(g), 0)
    return _df(od, vals)


def tablas_precio_competencia(estado: dict[str, Any], od: str, comp: str) -> dict[str, pd.DataFrame]:
    """Precio de cada competidor en T-1 (una tabla por competidor). Si su vuelo se ha llenado, su casilla pasa a «completo»."""
    if not estado["historial"]:
        return {}
    u = estado["historial"][-1]["od"][od]
    res = {}
    for c in u:
        if c == comp:
            continue
        vals = {}
        for h, d in RED.celdas(od):
            p = u[c][ck(h, d)]["precio"]
            if p > 0:
                vals[ck(h, d)] = "completo" if RED.completo(od, c, h, d, estado["acum"]) else p
        nombre = RED.nombre_alianza(RED.alianza_de_comp(od, c)) if RED.es_conectante(od) else c
        res[nombre] = _df(od, vals)
    return res


def _txt(df: pd.DataFrame) -> pd.DataFrame:
    """Matriz editable como texto con formato español (1.242): las casillas sin vuelo quedan vacías."""
    return df.map(lambda x: "" if pd.isna(x) else _num(x))


def _cfg_txt(df: pd.DataFrame) -> dict:
    return {c: st.column_config.TextColumn(width=58) for c in df.columns}


def _corto(x: float) -> str:
    return f"{_num(x / 1000, 1)} k€" if abs(x) >= 1000 else f"{_num(x)} €"


def panel_t1(estado: dict[str, Any], od: str, comp: str, titulo: str | None = None) -> None:
    if titulo:
        st.markdown(f"**{titulo}**")
    if not estado["historial"]:
        st.caption("Aún no hay datos del turno anterior.")
        return
    u = _ultimo(estado, od, comp)
    rev = sum(v["rev"] for v in u.values())
    pax = sum(v["pickup"] for v in u.values())
    rev_ac = sum(v["rev"] for reg in estado["historial"] for v in reg["od"][od][comp].values())
    pax_ac = sum(v["pickup"] for reg in estado["historial"] for v in reg["od"][od][comp].values())
    (c1, c2), (c3, _) = st.columns(2), st.columns(2)
    c1.metric("Ingresos T-1", _corto(rev))
    c2.metric("Pasajeros T-1", _num(pax))
    c3.metric("Ingresos acumulados", _corto(rev_ac), help=f"Ingresos acumulados de este mercado ({_num(pax_ac)} pasajeros). Los costes se cargan al cierre.")
    # orden: mi precio T-1, pick-up, ocupación acumulada y precios de la competencia
    mi_precio = _df(od, {k: (v["precio"] if v["precio"] > 0 else None) for k, v in u.items()})
    fm = {"Mi precio T-1 (€)": mi_precio,
          "Pick-up (pasajeros captados)": tabla_ultimo(estado, od, comp, "pickup"),
          "Ocupación acumulada del tramo (%)": tabla_ocupacion(estado, od, comp)}
    if RED.es_conectante(od):
        fm["Ocupación acumulada del tramo largo (%)"] = tabla_ocupacion_largo(estado, od, comp)
    fm |= {f"Precio de {n} (€)": df for n, df in tablas_precio_competencia(estado, od, comp).items()}
    for nombre, df in fm.items():
        st.caption(nombre)
        st.dataframe(df.map(lambda x: "—" if pd.isna(x) else (x if isinstance(x, str) else _num(x))), width="stretch")


def panel_ocupacion(estado: dict[str, Any], od: str, comp: str, titulo: str) -> None:
    """Compañeros de alianza: solo el factor de ocupación acumulada de sus vuelos punto a punto."""
    st.markdown(f"**{titulo}**")
    if not estado["historial"]:
        st.caption("Aún no hay datos del turno anterior.")
        return
    st.caption("Ocupación acumulada (%)")
    st.dataframe(tabla_ocupacion(estado, od, comp).map(lambda x: "—" if pd.isna(x) else _num(x)), width="stretch")


def grafica_precios(estado: dict[str, Any], od: str) -> None:
    if not estado["historial"]:
        return
    filas = []
    for reg in estado["historial"]:
        fila = {"Turno": reg["turno"]}
        for c, celdas in reg["od"][od].items():
            ps = [v["precio"] for v in celdas.values() if v["precio"] > 0]
            fila[RED.nombre_alianza(c) if RED.es_conectante(od) else c] = sum(ps) / len(ps) if ps else None
        filas.append(fila)
    st.caption("Evolución del precio medio de los competidores")
    largo = pd.DataFrame(filas).melt("Turno", var_name="Competidor", value_name="Precio (€)").dropna()
    eje_y = alt.Axis(labelExpr="replace(format(datum.value, ','), ',', '.')", title="Precio (€)")
    st.altair_chart(alt.Chart(largo).mark_line(point=True).encode(
        x=alt.X("Turno:O", title="Turno", axis=alt.Axis(labelAngle=0)), y=alt.Y("Precio (€):Q", axis=eje_y, scale=alt.Scale(zero=False)),
        color=alt.Color("Competidor:N", title=None, legend=alt.Legend(orient="bottom"))).properties(height=260), width="stretch")


# ----------------------------------------------------------------------------- vista del analista
def jugada_inicial(estado: dict[str, Any], od: str, comp: str) -> dict:
    prev = estado["jugadas"].get(f"{_alianza_de_comp(od, comp)}:{od}")
    if prev:
        return prev
    return jugada_ia(RED, od, comp, estado["turno"], estado["total_turnos"], estado["acum"], estado["semilla"])


def _alianza_de_comp(od: str, comp: str) -> str:
    return RED.alianza_de_comp(od, comp)


def vista_analista(estado: dict[str, Any], rol: str) -> None:
    aid, od = _split(rol)
    comp = comp_de_rol(rol)
    codigo = RED.aerolinea_de_rol(aid, od) if RED.es_conectante(od) else comp
    t = tema(codigo)
    st.markdown(
        f'<div style="display:flex;align-items:center;gap:12px;background:{t.primario};color:{t.texto_sobre_primario};'
        f'border-bottom:4px solid {t.secundario};border-radius:12px;padding:8px 14px;">'
        f'<span style="background:rgba(255,255,255,.92);border-radius:8px;padding:4px 7px;line-height:0;">{cola_html(codigo, 40)}</span>'
        f'<div><b style="font-size:20px">{RED.nombre_alianza(aid)} · {RED.nombre_od(od)}</b><br>'
        f'<span style="opacity:.9">Turno {min(estado["turno"], estado["total_turnos"])} de {estado["total_turnos"]}</span></div></div>',
        unsafe_allow_html=True,
    )
    if estado["fase"] == "final":
        vista_final(estado, rol)
        return
    guia = instrucciones_analista_md(RED.nombre_alianza(aid), RED.nombre_od(od), estado["total_turnos"], RED)
    with st.expander("📖 Guía del analista", expanded=estado["turno"] == 1 and not estado["historial"]):
        st.markdown(guia)
        st.download_button("Descargar guía (.md)", guia, f"guia_{rol.replace(':', '_')}.md", "text/markdown", key=f"dl_guia_{rol}")
    izq, der = st.columns([1.15, 1.35], gap="large")
    with izq:
        st.subheader("Datos del turno anterior")
        panel_t1(estado, od, comp)
        grafica_precios(estado, od)
        if estado["opciones"].get("ver_alianza"):
            st.divider()
            st.markdown("**% Ocupación Alianza**")
            for od2 in RED.cortos + RED.largos:
                if od2 != od:
                    comp2 = RED.comp_de(aid, od2)
                    panel_ocupacion(estado, od2, comp2, RED.nombre_od(od2))
    with der:
        st.subheader("Tu decisión")
        enviada = rol in estado["jugadas"]
        if enviada:
            st.success("Jugada enviada para este turno. Puedes modificarla y volver a enviarla hasta que el Game Master ejecute el turno.")
        j = jugada_inicial(estado, od, comp)
        celdas = RED.celdas(od)
        if RED.es_conectante(od):
            rs, rl = RED.conectores[od]
            st.caption(f"Itinerario conectante: cada plaza usa un asiento de {rs} y otro de {rl}. "
                       "La tarde no conecta con la salida nocturna, así que no hay demanda y no se decide.")
        libres = {ck(h, d): RED.libres(od, comp, h, d, estado["acum"]) for h, d in celdas}
        completos = [f"{h} {RED.ruta_de(od).dias[d]}" for h, d in celdas if libres[ck(h, d)] <= 0]
        relleno = st.session_state.get(f"fill_{rol}_{estado['turno']}", {})
        ver = relleno.get("v", 0)
        base = {k: dict(v) for k, v in j["celdas"].items()}
        for k in base:
            if "p" in relleno:
                base[k]["precio"] = relleno["p"]
            if "a" in relleno:
                base[k]["au"] = relleno["a"]
        dfp = _df(od, {k: v["precio"] for k, v in base.items() if sk(k) in set(celdas)})
        dfa = _df(od, {k: min(v["au"], libres[k]) for k, v in base.items() if sk(k) in set(celdas)})
        with st.expander("Rellenar la matriz: precio y AU, solo precio o solo AU"):
            cu1, cu2 = st.columns(2)
            p_unico = cu1.number_input("Precio único (€)", min_value=0, step=1, value=int(round(float(dfp.stack().mean()))) if dfp.stack().size else 100,
                                       key=f"pu_{rol}_{estado['turno']}")
            au_unico = cu2.number_input(f"AU único (1–{RED.plazas(od)})", min_value=1, max_value=RED.plazas(od), step=1,
                                        value=min(RED.plazas(od), 120), key=f"auu_{rol}_{estado['turno']}")

            def _rellenar(con_p: bool, con_a: bool) -> None:
                r = dict(relleno)
                r["v"] = ver + 1
                if con_p:
                    r["p"] = int(p_unico)
                if con_a:
                    r["a"] = int(au_unico)
                st.session_state[f"fill_{rol}_{estado['turno']}"] = r
                st.rerun()

            b1, b2, b3 = st.columns(3)
            if b1.button("Rellenar precio y AU", key=f"fpa_{rol}_{estado['turno']}", width="stretch"):
                _rellenar(True, True)
            if b2.button("Rellenar solo precio", key=f"fp_{rol}_{estado['turno']}", width="stretch"):
                _rellenar(True, False)
            if b3.button("Rellenar solo AU", key=f"fa_{rol}_{estado['turno']}", width="stretch"):
                _rellenar(False, True)
            st.caption("Cada opción solo cambia lo que indica; después puedes ajustar casilla a casilla.")
        st.caption("Precio (€) por vuelo. Escribe el número con o sin punto de miles (1.242 o 1242) y coma decimal.")
        ep = st.data_editor(_txt(dfp), key=f"p_{rol}_{estado['turno']}_{ver}", width="stretch", num_rows="fixed", column_config=_cfg_txt(dfp))
        st.caption(f"AU (asientos autorizados, máx. {RED.plazas(od)} y nunca más que las plazas libres del vuelo)")
        if completos:
            st.warning("Vuelos completos (no admiten AU): " + ", ".join(completos))
        ea = st.data_editor(_txt(dfa), key=f"a_{rol}_{estado['turno']}_{ver}", width="stretch", num_rows="fixed", column_config=_cfg_txt(dfa))
        asiento = st.number_input("Precio de asiento (ancillaries, €)", 0.0, 200.0, float(j["precio_asiento"]), 1.0,
                                  key=f"s_{rol}_{estado['turno']}")
        if st.button("Enviar jugada", type="primary", width="stretch", key=f"e_{rol}_{estado['turno']}"):
            nueva = {"precio_asiento": asiento, "celdas": {}}
            for h, d in celdas:
                p, a = _leer(ep.loc[h, ep.columns[d]]), _leer(ea.loc[h, ea.columns[d]])
                nueva["celdas"][ck(h, d)] = {"precio": 0 if p is None else p, "au": 0 if a is None else a}
            with FILE_LOCK:
                est = cargar()
                if est["turno"] == estado["turno"] and est["fase"] == "jugando":
                    est["jugadas"][rol] = RED.sanear(od, nueva, comp, est["acum"])
                    guardar(est)
            st.rerun()


# ----------------------------------------------------------------------------- resultados
def _eur(x: float) -> str:
    return f"{_num(x)} €"


def tablas_resultados(inf: dict[str, Any], final: bool = True) -> None:
    st.markdown("#### Resultado de las alianzas")
    orden = sorted(inf["alianzas"].values(), key=lambda v: -v["resultado"])
    filas = [{"Alianza": v["nombre"], "Ingresos": _eur(v["ingresos"]), "Costes": _eur(v["costes"]), "Resultado": _eur(v["resultado"]),
              "RASK (cént./ASK)": _num(100 * v["rask"], 3), "CASK (cént./ASK)": _num(100 * v["cask"], 3)} for v in orden]
    st.dataframe(pd.DataFrame(filas), width="stretch", hide_index=True)
    nombre_g = inf["alianzas"][inf["ganador"]]["nombre"]
    (st.success if final else st.info)(f"🏆 Alianza ganadora: **{nombre_g}**" if final else f"Líder provisional: **{nombre_g}**")
    st.markdown("#### Aerolíneas por ruta")
    filas = []
    for a, rutas in inf["aerolineas"].items():
        for rid, v in rutas.items():
            filas.append({"Aerolínea": a, "Ruta": rid, "Ocupación %": _num(100 * v["ocupacion"], 1), "Ingresos": _eur(v["ingresos"]),
                          "Costes": _eur(v["coste"]), "Resultado": _eur(v["resultado"]), "RASK": _num(100 * v["rask"], 3),
                          "CASK": _num(100 * v["cask"], 3)})
    st.dataframe(pd.DataFrame(filas), width="stretch", hide_index=True)
    st.markdown("#### Premios intermedios")
    p = inf["premios"]
    lineas = [f"- **Mejor aerolínea {rid}:** {p[f'mejor_aerolinea_{rid}']['aerolinea']} ({_eur(p[f'mejor_aerolinea_{rid}']['valor'])})"
              for rid in RED.cortos + RED.largos]
    st.markdown("\n".join(lineas) + "\n" +
        f"- **Mejor RASK relativo:** {p['mejor_rask_relativo']['aerolinea']} en {p['mejor_rask_relativo']['ruta']} "
        f"({_num(p['mejor_rask_relativo']['valor'], 2)}× la media de su ruta)\n"
        f"- **Mejor gestor de capacidad:** {etiqueta_rol(p['mejor_gestor_capacidad']['rol'])} "
        f"({_pct(p['mejor_gestor_capacidad']['valor'])} de ingresos desplazados)\n"
        f"- **Mejor OD conectante:** {etiqueta_rol(p['mejor_od_conectante']['rol'])} (yield {_eur(p['mejor_od_conectante']['valor'])} por pasajero)"
    )
    st.markdown("#### Coste de desplazamiento por analista")
    filas = [{"Analista": etiqueta_rol(r), "Ingresos": _eur(v["ingresos"]), "Pasajeros": _num(v["pax"]), "Yield": _eur(v["yield"]),
              "Ingreso desplazado": _eur(v["rev_desplazado"]), "% desplazado": _pct(v["desplazamiento"])}
             for r, v in inf["roles"].items()]
    st.dataframe(pd.DataFrame(filas), width="stretch", hide_index=True)
    st.caption("Ingreso desplazado = demanda aceptada que se rechazó porque el tramo se llenó con otros pasajeros, a tu precio.")


def vista_final(estado: dict[str, Any], rol: str | None = None) -> None:
    inf = estado.get("informe")
    if not inf:
        st.info("La partida ha terminado.")
        return
    if any("spill_ingreso" not in v for v in inf["roles"].values()) and estado.get("historial"):
        inf = resumen_final(RED, estado["historial"], estado["total_turnos"])  # copia anterior a spill/spoilage: se recalcula
    st.header("Resultados finales")
    tablas_resultados(inf)
    st.markdown("#### Informes")
    if rol:
        aid = rol.split(":")[0]
        txt = informe_analista(RED, inf, rol)
        with st.expander("Mi informe", expanded=True):
            st.markdown(txt)
        txt_al = informe_alianza(RED, inf, aid)
        with st.expander("Informe de mi alianza"):
            st.markdown(txt_al)
        st.download_button("Descargar mis informes (.md)", txt + "\n\n---\n\n" + txt_al, f"informe_{rol.replace(':', '_')}.md",
                           "text/markdown", key=f"dl_inf_{rol}")
    else:
        gm = informe_gm(RED, inf, estado.get("historial"), estado.get("eventos_demanda"))
        with st.expander("Informe del Game Master", expanded=True):
            st.markdown(gm)
        todos = gm + "".join("\n\n---\n\n" + informe_alianza(RED, inf, a) for a in inf["alianzas"]) + \
            "".join("\n\n---\n\n" + informe_analista(RED, inf, r) for r in inf["roles"])
        st.download_button("Descargar todos los informes (.md)", todos, "informes_revman_red.md", "text/markdown", key="dl_inf_gm")
    if rol:
        v = inf["roles"][rol]
        texto = (f"Tu OD: {_eur(v['ingresos'])} de ingresos, {_num(v['pax'])} pasajeros, yield {_eur(v['yield'])}. "
                 f"Dejaste de ingresar {_eur(v['rev_desplazado'])} ({_pct(v['desplazamiento'])}) por desplazamiento.")
        if "spill_ingreso" in v:  # las copias de seguridad antiguas no lo traen
            sp = spoilage_rol(RED, inf, rol)
            texto += (f" Spill: {_num(v['spill_llenos_pax'] + v['spill_au_pax'])} pasajeros sin atender ({_eur(v['spill_ingreso'])}). "
                      f"Spoilage: {_num(sp['vacios'])} asientos vacíos ({_pct(sp['pct'])} de la capacidad, {_eur(sp['valor'])}).")
        st.info(texto)


# ----------------------------------------------------------------------------- vista del Game Master
def aplicar_escala_demanda(estado: dict[str, Any], nuevas: dict[str, float]) -> int:
    """Fija el multiplicador de demanda por mercado (efectivo desde el turno que se ejecute a continuación). Devuelve cuántos cambian."""
    escala = estado.setdefault("escala_demanda", {})
    cambios = 0
    for od, f in nuevas.items():
        if od not in RED.ods:
            continue
        f = round(min(3.0, max(0.1, float(f))), 3)
        if abs(f - float(escala.get(od, 1.0))) > 1e-9:
            escala[od] = f
            estado.setdefault("eventos_demanda", []).append({"turno": estado["turno"], "od": od, "factor": f})
            cambios += 1
    guardar(estado)
    return cambios


def panel_demanda(estado: dict[str, Any]) -> None:
    with st.expander("📉📈 Demanda por mercado (crisis / crecimiento)", expanded=False):
        st.caption("Multiplica la demanda base de cada mercado. 100 % = normal, 70 % = crisis, 120 % = crecimiento. "
                   f"Se aplica al ejecutar el turno {estado['turno']} y los siguientes, hasta que lo cambies. Rango 10 %–300 %.")
        escala = estado.get("escala_demanda") or {}
        g1, g2 = st.columns([3, 1])
        masivo = g1.slider("Todos los mercados (%)", 10, 300, 100, 5, key="esc_todos")
        if g2.button("Aplicar a todos", key="esc_aplicar_todos"):
            n = aplicar_escala_demanda(estado, {od: masivo / 100 for od in RED.ods})
            st.success(f"{n} mercados cambiados.")
            st.rerun()
        filas = [{"Mercado": RED.nombre_od(od), "Demanda (%)": round(100 * float(escala.get(od, 1.0)))} for od in RED.ods]
        ed = st.data_editor(pd.DataFrame(filas), hide_index=True, width="stretch", key="esc_editor",
                            disabled=["Mercado"], column_config={"Demanda (%)": st.column_config.NumberColumn(min_value=10, max_value=300, step=5)})
        if st.button("Guardar demanda por mercado", key="esc_guardar"):
            nuevas = {od: float(v) / 100 for od, v in zip(RED.ods, ed["Demanda (%)"])}
            n = aplicar_escala_demanda(estado, nuevas)
            st.success(f"{n} mercados cambiados." if n else "Sin cambios.")
            if n:
                st.rerun()
        if estado.get("eventos_demanda"):
            st.caption("Historial de cambios")
            st.dataframe(pd.DataFrame([{"Desde el turno": e["turno"], "Mercado": RED.nombre_od(e["od"]), "Demanda (%)": round(100 * e["factor"])}
                                       for e in estado["eventos_demanda"]]), hide_index=True, width="stretch")


def vista_gm(estado: dict[str, Any]) -> None:
    st.header("Game Master · RevMan Red")
    c1, c2, c3 = st.columns(3)
    c1.metric("Turno", f"{min(estado['turno'], estado['total_turnos'])} / {estado['total_turnos']}")
    c2.metric("Jugadas recibidas", f"{len(estado['jugadas'])} / {len(RED.roles())}")
    c3.metric("Fase", "Partida terminada" if estado["fase"] == "final" else "En juego")
    guia = instrucciones_gm_md(estado["total_turnos"], RED)
    with st.expander("📖 Guía del Game Master"):
        st.markdown(guia)
        st.download_button("Descargar guía (.md)", guia, "guia_game_master_red.md", "text/markdown", key="dl_guia_gm")
    if estado["fase"] == "jugando":
        if st.button("⏱ Reiniciar cronómetro del turno"):
            reiniciar_turno(_ruta_reloj(), estado["turno"])
            st.rerun()
        completar = st.checkbox("Completar con IA las jugadas pendientes", value=False)
        if st.button("Ejecutar turno", type="primary"):
            ok, msg = ejecutar_turno(estado, completar)
            (st.success if ok else st.error)(msg)
            if ok:
                st.rerun()
        filas = [{"Analista": etiqueta_rol(r), "Estado": "✅ enviada" if r in estado["jugadas"] else "⏳ pendiente"} for r in RED.roles()]
        st.dataframe(pd.DataFrame(filas), width="stretch", hide_index=True)
    with st.expander("Opciones de la partida", expanded=False):
        ver = st.toggle("Los analistas ven la ocupación acumulada de los vuelos punto a punto de su alianza", value=estado["opciones"].get("ver_alianza", False))
        if ver != estado["opciones"].get("ver_alianza", False):
            estado["opciones"]["ver_alianza"] = ver
            guardar(estado)
            st.rerun()
    if estado["fase"] == "jugando":
        panel_demanda(estado)
    with st.expander("Claves de acceso", expanded=estado["turno"] == 1 and not estado["historial"]):
        st.caption("Reparte a cada analista su clave. Se generan al crear la partida (o vienen de variables/secrets REVMAN_PIN_*).")
        filas = [{"Analista": etiqueta_rol(r), "PIN": estado["pins"][r]} for r in RED.roles()]
        st.dataframe(pd.DataFrame(filas), width="stretch", hide_index=True)
    if estado["historial"] and estado["fase"] == "jugando":
        st.subheader("Clasificación provisional (solo Game Master)")
        st.caption("Los analistas no la ven hasta el final. Los costes se cargan el día de la salida; aquí se restan ya como estimación.")
        tablas_resultados(resumen_final(RED, estado["historial"], estado["total_turnos"], estimar_costes=True), final=False)
    if estado["fase"] == "final":
        vista_final(estado)
    with st.expander("Copia de seguridad y reinicio"):
        st.download_button("Descargar copia (JSON)", json.dumps(estado, ensure_ascii=False), "revman_red_backup.json", "application/json")
        sub = st.file_uploader("Restaurar copia", type="json")
        if sub is not None and st.button("Restaurar"):
            try:
                datos = json.loads(sub.getvalue().decode("utf-8"))
                if isinstance(datos, dict) and datos.get("version") == 1 and "acum" in datos and "historial" in datos:
                    guardar(datos)
                    reiniciar_reloj(_ruta_reloj(), int(datos.get("turno", 1)))
                    st.rerun()
                else:
                    st.error("El archivo no es una copia válida.")
            except Exception as exc:
                st.error(f"No se pudo leer: {exc}")
        total = st.number_input("Turnos de la nueva partida", 3, 20, estado["total_turnos"])
        semilla = st.number_input("Semilla", 1, 999999, estado["semilla"])
        if st.checkbox("Confirmo que quiero borrar la partida actual") and st.button("Nueva partida"):
            nuevo = _estado_inicial(int(total), int(semilla))
            nuevo["opciones"] = estado["opciones"]
            guardar(nuevo)
            reiniciar_reloj(_ruta_reloj(), 1)
            st.rerun()


# ----------------------------------------------------------------------------- principal
def main() -> None:
    st.set_page_config(page_title="RevMan Red", layout="wide")
    st.markdown(pie_html_streamlit(), unsafe_allow_html=True)
    estado = cargar()
    roles = {"Game Master": "GM"} | {etiqueta_rol(r): r for r in RED.roles()}
    with st.sidebar:
        st.title("RevMan Red")
        st.caption(f"Turno {min(estado['turno'], estado['total_turnos'])} / {estado['total_turnos']} · sync {estado['ultima_actualizacion']}")
        sel = st.selectbox("Rol", list(roles))
        pin = st.text_input("PIN de acceso", type="password")
        if st.button("Actualizar vista", width="stretch"):
            st.rerun()
    rol = roles[sel]
    if not pin_ok(pin, estado["pins"].get(rol, "")):
        st.warning("Elige tu rol e introduce tu PIN en la barra lateral.")
        return
    render_cronometro(estado)
    if rol == "GM":
        vista_gm(estado)
    else:
        vista_analista(estado, rol)


if __name__ == "__main__":
    main()
