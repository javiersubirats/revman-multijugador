# Idea original: Francesc Paloma · Edición y desarrollo: Javier Subirats
# Licencia: CC BY-NC-ND 4.0 (https://creativecommons.org/licenses/by-nc-nd/4.0/)
"""Motor de la red: PAR-MAD, MAD-EZE y PAR-EZE (vía MAD), con alianzas y plazas compartidas por tramo.

* Tres mercados OD con demanda independiente y su propio precio y AU. Cada OD tiene un analista por alianza.
* La capacidad es del tramo (``leg``). El conectante PAR-EZE usa una plaza del tramo corto y otra del largo.
* Si lo aceptado por los OD supera las plazas libres de un tramo, se reparte de forma proporcional; el conectante
  se limita por el tramo más escaso. Lo que sobra de un tramo se ofrece a los OD locales.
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
        self.cc: dict[str, float] = {k: float(v) for k, v in con.get("calidad_franja", {}).items()}
        self.vol_rel = float(con.get("volumen_relativo", 1.0))
        self.alianzas = {a.id: a for a in self.red.alianzas}
        self.corto = {a: al for al in self.alianzas.values() for a, r in al.miembros if r == OD_CORTO}
        self.largo = {a: al for al in self.alianzas.values() for a, r in al.miembros if r == OD_LARGO}
        self.al_corto = {al.id: a for a, al in self.corto.items()}
        self.al_largo = {al.id: a for a, al in self.largo.items()}
        self.modelos: dict[str, ModeloDemanda] = {
            OD_CORTO: modelo_desde_red(self.red, OD_CORTO),
            OD_LARGO: modelo_desde_red(self.red, OD_LARGO),
        }
        m3 = self.red.mercado(OD_CONECT)
        ruta3 = self.red.ruta(m3.ruta)
        calidad3 = {}
        for aid in self.alianzas:
            qs = self.red.aerolineas[self.al_corto[aid]].rutas[OD_CORTO].calidad
            ql = self.red.aerolineas[self.al_largo[aid]].rutas[OD_LARGO].calidad
            calidad3[aid] = {seg: math.sqrt(qs[seg] * ql[seg]) for seg in m3.demanda.segmentos}
        self.modelos[OD_CONECT] = ModeloDemanda(m3.demanda, calidad3, ruta3.plazas, ruta3.bloqueadas)
        # volumen del conectante: proporcional al del largo radio
        p2 = self.red.mercado(OD_LARGO).demanda
        total2 = p2.demanda_base * sum(p2.distribuciones["noche"])
        m = self.modelos[OD_CONECT]
        pesos = sum(m.peso_celda(h, d) * self.cc.get(h, 0.0) for h in m.franjas for d in range(7))
        self.base3 = self.vol_rel * total2 / pesos if pesos else 0.0

    # ------------------------------------------------------------------ estructura
    def competidores(self, od: str) -> list[str]:
        if od == OD_CONECT:
            return list(self.alianzas)
        return self.red.aerolineas_de_ruta(od)

    def ruta_de(self, od: str):
        return self.red.ruta(self.red.mercado(od).ruta)

    def celdas(self, od: str, solo_decision: bool = True) -> list[tuple[str, int]]:
        """Celdas con vuelo. Para PAR-EZE, solo las que tienen conexión posible (calidad > 0)."""
        ruta = self.ruta_de(od)
        res = []
        for h in ruta.franjas:
            if od == OD_CONECT and solo_decision and self.cc.get(h, 0.0) <= 0:
                continue
            for d in range(7):
                if (h, d) not in ruta.bloqueadas:
                    res.append((h, d))
        return res

    def base(self, od: str, h: str) -> float:
        if od == OD_CONECT:
            return self.base3 * self.cc.get(h, 0.0)
        return self.red.mercado(od).demanda.demanda_base

    def plazas(self, od: str) -> int:
        return self.ruta_de(od).plazas

    def roles(self) -> list[str]:
        return [f"{aid}:{od}" for aid in self.alianzas for od in ODS]

    def nombre_alianza(self, aid: str) -> str:
        return self.alianzas[aid].nombre

    def aerolinea_de_rol(self, aid: str, od: str) -> str:
        return {OD_CORTO: self.al_corto, OD_LARGO: self.al_largo}.get(od, self.al_corto)[aid]

    def legs(self, od: str, comp: str, h: str, d: int) -> list[tuple]:
        if od == OD_CORTO:
            return [("S", comp, h, d)]
        if od == OD_LARGO:
            return [("L", comp, d)]
        return [("S", self.al_corto[comp], h, d), ("L", self.al_largo[comp], d)]

    def capacidad_leg(self, leg: tuple) -> int:
        return self.plazas(OD_CORTO if leg[0] == "S" else OD_LARGO)

    def vendidos_leg(self, leg: tuple, acum: dict) -> int:
        if leg[0] == "S":
            _, a, h, d = leg
            tot = acum[OD_CORTO].get(a, {}).get(ck(h, d), 0)
            aid = self.corto[a].id
            return tot + acum[OD_CONECT].get(aid, {}).get(ck(h, d), 0)
        _, a, d = leg
        tot = acum[OD_LARGO].get(a, {}).get(ck("noche", d), 0)
        aid = self.largo[a].id
        for h, dd in self.celdas(OD_CONECT):
            if dd == d:
                tot += acum[OD_CONECT].get(aid, {}).get(ck(h, d), 0)
        return tot

    def libres(self, od: str, comp: str, h: str, d: int, acum: dict) -> int:
        """Plazas libres de la celda: las del tramo más escaso (el conectante necesita plaza en los dos)."""
        return max(0, min(self.capacidad_leg(g) - self.vendidos_leg(g, acum) for g in self.legs(od, comp, h, d)))

    def completo(self, od: str, comp: str, h: str, d: int, acum: dict) -> bool:
        return self.libres(od, comp, h, d, acum) <= 0

    def acum_vacio(self) -> dict:
        return {od: {c: {} for c in self.competidores(od)} for od in ODS}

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
    red: RedJuego, jugadas: dict, turno: int, total_turnos: int, acum: dict, semilla: int = 2024
) -> dict:
    """Simula un turno. ``jugadas[od][comp]`` = jugada saneada. Actualiza ``acum`` y devuelve el detalle del turno."""
    sembrado = {od: i * 7919 for i, od in enumerate(ODS)}
    pedido: dict[tuple, dict] = {}  # (od, comp, celda) -> datos
    for od in ODS:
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
                h, d, turno, total_turnos, red.base(od, h), precios, asientos, caps, semilla=semilla + sembrado[od]
            )
            for c in comps:
                pedido[(od, c, k)] = {
                    "precio": precios[c], "au": int(jugadas[od][c]["celdas"].get(k, {}).get("au", 0)),
                    "seat": asientos[c], "c0": int(capt[c]), "perd_cap": int(perd[c]),
                }

    # --- reparto proporcional de las plazas de cada tramo
    usuarios: dict[tuple, list] = defaultdict(list)
    for (od, c, k), v in pedido.items():
        if v["c0"] > 0:
            h, d = sk(k)
            for g in red.legs(od, c, h, d):
                usuarios[g].append((od, c, k))
    libre_leg = {g: red.capacidad_leg(g) - red.vendidos_leg(g, acum) for g in usuarios}
    f_leg = {}
    for g, lista in usuarios.items():
        carga = sum(pedido[x]["c0"] for x in lista)
        f_leg[g] = min(1.0, libre_leg[g] / carga) if carga > 0 else 1.0
    final: dict[tuple, int] = {}
    for x, v in pedido.items():
        if v["c0"] <= 0:
            final[x] = 0
            continue
        od, c, k = x
        h, d = sk(k)
        if od == OD_CONECT:
            f = min(f_leg[g] for g in red.legs(od, c, h, d))
            final[x] = int(math.floor(v["c0"] * f + 1e-9))
    for g, lista in usuarios.items():
        c3 = sum(final[x] for x in lista if x[0] == OD_CONECT)
        locales = [x for x in lista if x[0] != OD_CONECT]
        carga = sum(pedido[x]["c0"] for x in locales)
        if carga > 0:
            f = min(1.0, max(0, libre_leg[g] - c3) / carga)
            for x in locales:
                final[x] = int(math.floor(pedido[x]["c0"] * f + 1e-9))

    # --- resultados
    res: dict[str, dict[str, dict[str, dict]]] = {od: {c: {} for c in red.competidores(od)} for od in ODS}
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
    if od == OD_CONECT:
        ps = red.red.aerolineas[red.al_corto[comp]].rutas[OD_CORTO].perfil_ia
        pl = red.red.aerolineas[red.al_largo[comp]].rutas[OD_LARGO].perfil_ia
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
    return {od: {c: jugada_ia(red, od, c, turno, total_turnos, acum, semilla) for c in red.competidores(od)} for od in ODS}


def simular_partida_red(red: RedJuego, total_turnos: int = 10, semilla: int = 2024, estrategias: Optional[dict] = None) -> tuple[list, dict]:
    """Partida completa con IA. ``estrategias[(od, comp)]`` = callable(red, od, comp, turno, total, acum) -> jugada."""
    acum = red.acum_vacio()
    historial = []
    for t in range(1, total_turnos + 1):
        jugadas = {}
        for od in ODS:
            jugadas[od] = {}
            for c in red.competidores(od):
                f = (estrategias or {}).get((od, c))
                j = f(red, od, c, t, total_turnos, acum) if f else jugada_ia(red, od, c, t, total_turnos, acum, semilla)
                jugadas[od][c] = red.sanear(od, j)
        historial.append(simular_turno_red(red, jugadas, t, total_turnos, acum, semilla))
    return historial, acum


# ====================================================================== métricas y premios
def resumen_final(red: RedJuego, historial: list[dict], total_turnos: int) -> dict[str, Any]:
    """Resultados por aerolínea y ruta, por alianza y por analista, con los premios intermedios."""
    sumas = {od: {c: {"rev": 0.0, "pax": 0, "desp": 0.0, "rech": 0} for c in red.competidores(od)} for od in ODS}
    for reg in historial:
        for od in ODS:
            for c, celdas in reg["od"][od].items():
                s = sumas[od][c]
                for v in celdas.values():
                    s["rev"] += v["rev"]
                    s["pax"] += v["pickup"]
                    s["desp"] += v["rev_desplazado"]
                    s["rech"] += v["rechazados"]
    d_corto = red.red.ruta(OD_CORTO).distancia_km
    d_largo = red.red.ruta(OD_LARGO).distancia_km
    cuota_corto = d_corto / (d_corto + d_largo)
    aerolineas: dict[str, dict[str, dict]] = {}
    coste_t = red.coste_turno(total_turnos)
    jugados = len(historial)  # resultado provisional: costes y ASK solo de los turnos jugados
    for rid, od in ((OD_CORTO, OD_CORTO), (OD_LARGO, OD_LARGO)):
        ruta = red.red.ruta(rid)
        for a in red.red.aerolineas_de_ruta(rid):
            aid = (red.corto if rid == OD_CORTO else red.largo)[a].id
            ing_local = sumas[od][a]["rev"]
            ing_con = sumas[OD_CONECT][aid]["rev"] * (cuota_corto if rid == OD_CORTO else 1 - cuota_corto)
            pax_con = sumas[OD_CONECT][aid]["pax"]
            coste = coste_t[a][rid] * jugados
            ask = ruta.plazas * ruta.distancia_km * ruta.n_vuelos * jugados / total_turnos
            pax = sumas[od][a]["pax"] + pax_con
            aerolineas.setdefault(a, {})[rid] = {
                "ruta": rid, "alianza": aid, "ingresos_local": round(ing_local, 2), "ingresos_conectante": round(ing_con, 2),
                "ingresos": round(ing_local + ing_con, 2), "coste": round(coste, 2),
                "resultado": round(ing_local + ing_con - coste, 2), "ask": ask,
                "rask": (ing_local + ing_con) / ask, "cask": coste / ask, "pax": pax,
                "ocupacion": pax / (ruta.plazas * ruta.n_vuelos * jugados / total_turnos) if jugados else 0.0,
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
        for od in ODS:
            comp = aid if od == OD_CONECT else red.aerolinea_de_rol(aid, od)
            s = sumas[od][comp]
            roles[f"{aid}:{od}"] = {
                "alianza": aid, "od": od, "comp": comp, "ingresos": round(s["rev"], 2), "pax": s["pax"],
                "yield": s["rev"] / s["pax"] if s["pax"] else 0.0, "rev_desplazado": round(s["desp"], 2),
                "desplazamiento": s["desp"] / (s["rev"] + s["desp"]) if (s["rev"] + s["desp"]) > 0 else 0.0,
            }
    premios: dict[str, Any] = {}
    for rid in (OD_CORTO, OD_LARGO):
        mejores = max(red.red.aerolineas_de_ruta(rid), key=lambda a: aerolineas[a][rid]["resultado"])
        premios[f"mejor_aerolinea_{rid}"] = {"aerolinea": mejores, "valor": aerolineas[mejores][rid]["resultado"]}
    rel = {}
    for rid in (OD_CORTO, OD_LARGO):
        vals = [aerolineas[a][rid]["rask"] for a in red.red.aerolineas_de_ruta(rid)]
        media = sum(vals) / len(vals)
        for a in red.red.aerolineas_de_ruta(rid):
            rel[(a, rid)] = aerolineas[a][rid]["rask"] / media if media else 0.0
    (a, rid), v = max(rel.items(), key=lambda kv: kv[1])
    premios["mejor_rask_relativo"] = {"aerolinea": a, "ruta": rid, "valor": v}
    r, v = min(roles.items(), key=lambda kv: kv[1]["desplazamiento"])
    premios["mejor_gestor_capacidad"] = {"rol": r, "valor": v["desplazamiento"]}
    con = {r: v for r, v in roles.items() if v["od"] == OD_CONECT}
    media_pax = sum(v["pax"] for v in con.values()) / max(1, len(con))
    elegibles = {r: v for r, v in con.items() if v["pax"] >= 0.5 * media_pax} or con
    r, v = max(elegibles.items(), key=lambda kv: kv[1]["yield"])
    premios["mejor_od_conectante"] = {"rol": r, "valor": v["yield"]}
    ganador = max(al_res, key=lambda k: al_res[k]["resultado"])
    return {"aerolineas": aerolineas, "alianzas": al_res, "roles": roles, "premios": premios, "ganador": ganador}
