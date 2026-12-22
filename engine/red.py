# Idea original: Francesc Paloma · Edición y desarrollo: Javier Subirats
# Licencia: CC BY-NC-ND 4.0 (https://creativecommons.org/licenses/by-nc-nd/4.0/)
"""Configuración de la red (sin Streamlit): rutas, aerolíneas, alianzas y mercados OD.

Todo lo que antes estaba fijado en el código (distancia, plazas, casillas bloqueadas, CASK, calidades, perfiles de la IA y
parámetros del modelo de demanda) se lee de un archivo JSON (por defecto ``config/red_actual.json``, que reproduce el
juego actual con una sola ruta). La misma estructura admite varias rutas, alianzas y mercados.
"""
from __future__ import annotations

import json
from dataclasses import dataclass, field
from functools import lru_cache
from pathlib import Path
from typing import Any, Optional

RUTA_CONFIG_DEFECTO = Path(__file__).resolve().parents[1] / "config" / "red_actual.json"


class ErrorConfiguracion(ValueError):
    """La configuración de la red no es válida."""


# --------------------------------------------------------------------------- estructuras
@dataclass(frozen=True)
class RutaConfig:
    id: str
    origen: str
    destino: str
    distancia_km: float
    plazas: int
    franjas: tuple[str, ...]
    dias: tuple[str, ...]
    bloqueadas: frozenset[tuple[str, int]]

    @property
    def n_vuelos(self) -> int:
        """Vuelos operados por aerolínea y semana (celdas franja × día menos las bloqueadas)."""
        return len(self.franjas) * len(self.dias) - len(self.bloqueadas)


@dataclass(frozen=True)
class AerolineaRutaConfig:
    cask: float
    cask_ex_fuel: Optional[float]
    calidad: dict[str, float]
    perfil_ia: dict[str, float]


@dataclass(frozen=True)
class AerolineaConfig:
    codigo: str
    nombre: str
    rutas: dict[str, AerolineaRutaConfig]


@dataclass(frozen=True)
class AlianzaConfig:
    id: str
    nombre: str
    miembros: tuple[tuple[str, str], ...]  # (aerolínea, ruta)


@dataclass(frozen=True)
class ParametrosDemanda:
    demanda_base: float
    demanda_base_legacy_min: float
    precio_ref_base: float
    mult_ref_franja: dict[str, float]
    mult_ref_dia: tuple[float, ...]
    tasa_adopcion_asiento: float
    recaptura_desborde: float
    sigma_ruido: float
    distribuciones: dict[str, tuple[float, ...]]
    segmentos: dict[str, dict[str, float]]
    factor_celda: dict[str, dict[str, Any]]  # segmento -> {"franja": {...}, "dia": [...]}
    gamma_beta: float
    limite_beta: tuple[float, float]
    desplaza_centro: float
    limite_centro: float

    @staticmethod
    def desde_dict(d: dict[str, Any]) -> "ParametrosDemanda":
        mod = d["modulacion"]
        return ParametrosDemanda(
            demanda_base=float(d["demanda_base"]),
            demanda_base_legacy_min=float(d.get("demanda_base_legacy_min", 1500.0)),
            precio_ref_base=float(d["precio_ref_base"]),
            mult_ref_franja={k: float(v) for k, v in d["mult_ref_franja"].items()},
            mult_ref_dia=tuple(float(v) for v in d["mult_ref_dia"]),
            tasa_adopcion_asiento=float(d["tasa_adopcion_asiento"]),
            recaptura_desborde=float(d["recaptura_desborde"]),
            sigma_ruido=float(d["sigma_ruido"]),
            distribuciones={k: tuple(float(x) for x in v) for k, v in d["distribuciones"].items()},
            segmentos={s: {k: float(v) for k, v in cfg.items()} for s, cfg in d["segmentos"].items()},
            factor_celda={
                s: {"franja": {k: float(v) for k, v in f["franja"].items()}, "dia": [float(x) for x in f["dia"]]}
                for s, f in d["factor_celda"].items()
            },
            gamma_beta=float(mod["gamma_beta"]),
            limite_beta=(float(mod["limite_beta"][0]), float(mod["limite_beta"][1])),
            desplaza_centro=float(mod["desplaza_centro"]),
            limite_centro=float(mod["limite_centro"]),
        )


@dataclass(frozen=True)
class MercadoConfig:
    id: str
    tipo: str  # "local" o "conectante"
    ruta: str
    demanda: ParametrosDemanda


@dataclass(frozen=True)
class RedConfig:
    nombre: str
    rutas: dict[str, RutaConfig]
    aerolineas: dict[str, AerolineaConfig]
    alianzas: tuple[AlianzaConfig, ...]
    mercados: dict[str, MercadoConfig] = field(default_factory=dict)

    # consultas
    def ruta(self, ruta_id: str) -> RutaConfig:
        return self.rutas[ruta_id]

    def aerolineas_de_ruta(self, ruta_id: str) -> list[str]:
        """Códigos de las aerolíneas que operan la ruta, en el orden del archivo."""
        return [a.codigo for a in self.aerolineas.values() if ruta_id in a.rutas]

    def ruta_principal(self) -> RutaConfig:
        return next(iter(self.rutas.values()))

    def mercado(self, mercado_id: str) -> MercadoConfig:
        return self.mercados[mercado_id]

    def cask(self, aerolinea: str, ruta_id: str) -> float:
        return self.aerolineas[aerolinea].rutas[ruta_id].cask

    def calidades(self, ruta_id: str) -> dict[str, dict[str, float]]:
        return {a: dict(self.aerolineas[a].rutas[ruta_id].calidad) for a in self.aerolineas_de_ruta(ruta_id)}

    def coste_vuelo(self, aerolinea: str, ruta_id: str) -> float:
        r = self.rutas[ruta_id]
        return round(self.cask(aerolinea, ruta_id) * r.distancia_km * r.plazas, 4)

    def alianza_de(self, aerolinea: str) -> Optional[AlianzaConfig]:
        for al in self.alianzas:
            if any(m[0] == aerolinea for m in al.miembros):
                return al
        return None


# --------------------------------------------------------------------------- carga y validación
def _requerir(cond: bool, mensaje: str) -> None:
    if not cond:
        raise ErrorConfiguracion(mensaje)


def _parsear(datos: dict[str, Any]) -> RedConfig:
    try:
        rutas: dict[str, RutaConfig] = {}
        for r in datos["rutas"]:
            _requerir(r["id"] not in rutas, f"Ruta duplicada: {r['id']}")
            rutas[r["id"]] = RutaConfig(
                id=r["id"], origen=r["origen"], destino=r["destino"],
                distancia_km=float(r["distancia_km"]), plazas=int(r["plazas"]),
                franjas=tuple(r["franjas"]), dias=tuple(r["dias"]),
                bloqueadas=frozenset((str(f), int(d)) for f, d in r.get("bloqueadas", [])),
            )
        aerolineas: dict[str, AerolineaConfig] = {}
        for a in datos["aerolineas"]:
            _requerir(a["codigo"] not in aerolineas, f"Aerolínea duplicada: {a['codigo']}")
            por_ruta: dict[str, AerolineaRutaConfig] = {}
            for rid, v in a["rutas"].items():
                por_ruta[rid] = AerolineaRutaConfig(
                    cask=float(v["cask"]),
                    cask_ex_fuel=float(v["cask_ex_fuel"]) if v.get("cask_ex_fuel") is not None else None,
                    calidad={k: float(x) for k, x in v["calidad"].items()},
                    perfil_ia={k: float(x) for k, x in v.get("perfil_ia", {}).items()},
                )
            aerolineas[a["codigo"]] = AerolineaConfig(a["codigo"], a["nombre"], por_ruta)
        alianzas = tuple(
            AlianzaConfig(al["id"], al.get("nombre", al["id"]), tuple((str(m[0]), str(m[1])) for m in al["miembros"]))
            for al in datos.get("alianzas", [])
        )
        mercados: dict[str, MercadoConfig] = {}
        for m in datos.get("mercados", []):
            _requerir(m["id"] not in mercados, f"Mercado duplicado: {m['id']}")
            mercados[m["id"]] = MercadoConfig(m["id"], m["tipo"], m["ruta"], ParametrosDemanda.desde_dict(m["demanda"]))
    except KeyError as exc:
        raise ErrorConfiguracion(f"Falta el campo {exc} en la configuración de la red") from exc
    except (TypeError, ValueError, IndexError) as exc:
        if isinstance(exc, ErrorConfiguracion):
            raise
        raise ErrorConfiguracion(f"Valor no válido en la configuración de la red: {exc}") from exc
    red = RedConfig(datos.get("nombre", "red"), rutas, aerolineas, alianzas, mercados)
    validar(red)
    return red


def validar(red: RedConfig) -> None:
    """Comprueba la coherencia de la red; lanza ErrorConfiguracion con un mensaje claro si algo falla."""
    _requerir(bool(red.rutas), "La red no tiene rutas")
    _requerir(bool(red.aerolineas), "La red no tiene aerolíneas")
    for r in red.rutas.values():
        _requerir(r.plazas > 0 and r.distancia_km > 0, f"Ruta {r.id}: plazas y distancia deben ser positivas")
        _requerir(len(r.dias) == 7, f"Ruta {r.id}: se esperan 7 días")
        for f, d in r.bloqueadas:
            _requerir(f in r.franjas and 0 <= d < len(r.dias), f"Ruta {r.id}: casilla bloqueada fuera de la matriz: {(f, d)}")
        _requerir(r.n_vuelos > 0, f"Ruta {r.id}: no tiene vuelos")
    for a in red.aerolineas.values():
        _requerir(bool(a.rutas), f"Aerolínea {a.codigo}: no opera ninguna ruta")
        for rid, ar in a.rutas.items():
            _requerir(rid in red.rutas, f"Aerolínea {a.codigo}: la ruta {rid} no existe")
            _requerir(ar.cask > 0, f"Aerolínea {a.codigo} en {rid}: el CASK debe ser positivo")
    for al in red.alianzas:
        _requerir(len(al.miembros) >= 1, f"Alianza {al.id}: sin miembros")
        for cod, rid in al.miembros:
            _requerir(cod in red.aerolineas, f"Alianza {al.id}: la aerolínea {cod} no existe")
            _requerir(rid in red.aerolineas[cod].rutas, f"Alianza {al.id}: {cod} no opera la ruta {rid}")
    en_alianza: dict[str, str] = {}
    for al in red.alianzas:
        for cod, _ in al.miembros:
            _requerir(cod not in en_alianza or en_alianza[cod] == al.id, f"La aerolínea {cod} está en dos alianzas")
            en_alianza[cod] = al.id
    for m in red.mercados.values():
        _requerir(m.ruta in red.rutas, f"Mercado {m.id}: la ruta {m.ruta} no existe")
        _requerir(m.tipo in {"local", "conectante"}, f"Mercado {m.id}: tipo no válido ({m.tipo})")
        ruta = red.rutas[m.ruta]
        p = m.demanda
        _requerir(len(p.mult_ref_dia) == 7, f"Mercado {m.id}: mult_ref_dia debe tener 7 valores")
        for f in ruta.franjas:
            _requerir(f in p.distribuciones and len(p.distribuciones[f]) == 7, f"Mercado {m.id}: falta la distribución de {f}")
            _requerir(f in p.mult_ref_franja, f"Mercado {m.id}: falta mult_ref_franja de {f}")
        cuotas = sum(s["cuota"] for s in p.segmentos.values())
        _requerir(abs(cuotas - 1.0) < 1e-6, f"Mercado {m.id}: las cuotas de los segmentos suman {cuotas}, no 1")
        for seg in p.segmentos:
            fc = p.factor_celda.get(seg)
            _requerir(fc is not None and len(fc["dia"]) == 7 and all(f in fc["franja"] for f in ruta.franjas),
                      f"Mercado {m.id}: factor_celda incompleto para {seg}")
        for cod in red.aerolineas_de_ruta(m.ruta):
            cal = red.aerolineas[cod].rutas[m.ruta].calidad
            _requerir(all(s in cal for s in p.segmentos), f"Mercado {m.id}: la aerolínea {cod} no tiene calidad para todos los segmentos")


def cargar_red_desde_dict(datos: dict[str, Any]) -> RedConfig:
    return _parsear(datos)


def cargar_red(ruta: Optional[Path] = None) -> RedConfig:
    """Lee y valida un archivo de configuración. Sin argumento, usa ``config/red_actual.json`` (con caché)."""
    if ruta is None:
        return _red_por_defecto()
    return _parsear(json.loads(Path(ruta).read_text(encoding="utf-8")))


@lru_cache(maxsize=1)
def _red_por_defecto() -> RedConfig:
    return _parsear(json.loads(RUTA_CONFIG_DEFECTO.read_text(encoding="utf-8")))
