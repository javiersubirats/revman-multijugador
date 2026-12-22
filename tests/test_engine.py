# Idea original: Francesc Paloma · Edición y desarrollo: Javier Subirats
# Licencia: CC BY-NC-ND 4.0 (https://creativecommons.org/licenses/by-nc-nd/4.0/)
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import pytest

from domain.models import Operador
from engine.costs_and_profit import CalculadorCostesYBeneficio, resumen_desde_historial
from engine.demand import (
    asignar_demanda_celda,
    curva_acumulada,
    demanda_potencial_segmento,
    precio_referencia,
)
from run_game import (
    CAPACIDAD_MAXIMA,
    repartir_demanda,
    simular_turno,
    generar_jugada_ia,
)

OPS = list(Operador)


def _pesos(valor=1.0):
    return {op: valor for op in OPS}


def test_reparto_conserva_demanda_si_hay_capacidad():
    caps = {op: 180 for op in OPS}
    for demanda in (0, 1, 7, 101, 333):
        r = repartir_demanda(demanda, {Operador.UX: 3, Operador.FR: 1, Operador.U2: 2, Operador.VY: 2}, caps)
        assert sum(r.values()) == demanda


def test_reparto_respeta_capacidad_y_redistribuye():
    caps = {Operador.UX: 10, Operador.FR: 180, Operador.U2: 180, Operador.VY: 180}
    r = repartir_demanda(300, _pesos(), caps)
    assert r[Operador.UX] == 10
    assert sum(r.values()) == 300  # lo que UX no absorbe pasa a los demás
    assert all(r[op] <= caps[op] for op in OPS)


def test_reparto_demanda_mayor_que_capacidad_total():
    caps = {op: 20 for op in OPS}
    r = repartir_demanda(1000, _pesos(), caps)
    assert r == {op: 20 for op in OPS}


def test_reparto_sin_sesgo_de_orden():
    # Con pesos iguales y demanda no divisible, ningún operador recibe más de 1 unidad de diferencia
    caps = {op: 180 for op in OPS}
    r = repartir_demanda(7, _pesos(), caps)
    assert max(r.values()) - min(r.values()) <= 1


def test_reparto_es_determinista():
    caps = {op: 180 for op in OPS}
    pesos = {Operador.UX: 1.3, Operador.FR: 0.7, Operador.U2: 1.1, Operador.VY: 0.9}
    assert repartir_demanda(123, pesos, caps) == repartir_demanda(123, pesos, caps)


def test_simulacion_no_supera_capacidad_ni_au():
    jugadas = {op: generar_jugada_ia(op, 1) for op in OPS}
    est = simular_turno(jugadas, 1, {op.value: {} for op in OPS}, total_turnos=3)
    for op in OPS:
        for dias in est.resultados_actuales[op].values():
            for horarios in dias.values():
                for res in horarios.values():
                    assert 0 <= res.asientos_capturados <= CAPACIDAD_MAXIMA


def test_costes_por_turno_suman_el_coste_total():
    calc = CalculadorCostesYBeneficio()
    n = 10
    por_turno = calc.coste_turno(n)
    for op in OPS:
        assert por_turno[op] * n == pytest.approx(calc.costes_fijos_partida[op], abs=0.05 * n)


def test_resumen_historial_coincide_con_costes_totales_al_final():
    calc = CalculadorCostesYBeneficio()
    n = 4
    por_turno = calc.coste_turno(n)
    historial = [
        {
            "turno": t,
            "slots_operados": {op.value: 17 for op in OPS},
            "operadores": {
                op.value: {"asientos": 100, "ingresos": 10_000.0, "costes": por_turno[op]}
                for op in OPS
            },
        }
        for t in range(1, n + 1)
    ]
    cierre = resumen_desde_historial(historial)
    for op in OPS:
        d = cierre.detalle_por_operador[op]
        assert d.rev_actual_total == pytest.approx(40_000.0)
        assert d.coste_total == pytest.approx(calc.costes_fijos_partida[op], abs=0.05 * n)
        assert d.beneficio_neto == pytest.approx(d.rev_actual_total - d.coste_total, abs=0.01)
    # el operador más barato (FR) debe ser el líder en beneficio con ingresos iguales
    assert cierre.ganador_beneficio == Operador.FR


# ---------------------------------------------------------------- modelo de demanda v2
def _mercado(mult, seat=8.0, h="Mañana", d=0, turno=5, caps=None):
    precios = {op: precio_referencia(h, d) * mult for op in OPS}
    asientos = {op: seat for op in OPS}
    caps = caps or {op: 180 for op in OPS}
    cap, perd, total = asignar_demanda_celda(h, d, turno, 10, 800.0, precios, asientos, caps)
    return cap, perd, total


def test_mercado_se_contrae_si_suben_todos_los_precios():
    totales = [_mercado(m)[2] for m in (0.8, 1.0, 1.3, 1.8)]
    assert totales == sorted(totales, reverse=True) and totales[0] > totales[-1]


def test_bajar_precio_gana_cuota():
    precios = {op: precio_referencia("tarde", 4) for op in OPS}
    asientos = {op: 8.0 for op in OPS}
    caps = {op: 180 for op in OPS}
    base, _, _ = asignar_demanda_celda("tarde", 4, 4, 10, 800.0, precios, asientos, caps)
    precios[Operador.FR] *= 0.8
    rebaja, _, _ = asignar_demanda_celda("tarde", 4, 4, 10, 800.0, precios, asientos, caps)
    assert rebaja[Operador.FR] > base[Operador.FR]


def test_precio_de_asiento_alto_resta_demanda():
    barato, _, _ = _mercado(1.0, seat=0.0)
    caro, _, _ = _mercado(1.0, seat=15.0)
    assert sum(caro.values()) < sum(barato.values())


def test_negocio_reserva_mas_tarde_que_ocio():
    assert curva_acumulada(5, 10, 0.78, 9.0) < curva_acumulada(5, 10, 0.42, 7.0)
    tempr = demanda_potencial_segmento("ocio", "Mañana", 0, 2, 10, 800.0)
    tardio = demanda_potencial_segmento("negocio", "Mañana", 0, 9, 10, 800.0)
    assert tempr > 0 and tardio > 0
    assert demanda_potencial_segmento("negocio", "Mañana", 0, 1, 10, 800.0) < tardio


def test_desborde_se_recaptura_solo_en_parte():
    caps = {op: 180 for op in OPS}
    caps[Operador.UX] = 5
    cap, perd, total = _mercado(1.0, caps=caps)
    assert cap[Operador.UX] == 5 and perd[Operador.UX] > 0
    sin_limite, _, _ = _mercado(1.0)
    ganancia_resto = sum(cap[o] - sin_limite[o] for o in OPS if o != Operador.UX)
    assert 0 < ganancia_resto < perd[Operador.UX]  # recaptura parcial


def test_demanda_reproducible_con_semilla():
    assert _mercado(1.0) == _mercado(1.0)


def test_estrategia_segmentada_supera_a_precio_plano():
    """El juego debe premiar el revenue management: precio por segmento + AU creciente."""
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
    from engine.demand import _FACTOR_NEGOCIO_DIA, _FACTOR_NEGOCIO_FRANJA
    from run_game import obtener_estado_acumulado_previo, extraer_celdas_detalle
    from domain.models import DiaSemana, SlotTarifario, Turno

    def jugada(op, fn):
        ent = [
            {"horario": h.value, "slot": "UNICO", "dia_idx": d, "precio": int(round(fn(h.value, d)[0])), "au": fn(h.value, d)[1]}
            for h in Turno for d in range(7) if (h.value, d) not in {("medio dia", 1), ("medio dia", 2), ("tarde", 5), ("Mañana", 6)}
        ]
        return {"operador": op.value, "precio_asiento": 8.0, "entradas": ent}

    def plano(op, t, T):
        return jugada(op, lambda h, d: (precio_referencia(h, d), 180))

    def segmentado(op, t, T):
        pm, au = (0.9, 80) if t / T <= 0.55 else (1.3, 180)
        return jugada(op, lambda h, d: (precio_referencia(h, d) * pm * (1 + 0.5 * (_FACTOR_NEGOCIO_FRANJA[h] * _FACTOR_NEGOCIO_DIA[d] - 0.9)), au))

    def partida(estrategia_ux):
        hist, rev = [], 0.0
        for t in range(1, 11):
            ocup, _, _ = obtener_estado_acumulado_previo(hist)
            js = {op: (estrategia_ux if op == Operador.UX else plano)(op, t, 10) for op in OPS}
            est = simular_turno(js, t, ocup, total_turnos=10, demanda_base=800.0, semilla=7)
            hist.append({"celdas_detalle": extraer_celdas_detalle(est)})
            rev += sum(
                est.resultados_actuales[Operador.UX][SlotTarifario.UNICO][d][h].rev_actual
                for d in DiaSemana for h in Turno
                if est.resultados_actuales[Operador.UX][SlotTarifario.UNICO].get(d, {}).get(h)
            )
        return rev - CalculadorCostesYBeneficio().costes_fijos_partida[Operador.UX]

    assert partida(segmentado) > partida(plano) + 10_000


# ---------------------------------------------------------------- informes finales
def _historial_partida(estrategias=None, turnos=10):
    from run_game import simular_partida_headless
    return simular_partida_headless(total_turnos=turnos, estrategias=estrategias)


def test_informes_cubren_a_todos_los_jugadores_y_al_admin():
    from engine.debrief import generar_informes

    inf = generar_informes(_historial_partida(), 10)
    assert set(inf["jugadores"]) == {"UX", "FR", "U2", "VY"}
    for op, texto in inf["jugadores"].items():
        assert "Informe final" in texto and "Resultado" in texto
    assert "Informe del Game Master" in inf["admin"]
    assert all(nombre in inf["admin"] for nombre in ("Ryanair", "Vueling", "easyJet", "Air Europa"))


def test_informe_detecta_estrategia_mala():
    from engine.debrief import generar_informes

    def barato_y_plano(op, t, T, ocup):
        ent = [
            {"horario": h, "slot": "UNICO", "dia_idx": d, "precio": 45, "au": 180}
            for h in ("Mañana", "medio dia", "tarde") for d in range(7)
            if (h, d) not in {("medio dia", 1), ("medio dia", 2), ("tarde", 5), ("Mañana", 6)}
        ]
        return {"operador": op.value, "precio_asiento": 0.0, "entradas": ent}

    inf = generar_informes(_historial_partida({Operador.UX: barato_y_plano}), 10)
    codigos = {h["codigo"] for h in inf["hallazgos"]["UX"] if h["tipo"] == "fallo"}
    assert {"bajo_equilibrio", "precio_plano", "precio_estatico", "ancillaries_bajo"} <= codigos
    assert "Posibles fallos" in inf["jugadores"]["UX"] and "Puntos de mejora" in inf["jugadores"]["UX"]


def test_carga_llm_es_compacta():
    import json
    from engine.debrief import construir_carga_llm, generar_informes

    carga = construir_carga_llm(generar_informes(_historial_partida(), 10))
    assert len(json.dumps(carga, ensure_ascii=False)) < 3500  # unos 1.000 tokens para toda la sala


def test_narrar_con_llm_sin_clave_o_con_error_no_rompe(monkeypatch):
    import io, json, urllib.request
    from engine.debrief import generar_informes, narrar_con_llm

    inf = generar_informes(_historial_partida(), 10)
    assert narrar_con_llm(inf, "")[0] is None

    respuesta = {"content": [{"type": "text", "text": json.dumps({"UX": "a", "FR": "b", "U2": "c", "VY": "d", "admin": "e"})}],
                 "usage": {"input_tokens": 900, "output_tokens": 300}}

    class Falso(io.BytesIO):
        def __enter__(self): return self
        def __exit__(self, *a): return False

    monkeypatch.setattr(urllib.request, "urlopen", lambda *a, **k: Falso(json.dumps(respuesta).encode()))
    narrativa, msg = narrar_con_llm(inf, "clave-falsa")
    assert narrativa == {"UX": "a", "FR": "b", "U2": "c", "VY": "d", "admin": "e"} and "900" in msg

    def falla(*a, **k):
        raise urllib.error.URLError("sin red")
    monkeypatch.setattr(urllib.request, "urlopen", falla)
    assert narrar_con_llm(inf, "clave-falsa")[0] is None


def test_temas_corporativos_completos():
    from ui.themes import TEMAS, css_tema, svg_cola

    assert set(TEMAS) == {"UX", "FR", "U2", "VY", "IB", "SL", "AR"}
    assert len({t.primario for t in TEMAS.values()}) == 7
    for c in TEMAS:
        assert "<svg" in svg_cola(c) and TEMAS[c].primario in css_tema(c)


# ---------------------------------------------------------------- DOW y franja modulan la demanda
def test_celdas_pico_son_menos_sensibles_y_reservan_antes():
    from engine.demand import beta_celda, centro_celda, intensidad_celda

    for seg in ("ocio", "negocio"):
        # celda pico vs. floja de cada segmento
        pico, floja = (("tarde", 4), ("Mañana", 1)) if seg == "ocio" else (("Mañana", 0), ("medio dia", 3))
        assert intensidad_celda(seg, *pico) > 1 > intensidad_celda(seg, *floja)
        assert beta_celda(seg, *pico) < beta_celda(seg, *floja)       # menos sensible al precio
        assert centro_celda(seg, *pico) < centro_celda(seg, *floja)   # reserva antes


def test_modulacion_por_celda_esta_acotada():
    from engine.demand import DISTRIBUCIONES_DOW_TURNO, LIMITE_BETA, SEGMENTOS, beta_celda, peso_celda

    for seg, cfg in SEGMENTOS.items():
        for h in DISTRIBUCIONES_DOW_TURNO:
            for d in range(7):
                if peso_celda(h, d) > 0:
                    b = beta_celda(seg, h, d)
                    assert cfg["beta"] * LIMITE_BETA[0] - 1e-9 <= b <= cfg["beta"] * LIMITE_BETA[1] + 1e-9


def test_subida_de_precio_penaliza_mas_en_celda_floja():
    def captado(h, d, mult):
        precios = {op: precio_referencia(h, d) for op in OPS}
        precios[Operador.UX] *= mult
        cap, _, _ = asignar_demanda_celda(h, d, 3, 10, 800.0, precios, {op: 8.0 for op in OPS}, {op: 180 for op in OPS}, semilla=1)
        return cap[Operador.UX]
    # misma subida del 30 %: se pierde mayor proporción de ventas en la celda floja (mar mañana) que en la pico (vie tarde)
    pico = captado("tarde", 4, 1.3) / captado("tarde", 4, 1.0)
    floja = captado("Mañana", 1, 1.3) / captado("Mañana", 1, 1.0)
    assert pico > floja


# ---------------------------------------------------------------- colas reales y colores del GM
def test_cola_usa_imagen_oficial_si_existe(tmp_path, monkeypatch):
    import ui.themes as T

    monkeypatch.setattr(T, "DIR_COLAS", tmp_path)
    assert "<svg" in T.cola_html("UX")                       # sin archivo: cola estilizada
    (tmp_path / "UX.png").write_bytes(b"\x89PNG\r\n\x1a\nfake")
    html = T.cola_html("UX")
    assert "data:image/png;base64," in html and "<svg" not in html
    (tmp_path / "FR.svg").write_text("<svg xmlns='http://www.w3.org/2000/svg'/>")
    assert "data:image/svg+xml;base64," in T.cola_html("FR")


def test_chip_gamemaster_lleva_los_colores_de_cada_compania():
    from ui.themes import TEMAS, chip_html

    for codigo, t in TEMAS.items():
        h = chip_html(codigo, "texto")
        assert t.primario in h and t.nombre in h and "texto" in h


def test_colores_de_grafico_son_distintos_entre_compañias():
    from ui.themes import COLOR_GRAFICO

    assert len(set(COLOR_GRAFICO.values())) == len(COLOR_GRAFICO) == 7


def test_colas_incluidas_en_el_repositorio():
    from ui.themes import TEMAS, archivo_cola, cola_html

    for codigo in TEMAS:
        ruta = archivo_cola(codigo)
        assert ruta is not None and ruta.stat().st_size < 300_000
        assert "data:image/" in cola_html(codigo)


# ---------------------------------------------------------------- créditos y licencia
def test_todos_los_archivos_python_llevan_cabecera_de_autoria():
    raiz = Path(__file__).resolve().parents[1]
    for ruta in raiz.rglob("*.py"):
        if ".git" in ruta.parts:
            continue
        cab = ruta.read_text(encoding="utf-8").splitlines()[:3]
        texto = "\n".join(cab)
        assert "Francesc Paloma" in texto and "Javier Subirats" in texto and "CC BY-NC-ND 4.0" in texto, ruta


def test_pie_de_creditos_en_streamlit_y_en_html_estatico():
    from ui.credits import linea_texto, pie_html_estatico, pie_html_streamlit

    for html in (pie_html_streamlit(), pie_html_estatico()):
        assert "Francesc Paloma" in html and "Javier Subirats" in html and "CC BY-NC-ND 4.0" in html
    assert "creativecommons.org/licenses/by-nc-nd/4.0" in linea_texto()


def test_paginas_html_locales_incluyen_el_pie():
    from engine.costs_and_profit import resumen_desde_historial
    from run_game import simular_partida_headless
    from ui.local_html_turn_ui import GeneradorInterfazTurnoLocal

    h = simular_partida_headless(total_turnos=3)
    html = GeneradorInterfazTurnoLocal(capacidad_slot=180).generar_html_cierre_final(
        Operador.UX, 3, h, resumen_desde_historial(h)
    )
    assert "Francesc Paloma" in html and "Javier Subirats" in html


def test_licencia_incluida():
    raiz = Path(__file__).resolve().parents[1]
    texto = (raiz / "LICENSE").read_text(encoding="utf-8")
    assert "CC BY-NC-ND 4.0" in texto and "Francesc Paloma" in texto and "Javier Subirats" in texto


# ---------------------------------------------------------------- guías de uso
def test_guia_gm_cubre_conceptos_y_configuracion():
    from ui.instrucciones import instrucciones_gm_md

    g = instrucciones_gm_md(10, 800.0)
    for termino in ("AU", "Pick-up", "Ocupación", "IM", "Yield", "Ancillaries", "CASK", "Curva de reservas", "Opción exterior",
                    "Total de turnos", "Demanda base", "Controlado por IA", "Backup", "Ejecutar Turno", "Desbloquear",
                    "Informes finales", "Qué explicar a los jugadores", "CC BY-NC-ND 4.0"):
        assert termino in g, termino
    assert "180" in g and "15,00" in g and "17 vuelos" in g


def test_etiquetas_citadas_en_las_guias_existen_en_la_app():
    raiz = Path(__file__).resolve().parents[1]
    app = (raiz / "app_multijugador.py").read_text(encoding="utf-8")
    for etiqueta in ("Ejecutar Turno", "Guardar configuración de sala", "Reiniciar partida desde Turno 1",
                     "Completar operadores pendientes con IA si faltan", "Desbloquear", "Descargar backup de partida",
                     "Restaurar partida desde archivo", "Refrescar", "Actualizar estado", "Enviar jugada Turno",
                     "Rellenar la matriz: precio y AU, solo precio o solo AU", "Rellenar solo precio", "Rellenar solo AU", "Rellenar precio y AU", "Reiniciar cronómetro del turno", "Gráfica de precios medios visible para los jugadores", "Configuración de sala, PINs y operadores IA",
                     "Backup y Restauración de Partida", "Selecciona tu rol", "PIN de acceso", "Descargar todos los informes"):
        assert etiqueta in app, etiqueta


def test_guia_jugador_explica_el_turno_1_y_no_revela_costes():
    from ui.instrucciones import instrucciones_jugador_md, resumen_turno1_md

    t1 = instrucciones_jugador_md("FR", 10, turno1=True)
    otros = instrucciones_jugador_md("FR", 10, turno1=False)
    assert "Tu primer turno" in t1 and "Tu primer turno" not in otros
    for texto in (t1, otros):
        for termino in ("AU", "Pick-up", "Actualizar estado", "beneficio neto", "T-1"):
            assert termino in texto
        assert "CASK" not in texto and "8.964" not in texto and "16.632" not in texto  # los costes no se revelan
    assert "Ryanair" in t1 and "beneficio" in resumen_turno1_md("FR")


# ---------------------------------------------------------------- cronómetro de la sala
def test_formato_de_tiempo():
    from engine.reloj import fmt_tiempo

    assert fmt_tiempo(0) == "00:00" and fmt_tiempo(75) == "01:15" and fmt_tiempo(3600) == "1:00:00" and fmt_tiempo(-5) == "00:00"


def test_reloj_turno_partida_y_congelado(tmp_path):
    from engine.reloj import avanzar_reloj, cargar_reloj, html_cronometro, reiniciar_reloj, reiniciar_turno

    ruta = tmp_path / "reloj.json"
    reiniciar_reloj(ruta, 1, ahora=1000.0)
    assert "Turno 1" in html_cronometro(cargar_reloj(ruta), ahora=1075.0) and "01:15" in html_cronometro(cargar_reloj(ruta), ahora=1075.0)

    avanzar_reloj(ruta, 2, finalizada=False, ahora=1100.0)            # se ejecuta el turno 1
    h = html_cronometro(cargar_reloj(ruta), ahora=1130.0)
    assert "Turno 2" in h and "00:30" in h and "02:10" in h            # turno: 30 s · partida: 130 s

    reiniciar_turno(ruta, 2, ahora=1140.0)                              # reinicio manual: solo el turno
    h = html_cronometro(cargar_reloj(ruta), ahora=1150.0)
    assert "00:10" in h and "02:30" in h

    avanzar_reloj(ruta, 2, finalizada=True, ahora=1200.0)               # fin de partida: se congela
    h1 = html_cronometro(cargar_reloj(ruta), ahora=1200.0)
    h2 = html_cronometro(cargar_reloj(ruta), ahora=9999.0)
    assert "Partida finalizada" in h1 and h1 == h2


def test_reloj_se_crea_si_falta_o_esta_danado(tmp_path):
    from engine.reloj import cargar_reloj

    ruta = tmp_path / "carpeta" / "reloj.json"
    assert cargar_reloj(ruta, 3, ahora=50.0)["turno"] == 3 and ruta.exists()
    ruta.write_text("{roto", encoding="utf-8")
    assert cargar_reloj(ruta, 1, ahora=60.0)["inicio_partida"] == 60.0


def test_guias_mencionan_la_grafica_de_precios():
    from ui.instrucciones import instrucciones_gm_md, instrucciones_jugador_md

    assert "Gráfica de precios medios visible para los jugadores" in instrucciones_gm_md()
    assert "evolución del precio medio" in instrucciones_jugador_md("UX", turno1=False)


def test_colas_de_la_red_completas():
    """Las siete colas de la red (cuatro actuales más IB, SL y AR) están en el repositorio y pesan poco."""
    from ui.themes import DIR_COLAS

    for codigo in ("UX", "FR", "U2", "VY", "IB", "SL", "AR"):
        ruta = DIR_COLAS / f"{codigo}.png"
        assert ruta.is_file(), codigo
        assert ruta.stat().st_size < 300_000, codigo
