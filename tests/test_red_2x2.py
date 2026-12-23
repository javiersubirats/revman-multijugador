# Idea original: Francesc Paloma · Edición y desarrollo: Javier Subirats
# Licencia: CC BY-NC-ND 4.0 (https://creativecommons.org/licenses/by-nc-nd/4.0/)
from pathlib import Path

from engine.debrief_red import informe_gm
from engine.red_juego import RedJuego, resumen_final, simular_partida_red

RED = RedJuego(Path(__file__).resolve().parents[1] / "config" / "red_2x2.json")


def test_estructura_2x2():
    assert RED.ods == ("PAR-MAD", "ROM-MAD", "MAD-EZE", "MAD-BOG", "PAR-EZE", "PAR-BOG", "ROM-EZE", "ROM-BOG")
    assert len(RED.alianzas) == 4 and len(RED.roles()) == 32
    assert RED.competidores("ROM-MAD") == ["UX", "FR", "U2", "VY"]
    assert RED.competidores("MAD-BOG") == ["UX", "IB", "SL", "AR"]
    assert RED.competidores("ROM-EZE") == list(RED.alianzas)
    assert all(len(RED.celdas(o)) == 11 for o in RED.conectores)


def test_los_conectantes_cruzados_usan_los_tramos_correctos():
    legs = RED.legs("PAR-BOG", "A2", "Mañana", 0)
    assert [(g[0], g[1]) for g in legs] == [("PAR-MAD", "VY"), ("MAD-BOG", "IB")]
    legs = RED.legs("ROM-EZE", "A2", "Mañana", 0)
    assert [(g[0], g[1]) for g in legs] == [("ROM-MAD", "VY"), ("MAD-EZE", "IB")]
    assert set(RED.conectores) == {"PAR-EZE", "PAR-BOG", "ROM-EZE", "ROM-BOG"}
    assert {RED.conectores[o] for o in RED.conectores} == {(c, l) for c in RED.cortos for l in RED.largos}


def test_dos_conectantes_comparten_el_mismo_tramo_largo():
    hist, acum = simular_partida_red(RED, 6, 11)
    aid, comp_largo = "A3", "SL"
    d = RED.celdas("PAR-EZE")[0][1]
    vend = RED.vendidos_leg(("MAD-EZE", comp_largo, "noche", d), acum)
    propio = acum["MAD-EZE"][comp_largo].get(f"noche|{d}", 0)
    con = sum(acum[o][aid].get(f"{h}|{d}", 0) for o in ("PAR-EZE", "ROM-EZE") for h, dd in RED.celdas(o) if dd == d)
    assert vend == propio + con <= 299


def test_partida_2x2_respeta_capacidad_y_reparte_el_ingreso():
    hist, acum = simular_partida_red(RED, 10, 2025)
    for od in RED.ods:
        for c in RED.competidores(od):
            for h, d in RED.celdas(od):
                for g in RED.legs(od, c, h, d):
                    assert RED.vendidos_leg(g, acum) <= RED.capacidad_leg(g)
    inf = resumen_final(RED, hist, 10)
    total_od = sum(v["rev"] for reg in hist for od in RED.ods for cel in reg["od"][od].values() for v in cel.values())
    assert abs(sum(a["ingresos"] for a in inf["alianzas"].values()) - total_od) < 1.0
    assert all(a["costes"] > 0 and a["resultado"] > 0 for a in inf["alianzas"].values())
    for rid in RED.cortos + RED.largos:
        assert f"mejor_aerolinea_{rid}" in inf["premios"]
    assert inf["premios"]["mejor_od_conectante"]["rol"].split(":")[1] in RED.conectores
    assert "PAR-BOG" in informe_gm(RED, inf) and "ROM-EZE" in informe_gm(RED, inf)


def test_sin_costes_hasta_el_cierre_y_gm_estimado():
    hist, _ = simular_partida_red(RED, 4, 3)
    assert resumen_final(RED, hist[:2], 4)["alianzas"]["A1"]["costes"] == 0
    assert resumen_final(RED, hist[:2], 4, estimar_costes=True)["alianzas"]["A1"]["costes"] > 0


def test_gestor_de_capacidad_solo_entre_largos_y_conectantes():
    hist, _ = simular_partida_red(RED, 10, 2026)
    g = resumen_final(RED, hist, 10)["premios"]["mejor_gestor_capacidad"]
    od = g["rol"].split(":")[1]
    assert od in RED.largos or od in RED.conectores


def test_conectantes_tienen_demanda_propia(tmp_path):
    import json
    from pathlib import Path
    from engine.red_juego import RedJuego
    ruta = Path(__file__).resolve().parent.parent / "config" / "red_2x2.json"
    a = RedJuego(ruta)
    assert all(v is None for v in a.vol_rel.values())
    raw = json.loads(ruta.read_text(encoding="utf-8"))
    for m in raw["mercados"]:
        if m["id"] in ("MAD-EZE", "MAD-BOG"):
            m["demanda"]["demanda_base"] *= 2
    otro = tmp_path / "red.json"
    otro.write_text(json.dumps(raw), encoding="utf-8")
    b = RedJuego(otro)
    assert b.base3 == a.base3
    assert a.base3["PAR-EZE"] == 750.0 and a.base3["ROM-BOG"] == 700.0


def test_informe_analista_incluye_spill_y_spoilage():
    from engine.debrief_red import informe_analista, spoilage_rol
    from engine.red_juego import RedJuego, resumen_final, simular_partida_red
    red = RedJuego(__import__("pathlib").Path(__file__).resolve().parent.parent / "config" / "red_2x2.json")
    hist, _ = simular_partida_red(red, 3, 2026)
    inf = resumen_final(red, hist, 3)
    for rol in ("A1:PAR-MAD", "A2:PAR-EZE"):
        txt = informe_analista(red, inf, rol)
        assert "Spill" in txt and "Spoilage" in txt
        v = inf["roles"][rol]
        assert v["spill_llenos_pax"] >= 0 and v["spill_au_pax"] >= 0 and v["spill_ingreso"] >= v["rev_desplazado"] - 1e-6
        sp = spoilage_rol(red, inf, rol)
        assert 0 <= sp["pct"] <= 1 and sp["vacios"] >= 0


def test_debrief_gm_completo():
    from engine.debrief_red import informe_gm
    red = RedJuego(__import__("pathlib").Path(__file__).resolve().parent.parent / "config" / "red_2x2.json")
    hist, _ = simular_partida_red(red, 6, 5)
    inf = resumen_final(red, hist, 6)
    txt = informe_gm(red, inf, hist, [{"turno": 2, "od": "PAR-MAD", "factor": 0.7}])
    for t in ("## Resumen", "## Rutas físicas", "## Mercados (OD)", "## Spill y spoilage por alianza", "## Dinámica de la venta",
              "## Escenario de demanda", "## Lecturas para comentar", "## Para el debrief"):
        assert t in txt
    assert txt.count("| 1 |") >= 1 and not __import__("re").search(r"\b(nan|inf)\b", txt.lower())
    assert "## Dinámica" not in informe_gm(red, inf)
