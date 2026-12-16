# Idea original: Francesc Paloma · Edición y desarrollo: Javier Subirats
# Licencia: CC BY-NC-ND 4.0 (https://creativecommons.org/licenses/by-nc-nd/4.0/)
"""Créditos y licencia que se muestran en todas las pantallas (pie de página en gris claro)."""
from __future__ import annotations

AUTOR_IDEA = "Francesc Paloma"
AUTOR_EDICION = "Javier Subirats"
LICENCIA_NOMBRE = "CC BY-NC-ND 4.0"
LICENCIA_URL = "https://creativecommons.org/licenses/by-nc-nd/4.0/"
COLOR_PIE = "#b8b8b8"


def linea_texto() -> str:
    """Línea de créditos en texto plano (informes descargables, etc.)."""
    return f"Idea original de {AUTOR_IDEA} · Versión editada por {AUTOR_EDICION} · {LICENCIA_NOMBRE} ({LICENCIA_URL})"


def _contenido_html() -> str:
    return (
        f"Idea original de {AUTOR_IDEA} · Versión editada por {AUTOR_EDICION} · "
        f'<a href="{LICENCIA_URL}" target="_blank" rel="noopener noreferrer" '
        f'style="color:{COLOR_PIE};text-decoration:underline;">{LICENCIA_NOMBRE}</a>'
    )


def pie_html_streamlit() -> str:
    """Pie fijo en la parte inferior de cada pantalla de Streamlit."""
    return f"""
    <style>
      .block-container {{ padding-bottom: 3.4rem !important; }}
      .rm-pie {{
        position: fixed; left: 0; right: 0; bottom: 0; z-index: 999;
        text-align: center; font-size: 12px; line-height: 1.2; padding: 6px 10px;
        color: {COLOR_PIE}; background: transparent; pointer-events: none;
      }}
      .rm-pie a {{ pointer-events: auto; }}
    </style>
    <div class="rm-pie">{_contenido_html()}</div>
    """


def pie_html_estatico() -> str:
    """Pie para las páginas HTML independientes del modo local."""
    return (
        f'<div style="text-align:center;font-size:12px;color:{COLOR_PIE};margin:28px 0 10px 0;">'
        f"{_contenido_html()}</div>"
    )
