# Idea original: Francesc Paloma · Edición y desarrollo: Javier Subirats
# Licencia: CC BY-NC-ND 4.0 (https://creativecommons.org/licenses/by-nc-nd/4.0/)
"""Informes finales de texto de RevMan Red (deterministas, sin LLM)."""
from __future__ import annotations

from typing import Any

from engine.formato import eur, num, pct



def _eur(x: float) -> str:
    return eur(x)


def _pct(x: float, dec: int = 1) -> str:
    return pct(x, dec)


def _split(rol: str) -> tuple[str, str]:
    a, od = rol.split(":")
    return a, od


def _etq(red: Any, rol: str) -> str:
    a, od = _split(rol)
    return f"{red.nombre_alianza(a)} · {red.nombre_od(od)}"


def _ranking(inf: dict[str, Any]) -> list[tuple[int, str]]:
    orden = sorted(inf["alianzas"], key=lambda k: -inf["alianzas"][k]["resultado"])
    return [(i + 1, k) for i, k in enumerate(orden)]


def spoilage_rol(red: Any, inf: dict[str, Any], rol: str) -> dict[str, float]:
    """Asientos que salen vacíos en los vuelos que usa tu OD (en un conectante, los dos tramos) y su valor al yield de cada ruta."""
    a, od = _split(rol)
    rutas = list(red.conectores[od]) if red.es_conectante(od) else [od]
    vacios = valor = cap = 0.0
    for rid in rutas:
        ruta = red.red.ruta(rid)
        for ae, rs in inf["aerolineas"].items():
            x = rs.get(rid)
            if x and x["alianza"] == a:
                total = ruta.plazas * ruta.n_vuelos
                v = total - x["pax"]
                vacios += v
                cap += total
                valor += v * (x["ingresos"] / x["pax"] if x["pax"] else 0.0)
    return {"vacios": vacios, "pct": vacios / cap if cap else 0.0, "valor": valor}


def _spill_spoilage(red: Any, inf: dict[str, Any], rol: str) -> list[str]:
    v = inf["roles"][rol]
    if "spill_ingreso" not in v:  # copia de seguridad anterior a esta sección
        return []
    sp = spoilage_rol(red, inf, rol)
    pax_spill = v["spill_llenos_pax"] + v["spill_au_pax"]
    l = ["", "## Spill y spoilage",
         f"- **Spill** (demanda que quisiste vender y no pudiste): {num(pax_spill)} pasajeros, unos {_eur(v['spill_ingreso'])} a tu precio "
         f"({num(v['spill_llenos_pax'])} por vuelo lleno y {num(v['spill_au_pax'])} por AU o plazas agotadas al pedir)."]
    alto_spill = pax_spill > 0.1 * max(v["pax"], 1)
    if alto_spill and v["spill_au_pax"] >= v["spill_llenos_pax"]:
        l.append("  Lectura: la mayor parte salió por AU o plazas agotadas al pedir: tus AU fueron más restrictivos que la demanda. "
                 "Ábrelos antes en las celdas calientes.")
    elif alto_spill:
        l.append("  Lectura: la mayor parte salió porque el vuelo se llenó. Un precio algo más alto en las celdas calientes habría vendido mejor esas plazas.")
    else:
        l.append("  Lectura: el spill fue pequeño; apenas dejaste demanda fuera.")
    l.append(f"- **Spoilage** (asientos que despegan vacíos): {num(sp['vacios'])} asientos ({_pct(sp['pct'])} de la capacidad de los vuelos que usa tu OD), "
             f"unos {_eur(sp['valor'])} al yield medio de esas rutas.")
    if sp["pct"] > 0.2:
        l.append("  Lectura: muchas plazas sin vender. Probablemente el precio fue demasiado alto o los AU demasiado restrictivos en las celdas flojas.")
    else:
        l.append("  Lectura: spoilage contenido; la ocupación fue buena.")
    if alto_spill and sp["pct"] > 0.2:
        l.append("  Tienes a la vez spill y spoilage: el problema es el reparto entre celdas. Sube precio o abre AU donde se llena y baja precio donde se queda vacío.")
    l.append("  Equilibrio: bajar el precio o abrir AU reduce el spoilage pero aumenta el riesgo de spill; subir precio o proteger plazas hace lo contrario.")
    return l


def informe_analista(red: Any, inf: dict[str, Any], rol: str) -> str:
    a, od = _split(rol)
    v = inf["roles"][rol]
    al = inf["alianzas"][a]
    pos = dict((k, i) for i, k in _ranking(inf))[a]
    media_yield = [x["yield"] for x in inf["roles"].values() if x["od"] == od]
    media = sum(media_yield) / len(media_yield)
    l = [f"# Informe de {_etq(red, rol)}", "",
         f"Tu alianza **{al['nombre']}** ha terminado en el puesto **{pos}** de 4 con un resultado de {_eur(al['resultado'])} "
         f"({_eur(al['ingresos'])} de ingresos y {_eur(al['costes'])} de costes).", "",
         f"## Tu OD: {red.nombre_od(od)}",
         f"- Ingresos: {_eur(v['ingresos'])} con {num(v['pax'])} pasajeros (yield {_eur(v['yield'])}; media de los analistas de esta OD: {_eur(media)}).",
         f"- Ingreso desplazado: {_eur(v['rev_desplazado'])} ({_pct(v['desplazamiento'])} del ingreso potencial)."]
    if v["desplazamiento"] > 0.05:
        l.append("- Lectura: dejaste pasar demanda a tu precio porque el vuelo se llenó con pasajeros más baratos. "
                 "Con precios algo más altos al final de la venta habrías protegido plazas para esa demanda.")
    elif v["desplazamiento"] < 0.01:
        l.append("- Lectura: no hubo desplazamiento; ningún vuelo se llenó con pasajeros más baratos que demanda que tuvieras que rechazar.")
    else:
        l.append("- Lectura: desplazamiento moderado; el equilibrio entre llenar y proteger plazas fue razonable.")
    l += _spill_spoilage(red, inf, rol)
    if red.es_conectante(od):
        l.append("- Recuerda: tus pasajeros ocupan plaza en el tramo corto y en el largo; el sistema los sirve del más barato al más caro, "
                 "así que un precio bajo en el conectante compite con los vuelos secos de tus compañeros.")
    premios = [k for k, p in inf["premios"].items() if p.get("rol") == rol]
    if premios:
        l.append("")
        l.append("🏅 Reconocimientos: " + ", ".join(k.replace("_", " ") for k in premios) + ".")
    return "\n".join(l)


def informe_alianza(red: Any, inf: dict[str, Any], aid: str) -> str:
    al = inf["alianzas"][aid]
    roles = [r for r in inf["roles"] if _split(r)[0] == aid]
    l = [f"# Informe de la alianza {al['nombre']}", "",
         f"Resultado {_eur(al['resultado'])} = ingresos {_eur(al['ingresos'])} − costes {_eur(al['costes'])}.",
         f"RASK {num(100 * al['rask'], 3)} cént. · CASK {num(100 * al['cask'], 3)} cént.", ""]
    for r in sorted(roles, key=lambda r: red.ods.index(_split(r)[1])):
        v = inf["roles"][r]
        l.append(f"- {red.nombre_od(_split(r)[1])}: {_eur(v['ingresos'])} · {num(v['pax'])} pax · yield {_eur(v['yield'])} · desplazado {_pct(v['desplazamiento'])}")
    peor = max(roles, key=lambda r: inf["roles"][r]["desplazamiento"])
    l.append("")
    l.append(f"Mayor fuga por desplazamiento: {red.nombre_od(_split(peor)[1])} ({_eur(inf['roles'][peor]['rev_desplazado'])}).")
    if all("spill_ingreso" in inf["roles"][r] for r in roles):
        l += ["", "## Spill y spoilage de la alianza",
              "Spill = demanda que quisisteis vender y no pudisteis (AU o plazas agotadas, o vuelo lleno). Spoilage = asientos que despegan vacíos."]
        for r in sorted(roles, key=lambda r: red.ods.index(_split(r)[1])):
            v = inf["roles"][r]
            sp = spoilage_rol(red, inf, r)
            l.append(f"- {red.nombre_od(_split(r)[1])}: spill {num(v['spill_llenos_pax'] + v['spill_au_pax'])} pax ({_eur(v['spill_ingreso'])}) · "
                     f"spoilage {num(sp['vacios'])} asientos ({_pct(sp['pct'])}; {_eur(sp['valor'])})")
        mayor_spill = max(roles, key=lambda r: inf["roles"][r]["spill_ingreso"])
        l.append("")
        l.append(f"Mayor spill: {red.nombre_od(_split(mayor_spill)[1])} ({_eur(inf['roles'][mayor_spill]['spill_ingreso'])}). "
                 "Los asientos vacíos de un tramo los comparten los analistas que lo usan, así que su spoilage se repite en varias líneas.")
    return "\n".join(l)


def _tabla(cab: list[str], filas: list[list[str]]) -> list[str]:
    return ["| " + " | ".join(cab) + " |", "|" + "|".join("---" for _ in cab) + "|"] + ["| " + " | ".join(f) + " |" for f in filas]


def _por_turno(historial: list[dict]) -> list[dict]:
    """Pasajeros, ingresos y precio por pasajero de toda la red en cada turno."""
    res = []
    for reg in historial:
        pax = rev = rev_pax = rech = 0.0
        for od in reg["od"].values():
            for celdas in od.values():
                for v in celdas.values():
                    pax += v["pickup"]
                    rev += v["rev"]
                    rev_pax += v["pickup"] * v["precio"]
                    rech += v["rechazados"] + v["perd_cap"]
        res.append({"turno": reg["turno"], "pax": pax, "rev": rev, "precio": rev_pax / pax if pax else 0.0, "spill": rech})
    return res


def informe_gm(red: Any, inf: dict[str, Any], historial: list[dict] | None = None, eventos: list[dict] | None = None) -> str:
    rank = _ranking(inf)
    al = inf["alianzas"]
    l = ["# Informe del Game Master · RevMan Red", "", "## Resumen"]
    g, s2 = al[rank[0][1]], al[rank[1][1]]
    l.append(f"- **Ganadora:** {g['nombre']} con {_eur(g['resultado'])}, a {_eur(g['resultado'] - s2['resultado'])} de {s2['nombre']}.")
    ing_tot = sum(a["ingresos"] for a in al.values())
    cos_tot = sum(a["costes"] for a in al.values())
    pax_tot = sum(x["pax"] for rs in inf["aerolineas"].values() for x in rs.values())
    cap_tot = sum(red.red.ruta(rid).plazas * red.red.ruta(rid).n_vuelos for rs in inf["aerolineas"].values() for rid in rs)
    l.append(f"- **Red:** {_eur(ing_tot)} de ingresos y {_eur(cos_tot)} de costes entre las {len(al)} alianzas; "
             f"ocupación media de los vuelos {_pct(pax_tot / cap_tot if cap_tot else 0)}.")
    por_ing = sorted(al, key=lambda k: -al[k]["ingresos"])
    if por_ing != [k for _, k in rank]:
        l.append("- **Ingresos y resultado no coinciden:** por ingresos el orden es "
                 + " > ".join(al[k]["nombre"] for k in por_ing) + ". Los costes (CASK) cambian la clasificación: "
                 "gana quien convierte mejor los ingresos en resultado, no quien factura más.")
    else:
        l.append("- El orden por ingresos coincide con el orden por resultado.")
    l += ["", "## Clasificación"]
    for i, k in rank:
        a = al[k]
        l.append(f"{i}. {a['nombre']}: {_eur(a['resultado'])} (ingresos {_eur(a['ingresos'])}, costes {_eur(a['costes'])}; "
                 f"RASK {num(100 * a['rask'], 3)} · CASK {num(100 * a['cask'], 3)} cént.)")

    l += ["", "## Rutas físicas (por aerolínea)"]
    for rid in red.cortos + red.largos:
        ruta = red.red.ruta(rid)
        filas = [[a, rs[rid]["alianza"], _pct(rs[rid]["ocupacion"]), _eur(rs[rid]["ingresos"]), _eur(rs[rid]["coste"]), _eur(rs[rid]["resultado"]),
                  num(100 * rs[rid]["rask"], 3), num(100 * rs[rid]["cask"], 3)]
                 for a, rs in sorted(inf["aerolineas"].items(), key=lambda kv: -kv[1].get(rid, {"resultado": -1e18})["resultado"]) if rid in rs]
        l += ["", f"**{rid}** ({num(ruta.distancia_km)} km, {num(ruta.plazas)} plazas)", ""]
        l += _tabla(["Aerolínea", "Alianza", "Ocupación", "Ingresos", "Costes", "Resultado", "RASK", "CASK"], filas)

    l += ["", "## Mercados (OD)"]
    filas = []
    for od in red.ods:
        rs = [v for v in inf["roles"].values() if v["od"] == od]
        pax = sum(v["pax"] for v in rs)
        ing = sum(v["ingresos"] for v in rs)
        mejor = max(rs, key=lambda v: v["yield"])
        peor = min(rs, key=lambda v: v["yield"])
        filas.append([red.nombre_od(od), num(pax), _eur(ing), _eur(ing / pax if pax else 0),
                      f"{red.nombre_alianza(mejor['alianza'])} {_eur(mejor['yield'])}", f"{red.nombre_alianza(peor['alianza'])} {_eur(peor['yield'])}"])
    l += [""] + _tabla(["OD", "Pasajeros", "Ingresos", "Yield medio", "Mayor yield", "Menor yield"], filas)

    l += ["", "## Premios intermedios"]
    p = inf["premios"]
    for rid in red.cortos + red.largos:
        l.append(f"- Mejor aerolínea {rid}: {p[f'mejor_aerolinea_{rid}']['aerolinea']} ({_eur(p[f'mejor_aerolinea_{rid}']['valor'])})")
    r = p["mejor_rask_relativo"]
    l.append(f"- Mejor RASK relativo: {r['aerolinea']} en {r['ruta']} ({num(r['valor'], 2)}× la media)")
    gc = p["mejor_gestor_capacidad"]
    l.append(f"- Mejor gestor de capacidad: {_etq(red, gc['rol'])} ({_pct(gc['valor'])} desplazado; largos y conectantes; desempate por ingresos relativos)")
    c = p["mejor_od_conectante"]
    l.append(f"- Mejor OD conectante: {_etq(red, c['rol'])} (yield {_eur(c['valor'])})")

    for oid in red.conectores:
        l += ["", f"## Desplazamiento en la OD conectante {red.nombre_od(oid)}"]
        for r, v in sorted(((r, v) for r, v in inf["roles"].items() if v["od"] == oid), key=lambda kv: -kv[1]["rev_desplazado"]):
            l.append(f"- {_etq(red, r)}: {_eur(v['rev_desplazado'])} ({_pct(v['desplazamiento'])})")

    if all("spill_ingreso" in v for v in inf["roles"].values()):
        l += ["", "## Spill y spoilage por alianza",
              "Spill = demanda que no se pudo atender (AU, plazas agotadas o vuelo lleno). Spoilage = asientos que despegan vacíos, al yield medio de su ruta."]
        filas = []
        for aid, a in al.items():
            rs = [r for r, v in inf["roles"].items() if v["alianza"] == aid]
            spill = sum(inf["roles"][r]["spill_ingreso"] for r in rs)
            rutas = [(rid, x) for rr in inf["aerolineas"].values() for rid, x in rr.items() if x["alianza"] == aid]
            cap = sum(red.red.ruta(rid).plazas * red.red.ruta(rid).n_vuelos for rid, _ in rutas)
            vacios = sum(red.red.ruta(rid).plazas * red.red.ruta(rid).n_vuelos - x["pax"] for rid, x in rutas)
            valor = sum((red.red.ruta(rid).plazas * red.red.ruta(rid).n_vuelos - x["pax"]) * (x["ingresos"] / x["pax"] if x["pax"] else 0) for rid, x in rutas)
            filas.append([a["nombre"], _eur(spill), num(vacios), _pct(vacios / cap if cap else 0), _eur(valor)])
        l += [""] + _tabla(["Alianza", "Spill (ingreso)", "Asientos vacíos", "% capacidad", "Valor spoilage"], filas)

    if historial:
        pt = _por_turno(historial)
        l += ["", "## Dinámica de la venta (toda la red)", ""]
        l += _tabla(["Turno", "Pasajeros", "Ingresos", "Precio medio por pasajero", "Demanda sin atender (pax)"],
                    [[str(t["turno"]), num(t["pax"]), _eur(t["rev"]), _eur(t["precio"]), num(t["spill"])] for t in pt])
        pico = max(pt, key=lambda t: t["pax"])
        mitad = len(pt) // 2
        tot = sum(t["pax"] for t in pt) or 1
        l.append("")
        l.append(f"- Pico de venta en el turno {pico['turno']} ({num(pico['pax'])} pasajeros). "
                 f"El {_pct(sum(t['pax'] for t in pt[mitad:]) / tot, 0)} de los pasajeros se captó en la segunda mitad de la partida.")
        l.append(f"- El precio medio por pasajero pasó de {_eur(pt[0]['precio'])} en el turno 1 a {_eur(pt[-1]['precio'])} en el último "
                 "(depende también de la mezcla de rutas: al final pesan más los vuelos cortos, que son más baratos).")
        peor_final = pt[-1]["spill"] > pt[0]["spill"]
        l.append("- La demanda sin atender " + ("creció" if peor_final else "bajó") + " entre el primer y el último turno: "
                 + ("los vuelos se fueron llenando y parte de la demanda tardía ya no encontró plaza." if peor_final
                    else "los vuelos tenían plazas hasta el final; la demanda tardía se pudo atender."))
    if eventos:
        l += ["", "## Escenario de demanda aplicado por el GM"]
        for e in eventos:
            l.append(f"- Desde el turno {e['turno']}: {red.nombre_od(e['od'])} al {num(100 * e['factor'])} % de la demanda base.")

    l += ["", "## Lecturas para comentar"]
    despl = max(inf["roles"], key=lambda r: inf["roles"][r]["desplazamiento"])
    l.append(f"- Mayor fuga por desplazamiento: {_etq(red, despl)} ({_eur(inf['roles'][despl]['rev_desplazado'])}, {_pct(inf['roles'][despl]['desplazamiento'])}).")
    mejor_ocu = max(((a, rid, x["ocupacion"]) for a, rr in inf["aerolineas"].items() for rid, x in rr.items()), key=lambda t: t[2])
    peor_ocu = min(((a, rid, x["ocupacion"]) for a, rr in inf["aerolineas"].items() for rid, x in rr.items()), key=lambda t: t[2])
    l.append(f"- Mayor ocupación: {mejor_ocu[0]} en {mejor_ocu[1]} ({_pct(mejor_ocu[2])}); menor: {peor_ocu[0]} en {peor_ocu[1]} ({_pct(peor_ocu[2])}).")
    cask = sorted(al.values(), key=lambda a: a["cask"])
    l.append(f"- CASK: {cask[0]['nombre']} ({num(100 * cask[0]['cask'], 3)} cént.) frente a {cask[-1]['nombre']} ({num(100 * cask[-1]['cask'], 3)} cént.): "
             "una parte del resultado viene de la estructura de costes, no de la gestión de ingresos.")
    for rid in red.largos:
        rs = sorted(((a, x["ocupacion"]) for a, rr in inf["aerolineas"].items() for r2, x in rr.items() if r2 == rid), key=lambda t: -t[1])
        l.append(f"- {rid}: la ocupación va de {_pct(rs[-1][1])} ({rs[-1][0]}) a {_pct(rs[0][1])} ({rs[0][0]}).")

    l += ["", "## Para el debrief",
          f"- {g['nombre']} ganó con {_pct(g['resultado'] / g['ingresos'] if g['ingresos'] else 0)} de margen sobre ingresos: ¿ganó por ingresos, por costes o por ambos?",
          "- ¿Quién protegió plazas del tramo largo para el conectante y quién las vendió baratas en el corto?",
          f"- ¿Se coordinó la alianza entre sus {len(red.ods)} analistas o cada uno optimizó su OD? ¿Quién tuvo más spill y quién más spoilage, y por qué?",
          "- ¿Dónde se subió el precio demasiado pronto o demasiado tarde? Compara el precio de cada turno con la dinámica de la venta.",
          "- ¿El precio del conectante respetó que la mañana tiene menos disposición a pagar que el mediodía?",
          "- ¿Qué habríais hecho distinto sabiendo que el coste de los vuelos se carga el día de la salida?"]
    if eventos:
        l.append("- ¿Cómo reaccionó cada equipo al cambio de demanda del escenario?")
    return "\n".join(l)
