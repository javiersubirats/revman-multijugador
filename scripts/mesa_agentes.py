# Idea original: Francesc Paloma · Edición y desarrollo: Javier Subirats
# Licencia: CC BY-NC-ND 4.0 (https://creativecommons.org/licenses/by-nc-nd/4.0/)
"""Mesa de juego por línea de comandos para jugadores-agente de RevMan Red.

Uso (siempre con REVMAN_RED_DIR apuntando a la carpeta de la partida):
  mesa_agentes.py init [turnos] [semilla]     crea la partida
  mesa_agentes.py ver ROL                     lo que ve un analista (T-1, ocupación, competencia, plazas libres)
  mesa_agentes.py enviar ROL archivo.json     envía la jugada del turno
  mesa_agentes.py esperar TURNO [segundos]    espera a que el Game Master ejecute ese turno
  mesa_agentes.py gm                          Game Master: ejecuta cada turno en cuanto llegan todas las jugadas
ROL = alianza:mercado, por ejemplo A2:MAD-EZE o A2:PAR-BOG
"""
from __future__ import annotations

import fcntl
import json
import os
import sys
import time
from contextlib import contextmanager
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
os.environ.setdefault("REVMAN_RED_DIR", "/tmp/partida_agentes")
import app_red  # noqa: E402
from engine.red_juego import ck, sk  # noqa: E402

RED = app_red.RED
LOCK = app_red.ESTADO_DIR / ".lock"


@contextmanager
def candado():
    app_red.ESTADO_DIR.mkdir(parents=True, exist_ok=True)
    with open(LOCK, "w") as f:
        fcntl.flock(f, fcntl.LOCK_EX)
        try:
            yield
        finally:
            fcntl.flock(f, fcntl.LOCK_UN)


def ODS_ALIANZA(aid: str) -> list[tuple[str, str]]:
    return [(od, RED.comp_de(aid, od)) for od in RED.ods]


def observacion(estado: dict, rol: str) -> dict:
    aid, od = rol.split(":", 1)
    comp = app_red.comp_de_rol(rol)
    ruta = RED.ruta_de(od)
    celdas = RED.celdas(od)
    acum = estado["acum"]
    obs: dict = {
        "rol": rol, "alianza": RED.nombre_alianza(aid), "mercado": RED.nombre_od(od), "turno": estado["turno"],
        "total_turnos": estado["total_turnos"], "plazas_por_vuelo": RED.plazas(od),
        "dias": list(ruta.dias), "celdas": [ck(h, d) for h, d in celdas],
        "plazas_libres": {ck(h, d): RED.libres(od, comp, h, d, acum) for h, d in celdas},
        "jugada_enviada_este_turno": rol in estado["jugadas"],
    }
    if RED.es_conectante(od):
        obs["nota"] = ("Conectante: cada plaza usa un asiento del vuelo corto y otro del largo; "
                       "plazas_libres es el mínimo de ambos. La tarde no se puede vender.")
    obs["ocupacion_tramo_pct"] = {ck(h, d): round(100 * RED.vendidos_leg(RED.legs(od, comp, h, d)[0], acum) / RED.capacidad_leg(RED.legs(od, comp, h, d)[0])) for h, d in celdas}
    if RED.es_conectante(od):
        obs["ocupacion_tramo_largo_pct"] = {ck(h, d): round(100 * RED.vendidos_leg(RED.legs(od, comp, h, d)[1], acum) / RED.capacidad_leg(RED.legs(od, comp, h, d)[1])) for h, d in celdas}
    obs["vendidos_acumulados_mi_mercado"] = {k: v for k, v in acum[od][comp].items()}
    if estado["historial"]:
        u = estado["historial"][-1]["od"][od]
        comp_prom = {}
        for h, d in celdas:
            k = ck(h, d)
            otros = [u[c][k]["precio"] for c in u if c != comp and u[c][k]["precio"] > 0 and not RED.completo(od, c, h, d, acum)]
            comp_prom[k] = round(sum(otros) / len(otros)) if otros else None
        obs["t1"] = {k: {"mi_precio": v["precio"], "mi_au": v["au"], "pickup": v["pickup"], "ingreso": v["rev"],
                         "rechazados_por_falta_de_plaza": v["rechazados"], "ingreso_desplazado": v["rev_desplazado"],
                         "precio_medio_competencia": comp_prom[k]} for k, v in u[comp].items()}
        obs["competencia_sin_plazas_en_T1"] = [k for k, v in comp_prom.items() if v is None]
        hist = []
        for reg in estado["historial"]:
            cel = reg["od"][od][comp]
            hist.append({"turno": reg["turno"], "pasajeros": sum(v["pickup"] for v in cel.values()),
                         "ingresos": round(sum(v["rev"] for v in cel.values())),
                         "ingreso_desplazado": round(sum(v["rev_desplazado"] for v in cel.values())),
                         "precio_medio_propio": round(sum(v["precio"] for v in cel.values()) / len(cel))})
        obs["historial_mi_mercado"] = hist
        obs["ingresos_acumulados_mi_mercado_eur"] = round(sum(v["rev"] for reg in estado["historial"] for v in reg["od"][od][comp].values()))
        obs["pasajeros_acumulados_mi_mercado"] = sum(v["pickup"] for reg in estado["historial"] for v in reg["od"][od][comp].values())
        obs["ingresos_acumulados_mi_alianza_eur"] = round(sum(
            v["rev"] for reg in estado["historial"] for o in ODS_ALIANZA(aid) for v in reg["od"][o[0]][o[1]].values()))
        obs["nota_clasificacion"] = "La clasificación no se muestra hasta el final. Los costes de los vuelos se cargan el día de la salida (tras el último turno)."
    # costes conocidos
    costes = {}
    for a, r in RED.alianzas[aid].miembros:
        costes[f"{a} {r}"] = {"coste_por_vuelo_eur": round(RED.red.coste_vuelo(a, r)), "vuelos_por_semana": RED.red.ruta(r).n_vuelos}
    obs["costes_de_mi_alianza"] = costes
    return obs


def main() -> None:
    cmd = sys.argv[1]
    if cmd == "init":
        total = int(sys.argv[2]) if len(sys.argv) > 2 else 10
        semilla = int(sys.argv[3]) if len(sys.argv) > 3 else 2024
        with candado():
            app_red.guardar(app_red._estado_inicial(total, semilla))
        print("partida creada", app_red.ESTADO_FILE)
    elif cmd == "ver":
        with candado():
            estado = app_red.cargar()
        print(json.dumps(observacion(estado, sys.argv[2]), ensure_ascii=False))
    elif cmd == "enviar":
        rol = sys.argv[2]
        aid, od = rol.split(":", 1)
        jugada = json.loads(Path(sys.argv[3]).read_text(encoding="utf-8"))
        celdas = jugada.get("celdas", jugada)
        norm = {}
        for k, v in celdas.items():
            if k == "precio_asiento":
                continue
            norm[k] = {"precio": v[0], "au": v[1]} if isinstance(v, list) else v
        with candado():
            estado = app_red.cargar()
            if estado["fase"] != "jugando":
                sys.exit("La partida ha terminado.")
            validas = {ck(h, d) for h, d in RED.celdas(od)}
            faltan = sorted(validas - set(norm))
            if faltan:
                sys.exit(f"Faltan celdas: {faltan}")
            comp = app_red.comp_de_rol(rol)
            ps = float(jugada.get("precio_asiento", 0.0)) if isinstance(jugada, dict) else 0.0
            san = RED.sanear(od, {"precio_asiento": ps, "celdas": norm}, comp, estado["acum"])
            estado["jugadas"][rol] = san
            app_red.guardar(estado)
        recortes = [k for k in validas if norm[k].get("au", 0) > san["celdas"][k]["au"]]
        print(f"jugada de {rol} recibida (turno {estado['turno']})" + (f"; AU recortado por plazas libres en {recortes}" if recortes else ""))
    elif cmd == "esperar":
        turno = int(sys.argv[2])
        limite = time.time() + float(sys.argv[3] if len(sys.argv) > 3 else 100)
        while time.time() < limite:
            with candado():
                estado = app_red.cargar()
            if estado["turno"] > turno or estado["fase"] == "final":
                print("TURNO_EJECUTADO" if estado["fase"] != "final" else "PARTIDA_TERMINADA", "turno_actual", estado["turno"])
                return
            time.sleep(2)
        print("SIGUE_ESPERANDO")
    elif cmd == "gm":
        while True:
            with candado():
                estado = app_red.cargar()
                if estado["fase"] == "final":
                    print("final")
                    return
                if all(r in estado["jugadas"] for r in RED.roles()):
                    ok, msg = app_red.ejecutar_turno(estado, False)
                    print(time.strftime("%H:%M:%S"), msg, flush=True)
            time.sleep(2)


if __name__ == "__main__":
    main()
