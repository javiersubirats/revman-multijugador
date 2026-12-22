# Idea original: Francesc Paloma · Edición y desarrollo: Javier Subirats
# Licencia: CC BY-NC-ND 4.0 (https://creativecommons.org/licenses/by-nc-nd/4.0/)
"""Genera ``config/red_completa.json`` (PAR-MAD + MAD-EZE + PAR-EZE vía MAD, 4 alianzas) a partir de la red actual."""
from __future__ import annotations

import copy
import json
from pathlib import Path

RAIZ = Path(__file__).resolve().parents[1]


def generar() -> dict:
    d = json.loads((RAIZ / "config" / "red_actual.json").read_text(encoding="utf-8"))
    d["nombre"] = "RevMan Red: PAR-MAD, MAD-EZE y PAR-EZE vía MAD"
    corto = copy.deepcopy(d["mercados"][0])
    corto["demanda"]["demanda_base"] = 560.0  # la ruta corta comparte plazas con el conectante

    d["rutas"].append({
        "id": "MAD-EZE", "origen": "MAD", "destino": "EZE", "distancia_km": 10050, "plazas": 299,
        "franjas": ["noche"], "dias": d["rutas"][0]["dias"], "bloqueadas": [],
    })

    base_largo = {"ocio": 1.0, "negocio": 1.0}
    largo = {  # cask, calidad, perfil de la IA
        "UX": (0.0597, {"ocio": 1.05, "negocio": 1.40}, {"mult": 1.00, "amp": 0.45, "au_ini": 150, "au_fin": 299, "asiento": 25.0}),
        "IB": (0.0647, {"ocio": 1.15, "negocio": 1.50}, {"mult": 1.04, "amp": 0.45, "au_ini": 150, "au_fin": 299, "asiento": 25.0}),
        "SL": (0.0550, {"ocio": 1.00, "negocio": 0.90}, {"mult": 0.95, "amp": 0.25, "au_ini": 230, "au_fin": 299, "asiento": 40.0}),
        "AR": (0.0670, {"ocio": 1.25, "negocio": 1.65}, {"mult": 1.05, "amp": 0.40, "au_ini": 150, "au_fin": 299, "asiento": 30.0}),
    }
    nombres = {"IB": "Iberia", "SL": "Level", "AR": "Aerolíneas Argentinas"}
    for a in d["aerolineas"]:
        if a["codigo"] == "UX":
            c, cal, ia = largo["UX"]
            a["rutas"]["MAD-EZE"] = {"cask": c, "cask_ex_fuel": round(c * 0.77, 4), "calidad": cal, "perfil_ia": ia}
    for cod in ("IB", "SL", "AR"):
        c, cal, ia = largo[cod]
        d["aerolineas"].append({"codigo": cod, "nombre": nombres[cod],
                                "rutas": {"MAD-EZE": {"cask": c, "cask_ex_fuel": round(c * 0.77, 4), "calidad": cal, "perfil_ia": ia}}})
    d["alianzas"] = [
        {"id": "A1", "nombre": "UX-UX", "miembros": [["UX", "PAR-MAD"], ["UX", "MAD-EZE"]]},
        {"id": "A2", "nombre": "VY-IB", "miembros": [["VY", "PAR-MAD"], ["IB", "MAD-EZE"]]},
        {"id": "A3", "nombre": "FR-SL", "miembros": [["FR", "PAR-MAD"], ["SL", "MAD-EZE"]]},
        {"id": "A4", "nombre": "U2-AR", "miembros": [["U2", "PAR-MAD"], ["AR", "MAD-EZE"]]},
    ]

    dias_peso_largo = [1.0, 0.9, 0.9, 1.0, 1.15, 1.2, 1.1]
    od2 = {
        "id": "MAD-EZE", "tipo": "local", "ruta": "MAD-EZE",
        "demanda": {
            "demanda_base": 880.0, "demanda_base_legacy_min": 100000.0, "precio_ref_base": 800.0,
            "mult_ref_franja": {"noche": 1.0}, "mult_ref_dia": [1.0, 0.92, 0.92, 1.0, 1.1, 1.12, 1.08],
            "tasa_adopcion_asiento": 0.65, "recaptura_desborde": 0.45, "sigma_ruido": 0.07,
            "distribuciones": {"noche": dias_peso_largo},
            "segmentos": {
                "ocio": {"cuota": 0.65, "beta": 4.0, "centro": 0.30, "k": 7.0, "ref_mult": 0.90, "exterior": 1.6},
                "negocio": {"cuota": 0.35, "beta": 2.0, "centro": 0.55, "k": 8.0, "ref_mult": 1.55, "exterior": 0.9},
            },
            "factor_celda": {
                "negocio": {"franja": {"noche": 1.0}, "dia": [1.25, 1.15, 1.15, 1.2, 1.0, 0.6, 0.8]},
                "ocio": {"franja": {"noche": 1.0}, "dia": [0.85, 0.8, 0.8, 0.95, 1.15, 1.25, 1.2]},
            },
            "modulacion": {"gamma_beta": 0.35, "limite_beta": [0.7, 1.3], "desplaza_centro": 0.06, "limite_centro": 0.08},
        },
    }
    od3 = copy.deepcopy(corto)
    od3.update({"id": "PAR-EZE", "tipo": "conectante", "ruta": "PAR-MAD"})
    p3 = od3["demanda"]
    p3["precio_ref_base"] = 950.0
    # con escala larga (mañana) se paga menos que con conexión buena (mediodía)
    p3["mult_ref_franja"] = {"Mañana": 0.80, "medio dia": 1.10, "tarde": 1.10}
    p3["mult_ref_dia"] = [1.0, 0.95, 0.95, 1.0, 1.1, 1.08, 1.08]
    p3["demanda_base_legacy_min"] = 100000.0
    p3["segmentos"] = {
        "ocio": {"cuota": 0.68, "beta": 5.0, "centro": 0.30, "k": 7.0, "ref_mult": 0.90, "exterior": 1.6},
        "negocio": {"cuota": 0.32, "beta": 2.5, "centro": 0.55, "k": 8.0, "ref_mult": 1.50, "exterior": 0.9},
    }
    d["mercados"] = [corto, od2, od3]
    d["conexion"] = {
        "calidad_franja": {"Mañana": 0.2, "medio dia": 0.8, "tarde": 0.0},
        "volumen_relativo": 1.0,  # volumen semanal de PAR-EZE respecto al de MAD-EZE (1,0 = igual, como se acordó)
        "reparto_millas": True,
    }
    return d


def generar_2x2() -> dict:
    """Red 2x2: PAR-MAD y ROM-MAD (cortos), MAD-EZE y MAD-BOG (largos), los cuatro conectantes PAR-EZE, PAR-BOG, ROM-EZE y ROM-BOG."""
    d = generar()
    d["nombre"] = "RevMan Red 2x2: PAR-MAD, ROM-MAD, MAD-EZE, MAD-BOG, los cuatro conectantes vía MAD"
    por_id = {r["id"]: r for r in d["rutas"]}
    por_mercado = {m["id"]: m for m in d["mercados"]}
    # --- segundo corto: ROM-MAD (1.360 km), mismas aerolíneas, calidades y perfil que en PAR-MAD
    rom = copy.deepcopy(por_id["PAR-MAD"])
    rom.update({"id": "ROM-MAD", "origen": "ROM", "distancia_km": 1360})
    d["rutas"].insert(1, rom)
    mrom = copy.deepcopy(por_mercado["PAR-MAD"])
    mrom["id"] = mrom["ruta"] = "ROM-MAD"
    mrom["demanda"]["demanda_base"] = 520.0
    mrom["demanda"]["precio_ref_base"] = 96.0
    # --- segundo largo: MAD-BOG (8.000 km), mismas aerolíneas y CASK por asiento-km que MAD-EZE
    bog = copy.deepcopy(por_id["MAD-EZE"])
    bog.update({"id": "MAD-BOG", "destino": "BOG", "distancia_km": 8000})
    d["rutas"].append(bog)
    mbog = copy.deepcopy(por_mercado["MAD-EZE"])
    mbog["id"] = mbog["ruta"] = "MAD-BOG"
    mbog["demanda"]["demanda_base"] = 820.0
    mbog["demanda"]["precio_ref_base"] = 660.0
    # --- los cuatro conectantes (corto × largo). Cada largo y cada corto lo comparten dos conectantes.
    def conectante(oid: str, corto: str, ref: float, base: float) -> dict:
        m = copy.deepcopy(por_mercado["PAR-EZE"])
        m.update({"id": oid, "ruta": corto})
        m["demanda"]["precio_ref_base"] = ref
        m["demanda"]["demanda_base"] = base  # demanda propia del mercado conectante
        return m

    mercados_con = [conectante("PAR-EZE", "PAR-MAD", 950.0, 750.0), conectante("PAR-BOG", "PAR-MAD", 800.0, 700.0),
                    conectante("ROM-EZE", "ROM-MAD", 970.0, 750.0), conectante("ROM-BOG", "ROM-MAD", 820.0, 700.0)]
    d["mercados"] = [por_mercado["PAR-MAD"], mrom, por_mercado["MAD-EZE"], mbog] + mercados_con
    for a in d["aerolineas"]:
        if "PAR-MAD" in a["rutas"]:
            a["rutas"]["ROM-MAD"] = copy.deepcopy(a["rutas"]["PAR-MAD"])
        if "MAD-EZE" in a["rutas"]:
            a["rutas"]["MAD-BOG"] = copy.deepcopy(a["rutas"]["MAD-EZE"])
    for al in d["alianzas"]:
        (cc, _), (cl, _) = al["miembros"]
        al["miembros"] = [[cc, "PAR-MAD"], [cc, "ROM-MAD"], [cl, "MAD-EZE"], [cl, "MAD-BOG"]]
    d["conexion"].pop("volumen_relativo", None)  # 2x2: cada conectante tiene demanda propia (demanda_base de su mercado)
    d["conexion"].update({
        "cortos": ["PAR-MAD", "ROM-MAD"], "largos": ["MAD-EZE", "MAD-BOG"],
        # cada conectante tiene demanda propia (demanda_base de su mercado), independiente de su largo
        "conectores": [{"id": "PAR-EZE", "corto": "PAR-MAD", "largo": "MAD-EZE"},
                       {"id": "PAR-BOG", "corto": "PAR-MAD", "largo": "MAD-BOG"},
                       {"id": "ROM-EZE", "corto": "ROM-MAD", "largo": "MAD-EZE"},
                       {"id": "ROM-BOG", "corto": "ROM-MAD", "largo": "MAD-BOG"}],
    })
    return d


if __name__ == "__main__":
    out = RAIZ / "config" / "red_completa.json"
    out.write_text(json.dumps(generar(), ensure_ascii=False, indent=1), encoding="utf-8")
    print("escrito", out)
    out = RAIZ / "config" / "red_2x2.json"
    out.write_text(json.dumps(generar_2x2(), ensure_ascii=False, indent=1), encoding="utf-8")
    print("escrito", out)
