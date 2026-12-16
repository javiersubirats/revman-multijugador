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
from typing import Optional

from domain.models import Operador

CAPACIDAD_MAXIMA = 180
BLOQUEADAS: set[tuple[str, int]] = {
    ("medio dia", 1),
    ("medio dia", 2),
    ("tarde", 5),
    ("Mañana", 6),
}

# Peso base de cada celda (DOW: 0=Lun .. 6=Dom)
DISTRIBUCIONES_DOW_TURNO: dict[str, list[float]] = {
    "Mañana": [1.05, 0.85, 0.88, 1.00, 1.25, 0.95, 0.00],
    "medio dia": [0.85, 0.00, 0.00, 0.90, 1.05, 0.95, 1.15],
    "tarde": [1.00, 0.90, 0.92, 1.10, 1.45, 0.00, 1.35],
}

# Demanda potencial por unidad de peso de celda, a precio de referencia y sin opción exterior.
DEMANDA_BASE_DEFAULT = 800.0
# Los estados guardados con el modelo antiguo usaban 2400 (escala distinta).
DEMANDA_BASE_LEGACY_MIN = 1500.0

PRECIO_REF_BASE = 90.0
MULT_REF_FRANJA = {"Mañana": 1.05, "medio dia": 0.95, "tarde": 1.15}
MULT_REF_DIA = [1.00, 0.90, 0.90, 1.00, 1.20, 1.00, 1.20]
TASA_ADOPCION_ASIENTO = 0.65  # coherente con los ingresos de ancillaries (rev = pax × asiento × 0,65)
RECAPTURA_DESBORDE = 0.45     # fracción de la demanda no atendida que se redirige a otras compañías
SIGMA_RUIDO = 0.07

SEGMENTOS: dict[str, dict[str, float]] = {
    "ocio": {"cuota": 0.58, "beta": 3.4, "centro": 0.42, "k": 7.0, "ref_mult": 0.92, "exterior": 1.6},
    "negocio": {"cuota": 0.42, "beta": 1.4, "centro": 0.78, "k": 9.0, "ref_mult": 1.70, "exterior": 0.9},
}

CALIDAD_SEGMENTO: dict[Operador, dict[str, float]] = {
    Operador.UX: {"ocio": 1.10, "negocio": 1.50},
    Operador.VY: {"ocio": 1.05, "negocio": 1.12},
    Operador.U2: {"ocio": 1.03, "negocio": 1.05},
    Operador.FR: {"ocio": 1.00, "negocio": 0.80},
}

_FACTOR_NEGOCIO_FRANJA = {"Mañana": 1.35, "medio dia": 0.75, "tarde": 1.15}
_FACTOR_NEGOCIO_DIA = [1.25, 1.20, 1.20, 1.25, 1.05, 0.35, 0.55]
_FACTOR_OCIO_FRANJA = {"Mañana": 0.95, "medio dia": 1.10, "tarde": 1.0}
_FACTOR_OCIO_DIA = [0.85, 0.75, 0.75, 0.95, 1.30, 1.15, 1.30]
_FRANJAS = list(DISTRIBUCIONES_DOW_TURNO)


def peso_celda(h_val: str, d_idx: int) -> float:
    if (h_val, d_idx) in BLOQUEADAS:
        return 0.0
    return float(DISTRIBUCIONES_DOW_TURNO.get(h_val, [1.0] * 7)[d_idx])


def _factor_segmento(seg: str, h_val: str, d_idx: int) -> float:
    if seg == "negocio":
        return _FACTOR_NEGOCIO_FRANJA[h_val] * _FACTOR_NEGOCIO_DIA[d_idx]
    return _FACTOR_OCIO_FRANJA[h_val] * _FACTOR_OCIO_DIA[d_idx]


def _normalizacion(seg: str) -> float:
    """Hace que el volumen total de cada segmento no dependa de sus factores de celda."""
    tot_peso = tot_pond = 0.0
    for h in _FRANJAS:
        for d in range(7):
            w = peso_celda(h, d)
            tot_peso += w
            tot_pond += w * _factor_segmento(seg, h, d)
    return tot_peso / tot_pond if tot_pond else 1.0


_NORM = {seg: _normalizacion(seg) for seg in SEGMENTOS}

# Efecto de la "intensidad" de la celda (franja × día) sobre cada segmento:
#  * celdas pico (intensidad > 1): demanda MENOS sensible al precio y que reserva ANTES;
#  * celdas flojas (intensidad < 1): demanda más elástica y que reserva más tarde.
GAMMA_BETA = 0.35        # variación de β por unidad de intensidad
LIMITE_BETA = (0.70, 1.30)
DESPLAZA_CENTRO = 0.06   # adelanto de la curva de reservas por unidad de intensidad
LIMITE_CENTRO = 0.08


def _intensidad_bruta(seg: str, h_val: str, d_idx: int) -> float:
    return peso_celda(h_val, d_idx) * _factor_segmento(seg, h_val, d_idx)


def _media_intensidad(seg: str) -> float:
    vals = [_intensidad_bruta(seg, h, d) for h in _FRANJAS for d in range(7) if peso_celda(h, d) > 0]
    return sum(vals) / len(vals) if vals else 1.0


_MEDIA_INT = {seg: _media_intensidad(seg) for seg in SEGMENTOS}


def intensidad_celda(seg: str, h_val: str, d_idx: int) -> float:
    """Intensidad relativa de la celda para el segmento (1,0 = celda media)."""
    if peso_celda(h_val, d_idx) <= 0:
        return 0.0
    return _intensidad_bruta(seg, h_val, d_idx) / _MEDIA_INT[seg]


def beta_celda(seg: str, h_val: str, d_idx: int) -> float:
    i = intensidad_celda(seg, h_val, d_idx)
    mult = min(LIMITE_BETA[1], max(LIMITE_BETA[0], 1.0 - GAMMA_BETA * (i - 1.0)))
    return SEGMENTOS[seg]["beta"] * mult


def centro_celda(seg: str, h_val: str, d_idx: int) -> float:
    i = intensidad_celda(seg, h_val, d_idx)
    desplaza = min(LIMITE_CENTRO, max(-LIMITE_CENTRO, DESPLAZA_CENTRO * (i - 1.0)))
    return SEGMENTOS[seg]["centro"] - desplaza


def precio_referencia(h_val: str, d_idx: int) -> float:
    return PRECIO_REF_BASE * MULT_REF_FRANJA.get(h_val, 1.0) * MULT_REF_DIA[d_idx]


def curva_acumulada(turno: int, total_turnos: int, centro: float, k: float) -> float:
    """Fracción acumulada de reservas del segmento al final del ``turno`` (0..1)."""
    if total_turnos <= 1:
        return 1.0
    def f(p: float) -> float:
        return 1.0 / (1.0 + math.exp(-k * (p - centro)))
    p = min(1.0, max(0.0, turno / total_turnos))
    return max(0.0, min(1.0, (f(p) - f(0.0)) / (f(1.0) - f(0.0))))


def demanda_potencial_segmento(
    seg: str, h_val: str, d_idx: int, turno: int, total_turnos: int, demanda_base: float
) -> float:
    """Demanda incremental del segmento en la celda y turno, a precio de referencia."""
    w = peso_celda(h_val, d_idx)
    if w <= 0.0:
        return 0.0
    cfg = SEGMENTOS[seg]
    centro = centro_celda(seg, h_val, d_idx)
    delta = max(
        0.0,
        curva_acumulada(turno, total_turnos, centro, cfg["k"])
        - curva_acumulada(turno - 1, total_turnos, centro, cfg["k"]),
    )
    return demanda_base * w * cfg["cuota"] * _factor_segmento(seg, h_val, d_idx) * _NORM[seg] * delta


def precio_efectivo(precio: float, precio_asiento: float) -> float:
    return max(5.0, float(precio) + TASA_ADOPCION_ASIENTO * max(0.0, float(precio_asiento)))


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
    ops = list(precios)
    ref = precio_referencia(h_val, d_idx)
    esperada = {op: 0.0 for op in ops}

    for seg, cfg in SEGMENTOS.items():
        pot = demanda_potencial_segmento(seg, h_val, d_idx, turno, total_turnos, demanda_base)
        if pot <= 0:
            continue
        ref_seg = ref * cfg["ref_mult"]
        atractivo = {}
        for op in ops:
            if capacidades.get(op, 0) <= 0 and precios.get(op, 0) <= 0:
                atractivo[op] = 0.0
                continue
            rel = precio_efectivo(precios[op], precios_asiento.get(op, 0.0)) / ref_seg
            rel = min(4.0, max(0.4, rel))
            atractivo[op] = CALIDAD_SEGMENTO[op][seg] * math.exp(-beta_celda(seg, h_val, d_idx) * (rel - 1.0))
        suma = sum(atractivo.values())
        if suma <= 0:
            continue
        captada = pot * suma / (suma + cfg["exterior"])
        for op in ops:
            esperada[op] += captada * atractivo[op] / suma

    rng = random.Random(semilla * 100_003 + turno * 1_009 + _FRANJAS.index(h_val) * 31 + d_idx)
    ruido = math.exp(rng.gauss(0.0, SIGMA_RUIDO))
    esperada = {op: v * ruido for op, v in esperada.items()}
    total = int(round(sum(esperada.values())))

    holgado = {op: 10_000 for op in ops}
    ideal = repartir_demanda(total, esperada, holgado)
    captado1 = {op: min(capacidades.get(op, 0), ideal[op]) for op in ops}
    perdido = {op: max(0, ideal[op] - captado1[op]) for op in ops}
    desborde = sum(perdido.values())
    extra = repartir_demanda(
        int(round(desborde * RECAPTURA_DESBORDE)),
        esperada,
        {op: max(0, capacidades.get(op, 0) - captado1[op]) for op in ops},
    )
    capturados = {op: captado1[op] + extra[op] for op in ops}
    return capturados, perdido, total
