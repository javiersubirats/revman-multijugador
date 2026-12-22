# Idea original: Francesc Paloma · Edición y desarrollo: Javier Subirats
# Licencia: CC BY-NC-ND 4.0 (https://creativecommons.org/licenses/by-nc-nd/4.0/)
"""Identidad visual de cada aerolínea: colores corporativos aproximados y cola (tail fin) en SVG.

Si hay una imagen en ``assets/colas/`` (UX.png, FR.png, ...) se usa la cola real; si no, una cola
estilizada propia como alternativa. Los colores corresponden a los de las colas reales.
"""
from __future__ import annotations

import base64
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path


@dataclass(frozen=True)
class TemaAerolinea:
    codigo: str
    nombre: str
    primario: str      # color de marca principal (botones, cabeceras)
    secundario: str    # color de acento
    texto_sobre_primario: str
    fondo_suave: str   # fondo de celdas / avisos
    borde_suave: str
    oscuro: str        # texto de títulos


TEMAS: dict[str, TemaAerolinea] = {
    # Air Europa: azul marino + azul cielo
    "UX": TemaAerolinea("UX", "Air Europa", "#365295", "#627AB4", "#FFFFFF", "#EDF1F9", "#A9B8DC", "#223F84"),
    # Ryanair: azul real + amarillo
    "FR": TemaAerolinea("FR", "Ryanair", "#0F2757", "#EECB22", "#FFFFFF", "#EEF1F8", "#A7B3D0", "#0F2757"),
    # easyJet: naranja + gris carbón
    "U2": TemaAerolinea("U2", "easyJet", "#F06B11", "#333333", "#FFFFFF", "#FFF3EA", "#FFC299", "#7A3000"),
    # Vueling: amarillo + gris
    "VY": TemaAerolinea("VY", "Vueling", "#FFCC00", "#535253", "#2B2B2B", "#FFFBE6", "#FFE680", "#535253"),
    # Largo radio de la red (colores orientativos, ajustables)
    "IB": TemaAerolinea("IB", "Iberia", "#D7192D", "#F1B434", "#FFFFFF", "#FDEEF0", "#F0A3AB", "#8E0F1D"),
    "SL": TemaAerolinea("SL", "Level", "#E4003A", "#2B2B2B", "#FFFFFF", "#FDEBF0", "#F4A0B8", "#8C0024"),
    "AR": TemaAerolinea("AR", "Aerolíneas Argentinas", "#0A6BB0", "#7FC4EE", "#FFFFFF", "#E8F3FB", "#9CCBEA", "#064C7E"),
}

PERFIL_TEXTO = {
    "UX": "Aerolínea de servicio completo: gana en negocio, pero su estructura de costes exige yield alto.",
    "FR": "Ultra low cost: costes mínimos, domina el ocio sensible al precio; poca tracción en negocio.",
    "U2": "Low cost de red con producto intermedio: equilibrio entre ocio y negocio, márgenes ajustados.",
    "VY": "Low cost con identidad propia: buen equilibrio coste/producto y tracción en negocio de corta distancia.",
}


# Color con buen contraste para gráficos de líneas/barras: Air Europa (azul medio), Ryanair (azul marino),
# easyJet (naranja) y Vueling (gris de su librea), para poder distinguir las cuatro líneas.
COLOR_GRAFICO = {"UX": "#6D8FD9", "FR": "#0F2757", "U2": "#F06B11", "VY": "#8A8A8A", "IB": "#D7192D", "SL": "#E4003A", "AR": "#0A6BB0"}

# Carpeta para las colas oficiales (ver assets/colas/README.md)
DIR_COLAS = Path(__file__).resolve().parents[1] / "assets" / "colas"
_MIME = {".svg": "image/svg+xml", ".png": "image/png", ".webp": "image/webp", ".jpg": "image/jpeg", ".jpeg": "image/jpeg"}


def tema(op_code: str) -> TemaAerolinea:
    return TEMAS[str(op_code)]


def svg_cola(op_code: str, ancho: int = 64) -> str:
    """Cola de avión estilizada con la librea (colores y motivo) de la compañía."""
    t = tema(op_code)
    alto = int(ancho * 1.25)
    # Silueta de deriva vertical (fin) y motivo propio de cada compañía
    fin = "M8 98 L8 94 L34 8 Q36 4 40 4 L52 4 Q56 4 55 9 L40 98 Z"
    motivos = {
        # UX: gran trazo curvo celeste
        "UX": f'<path d="M8 80 Q30 62 50 22 L56 22 Q40 66 8 92 Z" fill="{t.secundario}"/>',
        # FR: sol amarillo sobre fondo azul
        "FR": f'<circle cx="34" cy="44" r="11" fill="{t.secundario}"/>',
        # U2: franja blanca diagonal
        "U2": '<path d="M12 70 L48 14 L54 14 L18 78 Z" fill="#FFFFFF" opacity="0.95"/>',
        # VY: banda gris inferior
        "VY": f'<path d="M8 74 L30 74 L25 98 L8 98 Z" fill="{t.secundario}"/>',
    }
    return (
        f'<svg xmlns="http://www.w3.org/2000/svg" width="{ancho}" height="{alto}" viewBox="0 0 64 104" '
        f'role="img" aria-label="Cola {t.nombre}">'
        f'<defs><clipPath id="cola_{t.codigo}"><path d="{fin}"/></clipPath></defs>'
        f'<path d="{fin}" fill="{t.primario}"/>'
        f'<g clip-path="url(#cola_{t.codigo})">{motivos.get(op_code, '')}</g>'
        f'<rect x="2" y="98" width="52" height="3" rx="1.5" fill="{t.secundario}" opacity="0.55"/>'
        f"</svg>"
    )


@lru_cache(maxsize=16)
def _datauri(ruta: str, mtime: float) -> str:
    p = Path(ruta)
    return f"data:{_MIME[p.suffix.lower()]};base64," + base64.b64encode(p.read_bytes()).decode("ascii")


def archivo_cola(op_code: str) -> Path | None:
    """Imagen oficial de la cola si existe en ``assets/colas/`` (UX.svg, FR.png, ...)."""
    for ext in (".svg", ".png", ".webp", ".jpg", ".jpeg"):
        p = DIR_COLAS / f"{op_code}{ext}"
        if p.is_file():
            return p
    return None


def cola_html(op_code: str, ancho: int = 54) -> str:
    """Cola oficial (si hay imagen en assets/colas/) o, si no, la cola estilizada propia."""
    p = archivo_cola(op_code)
    if p is None:
        return svg_cola(op_code, ancho)
    uri = _datauri(str(p), p.stat().st_mtime)
    alto = int(ancho * 0.95)  # las colas reales son apaisadas (≈1,3:1)
    return (
        f'<img src="{uri}" alt="Cola {tema(op_code).nombre}" '
        f'style="height:{alto}px;width:auto;display:block;">'
    )


def chip_html(op_code: str, texto: str = "", ancho_cola: int = 34) -> str:
    """Etiqueta con los colores de la compañía y su cola (para la vista del Game Master)."""
    t = tema(op_code)
    extra = f' <span style="font-weight:500;opacity:.92;">{texto}</span>' if texto else ""
    return (
        f'<div style="display:flex;align-items:center;gap:8px;background:{t.primario};color:{t.texto_sobre_primario};'
        f'border-bottom:3px solid {t.secundario};border-radius:10px;padding:5px 10px;font-weight:800;">'
        f'<span style="background:rgba(255,255,255,.92);border-radius:7px;padding:3px 6px 3px 6px;line-height:0;">'
        f'{cola_html(op_code, ancho_cola)}</span>'
        f'<span>{t.nombre} · {t.codigo}{extra}</span></div>'
    )


def cabecera_html(op_code: str, titulo: str, subtitulo: str = "") -> str:
    t = tema(op_code)
    sub = f'<div style="font-size:13px;opacity:.9;margin-top:2px;">{subtitulo}</div>' if subtitulo else ""
    return f"""
    <div class="rm-banner">
      <div class="rm-banner-tail">{cola_html(op_code, 54)}</div>
      <div>
        <div class="rm-banner-kicker">{t.nombre} · {t.codigo}</div>
        <div class="rm-banner-title">{titulo}</div>
        {sub}
      </div>
    </div>
    """


def css_tema(op_code: str) -> str:
    """CSS que recolorea la interfaz de Streamlit con la identidad de la compañía."""
    t = tema(op_code)
    return f"""
    <style>
      :root {{
        --rm-primary: {t.primario};
        --rm-accent: {t.secundario};
        --rm-on-primary: {t.texto_sobre_primario};
        --rm-soft: {t.fondo_suave};
        --rm-border: {t.borde_suave};
        --rm-dark: {t.oscuro};
      }}
      .rm-banner {{
        display:flex; align-items:center; gap:16px;
        background: var(--rm-primary);
        color: var(--rm-on-primary); padding: 12px 20px; border-radius: 14px; margin-bottom: 14px;
        border-bottom: 4px solid var(--rm-accent);
      }}
      .rm-banner-tail {{ background: rgba(255,255,255,.92); border-radius: 12px; padding: 7px 9px 7px 9px; line-height:0; }}
      .rm-banner-kicker {{ font-size: 12px; letter-spacing: .12em; text-transform: uppercase; opacity:.85; font-weight:700; }}
      .rm-banner-title {{ font-size: 24px; font-weight: 800; line-height: 1.15; }}
      .rm-card {{ background: var(--rm-soft); border: 1px solid var(--rm-border); border-left: 5px solid var(--rm-primary);
                  border-radius: 10px; padding: 12px 16px; margin: 8px 0 12px 0; color:#1f2937; }}
      .rm-card h4 {{ margin: 0 0 6px 0; color: var(--rm-dark); }}
      .rm-card ul {{ margin: 4px 0 4px 18px; padding: 0; }}
      .rm-tag {{ display:inline-block; background: var(--rm-primary); color: var(--rm-on-primary);
                 border-radius: 999px; padding: 2px 10px; font-size: 12px; font-weight: 700; margin-right: 6px; }}
      /* Botones principales y de formulario */
      .stButton > button[kind="primary"], .stFormSubmitButton > button, .stDownloadButton > button[kind="primary"] {{
        background: var(--rm-primary) !important; color: var(--rm-on-primary) !important;
        border: 2px solid var(--rm-accent) !important; font-weight: 700;
      }}
      .stButton > button[kind="primary"]:hover, .stFormSubmitButton > button:hover {{
        filter: brightness(1.08); border-color: var(--rm-primary) !important;
      }}
      /* Pestañas, enlaces y cabeceras */
      button[data-baseweb="tab"][aria-selected="true"] {{ color: var(--rm-dark) !important; }}
      div[data-baseweb="tab-highlight"] {{ background-color: var(--rm-accent) !important; height: 3px; }}
      [data-testid="stExpander"] summary {{ border-left: 4px solid var(--rm-primary); }}
      h1, h2, h3 {{ color: var(--rm-dark); }}
      [data-testid="stMetricValue"] {{ color: var(--rm-dark); }}
      div[data-testid="stSidebar"] {{ border-right: 4px solid var(--rm-primary); }}
    </style>
    """


def css_matriz_jugada() -> str:
    """Estilos de la pantalla de decisión del jugador.

    * Matriz: las etiquetas de la columna izquierda y las casillas «No opera» son campos de texto desactivados del mismo
      tipo que los numéricos (misma altura por construcción). Se les da un aspecto neutro y legible: texto oscuro sobre el
      fondo por defecto, con una marca de color de la compañía en el borde izquierdo.
    * Paneles: la columna de datos T-1 y la de decisión se desplazan por separado (solo en pantallas anchas).
    """
    return """
    <style>
      .block-container { padding-top: 2.4rem !important; }
      .rm-banner { padding: 8px 16px !important; margin-bottom: 8px !important; }
      .st-key-matriz_jugada [data-testid="stVerticalBlock"] { gap: .35rem; }
      .st-key-matriz_jugada [data-testid="stHorizontalBlock"] { gap: .4rem; }
      .st-key-matriz_jugada [data-testid="stWidgetLabel"] p { font-size: .76rem; font-weight: 700; white-space: nowrap; margin-bottom: 0; }
      .st-key-matriz_jugada input { text-align: center; font-weight: 700; }

      /* Campos desactivados (etiquetas y «No opera»): siempre legibles */
      .st-key-matriz_jugada [class*="st-key-lbl"] input,
      .st-key-matriz_jugada [class*="st-key-blq"] input {
        opacity: 1 !important; -webkit-text-fill-color: #1e293b !important; color: #1e293b !important;
        font-weight: 800; font-size: .74rem; padding-left: .15rem !important; padding-right: .15rem !important;
        text-overflow: clip; cursor: default;
      }
      .st-key-matriz_jugada [class*="st-key-lbl"] [data-testid="stWidgetLabel"],
      .st-key-matriz_jugada [class*="st-key-blq"] [data-testid="stWidgetLabel"],
      .st-key-matriz_jugada [class*="st-key-blq"] [data-testid="stWidgetLabel"] * { opacity: 1 !important; color: #1e293b !important; }
      .st-key-matriz_jugada [class*="st-key-lbl"] div:has(> input) { box-shadow: inset 5px 0 0 var(--rm-primary); background: var(--rm-soft) !important; }
      .st-key-matriz_jugada [class*="st-key-blq"] div:has(> input) { background: #cbd5e1 !important; }
      .st-key-matriz_jugada [class*="st-key-blq"] input { -webkit-text-fill-color: #475569 !important; color: #475569 !important; font-size: .6rem !important; }

      .rm-franja { border-radius: 8px; font-weight: 800; font-size: .85rem; padding: 4px 12px; margin: .45rem 0 .1rem 0;
                   background: var(--rm-primary); color: var(--rm-on-primary); }

      /* Paneles con desplazamiento independiente. Streamlit aplica la clase st-key-* al propio bloque (o a un contenedor
         exterior, según la versión) y ya lo hace desplazable con height=700; aquí se adapta a la altura de la ventana. */
      div.st-key-panel_t1, div.st-key-panel_jugada,
      div.st-key-panel_t1 > [data-testid="stVerticalBlock"], div.st-key-panel_jugada > [data-testid="stVerticalBlock"] {
        flex: 0 0 auto !important; height: calc(100vh - 100px) !important; max-height: none !important; min-height: 460px !important; overflow-y: auto !important;
      }
      div.st-key-panel_t1, div.st-key-panel_t1 > [data-testid="stVerticalBlock"] { border-right: 1px solid #e2e8f0; padding-right: 12px; }
      div.st-key-panel_jugada, div.st-key-panel_jugada > [data-testid="stVerticalBlock"] { padding-right: 6px; }
      @media (max-width: 1150px) {
        div[data-testid="stHorizontalBlock"]:has(.st-key-panel_t1) { flex-direction: column !important; }
        div[data-testid="stHorizontalBlock"]:has(.st-key-panel_t1) > div[data-testid="stColumn"] { width: 100% !important; flex: 1 1 100% !important; min-width: 100% !important; }
        div.st-key-panel_t1, div.st-key-panel_jugada,
        div.st-key-panel_t1 > [data-testid="stVerticalBlock"], div.st-key-panel_jugada > [data-testid="stVerticalBlock"] {
          flex: 0 0 auto !important; height: auto !important; min-height: 0 !important; overflow: visible !important; border-right: 0; padding-right: 0;
        }
      }
    </style>
    """
