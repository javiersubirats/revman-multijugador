import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import pytest

from domain.models import Operador
from engine.costs_and_profit import CalculadorCostesYBeneficio, resumen_desde_historial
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
