# Idea original: Francesc Paloma · Edición y desarrollo: Javier Subirats
# Licencia: CC BY-NC-ND 4.0 (https://creativecommons.org/licenses/by-nc-nd/4.0/)
"""Formato numérico español: punto para los miles y coma para los decimales."""
from __future__ import annotations


def num(x: float, dec: int = 0) -> str:
    """1234567.8 -> '1.234.568' (dec=0) o '1.234.567,8' (dec=1)."""
    s = f"{float(x):,.{dec}f}"
    return s.replace(",", "§").replace(".", ",").replace("§", ".")


def eur(x: float, dec: int = 0) -> str:
    return f"{num(x, dec)} €"


def pct(x: float, dec: int = 1) -> str:
    """Recibe una fracción: 0.123 -> '12,3 %'."""
    return f"{num(100 * x, dec)} %"


def leer(s) -> float | None:
    """Lee un número escrito a la española o a la inglesa: '1.242' -> 1242, '1,5' -> 1.5, '1242.5' -> 1242.5. Vacío -> None."""
    if s is None:
        return None
    if isinstance(s, (int, float)):
        return None if s != s else float(s)
    t = str(s).strip().replace(" ", "").replace("€", "")
    if not t or t in ("—", "-", "None", "nan"):
        return None
    if "," in t:
        t = t.replace(".", "").replace(",", ".")
    elif t.count(".") > 1 or (t.count(".") == 1 and len(t.split(".")[1]) == 3 and t.split(".")[0].lstrip("-").isdigit() and len(t.split(".")[0].lstrip("-")) <= 3):
        t = t.replace(".", "")
    try:
        return float(t)
    except ValueError:
        return None
