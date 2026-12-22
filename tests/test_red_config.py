# Idea original: Francesc Paloma · Edición y desarrollo: Javier Subirats
# Licencia: CC BY-NC-ND 4.0 (https://creativecommons.org/licenses/by-nc-nd/4.0/)
"""Fase 1 de la red multirruta: la configuración reproduce exactamente los valores que antes estaban en el código."""
import copy
import json

import pytest

from engine.red import RUTA_CONFIG_DEFECTO, ErrorConfiguracion, cargar_red, cargar_red_desde_dict


def _datos():
    return json.loads(RUTA_CONFIG_DEFECTO.read_text(encoding="utf-8"))


# ----------------------------------------------------------------------------- equivalencia con el juego actual
def test_la_configuracion_actual_es_una_sola_ruta_con_cuatro_aerolineas():
    red = cargar_red()
    assert list(red.rutas) == ["PAR-MAD"]
    ruta = red.ruta("PAR-MAD")
    assert (ruta.origen, ruta.destino, ruta.distancia_km, ruta.plazas) == ("PAR", "MAD", 1200, 180)
    assert ruta.n_vuelos == 17
    assert ruta.bloqueadas == {("medio dia", 1), ("medio dia", 2), ("tarde", 5), ("Mañana", 6)}
    assert red.aerolineas_de_ruta("PAR-MAD") == ["UX", "FR", "U2", "VY"]
    assert red.alianzas == ()


def test_cask_calidades_y_perfiles_son_los_historicos():
    red = cargar_red()
    cask = {"FR": 0.0415, "VY": 0.0590, "U2": 0.0695, "UX": 0.0770}
    ex_fuel = {"FR": 0.0250, "VY": 0.0430, "U2": 0.0510, "UX": 0.0590}
    calidad = {"UX": (1.10, 1.50), "VY": (1.05, 1.12), "U2": (1.03, 1.05), "FR": (1.00, 0.80)}
    ia = {
        "FR": {"mult": 0.85, "amp": 0.25, "au_ini": 140, "au_fin": 180, "asiento": 12.0},
        "U2": {"mult": 0.98, "amp": 0.40, "au_ini": 110, "au_fin": 170, "asiento": 9.0},
        "VY": {"mult": 1.00, "amp": 0.40, "au_ini": 100, "au_fin": 170, "asiento": 8.0},
        "UX": {"mult": 1.05, "amp": 0.55, "au_ini": 80, "au_fin": 160, "asiento": 7.0},
    }
    for cod in cask:
        ar = red.aerolineas[cod].rutas["PAR-MAD"]
        assert ar.cask == cask[cod] and ar.cask_ex_fuel == ex_fuel[cod]
        assert (ar.calidad["ocio"], ar.calidad["negocio"]) == calidad[cod]
        assert ar.perfil_ia == ia[cod]


def test_costes_por_vuelo_del_juego_actual():
    red = cargar_red()
    assert {c: red.coste_vuelo(c, "PAR-MAD") for c in ("UX", "U2", "VY", "FR")} == {
        "UX": 16632.0, "U2": 15012.0, "VY": 12744.0, "FR": 8964.0}


def test_los_modulos_del_motor_leen_la_configuracion():
    from engine import costs_and_profit as C
    from engine import demand as D
    import run_game as R

    assert D.CAPACIDAD_MAXIMA == 180 and len(D.BLOQUEADAS) == 4
    assert D.DEMANDA_BASE_DEFAULT == 800.0 and D.PRECIO_REF_BASE == 90.0
    assert D.SEGMENTOS["negocio"]["ref_mult"] == 1.70 and D.LIMITE_BETA == (0.70, 1.30)
    assert C.CalculadorCostesYBeneficio().costes_fijos_partida[next(iter(C.CASK_TOTAL_EUR_POR_ASIENTO))] > 0
    assert R.PERFILES_IA[next(iter(R.PERFILES_IA))]["asiento"] > 0


# ----------------------------------------------------------------------------- carga desde archivo
def test_cargar_desde_archivo_y_desde_dict(tmp_path):
    ruta = tmp_path / "otra.json"
    ruta.write_text(json.dumps(_datos()), encoding="utf-8")
    assert cargar_red(ruta).ruta("PAR-MAD").plazas == 180
    assert cargar_red_desde_dict(_datos()).aerolineas_de_ruta("PAR-MAD") == ["UX", "FR", "U2", "VY"]


# ----------------------------------------------------------------------------- validación
def _con(cambio):
    d = copy.deepcopy(_datos())
    cambio(d)
    return d


@pytest.mark.parametrize("cambio, texto", [
    (lambda d: d["rutas"].append(copy.deepcopy(d["rutas"][0])), "Ruta duplicada"),
    (lambda d: d["aerolineas"].append(copy.deepcopy(d["aerolineas"][0])), "Aerolínea duplicada"),
    (lambda d: d["aerolineas"][0]["rutas"].update({"XXX-YYY": d["aerolineas"][0]["rutas"]["PAR-MAD"]}), "no existe"),
    (lambda d: d["alianzas"].append({"id": "A", "miembros": [["ZZ", "PAR-MAD"]]}), "no existe"),
    (lambda d: d["alianzas"].append({"id": "A", "miembros": [["UX", "PAR-MAD"]]}) or d["alianzas"].append({"id": "B", "miembros": [["UX", "PAR-MAD"]]}), "dos alianzas"),
    (lambda d: d["rutas"][0]["bloqueadas"].append(["noche", 1]), "fuera de la matriz"),
    (lambda d: d["rutas"][0].update({"plazas": 0}), "positivas"),
    (lambda d: d["aerolineas"][0]["rutas"]["PAR-MAD"].update({"cask": 0}), "CASK"),
    (lambda d: d["mercados"][0]["demanda"]["segmentos"]["ocio"].update({"cuota": 0.9}), "suman"),
    (lambda d: d["mercados"][0]["demanda"]["distribuciones"].pop("tarde"), "distribución"),
    (lambda d: d["mercados"][0]["demanda"]["mult_ref_dia"].pop(), "7 valores"),
    (lambda d: d["aerolineas"][0]["rutas"]["PAR-MAD"]["calidad"].pop("negocio"), "calidad"),
    (lambda d: d["mercados"][0].update({"tipo": "raro"}), "tipo"),
    (lambda d: d["mercados"][0].update({"ruta": "NO-EXISTE"}), "no existe"),
    (lambda d: d["rutas"][0].pop("distancia_km"), "distancia_km"),
])
def test_validacion_detecta_errores(cambio, texto):
    with pytest.raises(ErrorConfiguracion, match=texto):
        cargar_red_desde_dict(_con(cambio))


# ----------------------------------------------------------------------------- la estructura admite la red multirruta
def _red_multirruta_dict():
    d = copy.deepcopy(_datos())
    d["rutas"].append({
        "id": "MAD-EZE", "origen": "MAD", "destino": "EZE", "distancia_km": 10050, "plazas": 299,
        "franjas": ["noche"], "dias": d["rutas"][0]["dias"], "bloqueadas": [],
    })
    base = d["aerolineas"][0]["rutas"]["PAR-MAD"]
    largo = {"UX": 0.0572, "IB": 0.0674, "SL": 0.0403, "AR": 0.0747}
    nombres = {"IB": "Iberia", "SL": "Level", "AR": "Aerolíneas Argentinas"}
    for a in d["aerolineas"]:
        if a["codigo"] == "UX":
            a["rutas"]["MAD-EZE"] = {**copy.deepcopy(base), "cask": largo["UX"]}
    for cod in ("IB", "SL", "AR"):
        d["aerolineas"].append({"codigo": cod, "nombre": nombres[cod],
                                "rutas": {"MAD-EZE": {**copy.deepcopy(base), "cask": largo[cod]}}})
    d["alianzas"] = [
        {"id": "A1", "miembros": [["UX", "PAR-MAD"], ["UX", "MAD-EZE"]]},
        {"id": "A2", "miembros": [["VY", "PAR-MAD"], ["IB", "MAD-EZE"]]},
        {"id": "A3", "miembros": [["FR", "PAR-MAD"], ["SL", "MAD-EZE"]]},
        {"id": "A4", "miembros": [["U2", "PAR-MAD"], ["AR", "MAD-EZE"]]},
    ]
    merc = copy.deepcopy(d["mercados"][0])
    merc.update({"id": "MAD-EZE", "ruta": "MAD-EZE"})
    merc["demanda"]["distribuciones"] = {"noche": [1.0] * 7}
    merc["demanda"]["mult_ref_franja"] = {"noche": 1.0}
    for seg in merc["demanda"]["factor_celda"].values():
        seg["franja"] = {"noche": 1.0}
    d["mercados"].append(merc)
    return d


def test_la_estructura_admite_dos_rutas_y_cuatro_alianzas():
    red = cargar_red_desde_dict(_red_multirruta_dict())
    assert list(red.rutas) == ["PAR-MAD", "MAD-EZE"]
    assert red.aerolineas_de_ruta("PAR-MAD") == ["UX", "FR", "U2", "VY"]
    assert red.aerolineas_de_ruta("MAD-EZE") == ["UX", "IB", "SL", "AR"]
    assert red.ruta("MAD-EZE").n_vuelos == 7
    assert red.alianza_de("IB").id == "A2" and red.alianza_de("U2").id == "A4"
    costes = {c: round(red.coste_vuelo(c, "MAD-EZE")) for c in ("UX", "IB", "SL", "AR")}
    assert costes == {"UX": 171883, "IB": 202534, "SL": 121099, "AR": 224470}
    assert abs(sum(costes.values()) / 4 - 180000) < 10  # media de unos 180.000 € por vuelo


def test_dos_modelos_de_demanda_no_comparten_estado():
    from engine.demand import MODELO_ACTUAL, modelo_desde_red, precio_referencia

    d = _red_multirruta_dict()
    d["mercados"][1]["demanda"]["precio_ref_base"] = 650.0
    red = cargar_red_desde_dict(d)
    largo = modelo_desde_red(red, "MAD-EZE")
    assert largo.precio_referencia("noche", 4) > 5 * MODELO_ACTUAL.precio_referencia("tarde", 4)
    assert precio_referencia("tarde", 4) == MODELO_ACTUAL.precio_referencia("tarde", 4)  # el modelo actual no cambia


def test_simular_turno_acepta_modelo_y_operadores_explicitos():
    from domain.models import OPERADORES
    from engine.demand import MODELO_ACTUAL
    from run_game import PERFILES_IA, obtener_estado_acumulado_previo, simular_turno

    jugadas = {
        op: {"precio_asiento": 5.0, "entradas": [
            {"horario": h, "dia_idx": d, "precio": 90, "au": 120}
            for h in ("Mañana", "medio dia", "tarde") for d in range(7) if (h, d) not in MODELO_ACTUAL.bloqueadas
        ]}
        for op in OPERADORES
    }
    ocup, _, _ = obtener_estado_acumulado_previo([])
    por_defecto = simular_turno(jugadas, 1, ocup, total_turnos=10)
    explicito = simular_turno(jugadas, 1, ocup, total_turnos=10, modelo=MODELO_ACTUAL, operadores=OPERADORES)
    assert por_defecto.resultados_actuales == explicito.resultados_actuales
    # con solo dos aerolíneas en la ruta, solo se simulan esas dos
    dos = OPERADORES[:2]
    parcial = simular_turno({op: jugadas[op] for op in dos}, 1, ocup, total_turnos=10, operadores=dos)
    assert set(parcial.resultados_actuales) == set(dos)
