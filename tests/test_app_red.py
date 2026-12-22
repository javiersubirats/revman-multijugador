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
    rol = "A2:PAR-EZE"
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
    assert not ok and "Faltan 12" in msg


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
