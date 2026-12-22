# Idea original: Francesc Paloma · Edición y desarrollo: Javier Subirats
# Licencia: CC BY-NC-ND 4.0 (https://creativecommons.org/licenses/by-nc-nd/4.0/)
"""Informes finales de texto de RevMan Red (deterministas, sin LLM)."""
from __future__ import annotations

from typing import Any

from engine.red_juego import NOMBRE_OD, OD_CONECT, OD_CORTO, OD_LARGO, ODS


def _eur(x: float) -> str:
    return f"{x:,.0f} €".replace(",", ".")


def _pct(x: float) -> str:
    return f"{100 * x:.1f} %".replace(".", ",")


def _split(rol: str) -> tuple[str, str]:
    a, od = rol.split(":")
    return a, od


def _etq(red: Any, rol: str) -> str:
    a, od = _split(rol)
    return f"{red.nombre_alianza(a)} · {NOMBRE_OD[od]}"


def _ranking(inf: dict[str, Any]) -> list[tuple[int, str]]:
    orden = sorted(inf["alianzas"], key=lambda k: -inf["alianzas"][k]["resultado"])
    return [(i + 1, k) for i, k in enumerate(orden)]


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
         f"## Tu OD ({NOMBRE_OD[od]})",
         f"- Ingresos: {_eur(v['ingresos'])} con {v['pax']} pasajeros (yield {_eur(v['yield'])}; media de los analistas de esta OD: {_eur(media)}).",
         f"- Ingreso desplazado: {_eur(v['rev_desplazado'])} ({_pct(v['desplazamiento'])} del ingreso potencial)."]
    if v["desplazamiento"] > 0.05:
        l.append("- Lectura: dejaste pasar demanda a tu precio porque el vuelo se llenó con pasajeros más baratos. "
                 "Con precios algo más altos al final de la venta habrías protegido plazas para esa demanda.")
    elif v["desplazamiento"] < 0.01:
        l.append("- Lectura: apenas rechazaste demanda; si el vuelo no se llenó, quizá había margen para subir precio.")
    else:
        l.append("- Lectura: desplazamiento moderado; el equilibrio entre llenar y proteger plazas fue razonable.")
    if od == OD_CONECT:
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
         f"RASK {100 * al['rask']:.3f} cént. · CASK {100 * al['cask']:.3f} cént.".replace(".", ","), ""]
    for r in sorted(roles, key=lambda r: ODS.index(_split(r)[1])):
        v = inf["roles"][r]
        l.append(f"- {NOMBRE_OD[_split(r)[1]]}: {_eur(v['ingresos'])} · {v['pax']} pax · yield {_eur(v['yield'])} · desplazado {_pct(v['desplazamiento'])}")
    peor = max(roles, key=lambda r: inf["roles"][r]["desplazamiento"])
    l.append("")
    l.append(f"Mayor fuga por desplazamiento: {NOMBRE_OD[_split(peor)[1]]} ({_eur(inf['roles'][peor]['rev_desplazado'])}).")
    return "\n".join(l)


def informe_gm(red: Any, inf: dict[str, Any]) -> str:
    l = ["# Informe del Game Master · RevMan Red", "", "## Clasificación"]
    for i, k in _ranking(inf):
        al = inf["alianzas"][k]
        l.append(f"{i}. {al['nombre']}: {_eur(al['resultado'])} (ingresos {_eur(al['ingresos'])}, costes {_eur(al['costes'])})")
    l += ["", "## Premios intermedios"]
    p = inf["premios"]
    l.append(f"- Mejor aerolínea PAR-MAD: {p['mejor_aerolinea_PAR-MAD']['aerolinea']} ({_eur(p['mejor_aerolinea_PAR-MAD']['valor'])})")
    l.append(f"- Mejor aerolínea MAD-EZE: {p['mejor_aerolinea_MAD-EZE']['aerolinea']} ({_eur(p['mejor_aerolinea_MAD-EZE']['valor'])})")
    r = p["mejor_rask_relativo"]
    l.append(f"- Mejor RASK relativo: {r['aerolinea']} en {r['ruta']} ({r['valor']:.2f}× la media)")
    g = p["mejor_gestor_capacidad"]
    l.append(f"- Mejor gestor de capacidad: {_etq(red, g['rol'])} ({_pct(g['valor'])} desplazado; desempate por ingresos)")
    c = p["mejor_od_conectante"]
    l.append(f"- Mejor OD conectante: {_etq(red, c['rol'])} (yield {_eur(c['valor'])})")
    l += ["", "## Desplazamiento en la OD conectante (PAR-EZE)"]
    for r, v in sorted(((r, v) for r, v in inf["roles"].items() if v["od"] == OD_CONECT), key=lambda kv: -kv[1]["rev_desplazado"]):
        l.append(f"- {_etq(red, r)}: {_eur(v['rev_desplazado'])} ({_pct(v['desplazamiento'])})")
    l += ["", "## Para el debrief",
          "- ¿Quién protegió plazas del tramo largo para el conectante y quién las vendió baratas en el corto?",
          "- ¿Se coordinó la alianza entre sus tres analistas o cada uno optimizó su OD?",
          "- ¿El precio del conectante respetó que la mañana tiene menos disposición a pagar que el mediodía?"]
    return "\n".join(l)
