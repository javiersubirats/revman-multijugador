# Idea original: Francesc Paloma · Edición y desarrollo: Javier Subirats
# Licencia: CC BY-NC-ND 4.0 (https://creativecommons.org/licenses/by-nc-nd/4.0/)
"""Cronómetro de la sala (sin Streamlit): tiempo del turno y tiempo total de la partida.

El estado del reloj vive en un archivo pequeño (``reloj.json``) junto al estado de la sala, para poder
leerlo cada segundo sin cargar el historial completo.
"""
from __future__ import annotations

import json
import threading
import time
from pathlib import Path
from typing import Any, Optional

_LOCK = threading.RLock()


def fmt_tiempo(segundos: float) -> str:
    """mm:ss (o h:mm:ss a partir de una hora)."""
    s = max(0, int(segundos))
    h, resto = divmod(s, 3600)
    m, sec = divmod(resto, 60)
    return f"{h}:{m:02d}:{sec:02d}" if h else f"{m:02d}:{sec:02d}"


def _nuevo(turno: int, ahora: float) -> dict[str, Any]:
    return {"inicio_partida": ahora, "inicio_turno": ahora, "turno": int(turno), "fin": None}


def _guardar(ruta: Path, reloj: dict[str, Any]) -> None:
    ruta.parent.mkdir(parents=True, exist_ok=True)
    with _LOCK:
        tmp = ruta.with_suffix(".tmp")
        tmp.write_text(json.dumps(reloj), encoding="utf-8")
        tmp.replace(ruta)


def cargar_reloj(ruta: Path, turno_actual: int = 1, ahora: Optional[float] = None) -> dict[str, Any]:
    """Lee el reloj; si no existe (o está dañado) lo crea empezando ahora."""
    ahora = time.time() if ahora is None else ahora
    with _LOCK:
        try:
            r = json.loads(ruta.read_text(encoding="utf-8"))
            if isinstance(r, dict) and "inicio_turno" in r and "inicio_partida" in r:
                return r
        except (OSError, ValueError):
            pass
        r = _nuevo(turno_actual, ahora)
        _guardar(ruta, r)
        return r


def reiniciar_reloj(ruta: Path, turno: int = 1, ahora: Optional[float] = None) -> dict[str, Any]:
    """Empieza de cero (partida nueva o restaurada)."""
    r = _nuevo(turno, time.time() if ahora is None else ahora)
    _guardar(ruta, r)
    return r


def reiniciar_turno(ruta: Path, turno: int, ahora: Optional[float] = None) -> dict[str, Any]:
    """Pone a cero solo el cronómetro del turno (la partida sigue contando)."""
    ahora = time.time() if ahora is None else ahora
    with _LOCK:
        r = cargar_reloj(ruta, turno, ahora)
        r.update({"turno": int(turno), "inicio_turno": ahora, "fin": None})
        _guardar(ruta, r)
        return r


def avanzar_reloj(ruta: Path, turno_nuevo: int, finalizada: bool, ahora: Optional[float] = None) -> dict[str, Any]:
    """Se llama al ejecutar un turno: arranca el cronómetro del siguiente o congela el de la partida."""
    ahora = time.time() if ahora is None else ahora
    with _LOCK:
        r = cargar_reloj(ruta, turno_nuevo, ahora)
        if finalizada:
            r["fin"] = ahora
        else:
            r.update({"turno": int(turno_nuevo), "inicio_turno": ahora, "fin": None})
        _guardar(ruta, r)
        return r


def html_cronometro(reloj: dict[str, Any], ahora: Optional[float] = None) -> str:
    ahora = time.time() if ahora is None else ahora
    fin = reloj.get("fin")
    ref = float(fin) if fin else ahora
    turno_s = ref - float(reloj["inicio_turno"])
    total_s = ref - float(reloj["inicio_partida"])
    etiqueta = "Partida finalizada" if fin else f"Turno {reloj.get('turno', 1)}"
    return (
        "<div class='rm-reloj'>"
        f"<span class='rm-reloj-et'>⏱ {etiqueta}</span><b>{fmt_tiempo(turno_s)}</b>"
        f"<span class='rm-reloj-sep'>·</span><span class='rm-reloj-et'>Partida</span><b>{fmt_tiempo(total_s)}</b>"
        "</div>"
    )


CSS_CRONOMETRO = """
<style>
  .rm-reloj { display:flex; justify-content:center; align-items:baseline; gap:10px; flex-wrap:wrap;
              margin: 0 auto 10px auto; padding: 6px 16px; width: fit-content; max-width: 100%;
              background:#f1f5f9; border:1px solid #cbd5e1; border-radius: 999px; color:#334155; font-size: 14px; }
  .rm-reloj b { font-size: 20px; font-variant-numeric: tabular-nums; letter-spacing: .03em; color: var(--rm-primary, #1e293b); }
  .rm-reloj-et { font-weight: 600; opacity: .85; }
  .rm-reloj-sep { opacity: .5; }
</style>
"""
