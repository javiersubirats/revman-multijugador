# Idea original: Francesc Paloma · Edición y desarrollo: Javier Subirats
# Licencia: CC BY-NC-ND 4.0 (https://creativecommons.org/licenses/by-nc-nd/4.0/)
from __future__ import annotations

from dataclasses import dataclass
from typing import Dict, Optional

from domain.models import OPERADORES, Operador
from engine.red import cargar_red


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


# CASK por aerolínea (EUR por asiento-km). Valores en ``config/red_actual.json``: CASK total orientativo (2025/2026) y
# CASK sin combustible. Las claves siguen siendo los miembros de ``Operador`` mientras dure la migración a la red.
_RED = cargar_red()
_RUTA = _RED.ruta_principal()
_COD = _RED.aerolineas_de_ruta(_RUTA.id)

CASK_TOTAL_EUR_POR_ASIENTO: Dict[Operador, float] = {
    Operador(c): _RED.aerolineas[c].rutas[_RUTA.id].cask for c in _COD
}

CASK_EX_FUEL_EUR_POR_ASIENTO: Dict[Operador, float] = {
    Operador(c): _RED.aerolineas[c].rutas[_RUTA.id].cask_ex_fuel for c in _COD
}


def calcular_costes_base_por_operador(
    capacidad_vuelo: int = _RUTA.plazas,
    distance: int = int(_RUTA.distancia_km),
    usar_ex_fuel: bool = False,
    cask_por_operador: Optional[Dict[Operador, float]] = None,
) -> Dict[Operador, float]:
    tabla_cask = cask_por_operador or (
        CASK_EX_FUEL_EUR_POR_ASIENTO if usar_ex_fuel else CASK_TOTAL_EUR_POR_ASIENTO
    )
    return {op: round(tabla_cask[op] * distance * capacidad_vuelo, 4) for op in OPERADORES}


class CalculadorCostesYBeneficio:
    def __init__(
        self,
        capacidad_vuelo: int = _RUTA.plazas,
        coste_por_asiento_disponible: bool = True,
        slots_partida: int = _RUTA.n_vuelos,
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
            op: self.costes_vuelo_base[op] * self.slots_partida for op in OPERADORES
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

    def coste_turno(self, total_turnos: int) -> Dict[Operador, float]:
        """Coste imputable a UN turno: el coste fijo de la partida repartido a partes iguales.

        Así la suma de los costes de todos los turnos coincide con el coste total de la
        partida (antes cada turno cargaba el coste completo y se multiplicaba por N).
        """
        n = max(1, int(total_turnos))
        return {op: round(self.costes_fijos_partida[op] / n, 2) for op in OPERADORES}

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
        rev_tot: Dict[Operador, float] = {op: 0.0 for op in OPERADORES}
        asientos_tot: Dict[Operador, int] = {op: 0 for op in OPERADORES}
        max_slots_op: Dict[Operador, int] = {op: 0 for op in OPERADORES}

        for reg in historial_turnos:
            snap = getattr(reg, "estado_snapshot", None)
            if snap and getattr(snap, "resultados_actuales", None):
                for op, slots in snap.resultados_actuales.items():
                    for _, dias in slots.items():
                        for _, horarios in dias.items():
                            for _, res in horarios.items():
                                rev_tot[op] += res.rev_actual
                                asientos_tot[op] += res.asientos_capturados
            for op in OPERADORES:
                n_slots = self._contar_slots_disponibles(snap, op)
                if n_slots > max_slots_op[op]:
                    max_slots_op[op] = n_slots

        detalle: Dict[Operador, ResumenFinancieroOperador] = {}
        for op in OPERADORES:
            rev_val = round(rev_tot[op], 2)
            coste_val = self.costes_fijos_partida[op]
            beneficio_val = round(rev_val - coste_val, 2)
            slots_ref = max_slots_op[op] if max_slots_op[op] > 0 else self.slots_partida
            plazas_disp = slots_ref * self.capacidad_vuelo

            detalle[op] = ResumenFinancieroOperador(
                operador=op,
                rev_actual_total=rev_val,
                coste_total=coste_val,
                beneficio_neto=beneficio_val,
                asientos_totales=asientos_tot[op],
                asientos_disponibles_totales=plazas_disp,
            )

        ganador_rev = max(OPERADORES, key=lambda o: detalle[o].rev_actual_total)
        ganador_ben = max(OPERADORES, key=lambda o: detalle[o].beneficio_neto)
        return CierrePartidaFinanciero(
            ganador_rev_actual=ganador_rev,
            max_rev_actual_total=detalle[ganador_rev].rev_actual_total,
            ganador_beneficio=ganador_ben,
            max_beneficio_neto=detalle[ganador_ben].beneficio_neto,
            detalle_por_operador=detalle,
        )



def resumen_desde_historial(
    historial: list,
    costes_fijos_partida: Optional[Dict[Operador, float]] = None,
    capacidad_vuelo: int = _RUTA.plazas,
    slots_partida: int = _RUTA.n_vuelos,
) -> CierrePartidaFinanciero:
    """Acumula ingresos, costes y beneficio sumando los registros por turno del historial.

    Usa los campos ``asientos``, ``ingresos`` y ``costes`` de cada turno, de modo que el
    resumen de la partida y las tablas turno a turno son siempre coherentes entre sí
    (también a mitad de partida).
    """
    detalle: Dict[Operador, ResumenFinancieroOperador] = {}
    for op in OPERADORES:
        rev = coste = 0.0
        asientos = 0
        slots_ref = 0
        for reg in historial:
            d = reg["operadores"][op.value]
            rev += float(d.get("ingresos", 0.0))
            coste += float(d.get("costes", 0.0))
            asientos += int(d.get("asientos", 0))
            slots_ref = max(slots_ref, int(reg.get("slots_operados", {}).get(op.value, 0)))
        slots_ref = slots_ref or slots_partida
        detalle[op] = ResumenFinancieroOperador(
            operador=op,
            rev_actual_total=round(rev, 2),
            coste_total=round(coste, 2),
            beneficio_neto=round(rev - coste, 2),
            asientos_totales=asientos,
            asientos_disponibles_totales=slots_ref * capacidad_vuelo,
        )
    ganador_rev = max(OPERADORES, key=lambda o: detalle[o].rev_actual_total)
    ganador_ben = max(OPERADORES, key=lambda o: detalle[o].beneficio_neto)
    return CierrePartidaFinanciero(
        ganador_rev_actual=ganador_rev,
        max_rev_actual_total=detalle[ganador_rev].rev_actual_total,
        ganador_beneficio=ganador_ben,
        max_beneficio_neto=detalle[ganador_ben].beneficio_neto,
        detalle_por_operador=detalle,
    )
