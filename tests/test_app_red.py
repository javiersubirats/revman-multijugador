# Idea original: Francesc Paloma · Edición y desarrollo: Javier Subirats
# Licencia: CC BY-NC-ND 4.0 (https://creativecommons.org/licenses/by-nc-nd/4.0/)
import importlib
import json

import pytest

pytest.importorskip("streamlit")
from streamlit.testing.v1 import AppTest  # noqa: E402


def _entrar(rol, pin):
    at = AppTest.from_file("../app_red.py", default_timeout=60).run()
    at.sidebar.selectbox[0].set_value(rol).run()
    at.sidebar.text_input[0].set_value(pin).run()
    return at


def test_partida_completa_en_la_app(tmp_path, monkeypatch):
    monkeypatch.setenv("REVMAN_RED_DIR", str(tmp_path))
    import app_red
    importlib.reload(app_red)
    est = app_red.cargar()
    # un analista envía su jugada desde la interfaz
    rol = "A2:PAR-BOG"
    at = _entrar(app_red.etiqueta_rol(rol), est["pins"][rol])
    assert not at.exception
    next(b for b in at.button if b.label == "Enviar jugada").click().run()
    assert rol in json.loads((tmp_path / "estado_red.json").read_text())["jugadas"]
    # el GM ejecuta los 10 turnos (la IA completa lo que falta) y la partida termina con informe
    est = app_red.cargar()
    for _ in range(10):
        ok, _msg = app_red.ejecutar_turno(est, True)
        assert ok
    assert est["fase"] == "final" and est["informe"]["ganador"] in est["informe"]["alianzas"]
    assert not _entrar("Game Master", est["pins"]["GM"]).exception
    assert not _entrar(app_red.etiqueta_rol(rol), est["pins"][rol]).exception


def test_no_se_ejecuta_con_jugadas_pendientes_si_no_se_pide_ia(tmp_path, monkeypatch):
    monkeypatch.setenv("REVMAN_RED_DIR", str(tmp_path))
    import app_red
    importlib.reload(app_red)
    ok, msg = app_red.ejecutar_turno(app_red.cargar(), False)
    assert not ok and "Faltan 32" in msg


def test_cronometro_relleno_y_reloj(tmp_path, monkeypatch):
    monkeypatch.setenv("REVMAN_RED_DIR", str(tmp_path))
    import app_red
    importlib.reload(app_red)
    est = app_red.cargar()
    rol = "A1:MAD-EZE"
    at = _entrar(app_red.etiqueta_rol(rol), est["pins"][rol])
    assert not at.exception
    assert (tmp_path / "reloj.json").exists()
    next(b for b in at.button if b.label == "Rellenar solo precio").click().run()
    assert not at.exception
    next(b for b in at.button if b.label == "Enviar jugada").click().run()
    j = json.loads((tmp_path / "estado_red.json").read_text())["jugadas"][rol]
    assert len({c["precio"] for c in j["celdas"].values() if c["precio"] > 0}) == 1
    app_red.ejecutar_turno(app_red.cargar(), True)
    assert json.loads((tmp_path / "reloj.json").read_text())["turno"] == 2
    gm = _entrar("Game Master", est["pins"]["GM"])
    assert not gm.exception
    next(b for b in gm.button if "Reiniciar cronómetro" in b.label).click().run()
    assert not gm.exception


def test_informes_finales_y_desempate():
    from engine.debrief_red import informe_alianza, informe_analista, informe_gm
    from engine.red_juego import RedJuego, simular_partida_red
    red = RedJuego()
    historial, _acum = simular_partida_red(red, 4, 7)
    from engine.red_juego import resumen_final
    inf = resumen_final(red, historial, 4)
    for r in inf["roles"]:
        assert "Informe de" in informe_analista(red, inf, r)
    for a in inf["alianzas"]:
        assert "Resultado" in informe_alianza(red, inf, a)
    assert "Clasificación" in informe_gm(red, inf)


def test_gm_ajusta_demanda_por_mercado(tmp_path, monkeypatch):
    monkeypatch.setenv("REVMAN_RED_DIR", str(tmp_path))
    import app_red
    importlib.reload(app_red)

    def pax_turno(est):
        return sum(x["pickup"] for d in est["historial"][-1]["od"]["PAR-MAD"].values() for x in d.values())

    base = app_red.cargar()
    app_red.ejecutar_turno(base, True)
    normal = pax_turno(base)
    (tmp_path / "estado_red.json").unlink()
    est = app_red.cargar()
    assert app_red.aplicar_escala_demanda(est, {"PAR-MAD": 0.5, "XXX": 2.0, "MAD-EZE": 9.0}) == 2
    assert est["escala_demanda"] == {"PAR-MAD": 0.5, "MAD-EZE": 3.0}
    assert app_red.aplicar_escala_demanda(est, {"PAR-MAD": 0.5}) == 0
    app_red.ejecutar_turno(est, True)
    assert pax_turno(est) < 0.75 * normal
    assert est["eventos_demanda"][0] == {"turno": 1, "od": "PAR-MAD", "factor": 0.5}
    gm = _entrar("Game Master", est["pins"]["GM"])
    assert not gm.exception
    assert any("Demanda por mercado" in e.label for e in gm.expander)


def test_t1_detalle_de_competidores_y_alianza_solo_ocupacion(tmp_path, monkeypatch):
    monkeypatch.setenv("REVMAN_RED_DIR", str(tmp_path))
    import app_red
    importlib.reload(app_red)
    est = app_red.cargar()
    app_red.ejecutar_turno(est, True)
    est["opciones"]["ver_alianza"] = True
    app_red.guardar(est)
    det = app_red.tablas_precio_competencia(est, "PAR-MAD", "UX")
    assert set(det) == {"FR", "U2", "VY"}
    det = app_red.tablas_precio_competencia(est, "PAR-EZE", "A1")
    assert len(det) == 3 and "UX-UX" not in det
    rol = "A1:PAR-EZE"
    at = _entrar(app_red.etiqueta_rol(rol), est["pins"][rol])
    assert not at.exception
    capt = [c.value for c in at.caption]
    assert any(c.startswith("Precio de ") for c in capt)
    assert sum(c.startswith("Pick-up") for c in capt) == 1
    nombres_od = [c.value for c in at.markdown if c.value.startswith("**") and c.value.endswith("**")]
    assert "**PAR-MAD**" in nombres_od or "**ROM-MAD**" in nombres_od
    assert not any("vía MAD" in n for n in nombres_od)


def test_resultados_finales_recalcula_copias_antiguas(tmp_path, monkeypatch):
    monkeypatch.setenv("REVMAN_RED_DIR", str(tmp_path))
    import app_red
    importlib.reload(app_red)
    est = app_red.cargar()
    est["total_turnos"] = 2
    for _ in range(2):
        app_red.ejecutar_turno(est, True)
    assert est["fase"] == "final"
    rol = "A2:PAR-EZE"
    at = _entrar(app_red.etiqueta_rol(rol), est["pins"][rol])
    assert not at.exception
    assert any("Spill y spoilage" in m.value for m in at.markdown) and any("Spoilage:" in i.value for i in at.info)
    for v in est["informe"]["roles"].values():
        for k in ("spill_llenos_pax", "spill_au_pax", "spill_ingreso"):
            v.pop(k)
    app_red.guardar(est)
    at = _entrar(app_red.etiqueta_rol(rol), est["pins"][rol])
    assert not at.exception
    assert any("Spill y spoilage" in m.value for m in at.markdown)  # se recalcula desde el historial
