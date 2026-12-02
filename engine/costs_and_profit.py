from __future__ import annotations

from dataclasses import dataclass
from typing import Dict, Optional

from domain.models import Operador


@dataclass
class ResumenFinancieroOperador:
    operador: Operador
    rev_actual_total: float
    coste_total: float
    beneficio_neto: float
    asientos_totales: int
    asientos_disponibles_totales: int = 0


@dataclass
class CierrePartidaFinanciero:
    ganador_rev_actual: Operador
    max_rev_actual_total: float
    ganador_beneficio: Operador
    max_beneficio_neto: float
    detalle_por_operador: Dict[Operador, ResumenFinancieroOperador]


# CASK total orientativo (2025/2026) en EUR por asiento (céntimos € / 100)
CASK_TOTAL_EUR_POR_ASIENTO: Dict[Operador, float] = {
    Operador.FR: 0.0415,  # ~4,0 - 4,3 cént. € (ULCC, base 0%)
    Operador.VY: 0.0590,  # ~5,6 - 6,2 cént. € (Low Cost hub, +35% a +50% vs FR)
    Operador.U2: 0.0695,  # ~6,5 - 7,4 cént. € (Aeropuerto primario, +55% a +75% vs FR)
    Operador.UX: 0.0770,  # ~7,2 - 8,2 cént. € (Red / Hybrid-Legacy ST/MT, +75% a +95% vs FR)
}

CASK_EX_FUEL_EUR_POR_ASIENTO: Dict[Operador, float] = {
    Operador.FR: 0.0250,  # ~2,4 - 2,6 cént. €
    Operador.VY: 0.0430,  # ~4,2 - 4,4 cént. €
    Operador.U2: 0.0510,  # ~4,8 - 5,4 cént. €
    Operador.UX: 0.0590,  # ~5,5 - 6,3 cént. €
}


def calcular_costes_base_por_operador(
    capacidad_vuelo: int = 180,
    usar_ex_fuel: bool = False,
    cask_por_operador: Optional[Dict[Operador, float]] = None,
) -> Dict[Operador, float]:
    tabla_cask = cask_por_operador or (
        CASK_EX_FUEL_EUR_POR_ASIENTO if usar_ex_fuel else CASK_TOTAL_EUR_POR_ASIENTO
    )
    return {op: round(tabla_cask[op] * capacidad_vuelo, 4) for op in Operador}


class CalculadorCostesYBeneficio:
    def __init__(
        self,
        capacidad_vuelo: int = 180,
        coste_por_asiento_disponible: bool = True,
        slots_partida: int = 17,
        usar_ex_fuel: bool = False,
        cask_por_operador: Optional[Dict[Operador, float]] = None,
        anclar_operador: Optional[Operador] = None,
        importe_ancla: Optional[float] = None,
    ) -> None:
        self.capacidad_vuelo = capacidad_vuelo
        self.coste_por_asiento_disponible = coste_por_asiento_disponible
        self.slots_partida = slots_partida
        self.costes_vuelo_base = calcular_costes_base_por_operador(
            capacidad_vuelo=capacidad_vuelo,
            usar_ex_fuel=usar_ex_fuel,
            cask_por_operador=cask_por_operador,
        )
        costes_fijos_partida = {
            op: self.costes_vuelo_base[op] * self.slots_partida for op in Operador
        }
        if anclar_operador is not None and importe_ancla is not None and costes_fijos_partida[anclar_operador] > 0:
            factor = importe_ancla / costes_fijos_partida[anclar_operador]
            self.costes_fijos_partida = {
                op: round(val * factor, 2) for op, val in costes_fijos_partida.items()
            }
        else:
            self.costes_fijos_partida = {
                op: round(val, 2) for op, val in costes_fijos_partida.items()
            }
