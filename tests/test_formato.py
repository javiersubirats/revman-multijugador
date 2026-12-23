# Idea original: Francesc Paloma · Edición y desarrollo: Javier Subirats
# Licencia: CC BY-NC-ND 4.0 (https://creativecommons.org/licenses/by-nc-nd/4.0/)
from engine.formato import eur, num, pct


def test_formato_espanol():
    assert num(1234567.8) == "1.234.568"
    assert num(1234567.8, 1) == "1.234.567,8"
    assert num(0.5, 2) == "0,50"
    assert num(-12345) == "-12.345"
    assert eur(3370577) == "3.370.577 €"
    assert pct(0.123) == "12,3 %"


def test_leer_numeros_en_ambos_formatos():
    from engine.formato import leer
    assert leer("1.242") == 1242 and leer("1242") == 1242 and leer("1,5") == 1.5 and leer("1242.5") == 1242.5
    assert leer("") is None and leer(None) is None and leer("abc") is None and leer(87) == 87
