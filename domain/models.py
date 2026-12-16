# Idea original: Francesc Paloma · Edición y desarrollo: Javier Subirats
# Licencia: CC BY-NC-ND 4.0 (https://creativecommons.org/licenses/by-nc-nd/4.0/)
from __future__ import annotations

from dataclasses import dataclass, field
from enum import Enum
from typing import Dict


class Operador(str, Enum):
    UX = "UX"
    FR = "FR"
    U2 = "U2"
    VY = "VY"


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