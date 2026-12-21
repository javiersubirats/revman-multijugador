# Idea original: Francesc Paloma · Edición y desarrollo: Javier Subirats
# Licencia: CC BY-NC-ND 4.0 (https://creativecommons.org/licenses/by-nc-nd/4.0/)
"""Red de seguridad (fase 0 de la red multirruta).

Fija los resultados exactos del juego actual (ruta de medio radio, 4 aerolíneas, 10 turnos, IA contra IA,
semilla 2024). Cuando se refactorice el motor para que sea configurable, la configuración de una sola ruta
debe seguir dando exactamente estos números. Si este test falla tras un cambio que NO pretende alterar el
juego actual, el cambio ha introducido una regresión.
"""
import pytest

from run_game import simular_partida_headless

ESPERADO = {
    "UX": {
        "ingresos": [6246.55, 11023.75, 17753.3, 22599.45, 30259.05, 39249.75, 54705.25, 64347.45, 50758.15, 27668.3],
        "asientos": [61, 105, 166, 199, 251, 305, 395, 419, 313, 166],
        "coste_turno": 28274.4,
    },
    "FR": {
        "ingresos": [8442.8, 15609.0, 23570.8, 30796.6, 36034.8, 36111.8, 36900.0, 32839.8, 27416.0, 17214.6],
        "asientos": [91, 165, 241, 307, 346, 346, 325, 276, 220, 132],
        "coste_turno": 15238.8,
    },
    "U2": {
        "ingresos": [6591.4, 11821.2, 18075.65, 23414.8, 28719.55, 34755.6, 42771.45, 48038.0, 39265.8, 24650.1],
        "asientos": [64, 112, 169, 208, 243, 296, 337, 340, 268, 166],
        "coste_turno": 25520.4,
    },
    "VY": {
        "ingresos": [6524.8, 11813.4, 18195.6, 23690.2, 28979.4, 35061.2, 44741.8, 50509.6, 41048.6, 24512.2],
        "asientos": [64, 112, 168, 211, 242, 291, 349, 358, 273, 161],
        "coste_turno": 21664.8,
    },
}


@pytest.fixture(scope="module")
def historial():
    return simular_partida_headless(total_turnos=10, semilla=2024)


@pytest.mark.parametrize("op", sorted(ESPERADO))
def test_ingresos_y_asientos_por_turno(historial, op):
    ingresos = [r["operadores"][op]["ingresos"] for r in historial]
    asientos = [r["operadores"][op]["asientos"] for r in historial]
    assert ingresos == pytest.approx(ESPERADO[op]["ingresos"], abs=0.01)
    assert asientos == ESPERADO[op]["asientos"]


@pytest.mark.parametrize("op", sorted(ESPERADO))
def test_coste_por_turno_y_total(historial, op):
    costes = [r["operadores"][op]["costes"] for r in historial]
    assert costes == pytest.approx([ESPERADO[op]["coste_turno"]] * 10, abs=0.01)
    assert sum(costes) == pytest.approx(ESPERADO[op]["coste_turno"] * 10, abs=0.1)


def test_la_partida_es_determinista(historial):
    otra = simular_partida_headless(total_turnos=10, semilla=2024)
    assert [r["operadores"] for r in otra] == [r["operadores"] for r in historial]


def test_ranking_de_beneficio_de_referencia(historial):
    beneficio = {op: sum(r["operadores"][op]["beneficio"] for r in historial) for op in ESPERADO}
    assert max(beneficio, key=beneficio.get) == "FR"
    assert sorted(beneficio, key=beneficio.get, reverse=True)[-1] in {"UX", "U2"}
