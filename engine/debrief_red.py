# Idea original: Francesc Paloma · Edición y desarrollo: Javier Subirats
# Licencia: CC BY-NC-ND 4.0 (https://creativecommons.org/licenses/by-nc-nd/4.0/)
"""Informes finales de texto de RevMan Red (deterministas, sin LLM)."""
from __future__ import annotations

from typing import Any

from engine.formato import eur, num, pct



def _eur(x: float) -> str:
    return eur(x)


def _pct(x: float) -> str:
    return pct(x)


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


def informe_gm(red: Any, inf: dict[str, Any]) -> str:
    l = ["# Informe del Game Master · RevMan Red", "", "## Clasificación"]
    for i, k in _ranking(inf):
        al = inf["alianzas"][k]
        l.append(f"{i}. {al['nombre']}: {_eur(al['resultado'])} (ingresos {_eur(al['ingresos'])}, costes {_eur(al['costes'])})")
    l += ["", "## Premios intermedios"]
    p = inf["premios"]
    for rid in red.cortos + red.largos:
        l.append(f"- Mejor aerolínea {rid}: {p[f'mejor_aerolinea_{rid}']['aerolinea']} ({_eur(p[f'mejor_aerolinea_{rid}']['valor'])})")
    r = p["mejor_rask_relativo"]
    l.append(f"- Mejor RASK relativo: {r['aerolinea']} en {r['ruta']} ({num(r['valor'], 2)}× la media)")
    g = p["mejor_gestor_capacidad"]
    l.append(f"- Mejor gestor de capacidad: {_etq(red, g['rol'])} ({_pct(g['valor'])} desplazado; largos y conectantes; desempate por ingresos relativos)")
    c = p["mejor_od_conectante"]
    l.append(f"- Mejor OD conectante: {_etq(red, c['rol'])} (yield {_eur(c['valor'])})")
    for oid in red.conectores:
        l += ["", f"## Desplazamiento en la OD conectante {red.nombre_od(oid)}"]
        for r, v in sorted(((r, v) for r, v in inf["roles"].items() if v["od"] == oid), key=lambda kv: -kv[1]["rev_desplazado"]):
            l.append(f"- {_etq(red, r)}: {_eur(v['rev_desplazado'])} ({_pct(v['desplazamiento'])})")
    if all("spill_ingreso" in v for v in inf["roles"].values()):
        l += ["", "## Spill y spoilage por alianza"]
        for aid, al in inf["alianzas"].items():
            rs = [r for r, v in inf["roles"].items() if v["alianza"] == aid]
            spill = sum(inf["roles"][r]["spill_ingreso"] for r in rs)
            rutas = [(a, rid, x) for a, rr in inf["aerolineas"].items() for rid, x in rr.items() if x["alianza"] == aid]
            cap = sum(red.red.ruta(rid).plazas * red.red.ruta(rid).n_vuelos for _, rid, _ in rutas)
            vacios = sum(red.red.ruta(rid).plazas * red.red.ruta(rid).n_vuelos - x["pax"] for _, rid, x in rutas)
            valor = sum((red.red.ruta(rid).plazas * red.red.ruta(rid).n_vuelos - x["pax"]) * (x["ingresos"] / x["pax"] if x["pax"] else 0) for _, rid, x in rutas)
            l.append(f"- {al['nombre']}: spill {_eur(spill)} · spoilage {num(vacios)} asientos ({_pct(vacios / cap if cap else 0)}; {_eur(valor)})")
    l += [""]
    l += ["", "## Para el debrief",
          "- ¿Quién protegió plazas del tramo largo para el conectante y quién las vendió baratas en el corto?",
          f"- ¿Se coordinó la alianza entre sus {len(red.ods)} analistas o cada uno optimizó su OD?",
          "- ¿El precio del conectante respetó que la mañana tiene menos disposición a pagar que el mediodía?"]
    return "\n".join(l)
