# Idea original: Francesc Paloma · Edición y desarrollo: Javier Subirats
# Licencia: CC BY-NC-ND 4.0 (https://creativecommons.org/licenses/by-nc-nd/4.0/)
from __future__ import annotations

import re

from pathlib import Path
from typing import Optional

from domain.models import DiaSemana, Operador, SlotTarifario, Turno

from ui.credits import pie_html_estatico
from ui.themes import TEMAS  # noqa: E402

# Colores corporativos por aerolínea (ver ui/themes.py)
COLORES_OPERADOR: dict[str, str] = {c: t.primario for c, t in TEMAS.items()}
TEXTO_SOBRE_COLOR: dict[str, str] = {c: t.texto_sobre_primario for c, t in TEMAS.items()}
FONDO_CELDA_OPERADOR: dict[str, str] = {c: t.fondo_suave for c, t in TEMAS.items()}
BORDE_CELDA_OPERADOR: dict[str, str] = {c: t.borde_suave for c, t in TEMAS.items()}


def _fmt_num(valor: float | int) -> str:
    return f"{float(valor):,.2f}".replace(",", "X").replace(".", ",").replace("X", ".")


def _fmt_eur(valor: float | int) -> str:
    return f"{_fmt_num(valor)} €"


def _fmt_precio_entero_eur(valor: float | int) -> str:
    n = max(0, int(round(float(valor))))
    return f"{n:,}".replace(",", ".") + " €"


# Estilos compartidos por todas las tablas 3×7 de resultados (app multijugador y páginas HTML locales).
CSS_TABLAS = """
.rm-grid { display: grid; grid-template-columns: repeat(auto-fit, minmax(var(--rm-min, 330px), 1fr)); gap: 12px 16px; align-items: start; margin: 6px 0 14px 0; }
.tabla-bloque { margin: 0; }
.tabla-marco { border: 1px solid #cbd5e1; border-radius: 8px; overflow: hidden; background: #fff; }
.tabla-titulo { font-weight: 800; font-size: 12px; padding: 5px 8px; letter-spacing: .02em; }
table.matriz-3x7 { border-collapse: collapse; width: 100%; table-layout: fixed; font-size: 12px; }
table.matriz-3x7 th, table.matriz-3x7 td { padding: 5px 2px; text-align: center; border-right: 1px solid #e2e8f0; border-bottom: 1px solid #e2e8f0; line-height: 1.2; font-variant-numeric: tabular-nums; white-space: nowrap; overflow: hidden; text-overflow: clip; }
table.matriz-3x7 th:last-child, table.matriz-3x7 td:last-child { border-right: 0; }
table.matriz-3x7 tbody tr:last-child th, table.matriz-3x7 tbody tr:last-child td { border-bottom: 0; }
table.matriz-3x7 thead th { font-size: 11px; font-weight: 700; }
table.matriz-3x7 th.th-horario { width: 58px; font-size: 11px; font-weight: 700; text-align: left; padding-left: 6px; }
table.matriz-3x7 th.th-titulo { width: 58px; text-align: left; padding-left: 6px; }
table.matriz-3x7 td.celda-bloqueada { background: repeating-linear-gradient(45deg, #e2e8f0, #e2e8f0 3px, #f1f5f9 3px, #f1f5f9 6px) !important; }
.comp-card { margin: 0; }
.comp-card.propia .tabla-marco { border: 2px solid var(--rm-borde, #64748b); }
"""

_NOMBRE_FRANJA = {"Mañana": "Mañana", "medio dia": "Mediodía", "tarde": "Tarde"}


def _minificar(html: str) -> str:
    """Quita saltos de línea y sangrías: Markdown no debe interpretar el HTML como bloque de código."""
    return "".join(linea.strip() for linea in html.splitlines())


def _hex_a_rgb(color: str) -> tuple[int, int, int]:
    c = color.lstrip("#")
    return int(c[0:2], 16), int(c[2:4], 16), int(c[4:6], 16)


def _compacta_eur(v: str) -> str:
    """'12.345,60 €' -> '12.346 €' (solo para mostrar; los datos del estado no cambian)."""
    m = re.fullmatch(r"\s*(-?[\d\.]+),(\d{2})\s*€\s*", str(v))
    if not m:
        return str(v)
    try:
        euros = round(float(m.group(1).replace(".", "") + "." + m.group(2)))
    except ValueError:
        return str(v)
    return f"{euros:,}".replace(",", ".") + " €"


def _render_matriz_3x7(
    titulo: str,
    matriz_valores: dict[str, list[str]],
    bloqueadas: set[tuple[str, int]],
    color_cabecera: str = "#00b0f0",
    color_etiqueta: str = "#0284c7",
    color_texto: str = "#ffffff",
    fondo_celda: str = "#f8fafc",
    heat: bool = False,
) -> str:
    """Tabla 3×7 compacta: título como barra superior, importes sin decimales, casillas bloqueadas rayadas.
    Con ``heat=True`` el fondo de cada casilla es más intenso cuanto mayor es el valor (para ocupación)."""
    dias_headers = "".join(f"<th>{d.value}</th>" for d in DiaSemana)
    r, g, b = _hex_a_rgb(color_cabecera) if re.fullmatch(r"#[0-9a-fA-F]{6}", color_cabecera) else (2, 132, 199)
    filas_html = []
    for h in Turno:
        h_val = h.value
        vals = matriz_valores.get(h_val, [""] * 7)
        celdas = []
        for idx, _ in enumerate(DiaSemana):
            if (h_val, idx) in bloqueadas:
                celdas.append("<td class='celda-bloqueada'></td>")
                continue
            v = vals[idx] if idx < len(vals) else ""
            fondo, extra = fondo_celda, ""
            if heat:
                try:
                    n = max(0.0, min(1.0, float(str(v).replace(",", ".")) / 180.0))
                    fondo = f"rgba({r},{g},{b},{0.06 + 0.5 * n:.2f})"
                    extra = "font-weight:700;" if n >= 0.95 else ""
                except ValueError:
                    pass
            celdas.append(f"<td class='celda-dato' style='background:{fondo};{extra}'>{_compacta_eur(v)}</td>")
        filas_html.append(
            f"<tr><th class='th-horario' style='background:{color_etiqueta};color:{color_texto};'>{_NOMBRE_FRANJA.get(h_val, h_val)}</th>{''.join(celdas)}</tr>"
        )

    return _minificar(f"""
  <div class="tabla-bloque"><div class="tabla-marco">
    <div class="tabla-titulo" style="background:{color_cabecera};color:{color_texto};">{titulo}</div>
    <table class="matriz-3x7">
      <thead><tr><th class="th-titulo" style="background:{fondo_celda};"></th>{dias_headers}</tr></thead>
      <tbody>{''.join(filas_html)}</tbody>
    </table>
  </div></div>
""")


def _render_bloque_competidor_t1(
    op_code: str,
    precios_3x7: dict[str, list[str]],
    bloqueadas: set[tuple[str, int]],
    color_badge: str,
    propia: bool = False,
) -> str:
    color_txt = TEXTO_SOBRE_COLOR.get(op_code, "#ffffff")
    fondo_c = FONDO_CELDA_OPERADOR.get(op_code, "#f8fafc")
    clase = "comp-card propia" if propia else "comp-card"
    marca = " · tú" if propia else ""
    return _minificar(f"""
  <div class="{clase}" style="--rm-borde:{color_badge};">
    {_render_matriz_3x7(f"{op_code} · precios T-1{marca}", precios_3x7, bloqueadas, color_cabecera=color_badge, color_etiqueta=color_badge, color_texto=color_txt, fondo_celda=fondo_c)}
  </div>
""")


def render_grid_tablas(bloques: list[str], min_px: int = 330) -> str:
    """Cuadrícula adaptable: tantas tablas por fila como quepan (mínimo ``min_px`` px cada una)."""
    return f"<style>{CSS_TABLAS}</style><div class='rm-grid' style='--rm-min:{min_px}px;'>{''.join(bloques)}</div>"


class GeneradorInterfazTurnoLocal:
    def __init__(self, capacidad_slot: int = 180) -> None:
        self.capacidad_slot = capacidad_slot

    def generar_html_decision(
        self,
        operador: Operador,
        numero_turno: int,
        total_turnos: int = 3,
        turno_simulado: Turno = Turno.MANANA,
        informe_previo: Optional[dict] = None,
    ) -> str:
        op_code = operador.value
        color_op = COLORES_OPERADOR.get(op_code, "#00b0f0")
        color_txt_op = TEXTO_SOBRE_COLOR.get(op_code, "#ffffff")
        fondo_celda_op = FONDO_CELDA_OPERADOR.get(op_code, "#f0f9ff")
        borde_celda_op = BORDE_CELDA_OPERADOR.get(op_code, "#7dd3fc")

        bloqueadas: set[tuple[str, int]] = {
            ("medio dia", 1),
            ("medio dia", 2),
            ("tarde", 5),
            ("Mañana", 6),
        }

        valores_celda: dict[tuple[str, int], tuple[int, int]] = {}
        seat_inicial = 8.00

        if informe_previo and isinstance(informe_previo.get("jugada_previa"), dict):
            jp = informe_previo["jugada_previa"]
            try:
                seat_inicial = min(15.0, max(0.0, float(jp.get("precio_asiento", 8.00))))
            except (TypeError, ValueError):
                seat_inicial = 8.00

            for ent in jp.get("entradas", []):
                try:
                    h_k = str(ent["horario"])
                    d_k = int(ent["dia_idx"])
                    p_k = max(0, int(round(float(ent["precio"]))))
                    au_k = min(self.capacidad_slot, max(1, int(ent["au"])))
                    valores_celda[(h_k, d_k)] = (p_k, au_k)
                except (KeyError, TypeError, ValueError):
                    continue

        filas_input = []
        for h in Turno:
            h_val = h.value
            celdas = []
            for idx, _ in enumerate(DiaSemana):
                if (h_val, idx) in bloqueadas:
                    celdas.append("<td class='celda-bloqueada' data-disponible='0' title='Franja no disponible'></td>")
                else:
                    p_def, au_def = valores_celda.get((h_val, idx), (75, 120))
                    p_int = max(0, int(round(p_def)))
                    celdas.append(
                        f"<td class='celda-activa' style='background:{fondo_celda_op};' data-disponible='1' data-horario='{h_val}' data-dia='{idx}'>"
                        f"<input type='number' step='1' min='0' value='{p_int}' placeholder='€' class='inp-precio' style='border-color:{borde_celda_op};' oninput='sanearPrecioEntero(this)' onchange='sanearPrecioEntero(this)'/> "
                        f"<input type='number' step='1' min='1' max='{self.capacidad_slot}' value='{au_def}' placeholder='AU' class='inp-au' style='border-color:{borde_celda_op};' oninput='sanearAU(this)' onchange='sanearAU(this)'/>"
                        f"</td>"
                    )
            filas_input.append(
                f"<tr data-horario='{h_val}' data-slot='{SlotTarifario.UNICO.value}'>"
                f"<th class='th-horario' style='background:{color_op};color:{color_txt_op};'>{h_val}</th>{''.join(celdas)}</tr>"
            )

        tablas_seguimiento_html = ""
        if informe_previo:
            prev_turno = informe_previo.get("turno", numero_turno - 1)
            prev_precios = informe_previo.get("precios", {})
            prev_au = informe_previo.get("au", {})
            prev_pickup = informe_previo.get("pickup", {})
            prev_ocupacion = informe_previo.get("ocupacion", {})
            prev_im = informe_previo.get("im_actual", {})
            prev_rev_tiquet = informe_previo.get("rev_tiquet", {})
            prev_rev_actual = informe_previo.get("rev_actual", {})

            precios_comp_t1: dict[str, dict[str, list[str]]] = informe_previo.get("precios_competencia_t1", {})
            bloques_comp = [
                _render_bloque_competidor_t1(
                    code,
                    precios_comp_t1[code],
                    bloqueadas,
                    COLORES_OPERADOR.get(code, "#334155"),
                )
                for code in ["FR", "UX", "VY", "U2"]
                if code in precios_comp_t1
            ]

            seat_ux_fmt = _fmt_num(informe_previo.get("precio_asiento_t1", seat_inicial))
            ing_turno_fmt = _fmt_eur(informe_previo.get("ingresos", 0.0))
            ing_acum_fmt = _fmt_eur(informe_previo.get("ingresos_acum", 0.0))

            tablas_seguimiento_html = f"""
  <div class="seccion-seguimiento">
    <h3>Situación y Precios de Competencia en T-1 (Cierre Turno {prev_turno})</h3>
    <p class="nota-oculta">
      Se muestran los precios publicados en T-1 de las compañías y tus métricas operativas.
      Los costes y el beneficio neto permanecen ocultos hasta completar el Turno {total_turnos}.
    </p>

    <div class="grid-dos-columnas">
      <div>
        <h4>Precios de competencia (T-1)</h4>
        {''.join(bloques_comp)}
        <div class="tabla-bloque">
          <table class="matriz-3x7">
            <thead>
              <tr>
                <th class="th-titulo" style="background:{color_op};color:{color_txt_op};">Seat Assignment</th>
                <th>Lun</th><th>Mar</th><th>Mié</th><th>Jue</th><th>Vie</th><th>Sáb</th><th>Dom</th>
              </tr>
            </thead>
            <tbody>
              <tr>
                <th class="th-horario" style="background:{fondo_celda_op};color:#0f172a !important;">{seat_ux_fmt} €</th>
                <td class="celda-dato" style="background:{fondo_celda_op};" colspan="7">Cargo de asiento aplicado en T-1: {seat_ux_fmt} € (tope 15,00 €)</td>
              </tr>
            </tbody>
          </table>
        </div>
      </div>

      <div>
        <h4>Tu operativa y seguimiento (T-1)</h4>
        <div class="kpis">
          <div class="kpi"><span>Tus asientos (T-1)</span><b>{informe_previo.get("asientos", 0)}</b></div>
          <div class="kpi"><span>Tus ingresos (T-1)</span><b>{ing_turno_fmt}</b></div>
          <div class="kpi"><span>Ocupación acumulada</span><b>{informe_previo.get("asientos_acum", 0)}</b></div>
          <div class="kpi"><span>Ingresos acumulados</span><b>{ing_acum_fmt}</b></div>
        </div>
        {_render_matriz_3x7("Precios (T-1)", prev_precios, bloqueadas, color_op, color_op, color_txt_op, fondo_celda_op)}
        {_render_matriz_3x7("AU (T-1)", prev_au, bloqueadas, color_op, color_op, color_txt_op, fondo_celda_op)}
        {_render_matriz_3x7("Pick Up (T-1)", prev_pickup, bloqueadas, color_op, color_op, color_txt_op, fondo_celda_op)}
        {_render_matriz_3x7("Ocup T-1", prev_ocupacion, bloqueadas, color_op, color_op, color_txt_op, fondo_celda_op)}
        {_render_matriz_3x7("IM T-1", prev_im, bloqueadas, color_op, color_op, color_txt_op, fondo_celda_op)}
        {_render_matriz_3x7("Rev tiquet T-1", prev_rev_tiquet, bloqueadas, color_op, color_op, color_txt_op, fondo_celda_op)}
        {_render_matriz_3x7("Rev Total T-1", prev_rev_actual, bloqueadas, color_op, color_op, color_txt_op, fondo_celda_op)}
      </div>
    </div>
  </div>
"""

        return f"""<!DOCTYPE html>
<html lang="es">
<head>
  <meta charset="utf-8" />
  <title>RevMan {op_code} — Turno {numero_turno} de {total_turnos}</title>
  <style>
    body {{ font-family: system-ui, -apple-system, sans-serif; margin: 24px; color: #0f172a; background: #ffffff; }}
    .header-bar {{ display: flex; justify-content: space-between; align-items: center; flex-wrap: wrap; gap: 12px; margin-bottom: 14px; padding-bottom: 10px; border-bottom: 3px solid {color_op}; }}
    .op-pill {{ display: inline-block; background: {color_op}; color: {color_txt_op}; font-weight: 800; padding: 4px 12px; border-radius: 999px; font-size: 13px; margin-right: 8px; }}
    .kpis {{ display: grid; grid-template-columns: repeat(auto-fit, minmax(150px, 1fr)); gap: 10px; margin: 12px 0 16px 0; }}
    .kpi {{ background: #f8fafc; border: 1px solid {borde_celda_op}; border-radius: 8px; padding: 10px 12px; }}
    .kpi span {{ display: block; font-size: 11px; color: #64748b; text-transform: uppercase; }}
    .kpi b {{ font-size: 14px; color: #0f172a; }}
    .instrucciones {{ background: #f8fafc; border-left: 4px solid {color_op}; border-top: 1px solid #e2e8f0; border-right: 1px solid #e2e8f0; border-bottom: 1px solid #e2e8f0; padding: 14px 16px; border-radius: 8px; margin-bottom: 14px; font-size: 13px; line-height: 1.45; }}
    .instrucciones h3 {{ margin: 0 0 8px 0; font-size: 15px; color: #0f172a; }}
    .instrucciones ol {{ margin: 0; padding-left: 20px; }}
    .barra {{ background: #f8fafc; border: 1px solid {borde_celda_op}; padding: 12px; border-radius: 8px; margin-bottom: 14px; display: flex; gap: 12px; flex-wrap: wrap; align-items: center; }}
    table.matriz-input {{ border-collapse: collapse; width: 100%; font-size: 12px; }}
    table.matriz-input th, table.matriz-input td {{ border: 1px solid #cbd5e1; padding: 6px; text-align: center; }}
    table.matriz-input thead th {{ background: {color_op}; color: {color_txt_op}; font-weight: 700; }}
    th.th-horario {{ font-weight: 700; width: 95px; }}
    td.celda-bloqueada {{ background: #cbd5e1 !important; }}
    {CSS_TABLAS}
    td.celda-dato {{ font-variant-numeric: tabular-nums; }}
    .inp-precio {{ width: 64px; padding: 3px; border: 1px solid #94a3b8; border-radius: 4px; background: #ffffff; color: #0f172a; }}
    .inp-au {{ width: 56px; padding: 3px; border: 1px solid #94a3b8; border-radius: 4px; background: #ffffff; color: #0f172a; }}
    .seccion-seguimiento {{ margin-top: 24px; padding-top: 16px; border-top: 2px solid #e2e8f0; }}
    .grid-dos-columnas {{ display: grid; grid-template-columns: repeat(auto-fit, minmax(420px, 1fr)); gap: 22px; align-items: start; }}
    .comp-card {{ margin-bottom: 14px; }}
    .comp-badge {{ display: inline-block; font-weight: 700; font-size: 12px; padding: 4px 12px; border-radius: 4px 4px 0 0; }}
    .nota-oculta {{ margin: 6px 0 12px 0; font-size: 12px; color: #475569; }}
    .error-msg {{ color: #b91c1c; font-weight: 600; margin-top: 10px; }}
    .ok-msg {{ color: #15803d; font-weight: 600; margin-top: 10px; }}
    .btn-primario {{ background: {color_op}; color: {color_txt_op}; border: none; padding: 10px 16px; border-radius: 6px; cursor: pointer; font-weight: 700; }}
  </style>
</head>
<body>
  <div class="header-bar">
    <h2 style="margin:0;"><span class="op-pill">{op_code}</span>Turno {numero_turno} de {total_turnos} ({turno_simulado.value})</h2>
  </div>

  <div class="kpis">
    <div class="kpi"><span>Operador</span><b>{op_code}</b></div>
    <div class="kpi"><span>Progreso partida</span><b>Turno {numero_turno} / {total_turnos}</b></div>
    <div class="kpi"><span>Capacidad máxima AU</span><b>{self.capacidad_slot} plazas</b></div>
    <div class="kpi"><span>Tope cargo asiento</span><b>15,00 €</b></div>
  </div>

  <div class="instrucciones">
    <h3>Cómo jugar este turno</h3>
    <ol>
      <li><b>Valores conservados y precios enteros:</b> A partir del Turno 2 se cargan automáticamente tus últimos <b>Precio</b> (entero ≥ 0 €), <b>AU</b> y <b>Precio asiento</b>. Refresca este mismo HTML tras cada ejecución en terminal.</li>
      <li><b>Límite estricto de AU y asiento:</b> El <b>AU</b> de cada casilla no puede superar <b>{self.capacidad_slot}</b> plazas (ni ser inferior a 1). El cargo de asiento tiene tope de <b>15,00 €</b>.</li>
      <li><b>Precios de competencia T-1:</b> Ves los precios de competencia en T-1 y tus tablas operativas. Los costes y el beneficio neto se muestran al finalizar el Turno {total_turnos}.</li>
      <li><b>Exportar y simular:</b> Pulsa <i>Exportar jugada (.json)</i> y ejecuta <code>run_game.py --jugada ~/Downloads/jugada_{op_code}.json --total-turnos {total_turnos} --salida ./salida_local</code>.</li>
    </ol>
  </div>

  <div class="barra">
    <label><b>Precio único (€, entero ≥ 0):</b>
      <input id="precioUnico" type="number" step="1" min="0" value="75" oninput="sanearPrecioEntero(this)" onchange="sanearPrecioEntero(this)" style="width:76px;" />
    </label>
    <label><b>AU único (máx. {self.capacidad_slot}):</b>
      <input id="auUnico" type="number" step="1" min="1" max="{self.capacidad_slot}" value="120" oninput="sanearAU(this)" onchange="sanearAU(this)" style="width:68px;" />
    </label>
    <button type="button" onclick="aplicarValorUnico()">Aplicar a todas las casillas</button>
    <label><b>Precio asiento (€, máx. 15,00):</b>
      <input id="seatPrice" type="number" step="0.01" min="0" max="15" value="{seat_inicial:.2f}" oninput="sanearAsiento(this)" onchange="sanearAsiento(this)" style="width:68px;" />
    </label>
  </div>

  <table class="matriz-input">
    <thead>
      <tr>
        <th>Decisión (Precio / AU)</th>
        <th>Lun</th><th>Mar</th><th>Mié</th><th>Jue</th><th>Vie</th><th>Sáb</th><th>Dom</th>
      </tr>
    </thead>
    <tbody>{''.join(filas_input)}</tbody>
  </table>

  <div id="errorBox" class="error-msg"></div>
  <div id="okBox" class="ok-msg"></div>
  <br/>
  <button type="button" class="btn-primario" onclick="exportarJugada()">Exportar jugada (.json)</button>

  {tablas_seguimiento_html}

  <script>
    const MAX_AU = {self.capacidad_slot};

    function sanearPrecioEntero(inputEl) {{
      if (inputEl.value === "") return;
      let val = parseInt(inputEl.value, 10);
      if (isNaN(val)) return;
      if (val < 0) {{
        inputEl.value = "0";
      }} else {{
        inputEl.value = String(val);
      }}
    }}

    function sanearAU(inputEl) {{
      if (inputEl.value === "") return;
      let val = parseInt(inputEl.value, 10);
      if (isNaN(val)) return;
      if (val > MAX_AU) {{
        inputEl.value = String(MAX_AU);
      }} else if (val < 1) {{
        inputEl.value = "1";
      }}
    }}

    function sanearAsiento(inputEl) {{
      if (inputEl.value === "") return;
      let val = parseFloat(inputEl.value);
      if (isNaN(val)) return;
      if (val > 15) {{
        inputEl.value = "15.00";
      }} else if (val < 0) {{
        inputEl.value = "0.00";
      }}
    }}

    function aplicarValorUnico() {{
      const errBox = document.getElementById("errorBox");
      const okBox = document.getElementById("okBox");
      okBox.innerText = "";
      let p = parseInt(document.getElementById("precioUnico").value, 10);
      let au = parseInt(document.getElementById("auUnico").value, 10);
      if (isNaN(p) || p < 0 || isNaN(au) || au < 1) {{
        errBox.innerText = "Indica un precio entero (>= 0) y un AU único entre 1 y " + MAX_AU + ".";
        return;
      }}
      if (au > MAX_AU) {{
        au = MAX_AU;
        document.getElementById("auUnico").value = String(MAX_AU);
      }}
      errBox.innerText = "";
      document.querySelectorAll("td[data-disponible='1'] .inp-precio").forEach(el => el.value = String(p));
      document.querySelectorAll("td[data-disponible='1'] .inp-au").forEach(el => el.value = String(au));
    }}

    function exportarJugada() {{
      const errBox = document.getElementById("errorBox");
      const okBox = document.getElementById("okBox");
      errBox.innerText = "";
      okBox.innerText = "";
      const seatRaw = parseFloat(document.getElementById("seatPrice").value);
      if (isNaN(seatRaw) || seatRaw < 0 || seatRaw > 15) {{
        errBox.innerText = "El precio de asiento debe estar entre 0,00 € y 15,00 €.";
        return;
      }}
      const seat = Math.min(15, Math.max(0, seatRaw));
      const entradas = [];

      for (const tr of document.querySelectorAll("tbody tr")) {{
        const horario = tr.getAttribute("data-horario");
        const slot = tr.getAttribute("data-slot");
        const tds = Array.from(tr.querySelectorAll("td"));
        for (let idx = 0; idx < tds.length; idx++) {{
          const td = tds[idx];
          if (td.getAttribute("data-disponible") !== "1") continue;
          const precio = parseInt(td.querySelector(".inp-precio").value, 10);
          const au = parseInt(td.querySelector(".inp-au").value, 10);
          if (isNaN(precio) || precio < 0) {{
            errBox.innerText = `Revisa precio en ${{horario}} (día ${{idx + 1}}): debe ser un entero >= 0.`;
            return;
          }}
          if (isNaN(au) || au < 1 || au > MAX_AU) {{
            errBox.innerText = `Revisa AU en ${{horario}} (día ${{idx + 1}}): debe estar entre 1 y ${{MAX_AU}}.`;
            return;
          }}
          entradas.push({{ horario, slot, dia_idx: idx, precio, au }});
        }}
      }}

      const payload = JSON.stringify({{
        operador: "{op_code}",
        turno: {numero_turno},
        precio_asiento: seat,
        entradas
      }}, null, 2);
      const blob = new Blob([payload], {{ type: "application/json" }});
      const a = document.createElement("a");
      a.href = URL.createObjectURL(blob);
      a.download = "jugada_{op_code}.json";
      a.click();
      okBox.innerText = `Exportada jugada_{op_code}.json para el Turno {numero_turno} (${{entradas.length}} franjas).`;
    }}
  </script>
{pie_html_estatico()}
</body>
</html>"""

    def generar_html_cierre_final(self, operador_humano: Operador, total_turnos: int, historial: list[dict], cierre) -> str:
        filas_ranking = []
        for op in Operador:
            d = cierre.detalle_por_operador[op]
            op_c = op.value
            c_bg = COLORES_OPERADOR.get(op_c, "#334155")
            c_txt = TEXTO_SOBRE_COLOR.get(op_c, "#ffffff")
            destacado = " style='background:#f0fdf4;font-weight:700;'" if op == operador_humano else ""
            etiqueta = f"<span style='background:{c_bg};color:{c_txt};padding:2px 8px;border-radius:4px;'>{op_c} (TÚ)</span>" if op == operador_humano else f"<span style='background:{c_bg};color:{c_txt};padding:2px 8px;border-radius:4px;'>{op_c}</span>"
            filas_ranking.append(
                f"<tr{destacado}>"
                f"<td>{etiqueta}</td>"
                f"<td>{d.asientos_totales}</td>"
                f"<td>{_fmt_eur(d.rev_actual_total)}</td>"
                f"<td>{_fmt_eur(d.coste_total)}</td>"
                f"<td>{_fmt_eur(d.beneficio_neto)}</td>"
                f"</tr>"
            )

        filas_turnos = []
        for item in historial:
            t_num = item["turno"]
            for op_code, datos in item["operadores"].items():
                c_bg = COLORES_OPERADOR.get(op_code, "#334155")
                c_txt = TEXTO_SOBRE_COLOR.get(op_code, "#ffffff")
                filas_turnos.append(
                    f"<tr>"
                    f"<td>Turno {t_num}</td>"
                    f"<td><span style='background:{c_bg};color:{c_txt};padding:2px 8px;border-radius:4px;'>{op_code}</span></td>"
                    f"<td>{datos['asientos']}</td>"
                    f"<td>{_fmt_eur(datos['ingresos'])}</td>"
                    f"<td>{_fmt_eur(datos['costes'])}</td>"
                    f"<td>{_fmt_eur(datos['beneficio'])}</td>"
                    f"</tr>"
                )

        return f"""<!DOCTYPE html>
<html lang="es">
<head>
  <meta charset="utf-8" />
  <title>RevMan UX — Cierre Final ({total_turnos} Turnos)</title>
  <style>
    body {{ font-family: system-ui, -apple-system, sans-serif; margin: 24px; color: #0f172a; }}
    .banner {{ background: #0f172a; color: #fff; padding: 16px 20px; border-radius: 8px; margin-bottom: 16px; }}
    table {{ border-collapse: collapse; width: 100%; font-size: 13px; margin-bottom: 20px; }}
    th, td {{ border: 1px solid #cbd5e1; padding: 8px; text-align: center; }}
    th {{ background: #1e293b; color: #fff; }}
  </style>
</head>
<body>
  <div class="banner">
    <h2 style="margin:0 0 6px 0;">Cierre Final de Partida — {total_turnos} Turnos Completados</h2>
    <div>Líder en Ingresos: <b>{cierre.ganador_rev_actual.value} ({_fmt_eur(cierre.max_rev_actual_total)})</b> | Líder en Beneficio Neto: <b>{cierre.ganador_beneficio.value} ({_fmt_eur(cierre.max_beneficio_neto)})</b></div>
  </div>

  <h3>Clasificación Final Acumulada</h3>
  <table>
    <thead><tr><th>Compañía</th><th>Asientos Totales</th><th>Ingresos Totales</th><th>Costes Totales</th><th>Beneficio Neto</th></tr></thead>
    <tbody>{''.join(filas_ranking)}</tbody>
  </table>

  <h3>Desglose Completo por Turno y Compañía</h3>
  <table>
    <thead><tr><th>Turno</th><th>Compañía</th><th>Asientos</th><th>Ingresos</th><th>Costes</th><th>Beneficio</th></tr></thead>
    <tbody>{''.join(filas_turnos)}</tbody>
  </table>
{pie_html_estatico()}
</body>
</html>"""

    def guardar_html(self, ruta: Path, contenido: str) -> Path:
        ruta.parent.mkdir(parents=True, exist_ok=True)
        ruta.write_text(contenido, encoding="utf-8")
        return ruta