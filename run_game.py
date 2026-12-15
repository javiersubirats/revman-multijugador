from __future__ import annotations

import argparse
import json
import math
import random
import sys
from pathlib import Path

RAIZ = Path(__file__).resolve().parent
if str(RAIZ) not in sys.path:
    sys.path.insert(0, str(RAIZ))

from domain.models import CeldaJugada, DiaSemana, EstadoTurno, Operador, ResultadoCelda, SlotTarifario, Turno
from engine.costs_and_profit import CalculadorCostesYBeneficio
from ui.local_html_turn_ui import GeneradorInterfazTurnoLocal

CAPACIDAD_MAXIMA = 180
BLOQUEADAS: set[tuple[str, int]] = {
    ("medio dia", 1),
    ("medio dia", 2),
    ("tarde", 5),
    ("Mañana", 6),
}

# Distribuciones por franja horaria y día de la semana (DOW: 0=Lun .. 6=Dom)
DISTRIBUCIONES_DOW_TURNO: dict[str, list[float]] = {
    "Mañana": [1.05, 0.85, 0.88, 1.00, 1.25, 0.95, 0.00],
    "medio dia": [0.85, 0.00, 0.00, 0.90, 1.05, 0.95, 1.15],
    "tarde": [1.00, 0.90, 0.92, 1.10, 1.45, 0.00, 1.35],
}
DEMANDA_BASE_DEFAULT = 2400.0


def fmt_es(valor: float | int) -> str:
    return f"{float(valor):,.2f}".replace(",", "X").replace(".", ",").replace("X", ".")


def fmt_eur(valor: float | int) -> str:
    return f"{fmt_es(valor)} €"


def fmt_precio_entero_eur(valor: float | int) -> str:
    n = max(0, int(round(float(valor))))
    return f"{n:,}".replace(",", ".") + " €"


def _curva_acumulada_turno(turno: int, total_turnos: int) -> float:
    if total_turnos <= 1:
        return 1.0
    progreso = min(1.0, max(0.0, turno / total_turnos))
    k = 7.0
    raw = 1.0 / (1.0 + math.exp(-k * (progreso - 0.55)))
    p0 = 1.0 / (1.0 + math.exp(-k * (0.0 - 0.55)))
    p1 = 1.0 / (1.0 + math.exp(-k * (1.0 - 0.55)))
    return max(0.0, min(1.0, (raw - p0) / (p1 - p0)))


def demanda_incremental_celda(
    h_val: str,
    d_idx: int,
    numero_turno: int,
    total_turnos: int,
    demanda_base: float = DEMANDA_BASE_DEFAULT,
) -> int:
    if (h_val, d_idx) in BLOQUEADAS:
        return 0
    peso_celda = DISTRIBUCIONES_DOW_TURNO.get(h_val, [1.0] * 7)[d_idx]
    if peso_celda <= 0.0:
        return 0

    demanda_total_horizonte = float(demanda_base) * peso_celda
    curva_actual = _curva_acumulada_turno(numero_turno, total_turnos)
    curva_anterior = _curva_acumulada_turno(max(0, numero_turno - 1), total_turnos)
    delta_curva = max(0.0, curva_actual - curva_anterior)
    return max(0, round(demanda_total_horizonte * delta_curva))


def generar_jugada_ia(op: Operador, turno: int, ocup_prev_op: dict[str, list[int]] | None = None) -> dict:
    perfiles = {
        Operador.FR: {"precio": 58, "au": 160, "asiento": 12.0},
        Operador.U2: {"precio": 68, "au": 150, "asiento": 10.0},
        Operador.VY: {"precio": 74, "au": 140, "asiento": 9.0},
        Operador.UX: {"precio": 78, "au": 130, "asiento": 8.0},
    }
    p = perfiles[op]
    entradas = []
    for h in Turno:
        mult_h = 1.15 if h == Turno.TARDE else (1.05 if h == Turno.MANANA else 0.95)
        for s in SlotTarifario:
            for d_idx, _ in enumerate(DiaSemana):
                if (h.value, d_idx) in BLOQUEADAS:
                    continue
                mult_d = 1.20 if d_idx in (4, 6) else (0.90 if d_idx in (1, 2) else 1.0)
                ocup_celda = 0
                if ocup_prev_op and h.value in ocup_prev_op and d_idx < len(ocup_prev_op[h.value]):
                    ocup_celda = int(ocup_prev_op[h.value][d_idx])
                factor_ocup = 1.0 + 0.15 * (ocup_celda / CAPACIDAD_MAXIMA) + 0.03 * max(0, turno - 1)
                precio = max(0, int(round(p["precio"] * mult_h * mult_d * factor_ocup * random.uniform(0.96, 1.04))))
                au_val = min(CAPACIDAD_MAXIMA, max(1, int(p["au"])))
                entradas.append({
                    "horario": h.value,
                    "slot": s.value,
                    "dia_idx": d_idx,
                    "precio": precio,
                    "au": au_val,
                })
    return {"operador": op.value, "turno": turno, "precio_asiento": p["asiento"], "entradas": entradas}


def sanear_jugada_humana(jugada_humana: dict) -> dict:
    saneada = dict(jugada_humana)
    seat_raw = float(jugada_humana.get("precio_asiento", 0.0))
    saneada["precio_asiento"] = min(15.0, max(0.0, seat_raw))

    entradas_saneadas = []
    for ent in jugada_humana.get("entradas", []):
        h_val = str(ent["horario"])
        d_idx = int(ent["dia_idx"])
        if (h_val, d_idx) in BLOQUEADAS:
            continue
        precio_val = max(0, int(round(float(ent["precio"]))))
        au_raw = int(ent["au"])
        au_val = min(CAPACIDAD_MAXIMA, max(1, au_raw))
        entradas_saneadas.append({
            "horario": h_val,
            "slot": str(ent.get("slot", SlotTarifario.UNICO.value)),
            "dia_idx": d_idx,
            "precio": precio_val,
            "au": au_val,
        })
    saneada["entradas"] = entradas_saneadas
    return saneada


def obtener_estado_acumulado_previo(
    historial: list[dict],
) -> tuple[
    dict[str, dict[str, list[int]]],
    dict[str, dict[str, list[float]]],
    dict[str, dict[str, list[float]]],
]:
    ocup_prev: dict[str, dict[str, list[int]]] = {
        op.value: {h.value: [0] * 7 for h in Turno} for op in Operador
    }
    rev_tiquet_prev: dict[str, dict[str, list[float]]] = {
        op.value: {h.value: [0.0] * 7 for h in Turno} for op in Operador
    }
    rev_actual_prev: dict[str, dict[str, list[float]]] = {
        op.value: {h.value: [0.0] * 7 for h in Turno} for op in Operador
    }

    for item in historial:
        if not isinstance(item, dict):
            continue
        celdas = item.get("celdas_detalle")
        if not isinstance(celdas, dict):
            continue

        for op_code, horarios in celdas.items():
            if op_code not in ocup_prev or not isinstance(horarios, dict):
                continue
            for h_val, lista_dias in horarios.items():
                if h_val not in ocup_prev[op_code] or not isinstance(lista_dias, list):
                    continue
                for d_idx, info in enumerate(lista_dias):
                    if d_idx < 7 and isinstance(info, dict):
                        ocup_prev[op_code][h_val][d_idx] = min(
                            CAPACIDAD_MAXIMA,
                            ocup_prev[op_code][h_val][d_idx] + int(info.get("pickup", 0) or 0),
                        )
                        rev_tiquet_prev[op_code][h_val][d_idx] = round(
                            rev_tiquet_prev[op_code][h_val][d_idx] + float(info.get("rev_tiquet", 0.0) or 0.0),
                            2,
                        )
                        rev_actual_prev[op_code][h_val][d_idx] = round(
                            rev_actual_prev[op_code][h_val][d_idx] + float(info.get("rev_actual", 0.0) or 0.0),
                            2,
                        )

    return ocup_prev, rev_tiquet_prev, rev_actual_prev


def repartir_demanda(
    demanda: int,
    pesos: dict[Operador, float],
    capacidades: dict[Operador, int],
) -> dict[Operador, int]:
    """Reparte ``demanda`` entre operadores según ``pesos`` respetando sus capacidades.

    - La demanda que un operador no puede absorber (AU o avión lleno) se redistribuye
      entre los demás en proporción a sus pesos (no se pierde).
    - El redondeo usa el método del mayor resto: no depende del orden de los operadores.
    - Es determinista (los empates se resuelven por peso y luego por orden del enum).
    """
    asignado: dict[Operador, int] = {op: 0 for op in pesos}
    restante = max(0, int(demanda))
    activos = [op for op in pesos if capacidades.get(op, 0) > 0 and pesos[op] > 0]

    # 1) Los operadores cuyo cupo es menor que su cuota ideal se llenan y salen del reparto.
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

    # 2) Reparto del resto entre los no saturados: parte entera + mayor resto.
    if restante > 0 and activos:
        total_w = sum(pesos[o] for o in activos)
        ideal = {o: restante * pesos[o] / total_w for o in activos}
        base = {o: min(int(ideal[o]), capacidades[o] - asignado[o]) for o in activos}
        for o in activos:
            asignado[o] += base[o]
        sobrante = restante - sum(base.values())
        orden = sorted(
            activos,
            key=lambda o: (-(ideal[o] - int(ideal[o])), -pesos[o], list(Operador).index(o)),
        )
        i = 0
        while sobrante > 0 and any(asignado[o] < capacidades[o] for o in activos):
            o = orden[i % len(orden)]
            if asignado[o] < capacidades[o]:
                asignado[o] += 1
                sobrante -= 1
            i += 1
    return asignado


def simular_turno(
    jugadas: dict[Operador, dict],
    numero_turno: int,
    ocup_prev: dict[str, dict[str, list[int]]],
    total_turnos: int = 3,
    demanda_base: float = DEMANDA_BASE_DEFAULT,
) -> EstadoTurno:
    estado = EstadoTurno(numero_turno=numero_turno, turno_actual=Turno.MANANA)
    dias_lista = list(DiaSemana)

    for op, data in jugadas.items():
        estado.jugada_actual[op] = {SlotTarifario.UNICO: {d: {} for d in DiaSemana}}
        estado.resultados_actuales[op] = {SlotTarifario.UNICO: {d: {} for d in DiaSemana}}
        seat_price = float(data.get("precio_asiento", 0.0))

        for h in Turno:
            for d_idx, d in enumerate(dias_lista):
                if (h.value, d_idx) in BLOQUEADAS:
                    estado.jugada_actual[op][SlotTarifario.UNICO][d][h] = CeldaJugada(
                        disponible=False, precio=0, au=0
                    )
                    estado.resultados_actuales[op][SlotTarifario.UNICO][d][h] = ResultadoCelda()
                    estado.resultados_actuales[op][SlotTarifario.UNICO][d][h]._seat = 0.0  # type: ignore

        for ent in data["entradas"]:
            h = Turno(ent["horario"])
            d_idx = int(ent["dia_idx"])
            if (h.value, d_idx) in BLOQUEADAS:
                continue
            d = dias_lista[d_idx]
            au_tope = min(CAPACIDAD_MAXIMA, max(1, int(ent["au"])))
            precio_int = max(0, int(round(float(ent["precio"]))))
            estado.jugada_actual[op][SlotTarifario.UNICO][d][h] = CeldaJugada(
                disponible=True, precio=precio_int, au=au_tope
            )
            estado.resultados_actuales[op][SlotTarifario.UNICO][d][h] = ResultadoCelda()
            estado.resultados_actuales[op][SlotTarifario.UNICO][d][h]._seat = seat_price  # type: ignore

    calidad = {Operador.UX: 1.22, Operador.VY: 1.08, Operador.U2: 1.02, Operador.FR: 0.95}
    elasticidad = 2.4

    for h in Turno:
        h_val = h.value
        for d_idx, d in enumerate(dias_lista):
            if (h_val, d_idx) in BLOQUEADAS:
                continue

            demanda_celda = demanda_incremental_celda(
                h_val, d_idx, numero_turno, total_turnos, demanda_base=demanda_base
            )

            pesos = {}
            capacidades = {}
            for op in Operador:
                celda = estado.jugada_actual[op][SlotTarifario.UNICO][d][h]
                precio_eff = max(1, int(celda.precio))
                pesos[op] = calidad[op] / (precio_eff ** elasticidad)
                ya_ocupados = ocup_prev.get(op.value, {}).get(h_val, [0] * 7)[d_idx]
                plazas_libres_avion = max(0, CAPACIDAD_MAXIMA - ya_ocupados)
                capacidades[op] = min(celda.au, plazas_libres_avion)

            reparto = repartir_demanda(demanda_celda, pesos, capacidades)

            for op in Operador:
                celda = estado.jugada_actual[op][SlotTarifario.UNICO][d][h]
                res = estado.resultados_actuales[op][SlotTarifario.UNICO][d][h]
                capturados = reparto[op]

                seat_p = getattr(res, "_seat", 0.0)
                rev_tiquet = round(capturados * int(celda.precio), 2)
                rev_anc = round(capturados * seat_p * 0.65, 2)
                res.asientos_capturados = capturados
                res.rev_tiquet = rev_tiquet
                res.rev_ancillaries = rev_anc
                res.rev_actual = round(rev_tiquet + rev_anc, 2)
                res.au_restante = max(0, capacidades[op] - capturados)

    return estado


def extraer_celdas_detalle(estado: EstadoTurno) -> dict[str, dict[str, list[dict]]]:
    dias_lista = list(DiaSemana)
    detalle: dict[str, dict[str, list[dict]]] = {}
    for op in Operador:
        detalle[op.value] = {}
        for h in Turno:
            h_val = h.value
            fila: list[dict] = []
            for d_idx, d in enumerate(dias_lista):
                if (h_val, d_idx) in BLOQUEADAS:
                    fila.append({})
                else:
                    res = estado.resultados_actuales[op][SlotTarifario.UNICO][d][h]
                    fila.append({
                        "pickup": res.asientos_capturados,
                        "rev_tiquet": res.rev_tiquet,
                        "rev_actual": res.rev_actual,
                    })
            detalle[op.value][h_val] = fila
    return detalle


def construir_tablas_operador(
    estado: EstadoTurno,
    op: Operador,
    ocup_prev_op: dict[str, list[int]],
    rev_tiquet_prev_op: dict[str, list[float]],
    rev_actual_prev_op: dict[str, list[float]],
) -> dict[str, dict[str, list[str]]]:
    dias_lista = list(DiaSemana)
    precios: dict[str, list[str]] = {}
    au_dict: dict[str, list[str]] = {}
    pickup: dict[str, list[str]] = {}
    ocupacion: dict[str, list[str]] = {}
    im_actual: dict[str, list[str]] = {}
    rev_tiquet: dict[str, list[str]] = {}
    rev_actual: dict[str, list[str]] = {}

    for h in Turno:
        h_val = h.value
        precios[h_val] = []
        au_dict[h_val] = []
        pickup[h_val] = []
        ocupacion[h_val] = []
        im_actual[h_val] = []
        rev_tiquet[h_val] = []
        rev_actual[h_val] = []

        for d_idx, d in enumerate(dias_lista):
            if (h_val, d_idx) in BLOQUEADAS:
                for lst in (
                    precios[h_val],
                    au_dict[h_val],
                    pickup[h_val],
                    ocupacion[h_val],
                    im_actual[h_val],
                    rev_tiquet[h_val],
                    rev_actual[h_val],
                ):
                    lst.append("")
                continue

            celda = estado.jugada_actual[op][SlotTarifario.UNICO][d][h]
            res = estado.resultados_actuales[op][SlotTarifario.UNICO][d][h]

            pickup_turno = res.asientos_capturados
            ocup_acum = min(CAPACIDAD_MAXIMA, ocup_prev_op.get(h_val, [0] * 7)[d_idx] + pickup_turno)
            rev_tiq_acum = round(rev_tiquet_prev_op.get(h_val, [0.0] * 7)[d_idx] + res.rev_tiquet, 2)
            rev_act_acum = round(rev_actual_prev_op.get(h_val, [0.0] * 7)[d_idx] + res.rev_actual, 2)
            im = (rev_act_acum / ocup_acum) if ocup_acum > 0 else float(celda.precio)

            precios[h_val].append(fmt_precio_entero_eur(celda.precio))
            au_dict[h_val].append(str(celda.au))
            pickup[h_val].append(str(pickup_turno))
            ocupacion[h_val].append(str(ocup_acum))
            im_actual[h_val].append(fmt_eur(im))
            rev_tiquet[h_val].append(fmt_eur(rev_tiq_acum))
            rev_actual[h_val].append(fmt_eur(rev_act_acum))

    return {
        "precios": precios,
        "au": au_dict,
        "pickup": pickup,
        "ocupacion": ocupacion,
        "im_actual": im_actual,
        "rev_tiquet": rev_tiquet,
        "rev_actual": rev_actual,
    }


def construir_precios_competencia_t1(estado: EstadoTurno) -> dict[str, dict[str, list[str]]]:
    dias_lista = list(DiaSemana)
    salida: dict[str, dict[str, list[str]]] = {}
    for op in Operador:
        tabla_op: dict[str, list[str]] = {}
        for h in Turno:
            h_val = h.value
            fila = []
            for d_idx, d in enumerate(dias_lista):
                if (h_val, d_idx) in BLOQUEADAS:
                    fila.append("")
                else:
                    celda = estado.jugada_actual[op][SlotTarifario.UNICO][d][h]
                    fila.append(fmt_precio_entero_eur(celda.precio))
            tabla_op[h_val] = fila
        salida[op.value] = tabla_op
    return salida


class RegistroSimple:
    def __init__(self, snap: EstadoTurno) -> None:
        self.estado_snapshot = snap


def reconstruir_snapshots(historial: list[dict], factor_coste: float = 1.0) -> list[RegistroSimple]:
    registros = []
    dias_lista = list(DiaSemana)
    horarios_lista = list(Turno)
    for item in historial:
        est = EstadoTurno(numero_turno=item["turno"])
        slots_por_op = item.get("slots_operados", {})
        for op_code, datos in item["operadores"].items():
            op = Operador(op_code)
            res = ResultadoCelda(
                asientos_capturados=int(datos["asientos"]),
                rev_actual=float(datos["ingresos"]),
            )
            est.resultados_actuales[op] = {SlotTarifario.UNICO: {DiaSemana.LUN: {Turno.MANANA: res}}}

            n_slots = int(slots_por_op.get(op_code, 17))
            est.jugada_actual[op] = {SlotTarifario.UNICO: {d: {} for d in DiaSemana}}
            restantes = n_slots
            for d in dias_lista:
                for h in horarios_lista:
                    activa = restantes > 0
                    if activa:
                        restantes -= 1
                    est.jugada_actual[op][SlotTarifario.UNICO][d][h] = CeldaJugada(
                        disponible=activa,
                        precio=0,
                        au=CAPACIDAD_MAXIMA if activa else 0,
                    )
        registros.append(RegistroSimple(est))
    return registros


def resolver_ruta_jugada(jugada_arg: str | None, op_code: str) -> Path | None:
    if jugada_arg:
        return Path(jugada_arg).expanduser()
    downloads = Path.home() / "Downloads"
    if not downloads.exists():
        return None
    candidatos = sorted(
        downloads.glob(f"jugada_{op_code}*.json"),
        key=lambda p: p.stat().st_mtime,
        reverse=True,
    )
    return candidatos[0] if candidatos else None


def main() -> int:
    parser = argparse.ArgumentParser(description="RevMan UX — Simulador local")
    parser.add_argument("--operador", default="UX", help="Operador humano (UX, FR, U2, VY)")
    parser.add_argument("--turno", type=int, default=1, help="Número de turno inicial")
    parser.add_argument("--total-turnos", type=int, default=3, help="Número total de turnos de la partida")
    parser.add_argument("--jugada", help="Ruta al archivo jugada_UX.json exportado desde el navegador")
    parser.add_argument("--salida", default="./salida_local", help="Carpeta local de salida")
    parser.add_argument("--demanda-base", type=float, default=DEMANDA_BASE_DEFAULT, help="Demanda base por celda en el horizonte")
    parser.add_argument("--factor-coste", type=float, default=1.0, help="Multiplicador sobre el coste por plaza disponible")
    parser.add_argument("--reiniciar", action="store_true", help="Reinicia el historial guardado en la carpeta de salida")
    args = parser.parse_args()

    op_humano = Operador(args.operador.strip().upper())
    carpeta = Path(args.salida)
    carpeta.mkdir(parents=True, exist_ok=True)
    historial_path = carpeta / "historial_partida.json"
    html_vivo = carpeta / f"decision_{op_humano.value}.html"
    ui = GeneradorInterfazTurnoLocal(capacidad_slot=CAPACIDAD_MAXIMA)

    if args.reiniciar:
        if historial_path.exists():
            historial_path.unlink()
        ui.guardar_html(
            html_vivo,
            ui.generar_html_decision(op_humano, 1, total_turnos=args.total_turnos, turno_simulado=Turno.MANANA),
        )
        print(f"Partida reiniciada ({args.total_turnos} turnos). Abre y refresca en tu navegador: {html_vivo.resolve()}")
        return 0

    historial_previo: list[dict] = []
    if historial_path.exists():
        historial_previo = json.loads(historial_path.read_text(encoding="utf-8"))

    ruta_json = resolver_ruta_jugada(args.jugada, op_humano.value)

    if not ruta_json or not ruta_json.exists():
        if not historial_previo:
            ui.guardar_html(
                html_vivo,
                ui.generar_html_decision(op_humano, args.turno, total_turnos=args.total_turnos, turno_simulado=Turno.MANANA),
            )
            print(f"Partida preparada ({args.total_turnos} turnos). Abre en tu navegador: {html_vivo.resolve()}")
        else:
            print(f"No se encontró archivo de jugada en {ruta_json}. Refresca {html_vivo.resolve()} tras exportar jugada_{op_humano.value}.json.")
        return 0

    jugada_raw = json.loads(ruta_json.read_text(encoding="utf-8"))
    jugada_humana = sanear_jugada_humana(jugada_raw)

    siguiente_turno_esperado = len(historial_previo) + 1
    turno_actual = int(jugada_humana.get("turno", siguiente_turno_esperado))
    if turno_actual != siguiente_turno_esperado:
        turno_actual = siguiente_turno_esperado

    precios_leidos = [int(e["precio"]) for e in jugada_humana.get("entradas", [])]
    aus_leidos = [int(e["au"]) for e in jugada_humana.get("entradas", [])]
    if precios_leidos:
        print(
            f"[Diagnóstico] Archivo: {ruta_json} | Turno: {turno_actual} | "
            f"Precio min/max/media: {min(precios_leidos)} € / {max(precios_leidos)} € / {sum(precios_leidos)/len(precios_leidos):.1f} € | "
            f"AU min/max/media: {min(aus_leidos)} / {max(aus_leidos)} / {sum(aus_leidos)/len(aus_leidos):.1f}"
        )

    historial = [h for h in historial_previo if int(h.get("turno", 0)) < turno_actual]
    ocup_prev, rev_tiq_prev, rev_act_prev = obtener_estado_acumulado_previo(historial)

    random.seed(42 + turno_actual)
    jugadas = {op_humano: jugada_humana}
    for op in Operador:
        if op != op_humano:
            jugadas[op] = generar_jugada_ia(op, turno_actual, ocup_prev_op=ocup_prev.get(op.value))

    estado = simular_turno(
        jugadas,
        turno_actual,
        ocup_prev,
        total_turnos=args.total_turnos,
        demanda_base=args.demanda_base,
    )
    celdas_detalle = extraer_celdas_detalle(estado)
    tablas_op = construir_tablas_operador(
        estado,
        op_humano,
        ocup_prev[op_humano.value],
        rev_tiq_prev[op_humano.value],
        rev_act_prev[op_humano.value],
    )
    precios_comp_t1 = construir_precios_competencia_t1(estado)

    calc = CalculadorCostesYBeneficio(capacidad_vuelo=CAPACIDAD_MAXIMA, coste_por_asiento_disponible=True)
    cierre_turno = calc.evaluar_partida_completa([RegistroSimple(estado)], {})
    costes_turno = calc.coste_turno(args.total_turnos)

    slots_operados = {
        op.value: sum(
            1
            for d in DiaSemana
            for h in Turno
            if estado.jugada_actual.get(op, {})
            .get(SlotTarifario.UNICO, {})
            .get(d, {})
            .get(h, CeldaJugada(disponible=False))
            .disponible
        )
        for op in Operador
    }

    registro_turno = {
        "turno": turno_actual,
        "slots_operados": slots_operados,
        "operadores": {
            op.value: {
                "asientos": cierre_turno.detalle_por_operador[op].asientos_totales,
                "ingresos": cierre_turno.detalle_por_operador[op].rev_actual_total,
                "costes": round(costes_turno[op] * args.factor_coste, 2),
                "beneficio": round(
                    cierre_turno.detalle_por_operador[op].rev_actual_total
                    - costes_turno[op] * args.factor_coste,
                    2,
                ),
            }
            for op in Operador
        },
        "celdas_detalle": celdas_detalle,
        "tablas_humano": tablas_op,
        "precios_competencia_t1": precios_comp_t1,
    }
    historial.append(registro_turno)
    historial_path.write_text(json.dumps(historial, indent=2, ensure_ascii=False), encoding="utf-8")

    datos_propios = registro_turno["operadores"][op_humano.value]
    asientos_acum = sum(h["operadores"][op_humano.value]["asientos"] for h in historial)
    ingresos_acum = round(sum(h["operadores"][op_humano.value]["ingresos"] for h in historial), 2)

    informe_previo = {
        "turno": turno_actual,
        "asientos": datos_propios["asientos"],
        "ingresos": datos_propios["ingresos"],
        "asientos_acum": asientos_acum,
        "ingresos_acum": ingresos_acum,
        "precio_asiento_t1": jugada_humana.get("precio_asiento", 8.0),
        "jugada_previa": jugada_humana,
        "precios_competencia_t1": precios_comp_t1,
        **tablas_op,
    }

    if turno_actual < args.total_turnos:
        print(f"\n=== RESUMEN PARCIAL TURNO {turno_actual} DE {args.total_turnos} ({op_humano.value}) ===")
        print(f"Tus asientos en este turno (Pick Up): {datos_propios['asientos']}")
        print(f"Tus ingresos en este turno          : {fmt_eur(datos_propios['ingresos'])}")
        print(f"Tu ocupación acumulada              : {asientos_acum}")
        print(f"Tus ingresos acumulados             : {fmt_eur(ingresos_acum)}")
        print("Nota: Los costes y beneficios netos se mostrarán al terminar el último turno.\n")

        sig_turno = turno_actual + 1
        ui.guardar_html(
            html_vivo,
            ui.generar_html_decision(
                op_humano,
                sig_turno,
                total_turnos=args.total_turnos,
                turno_simulado=Turno.MANANA,
                informe_previo=informe_previo,
            ),
        )
        print(f"HTML actualizado en el mismo archivo: {html_vivo.resolve()} (refresca el navegador para jugar el Turno {sig_turno})")
        return 0

    cierre_final = calc.evaluar_partida_completa(reconstruir_snapshots(historial, factor_coste=args.factor_coste), {})
    print(f"\n=== CIERRE FINAL DE PARTIDA ({args.total_turnos} TURNOS) ===")
    for op in Operador:
        d = cierre_final.detalle_por_operador[op]
        coste_aj = round(d.coste_total * args.factor_coste, 2)
        ben_aj = round(d.rev_actual_total - coste_aj, 2)
        marca = " <-- TÚ" if op == op_humano else ""
        print(
            f"{op.value}: Ocupación={d.asientos_totales:5d} | "
            f"Ingresos={fmt_eur(d.rev_actual_total):>14} | "
            f"Costes={fmt_eur(coste_aj):>14} | "
            f"Beneficio={fmt_eur(ben_aj):>14}{marca}"
        )
    print(f"Ganador Ingresos : {cierre_final.ganador_rev_actual.value} ({fmt_eur(cierre_final.max_rev_actual_total)})")
    print(f"Ganador Beneficio: {cierre_final.ganador_beneficio.value} ({fmt_eur(cierre_final.max_beneficio_neto)})\n")

    ui.guardar_html(
        html_vivo,
        ui.generar_html_decision(
            op_humano,
            args.total_turnos,
            total_turnos=args.total_turnos,
            turno_simulado=Turno.MANANA,
            informe_previo=informe_previo,
        ),
    )
    final_html = carpeta / f"cierre_final_{op_humano.value}.html"
    ui.guardar_html(final_html, ui.generar_html_cierre_final(op_humano, args.total_turnos, historial, cierre_final))
    print(f"Informe final HTML generado en: {final_html.resolve()}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())