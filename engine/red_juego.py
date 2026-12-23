# Idea original: Francesc Paloma · Edición y desarrollo: Javier Subirats
# Licencia: CC BY-NC-ND 4.0 (https://creativecommons.org/licenses/by-nc-nd/4.0/)
"""Motor de la red: rutas cortas a MAD, rutas de largo radio desde MAD y mercados conectantes, con alianzas.

La red se lee del JSON: ``conexion.cortos``, ``conexion.largos`` y ``conexion.conectores`` (cada uno con su corto y su
largo). Sin esas claves se asume la red original de tres mercados (PAR-MAD, MAD-EZE y PAR-EZE vía MAD).

* Tres mercados OD con demanda independiente y su propio precio y AU. Cada OD tiene un analista por alianza.
* La capacidad es del tramo (``leg``). El conectante PAR-EZE usa una plaza del tramo corto y otra del largo.
* Si lo aceptado por los OD supera las plazas libres de un tramo, se sirve por tarifa de menor a mayor (primero lo más
  barato); el conectante necesita plaza en los dos tramos y se limita por el más escaso.
* El ingreso desplazado (demanda aceptada pero rechazada por falta de plaza en el tramo) se mide por analista.
"""
from __future__ import annotations

import json
import math
import random
from collections import defaultdict
from pathlib import Path
from typing import Any, Optional

from engine.demand import ModeloDemanda, modelo_desde_red
from engine.red import RedConfig, cargar_red

RAIZ = Path(__file__).resolve().parents[1]
CONFIG_DEFECTO = RAIZ / "config" / "red_completa.json"

OD_CORTO = "PAR-MAD"
OD_LARGO = "MAD-EZE"
OD_CONECT = "PAR-EZE"
ODS = (OD_CORTO, OD_LARGO, OD_CONECT)
NOMBRE_OD = {OD_CORTO: "PAR-MAD", OD_LARGO: "MAD-EZE", OD_CONECT: "PAR-EZE (vía MAD)"}
TASA_ANCILLARIES = 0.65


def ck(franja: str, d_idx: int) -> str:
    """Clave de celda."""
    return f"{franja}|{d_idx}"


def sk(clave: str) -> tuple[str, int]:
    f, d = clave.rsplit("|", 1)
    return f, int(d)


class RedJuego:
    """Red completa cargada desde configuración, con el modelo de demanda de cada OD."""

    def __init__(self, ruta: Optional[Path] = None) -> None:
        ruta = Path(ruta) if ruta else CONFIG_DEFECTO
        raw = json.loads(ruta.read_text(encoding="utf-8"))
        self.red: RedConfig = cargar_red(ruta)
        con = raw.get("conexion", {})
        self.cc_global: dict[str, float] = {k: float(v) for k, v in con.get("calidad_franja", {}).items()}
        self.cortos: list[str] = list(con.get("cortos") or [OD_CORTO])
        self.largos: list[str] = list(con.get("largos") or [OD_LARGO])
        conectores = con.get("conectores") or [{"id": OD_CONECT, "corto": OD_CORTO, "largo": OD_LARGO}]
        self.conectores: dict[str, tuple[str, str]] = {c["id"]: (c["corto"], c["largo"]) for c in conectores}
        self.cc: dict[str, dict[str, float]] = {
            c["id"]: {k: float(v) for k, v in (c.get("calidad_franja") or self.cc_global).items()} for c in conectores}
        # Si el conector (o la conexión) define volumen_relativo, el volumen deriva del largo (modo heredado).
        # Si no, el conectante tiene demanda propia: la demanda_base de su mercado.
        self.vol_rel: dict[str, Optional[float]] = {
            c["id"]: (float(c.get("volumen_relativo", con["volumen_relativo"]))
                      if ("volumen_relativo" in c or "volumen_relativo" in con) else None) for c in conectores}
        self.ods: tuple[str, ...] = tuple(self.cortos + self.largos + list(self.conectores))
        self.alianzas = {a.id: a for a in self.red.alianzas}
        self.aer: dict[tuple[str, str], str] = {(al.id, r): a for al in self.alianzas.values() for a, r in al.miembros}
        self.al_de: dict[tuple[str, str], str] = {(a, r): al.id for al in self.alianzas.values() for a, r in al.miembros}
        self.modelos: dict[str, ModeloDemanda] = {rid: modelo_desde_red(self.red, rid) for rid in self.cortos + self.largos}
        self.base3: dict[str, float] = {}
        for oid, (rs, rl) in self.conectores.items():
            m3 = self.red.mercado(oid)
            ruta3 = self.red.ruta(m3.ruta)
            calidad3 = {}
            for aid in self.alianzas:
                qs = self.red.aerolineas[self.aer[(aid, rs)]].rutas[rs].calidad
                ql = self.red.aerolineas[self.aer[(aid, rl)]].rutas[rl].calidad
                calidad3[aid] = {seg: math.sqrt(qs[seg] * ql[seg]) for seg in m3.demanda.segmentos}
            self.modelos[oid] = ModeloDemanda(m3.demanda, calidad3, ruta3.plazas, ruta3.bloqueadas)
            m = self.modelos[oid]
            if self.vol_rel[oid] is None:
                # demanda propia del mercado conectante: independiente de la de sus tramos
                self.base3[oid] = m3.demanda.demanda_base
                continue
            # modo heredado: volumen proporcional al del largo radio
            p2 = self.red.mercado(rl).demanda
            total2 = p2.demanda_base * sum(p2.distribuciones[self.red.ruta(rl).franjas[0]])
            pesos = sum(m.peso_celda(h, d) * self.cc[oid].get(h, 0.0) for h in m.franjas for d in range(7))
            self.base3[oid] = self.vol_rel[oid] * total2 / pesos if pesos else 0.0

    # ------------------------------------------------------------------ estructura
    def nombre_od(self, od: str) -> str:
        return f"{od} (vía MAD)" if od in self.conectores else od

    def es_conectante(self, od: str) -> bool:
        return od in self.conectores

    def es_largo(self, od: str) -> bool:
        return od in self.largos

    def competidores(self, od: str) -> list[str]:
        if self.es_conectante(od):
            return list(self.alianzas)
        return self.red.aerolineas_de_ruta(od)

    def ruta_de(self, od: str):
        return self.red.ruta(self.red.mercado(od).ruta)

    def celdas(self, od: str, solo_decision: bool = True) -> list[tuple[str, int]]:
        """Celdas con vuelo. Para un conectante, solo las que tienen conexión posible (calidad > 0)."""
        ruta = self.ruta_de(od)
        res = []
        for h in ruta.franjas:
            if self.es_conectante(od) and solo_decision and self.cc[od].get(h, 0.0) <= 0:
                continue
            for d in range(7):
                if (h, d) not in ruta.bloqueadas:
                    res.append((h, d))
        return res

    def base(self, od: str, h: str) -> float:
        if self.es_conectante(od):
            return self.base3[od] * self.cc[od].get(h, 0.0)
        return self.red.mercado(od).demanda.demanda_base

    def plazas(self, od: str) -> int:
        return self.ruta_de(od).plazas

    def roles(self) -> list[str]:
        return [f"{aid}:{od}" for aid in self.alianzas for od in self.ods]

    def nombre_alianza(self, aid: str) -> str:
        return self.alianzas[aid].nombre

    def comp_de(self, aid: str, od: str) -> str:
        """Competidor que gestiona la alianza en ese OD: la propia alianza (conectante) o su aerolínea en la ruta."""
        return aid if self.es_conectante(od) else self.aer[(aid, od)]

    def aerolinea_de_rol(self, aid: str, od: str) -> str:
        return self.aer[(aid, self.conectores[od][0] if self.es_conectante(od) else od)]

    def alianza_de_comp(self, od: str, comp: str) -> str:
        return comp if self.es_conectante(od) else self.al_de[(comp, od)]

    def legs(self, od: str, comp: str, h: str, d: int) -> list[tuple]:
        if not self.es_conectante(od):
            return [(od, comp, h, d)]
        rs, rl = self.conectores[od]
        return [(rs, self.aer[(comp, rs)], h, d), (rl, self.aer[(comp, rl)], self.red.ruta(rl).franjas[0], d)]

    def capacidad_leg(self, leg: tuple) -> int:
        return self.red.ruta(leg[0]).plazas

    def vendidos_leg(self, leg: tuple, acum: dict) -> int:
        rid, a, h, d = leg
        tot = acum[rid].get(a, {}).get(ck(h, d), 0)
        aid = self.al_de.get((a, rid))
        if aid is None:
            return tot
        for oid, (rs, rl) in self.conectores.items():
            if rs == rid:
                tot += acum[oid].get(aid, {}).get(ck(h, d), 0)
            elif rl == rid:
                for h2, d2 in self.celdas(oid):
                    if d2 == d:
                        tot += acum[oid].get(aid, {}).get(ck(h2, d), 0)
        return tot

    def libres(self, od: str, comp: str, h: str, d: int, acum: dict) -> int:
        """Plazas libres de la celda: las del tramo más escaso (el conectante necesita plaza en los dos)."""
        return max(0, min(self.capacidad_leg(g) - self.vendidos_leg(g, acum) for g in self.legs(od, comp, h, d)))

    def completo(self, od: str, comp: str, h: str, d: int, acum: dict) -> bool:
        return self.libres(od, comp, h, d, acum) <= 0

    def acum_vacio(self) -> dict:
        return {od: {c: {} for c in self.competidores(od)} for od in self.ods}

    # ------------------------------------------------------------------ costes
    def coste_turno(self, total_turnos: int) -> dict[str, dict[str, float]]:
        """Coste fijo por turno de cada aerolínea y ruta (el coste total de la partida no depende del nº de turnos)."""
        out: dict[str, dict[str, float]] = {}
        for a, ar in self.red.aerolineas.items():
            out[a] = {}
            for rid in ar.rutas:
                total = self.red.coste_vuelo(a, rid) * self.red.ruta(rid).n_vuelos
                out[a][rid] = round(total / total_turnos, 2)
        return out

    # ------------------------------------------------------------------ jugada por defecto y saneado
    def jugada_vacia(self, od: str, comp: str) -> dict:
        return {"precio_asiento": 0.0, "celdas": {ck(h, d): {"precio": 0, "au": 0} for h, d in self.celdas(od)}}

    def sanear(self, od: str, jugada: dict, comp: Optional[str] = None, acum: Optional[dict] = None) -> dict:
        """Deja solo celdas válidas, con precio entero ≥ 0 y AU entre 0 y las plazas.

        Con ``comp`` y ``acum`` el AU también se limita a las plazas libres: si el vuelo está lleno no se pueden poner AU."""
        plazas = self.plazas(od)
        out = {"precio_asiento": max(0.0, min(200.0, float(jugada.get("precio_asiento", 0.0) or 0.0))), "celdas": {}}
        validas = {ck(h, d) for h, d in self.celdas(od)}
        for k, v in (jugada.get("celdas") or {}).items():
            if k in validas:
                h, d = sk(k)
                tope = plazas if acum is None or comp is None else self.libres(od, comp, h, d, acum)
                out["celdas"][k] = {
                    "precio": max(0, int(round(float(v.get("precio", 0) or 0)))),
                    "au": max(0, min(tope, int(round(float(v.get("au", 0) or 0))))),
                }
        for k in validas:
            out["celdas"].setdefault(k, {"precio": 0, "au": 0})
        return out


# ====================================================================== simulación de un turno
def simular_turno_red(
    red: RedJuego, jugadas: dict, turno: int, total_turnos: int, acum: dict, semilla: int = 2024,
    escala_demanda: Optional[dict] = None,
) -> dict:
    """Simula un turno. ``jugadas[od][comp]`` = jugada saneada. Actualiza ``acum`` y devuelve el detalle del turno.

    ``escala_demanda[od]`` multiplica la demanda base del mercado ``od`` (1,0 = normal; 0,7 = crisis; 1,2 = crecimiento)."""
    escala_demanda = escala_demanda or {}
    sembrado = {od: i * 7919 for i, od in enumerate(red.ods)}
    pedido: dict[tuple, dict] = {}  # (od, comp, celda) -> datos
    for od in red.ods:
        modelo = red.modelos[od]
        comps = red.competidores(od)
        for h, d in red.celdas(od):
            k = ck(h, d)
            precios, asientos, caps = {}, {}, {}
            for c in comps:
                j = jugadas[od][c]
                cel = j["celdas"].get(k, {"precio": 0, "au": 0})
                precios[c] = int(cel["precio"])
                asientos[c] = float(j["precio_asiento"])
                libre = min(red.capacidad_leg(g) - red.vendidos_leg(g, acum) for g in red.legs(od, c, h, d))
                caps[c] = max(0, min(int(cel["au"]), libre)) if precios[c] > 0 else 0
            capt, perd, _ = modelo.asignar_demanda_celda(
                h, d, turno, total_turnos, red.base(od, h) * float(escala_demanda.get(od, 1.0)), precios, asientos, caps, semilla=semilla + sembrado[od]
            )
            for c in comps:
                pedido[(od, c, k)] = {
                    "precio": precios[c], "au": int(jugadas[od][c]["celdas"].get(k, {}).get("au", 0)),
                    "seat": asientos[c], "c0": int(capt[c]), "perd_cap": int(perd[c]),
                }

    # --- reparto de las plazas de cada tramo: se sirve primero lo más barato y se termina por lo más caro
    orden_od = {od: i for i, od in enumerate(red.ods)}
    restante: dict[tuple, int] = {}
    final: dict[tuple, int] = {}
    ordenados = sorted((x for x, v in pedido.items() if v["c0"] > 0), key=lambda x: (pedido[x]["precio"], orden_od[x[0]]))
    for x in ordenados:
        od, c, k = x
        h, d = sk(k)
        legs = red.legs(od, c, h, d)
        for g in legs:
            restante.setdefault(g, max(0, red.capacidad_leg(g) - red.vendidos_leg(g, acum)))
        n = min([pedido[x]["c0"]] + [restante[g] for g in legs])
        final[x] = n
        for g in legs:
            restante[g] -= n

    # --- resultados
    res: dict[str, dict[str, dict[str, dict]]] = {od: {c: {} for c in red.competidores(od)} for od in red.ods}
    for (od, c, k), v in pedido.items():
        n = final.get((od, c, k), 0)
        rev_t = round(n * v["precio"], 2)
        rev_a = round(n * v["seat"] * TASA_ANCILLARIES, 2)
        rechazados = max(0, v["c0"] - n)
        res[od][c][k] = {
            "precio": v["precio"], "au": v["au"], "pickup": n, "rev_tiquet": rev_t, "rev_anc": rev_a,
            "rev": round(rev_t + rev_a, 2), "perd_cap": v["perd_cap"], "rechazados": rechazados,
            "rev_desplazado": round(rechazados * v["precio"], 2),
        }
        acum[od][c][k] = acum[od][c].get(k, 0) + n
    return {"turno": turno, "od": res}


# ====================================================================== IA (bots)
def jugada_ia(red: RedJuego, od: str, comp: str, turno: int, total_turnos: int, acum: dict, semilla: int = 2024) -> dict:
    modelo = red.modelos[od]
    rng = random.Random(f"{semilla}-{od}-{comp}-{turno}")
    if red.es_conectante(od):
        rs, rl = red.conectores[od]
        ps = red.red.aerolineas[red.aer[(comp, rs)]].rutas[rs].perfil_ia
        pl = red.red.aerolineas[red.aer[(comp, rl)]].rutas[rl].perfil_ia
        mult = 0.5 * (ps["mult"] + pl["mult"])
        amp = 0.5 * (ps["amp"] + pl["amp"])
        asiento = pl["asiento"]
        au_ini, au_fin = 70.0, 120.0
    else:
        p = red.red.aerolineas[comp].rutas[od].perfil_ia
        mult, amp, asiento = p["mult"], p["amp"], p["asiento"]
        au_ini, au_fin = p["au_ini"], p["au_fin"]
    progreso = min(1.0, max(0.0, turno / max(1, total_turnos)))
    rampa = 0.92 + 0.80 * progreso ** 1.5
    au = int(round(au_ini + (au_fin - au_ini) * progreso))
    plazas = red.plazas(od)
    celdas = {}
    for h, d in red.celdas(od):
        negocio = modelo.factor_segmento("negocio", h, d)
        lf = min(red.vendidos_leg(g, acum) / red.capacidad_leg(g) for g in red.legs(od, comp, h, d))
        ajuste = 1.0 + (0.12 if lf > 0.70 else (-0.08 if (lf < 0.35 and progreso > 0.5) else 0.0))
        precio = modelo.precio_referencia(h, d) * mult * (1.0 + amp * (negocio - 0.9)) * rampa * ajuste * rng.uniform(0.97, 1.03)
        celdas[ck(h, d)] = {"precio": max(1, int(round(precio))), "au": min(plazas, max(1, au))}
    return {"precio_asiento": float(asiento), "celdas": celdas}


def jugadas_ia_todas(red: RedJuego, turno: int, total_turnos: int, acum: dict, semilla: int = 2024) -> dict:
    return {od: {c: jugada_ia(red, od, c, turno, total_turnos, acum, semilla) for c in red.competidores(od)} for od in red.ods}


def simular_partida_red(red: RedJuego, total_turnos: int = 10, semilla: int = 2024, estrategias: Optional[dict] = None) -> tuple[list, dict]:
    """Partida completa con IA. ``estrategias[(od, comp)]`` = callable(red, od, comp, turno, total, acum) -> jugada."""
    acum = red.acum_vacio()
    historial = []
    for t in range(1, total_turnos + 1):
        jugadas = {}
        for od in red.ods:
            jugadas[od] = {}
            for c in red.competidores(od):
                f = (estrategias or {}).get((od, c))
                j = f(red, od, c, t, total_turnos, acum) if f else jugada_ia(red, od, c, t, total_turnos, acum, semilla)
                jugadas[od][c] = red.sanear(od, j)
        historial.append(simular_turno_red(red, jugadas, t, total_turnos, acum, semilla))
    return historial, acum


# ====================================================================== métricas y premios
def resumen_final(red: RedJuego, historial: list[dict], total_turnos: int, estimar_costes: bool = False) -> dict[str, Any]:
    """Resultados por aerolínea y ruta, por alianza y por analista, con los premios intermedios."""
    sumas = {od: {c: {"rev": 0.0, "pax": 0, "desp": 0.0, "rech": 0, "perd": 0, "perd_rev": 0.0} for c in red.competidores(od)} for od in red.ods}
    for reg in historial:
        for od in red.ods:
            for c, celdas in reg["od"][od].items():
                s = sumas[od][c]
                for v in celdas.values():
                    s["rev"] += v["rev"]
                    s["pax"] += v["pickup"]
                    s["desp"] += v["rev_desplazado"]
                    s["rech"] += v["rechazados"]
                    s["perd"] += v["perd_cap"]
                    s["perd_rev"] += v["perd_cap"] * v["precio"]
    cuota_corto = {}
    for oid, (rs, rl) in red.conectores.items():
        d_c, d_l = red.red.ruta(rs).distancia_km, red.red.ruta(rl).distancia_km
        cuota_corto[oid] = d_c / (d_c + d_l)
    aerolineas: dict[str, dict[str, dict]] = {}
    # Los costes se cargan el día de la salida de los vuelos, que es después de cerrar la venta (último turno):
    # hasta entonces solo hay ingresos.
    # ``estimar_costes`` (vista del Game Master): resultado provisional restando ya los costes de la partida.
    partida_cerrada = len(historial) >= total_turnos or estimar_costes
    for rid in red.cortos + red.largos:
        ruta = red.red.ruta(rid)
        for a in red.red.aerolineas_de_ruta(rid):
            aid = red.al_de[(a, rid)]
            ing_local = sumas[rid][a]["rev"]
            ing_con = 0.0
            pax_con = 0
            for oid, (rs, rl) in red.conectores.items():
                if rid in (rs, rl):
                    ing_con += sumas[oid][aid]["rev"] * (cuota_corto[oid] if rid == rs else 1 - cuota_corto[oid])
                    pax_con += sumas[oid][aid]["pax"]
            coste = red.red.coste_vuelo(a, rid) * ruta.n_vuelos if partida_cerrada else 0.0
            ask = ruta.plazas * ruta.distancia_km * ruta.n_vuelos
            pax = sumas[rid][a]["pax"] + pax_con
            aerolineas.setdefault(a, {})[rid] = {
                "ruta": rid, "alianza": aid, "ingresos_local": round(ing_local, 2), "ingresos_conectante": round(ing_con, 2),
                "ingresos": round(ing_local + ing_con, 2), "coste": round(coste, 2),
                "resultado": round(ing_local + ing_con - coste, 2), "ask": ask,
                "rask": (ing_local + ing_con) / ask, "cask": coste / ask, "pax": pax,
                "ocupacion": pax / (ruta.plazas * ruta.n_vuelos),
            }
    al_res: dict[str, dict] = {}
    for aid, al in red.alianzas.items():
        legs = [aerolineas[a][r] for a, r in al.miembros]
        ing = sum(x["ingresos"] for x in legs)
        cos = sum(x["coste"] for x in legs)
        ask = sum(x["ask"] for x in legs)
        al_res[aid] = {
            "nombre": al.nombre, "ingresos": round(ing, 2), "costes": round(cos, 2), "resultado": round(ing - cos, 2),
            "ask": ask, "rask": ing / ask, "cask": cos / ask,
        }
    roles: dict[str, dict] = {}
    for aid in red.alianzas:
        for od in red.ods:
            comp = red.comp_de(aid, od)
            s = sumas[od][comp]
            roles[f"{aid}:{od}"] = {
                "alianza": aid, "od": od, "comp": comp, "ingresos": round(s["rev"], 2), "pax": s["pax"],
                "yield": s["rev"] / s["pax"] if s["pax"] else 0.0, "rev_desplazado": round(s["desp"], 2),
                "desplazamiento": s["desp"] / (s["rev"] + s["desp"]) if (s["rev"] + s["desp"]) > 0 else 0.0,
                # spill: demanda que no se pudo atender (AU / plazas agotadas al pedir, o vuelo lleno al repartir)
                "spill_llenos_pax": s["rech"], "spill_au_pax": s["perd"],
                "spill_ingreso": round(s["desp"] + s["perd_rev"], 2),
            }
    premios: dict[str, Any] = {}
    rutas_fisicas = red.cortos + red.largos
    for rid in rutas_fisicas:
        mejores = max(red.red.aerolineas_de_ruta(rid), key=lambda a: aerolineas[a][rid]["resultado"])
        premios[f"mejor_aerolinea_{rid}"] = {"aerolinea": mejores, "valor": aerolineas[mejores][rid]["resultado"]}
    rel = {}
    for rid in rutas_fisicas:
        vals = [aerolineas[a][rid]["rask"] for a in red.red.aerolineas_de_ruta(rid)]
        media = sum(vals) / len(vals)
        for a in red.red.aerolineas_de_ruta(rid):
            rel[(a, rid)] = aerolineas[a][rid]["rask"] / media if media else 0.0
    (a, rid), v = max(rel.items(), key=lambda kv: kv[1])
    premios["mejor_rask_relativo"] = {"aerolinea": a, "ruta": rid, "valor": v}
    # gestor de capacidad: solo en largos y conectantes (los cortos casi nunca se llenan); desempate por ingresos
    # relativos a la media de su mercado, porque los mercados tienen escalas muy distintas
    cand = {r: v for r, v in roles.items() if v["od"] in red.largos or v["od"] in red.conectores} or roles
    media_ing = {od: sum(v["ingresos"] for v in roles.values() if v["od"] == od) / max(1, sum(1 for v in roles.values() if v["od"] == od))
                 for od in red.ods}
    r, v = min(cand.items(), key=lambda kv: (round(kv[1]["desplazamiento"], 6),
                                             -(kv[1]["ingresos"] / media_ing[kv[1]["od"]] if media_ing[kv[1]["od"]] else 0.0)))
    premios["mejor_gestor_capacidad"] = {"rol": r, "valor": v["desplazamiento"]}
    # mejor conectante: yield relativo a la media de su mercado, con un volumen mínimo
    relativos: dict[str, float] = {}
    for oid in red.conectores:
        con = {r: v for r, v in roles.items() if v["od"] == oid}
        media_pax = sum(v["pax"] for v in con.values()) / max(1, len(con))
        media_yield = sum(v["yield"] for v in con.values()) / max(1, len(con))
        elegibles = {r: v for r, v in con.items() if v["pax"] >= 0.5 * media_pax} or con
        for r, v in elegibles.items():
            relativos[r] = v["yield"] / media_yield if media_yield else 0.0
    r = max(relativos, key=relativos.get)
    premios["mejor_od_conectante"] = {"rol": r, "valor": roles[r]["yield"], "relativo": relativos[r]}
    ganador = max(al_res, key=lambda k: al_res[k]["resultado"])
    return {"aerolineas": aerolineas, "alianzas": al_res, "roles": roles, "premios": premios, "ganador": ganador}
