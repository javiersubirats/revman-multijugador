from __future__ import annotations

from dataclasses import dataclass
from typing import Dict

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


def calcular_costes_base_por_operador(capacidad_vuelo: int = 180) -> Dict[Operador, float]:
    e1 = (42.08 * 0.95 * 186.0) / 180.0
    gaps = {
        Operador.UX: 20.0,
        Operador.FR: 1.0,
        Operador.U2: 10.0,
        Operador.VY: 10.0,
    }
    return {op: round(e1 + gaps[op] * capacidad_vuelo, 4) for op in Operador}


class CalculadorCostesYBeneficio:
    def __init__(self, capacidad_vuelo: int = 180, coste_por_asiento_disponible: bool = True) -> None:
        self.capacidad_vuelo = capacidad_vuelo
        self.coste_por_asiento_disponible = coste_por_asiento_disponible
        self.costes_base = calcular_costes_base_por_operador(capacidad_vuelo)
        self._factor_fijo_partida = 313022.45 / (self.costes_base[Operador.U2] * 17)

    def _contar_slots_disponibles(self, snap, op: Operador) -> int:
        slots_activos = 0
        if snap and getattr(snap, "jugada_actual", None) and op in snap.jugada_actual:
            for _, dias in snap.jugada_actual[op].items():
                for _, horarios in dias.items():
                    for _, celda in horarios.items():
                        if getattr(celda, "disponible", False):
                            slots_activos += 1
        if slots_activos == 0 and snap and getattr(snap, "resultados_actuales", None) and op in snap.resultados_actuales:
            for _, dias in snap.resultados_actuales[op].items():
                for _, horarios in dias.items():
                    for _, res in horarios.items():
                        if getattr(res, "asientos_capturados", 0) > 0 or getattr(res, "rev_actual", 0) > 0:
                            slots_activos += 1
        return slots_activos

    def evaluar_partida_completa(self, historial_turnos: list, informes_finales: dict) -> CierrePartidaFinanciero:
        rev_tot: Dict[Operador, float] = {op: 0.0 for op in Operador}
        asientos_tot: Dict[Operador, int] = {op: 0 for op in Operador}
        slots_partida: Dict[Operador, int] = {op: 0 for op in Operador}

        for reg in historial_turnos:
            snap = getattr(reg, "estado_snapshot", None)
            if snap and getattr(snap, "resultados_actuales", None):
                for op, slots in snap.resultados_actuales.items():
                    for _, dias in slots.items():
                        for _, horarios in dias.items():
                            for _, res in horarios.items():
                                rev_tot[op] += res.rev_actual
                                asientos_tot[op] += res.asientos_capturados
            for op in Operador:
                n_slots = self._contar_slots_disponibles(snap, op)
                if n_slots > slots_partida[op]:
                    slots_partida[op] = n_slots

        detalle: Dict[Operador, ResumenFinancieroOperador] = {}
        for op in Operador:
            rev_val = round(rev_tot[op], 2)
            # Coste fijo de la partida por operador (independiente del número de turnos): UX > U2 = VY > FR
            coste_fijo_operador = self.costes_base[op] * 17 * self._factor_fijo_partida
            coste_val = round(coste_fijo_operador, 2)
            beneficio_val = round(rev_val - coste_val, 2)
            plazas_disp = (slots_partida[op] * self.capacidad_vuelo) if slots_partida[op] > 0 else self.capacidad_vuelo * 17

            detalle[op] = ResumenFinancieroOperador(
                operador=op,
                rev_actual_total=rev_val,
                coste_total=coste_val,
                beneficio_neto=beneficio_val,
                asientos_totales=asientos_tot[op],
                asientos_disponibles_totales=plazas_disp,
            )

        ganador_rev = max(Operador, key=lambda o: detalle[o].rev_actual_total)
        ganador_ben = max(Operador, key=lambda o: detalle[o].beneficio_neto)
        return CierrePartidaFinanciero(
            ganador_rev_actual=ganador_rev,
            max_rev_actual_total=detalle[ganador_rev].rev_actual_total,
            ganador_beneficio=ganador_ben,
            max_beneficio_neto=detalle[ganador_ben].beneficio_neto,
            detalle_por_operador=detalle,
        )
