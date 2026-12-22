# Idea original: Francesc Paloma · Edición y desarrollo: Javier Subirats
# Licencia: CC BY-NC-ND 4.0 (https://creativecommons.org/licenses/by-nc-nd/4.0/)
from engine.red_juego import (
    OD_CONECT, OD_CORTO, OD_LARGO, ODS, RedJuego, ck, jugadas_ia_todas, resumen_final, simular_partida_red,
    simular_turno_red,
)

RED = RedJuego()


def test_estructura_de_la_red():
    assert len(RED.alianzas) == 4 and len(RED.roles()) == 12
    assert len(RED.celdas(OD_CORTO)) == 17 and len(RED.celdas(OD_LARGO)) == 7
    assert len(RED.celdas(OD_CONECT)) == 11  # sin la tarde (no conecta con la salida nocturna)
    assert ("medio dia", 1) not in RED.celdas(OD_CONECT)  # martes y miércoles sin mediodía
    assert RED.competidores(OD_CORTO) == ["UX", "FR", "U2", "VY"]
    assert RED.competidores(OD_LARGO) == ["UX", "IB", "SL", "AR"]


def test_partida_completa_cumple_capacidad_y_es_determinista():
    h1, a1 = simular_partida_red(RED, 10, 2024)
    h2, a2 = simular_partida_red(RED, 10, 2024)
    assert h1 == h2
    for a in RED.competidores(OD_CORTO):
        for hh, d in RED.celdas(OD_CORTO):
            assert RED.vendidos_leg((OD_CORTO, a, hh, d), a1) <= 180
    for a in RED.competidores(OD_LARGO):
        for d in range(7):
            assert RED.vendidos_leg((OD_LARGO, a, "noche", d), a1) <= 299
    assert simular_partida_red(RED, 10, 7)[0] != h1


def test_resumen_alianzas_costes_y_premios():
    h, _ = simular_partida_red(RED, 10, 2024)
    res = resumen_final(RED, h, 10)
    ux = res["alianzas"]["A1"]
    assert abs(ux["costes"] - (RED.red.coste_vuelo("UX", OD_CORTO) * 17 + RED.red.coste_vuelo("UX", OD_LARGO) * 7)) < 1
    assert abs(ux["resultado"] - (ux["ingresos"] - ux["costes"])) < 0.01
    assert res["ganador"] == max(res["alianzas"], key=lambda k: res["alianzas"][k]["resultado"])
    assert set(res["premios"]) == {
        "mejor_aerolinea_PAR-MAD", "mejor_aerolinea_MAD-EZE", "mejor_rask_relativo", "mejor_gestor_capacidad", "mejor_od_conectante",
    }
    assert len(res["roles"]) == 12


def test_conectante_no_vende_la_tarde_y_se_limita_por_el_tramo_mas_escaso():
    acum = RED.acum_vacio()
    jug = {od: {c: RED.sanear(od, j) for c, j in js.items()} for od, js in jugadas_ia_todas(RED, 1, 10, acum).items()}
    # el tramo largo de UX (299 plazas) casi lleno antes de empezar: el conectante de A1 no puede vender ese día
    for d in range(7):
        acum[OD_LARGO]["UX"][ck("noche", d)] = 299
    res = simular_turno_red(RED, jug, 1, 10, acum, 2024)
    assert all(v["pickup"] == 0 for v in res["od"][OD_CONECT]["A1"].values())
    assert all(v["pickup"] == 0 for v in res["od"][OD_LARGO]["UX"].values())
    assert any(v["pickup"] > 0 for v in res["od"][OD_CONECT]["A2"].values())
    assert sum(v["rechazados"] for v in res["od"][OD_CONECT]["A1"].values()) == 0  # la AU ya quedó a 0 por capacidad


def test_las_plazas_de_un_tramo_se_sirven_de_lo_barato_a_lo_caro():
    acum = RED.acum_vacio()
    jug = {od: {c: RED.sanear(od, j) for c, j in js.items()} for od, js in jugadas_ia_todas(RED, 1, 10, acum).items()}
    # AU enorme y precios bajos: la demanda aceptada supera las plazas de algún tramo corto de A3 (FR)
    for od in (OD_CORTO, OD_CONECT):
        comp = "FR" if od == OD_CORTO else "A3"
        for v in jug[od][comp]["celdas"].values():
            v["au"] = 180
    res = simular_turno_red(RED, jug, 1, 10, acum, 2024)
    for hh, d in RED.celdas(OD_CORTO):
        k = ck(hh, d)
        vendido = res["od"][OD_CORTO]["FR"][k]["pickup"] + res["od"][OD_CONECT]["A3"].get(k, {"pickup": 0})["pickup"]
        assert vendido <= 180


def test_vuelo_completo_no_admite_au_y_desaparece_del_t1_de_la_competencia():
    acum = RED.acum_vacio()
    acum[OD_CORTO]["FR"][ck("Mañana", 0)] = 180
    j = {"precio_asiento": 5, "celdas": {ck("Mañana", 0): {"precio": 90, "au": 120}, ck("Mañana", 1): {"precio": 90, "au": 120}}}
    s = RED.sanear(OD_CORTO, j, "FR", acum)
    assert s["celdas"][ck("Mañana", 0)]["au"] == 0 and s["celdas"][ck("Mañana", 1)]["au"] == 120
    assert RED.completo(OD_CORTO, "FR", "Mañana", 0, acum) and not RED.completo(OD_CORTO, "UX", "Mañana", 0, acum)
    # el conectante de una alianza necesita plaza en los dos tramos: con el largo lleno, no hay plaza
    for d in range(7):
        acum[OD_LARGO]["UX"][ck("noche", d)] = 299
    assert RED.libres(OD_CONECT, "A1", "Mañana", 0, acum) == 0 and RED.libres(OD_CONECT, "A2", "Mañana", 0, acum) > 0


def test_cask_del_largo_radio_y_disponibilidad_de_pago_del_conectante():
    for a, c in {"SL": 0.055, "AR": 0.067, "UX": 0.0597, "IB": 0.0647}.items():
        assert RED.red.cask(a, OD_LARGO) == c
    m = RED.modelos[OD_CONECT]
    assert m.precio_referencia("Mañana", 0) < m.precio_referencia("medio dia", 0)


def test_con_pocas_plazas_libres_se_sirve_antes_el_mercado_mas_barato():
    acum = RED.acum_vacio()
    jug = {od: {c: RED.sanear(od, j) for c, j in js.items()} for od, js in jugadas_ia_todas(RED, 1, 10, acum).items()}
    k = ck("medio dia", 4)
    acum[OD_CORTO]["FR"][k] = 170  # quedan 10 plazas en el vuelo de FR
    jug[OD_CORTO]["FR"]["celdas"][k] = {"precio": 90, "au": 180}
    jug[OD_CONECT]["A3"]["celdas"][k] = {"precio": 900, "au": 180}
    res = simular_turno_red(RED, jug, 1, 10, acum, 2024)
    local, conect = res["od"][OD_CORTO]["FR"][k], res["od"][OD_CONECT]["A3"][k]
    assert local["pickup"] <= 10 and local["pickup"] + conect["pickup"] <= 10
    assert local["pickup"] >= 1 and conect["pickup"] == 10 - local["pickup"] if local["pickup"] < 10 else conect["pickup"] == 0
    # lo que el conectante pedía y no pudo vender se contabiliza como ingreso desplazado
    assert conect["rechazados"] > 0 and conect["rev_desplazado"] == conect["rechazados"] * 900


def test_los_costes_se_cargan_solo_el_dia_de_la_salida():
    h, _ = simular_partida_red(RED, 10, 2024)
    parcial = resumen_final(RED, h[:6], 10)
    assert all(v["costes"] == 0 for v in parcial["alianzas"].values())
    assert all(v["resultado"] == v["ingresos"] for v in parcial["alianzas"].values())
    final = resumen_final(RED, h, 10)
    assert all(v["costes"] > 0 for v in final["alianzas"].values())
    # los ingresos del turno 6 no cambian por cerrar la partida
    assert parcial["alianzas"]["A1"]["ingresos"] <= final["alianzas"]["A1"]["ingresos"]


def test_el_game_master_puede_ver_la_clasificacion_provisional_con_costes_estimados():
    h, _ = simular_partida_red(RED, 10, 2024)
    est = resumen_final(RED, h[:4], 10, estimar_costes=True)
    assert all(v["costes"] > 0 for v in est["alianzas"].values())
    assert resumen_final(RED, h[:4], 10)["alianzas"]["A1"]["costes"] == 0
