# Idea original: Francesc Paloma · Edición y desarrollo: Javier Subirats
# Licencia: CC BY-NC-ND 4.0 (https://creativecommons.org/licenses/by-nc-nd/4.0/)
"""Modelo de demanda v2 (sin dependencias de Streamlit).

Ideas principales
-----------------
* Dos segmentos con comportamiento distinto: **ocio** (sensible al precio, reserva pronto)
  y **negocio** (poco sensible al precio, reserva tarde, valora la calidad y las franjas de
  primera hora / última hora entre semana).
* Cada compañía tiene un "atractivo" por segmento: ``calidad × exp(-beta × (precio_efectivo / precio_ref - 1))``.
  El precio efectivo incluye el precio de asiento (ancillaries) ponderado por su tasa de adopción.
* **Opción exterior** (tren, coche, no viajar): la demanda total captada por el mercado depende
  del precio, así que subir todos los precios reduce el mercado (antes era fijo).
* La demanda que una compañía no puede atender (AU o avión lleno) se recaptura solo en parte
  por las demás; el resto se pierde.
* La **franja horaria y el día de la semana** modulan a cada segmento: en las celdas pico la demanda
  es menos sensible al precio y reserva antes; en las flojas es más elástica y reserva más tarde.
* Ruido de demanda reproducible (semilla de partida), ±7 % por celda y turno.
"""
from __future__ import annotations

import math
import random
from typing import Iterable, Optional

from domain.models import Operador
from engine.red import ParametrosDemanda, RedConfig, cargar_red


def repartir_demanda(demanda: int, pesos: dict, capacidades: dict) -> dict:
    """Reparte ``demanda`` según ``pesos`` respetando ``capacidades`` (redistribuye lo saturado,
    redondeo por mayor resto, determinista)."""
    asignado = {op: 0 for op in pesos}
    restante = max(0, int(demanda))
    activos = [op for op in pesos if capacidades.get(op, 0) > 0 and pesos[op] > 0]

    while restante > 0 and activos:
        total_w = sum(pesos[o] for o in activos)
        saturados = [o for o in activos if restante * pesos[o] / total_w >= capacidades[o] - asignado[o]]
        if not saturados:
            break
        for o in saturados:
            libre = capacidades[o] - asignado[o]
            asignado[o] += libre
            restante -= libre
        activos = [o for o in activos if o not in saturados]

    if restante > 0 and activos:
        total_w = sum(pesos[o] for o in activos)
        ideal = {o: restante * pesos[o] / total_w for o in activos}
        base = {o: min(int(ideal[o]), capacidades[o] - asignado[o]) for o in activos}
        for o in activos:
            asignado[o] += base[o]
        sobrante = restante - sum(base.values())
        orden = sorted(
            activos,
            key=lambda o: (-(ideal[o] - int(ideal[o])), -pesos[o], list(pesos).index(o)),
        )
        i = 0
        while sobrante > 0 and any(asignado[o] < capacidades[o] for o in activos):
            o = orden[i % len(orden)]
            if asignado[o] < capacidades[o]:
                asignado[o] += 1
                sobrante -= 1
            i += 1
    return asignado


def curva_acumulada(turno: int, total_turnos: int, centro: float, k: float) -> float:
    """Fracción acumulada de reservas del segmento al final del ``turno`` (0..1)."""
    if total_turnos <= 1:
        return 1.0
    def f(p: float) -> float:
        return 1.0 / (1.0 + math.exp(-k * (p - centro)))
    p = min(1.0, max(0.0, turno / total_turnos))
    return max(0.0, min(1.0, (f(p) - f(0.0)) / (f(1.0) - f(0.0))))


class ModeloDemanda:
    """Modelo de demanda de un mercado, totalmente parametrizado (ver ``engine/red.py``).

    Ideas principales
    -----------------
    * Dos segmentos con comportamiento distinto: **ocio** (sensible al precio, reserva pronto) y **negocio** (poco sensible,
      reserva tarde, valora la calidad y las franjas de primera hora / última hora entre semana).
    * Cada compañía tiene un "atractivo" por segmento: ``calidad × exp(-beta × (precio_efectivo / precio_ref - 1))``.
      El precio efectivo incluye el precio de asiento (ancillaries) ponderado por su tasa de adopción.
    * **Opción exterior** (tren, coche, no viajar): la demanda captada por el mercado depende del precio.
    * La demanda que una compañía no puede atender (AU o avión lleno) se recaptura solo en parte por las demás.
    * La **franja horaria y el día de la semana** modulan a cada segmento: en las celdas pico la demanda es menos sensible
      al precio y reserva antes; en las flojas es más elástica y reserva más tarde.
    * Ruido de demanda reproducible (semilla de partida).
    """

    def __init__(
        self,
        params: ParametrosDemanda,
        calidad: dict[str, dict[str, float]],
        plazas: int,
        bloqueadas: Iterable[tuple[str, int]],
    ) -> None:
        self.p = params
        self.calidad = calidad
        self.plazas = int(plazas)
        self.bloqueadas = frozenset(bloqueadas)
        self.franjas = list(params.distribuciones)
        self.norm = {seg: self._normalizacion(seg) for seg in params.segmentos}
        self.media_int = {seg: self._media_intensidad(seg) for seg in params.segmentos}

    # ---- estructura de la matriz
    def peso_celda(self, h_val: str, d_idx: int) -> float:
        if (h_val, d_idx) in self.bloqueadas:
            return 0.0
        return float(self.p.distribuciones.get(h_val, (1.0,) * 7)[d_idx])

    def factor_segmento(self, seg: str, h_val: str, d_idx: int) -> float:
        fc = self.p.factor_celda[seg]
        return fc["franja"][h_val] * fc["dia"][d_idx]

    def _normalizacion(self, seg: str) -> float:
        """Hace que el volumen total de cada segmento no dependa de sus factores de celda."""
        tot_peso = tot_pond = 0.0
        for h in self.franjas:
            for d in range(7):
                w = self.peso_celda(h, d)
                tot_peso += w
                tot_pond += w * self.factor_segmento(seg, h, d)
        return tot_peso / tot_pond if tot_pond else 1.0

    def _intensidad_bruta(self, seg: str, h_val: str, d_idx: int) -> float:
        return self.peso_celda(h_val, d_idx) * self.factor_segmento(seg, h_val, d_idx)

    def _media_intensidad(self, seg: str) -> float:
        vals = [self._intensidad_bruta(seg, h, d) for h in self.franjas for d in range(7) if self.peso_celda(h, d) > 0]
        return sum(vals) / len(vals) if vals else 1.0

    def intensidad_celda(self, seg: str, h_val: str, d_idx: int) -> float:
        """Intensidad relativa de la celda para el segmento (1,0 = celda media)."""
        if self.peso_celda(h_val, d_idx) <= 0:
            return 0.0
        return self._intensidad_bruta(seg, h_val, d_idx) / self.media_int[seg]

    def beta_celda(self, seg: str, h_val: str, d_idx: int) -> float:
        i = self.intensidad_celda(seg, h_val, d_idx)
        lo, hi = self.p.limite_beta
        mult = min(hi, max(lo, 1.0 - self.p.gamma_beta * (i - 1.0)))
        return self.p.segmentos[seg]["beta"] * mult

    def centro_celda(self, seg: str, h_val: str, d_idx: int) -> float:
        i = self.intensidad_celda(seg, h_val, d_idx)
        lc = self.p.limite_centro
        desplaza = min(lc, max(-lc, self.p.desplaza_centro * (i - 1.0)))
        return self.p.segmentos[seg]["centro"] - desplaza

    def precio_referencia(self, h_val: str, d_idx: int) -> float:
        return self.p.precio_ref_base * self.p.mult_ref_franja.get(h_val, 1.0) * self.p.mult_ref_dia[d_idx]

    def precio_efectivo(self, precio: float, precio_asiento: float) -> float:
        return max(5.0, float(precio) + self.p.tasa_adopcion_asiento * max(0.0, float(precio_asiento)))

    # ---- demanda
    def demanda_potencial_segmento(
        self, seg: str, h_val: str, d_idx: int, turno: int, total_turnos: int, demanda_base: float
    ) -> float:
        """Demanda incremental del segmento en la celda y turno, a precio de referencia."""
        w = self.peso_celda(h_val, d_idx)
        if w <= 0.0:
            return 0.0
        cfg = self.p.segmentos[seg]
        centro = self.centro_celda(seg, h_val, d_idx)
        delta = max(
            0.0,
            curva_acumulada(turno, total_turnos, centro, cfg["k"])
            - curva_acumulada(turno - 1, total_turnos, centro, cfg["k"]),
        )
        return demanda_base * w * cfg["cuota"] * self.factor_segmento(seg, h_val, d_idx) * self.norm[seg] * delta

    def asignar_demanda_celda(
        self,
        h_val: str,
        d_idx: int,
        turno: int,
        total_turnos: int,
        demanda_base: float,
        precios: dict,
        precios_asiento: dict,
        capacidades: dict,
        semilla: int = 2024,
    ) -> tuple[dict, dict, int]:
        """Devuelve (capturados, perdidos_por_capacidad, demanda_total_mercado) para una celda."""
        ops = list(precios)
        ref = self.precio_referencia(h_val, d_idx)
        esperada = {op: 0.0 for op in ops}

        for seg, cfg in self.p.segmentos.items():
            pot = self.demanda_potencial_segmento(seg, h_val, d_idx, turno, total_turnos, demanda_base)
            if pot <= 0:
                continue
            ref_seg = ref * cfg["ref_mult"]
            atractivo = {}
            for op in ops:
                if capacidades.get(op, 0) <= 0 and precios.get(op, 0) <= 0:
                    atractivo[op] = 0.0
                    continue
                rel = self.precio_efectivo(precios[op], precios_asiento.get(op, 0.0)) / ref_seg
                rel = min(4.0, max(0.4, rel))
                atractivo[op] = self.calidad[op][seg] * math.exp(-self.beta_celda(seg, h_val, d_idx) * (rel - 1.0))
            suma = sum(atractivo.values())
            if suma <= 0:
                continue
            captada = pot * suma / (suma + cfg["exterior"])
            for op in ops:
                esperada[op] += captada * atractivo[op] / suma

        rng = random.Random(semilla * 100_003 + turno * 1_009 + self.franjas.index(h_val) * 31 + d_idx)
        ruido = math.exp(rng.gauss(0.0, self.p.sigma_ruido))
        esperada = {op: v * ruido for op, v in esperada.items()}
        total = int(round(sum(esperada.values())))

        holgado = {op: 10_000 for op in ops}
        ideal = repartir_demanda(total, esperada, holgado)
        captado1 = {op: min(capacidades.get(op, 0), ideal[op]) for op in ops}
        perdido = {op: max(0, ideal[op] - captado1[op]) for op in ops}
        desborde = sum(perdido.values())
        extra = repartir_demanda(
            int(round(desborde * self.p.recaptura_desborde)),
            esperada,
            {op: max(0, capacidades.get(op, 0) - captado1[op]) for op in ops},
        )
        capturados = {op: captado1[op] + extra[op] for op in ops}
        return capturados, perdido, total


def modelo_desde_red(red: RedConfig, mercado_id: Optional[str] = None) -> ModeloDemanda:
    """Construye el modelo de un mercado de la red (por defecto, el de la ruta principal)."""
    merc = red.mercado(mercado_id) if mercado_id else next(iter(red.mercados.values()))
    ruta = red.ruta(merc.ruta)
    return ModeloDemanda(merc.demanda, red.calidades(merc.ruta), ruta.plazas, ruta.bloqueadas)


# --------------------------------------------------------------------------- modelo del juego actual
# Se mantienen los nombres de módulo anteriores como alias del modelo por defecto (compatibilidad con run_game,
# la app y los tests). Todos sus valores salen de ``config/red_actual.json``.
_RED = cargar_red()
MODELO_ACTUAL = modelo_desde_red(_RED)
_P = MODELO_ACTUAL.p

CAPACIDAD_MAXIMA = MODELO_ACTUAL.plazas
BLOQUEADAS: set[tuple[str, int]] = set(MODELO_ACTUAL.bloqueadas)
DISTRIBUCIONES_DOW_TURNO: dict[str, list[float]] = {k: list(v) for k, v in _P.distribuciones.items()}
DEMANDA_BASE_DEFAULT = _P.demanda_base
DEMANDA_BASE_LEGACY_MIN = _P.demanda_base_legacy_min
PRECIO_REF_BASE = _P.precio_ref_base
MULT_REF_FRANJA = dict(_P.mult_ref_franja)
MULT_REF_DIA = list(_P.mult_ref_dia)
TASA_ADOPCION_ASIENTO = _P.tasa_adopcion_asiento
RECAPTURA_DESBORDE = _P.recaptura_desborde
SIGMA_RUIDO = _P.sigma_ruido
SEGMENTOS: dict[str, dict[str, float]] = {s: dict(c) for s, c in _P.segmentos.items()}
CALIDAD_SEGMENTO: dict[str, dict[str, float]] = {a: dict(c) for a, c in MODELO_ACTUAL.calidad.items()}
_FACTOR_NEGOCIO_FRANJA = dict(_P.factor_celda["negocio"]["franja"])
_FACTOR_NEGOCIO_DIA = list(_P.factor_celda["negocio"]["dia"])
_FACTOR_OCIO_FRANJA = dict(_P.factor_celda["ocio"]["franja"])
_FACTOR_OCIO_DIA = list(_P.factor_celda["ocio"]["dia"])
_FRANJAS = list(MODELO_ACTUAL.franjas)
_NORM = dict(MODELO_ACTUAL.norm)
_MEDIA_INT = dict(MODELO_ACTUAL.media_int)
GAMMA_BETA = _P.gamma_beta
LIMITE_BETA = _P.limite_beta
DESPLAZA_CENTRO = _P.desplaza_centro
LIMITE_CENTRO = _P.limite_centro


def peso_celda(h_val: str, d_idx: int) -> float:
    return MODELO_ACTUAL.peso_celda(h_val, d_idx)


def _factor_segmento(seg: str, h_val: str, d_idx: int) -> float:
    return MODELO_ACTUAL.factor_segmento(seg, h_val, d_idx)


def _normalizacion(seg: str) -> float:
    return MODELO_ACTUAL._normalizacion(seg)


def intensidad_celda(seg: str, h_val: str, d_idx: int) -> float:
    return MODELO_ACTUAL.intensidad_celda(seg, h_val, d_idx)


def beta_celda(seg: str, h_val: str, d_idx: int) -> float:
    return MODELO_ACTUAL.beta_celda(seg, h_val, d_idx)


def centro_celda(seg: str, h_val: str, d_idx: int) -> float:
    return MODELO_ACTUAL.centro_celda(seg, h_val, d_idx)


def precio_referencia(h_val: str, d_idx: int) -> float:
    return MODELO_ACTUAL.precio_referencia(h_val, d_idx)


def precio_efectivo(precio: float, precio_asiento: float) -> float:
    return MODELO_ACTUAL.precio_efectivo(precio, precio_asiento)


def demanda_potencial_segmento(
    seg: str, h_val: str, d_idx: int, turno: int, total_turnos: int, demanda_base: float
) -> float:
    return MODELO_ACTUAL.demanda_potencial_segmento(seg, h_val, d_idx, turno, total_turnos, demanda_base)


def asignar_demanda_celda(
    h_val: str,
    d_idx: int,
    turno: int,
    total_turnos: int,
    demanda_base: float,
    precios: dict[Operador, float],
    precios_asiento: dict[Operador, float],
    capacidades: dict[Operador, int],
    semilla: int = 2024,
) -> tuple[dict[Operador, int], dict[Operador, int], int]:
    """Devuelve (capturados, perdidos_por_capacidad, demanda_total_mercado) para una celda."""
    return MODELO_ACTUAL.asignar_demanda_celda(
        h_val, d_idx, turno, total_turnos, demanda_base, precios, precios_asiento, capacidades, semilla
    )
