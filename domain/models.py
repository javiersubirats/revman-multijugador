# Idea original: Francesc Paloma · Edición y desarrollo: Javier Subirats
# Licencia: CC BY-NC-ND 4.0 (https://creativecommons.org/licenses/by-nc-nd/4.0/)
from __future__ import annotations

from dataclasses import dataclass, field
from enum import Enum
from typing import Dict


def _crear_operador():
    """Enum de aerolíneas construido desde ``config/red_actual.json`` (ya no está fijo en el código)."""
    from engine.red import cargar_red

    codigos = list(cargar_red().aerolineas)
    enum = Enum("Operador", {c: c for c in codigos}, type=str, module=__name__)
    return enum


Operador = _crear_operador()


def operadores_de_ruta(ruta_id: str | None = None) -> tuple:
    """Aerolíneas que operan una ruta (por defecto, la principal), en el orden del archivo de configuración."""
    from engine.red import cargar_red

    red = cargar_red()
    ruta = red.ruta_principal().id if ruta_id is None else ruta_id
    return tuple(Operador(c) for c in red.aerolineas_de_ruta(ruta))


OPERADORES = operadores_de_ruta()


class Turno(str, Enum):
    MANANA = "Mañana"
    MEDIO_DIA = "medio dia"
    TARDE = "tarde"


class DiaSemana(str, Enum):
    LUN = "Lun"
    MAR = "Mar"
    MIE = "Mié"
    JUE = "Jue"
    VIE = "Vie"
    SAB = "Sáb"
    DOM = "Dom"


class SlotTarifario(str, Enum):
    UNICO = "UNICO"


@dataclass
class CeldaJugada:
    disponible: bool = True
    precio: float = 75.0
    au: int = 180


@dataclass
class ResultadoCelda:
    asientos_capturados: int = 0
    rev_tiquet: float = 0.0
    rev_ancillaries: float = 0.0
    rev_actual: float = 0.0
    au_restante: int = 0


@dataclass
class EstadoTurno:
    numero_turno: int = 1
    turno_actual: Turno = Turno.MANANA
    jugada_actual: Dict[Operador, Dict[SlotTarifario, Dict[DiaSemana, Dict[Turno, CeldaJugada]]]] = field(default_factory=dict)
    resultados_actuales: Dict[Operador, Dict[SlotTarifario, Dict[DiaSemana, Dict[Turno, ResultadoCelda]]]] = field(default_factory=dict)
    rev_tiquet_actual_global: float = 0.0
    rev_actual_global: float = 0.0
    ocupacion_actual: float = 0.0