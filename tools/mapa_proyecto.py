"""Genera PROJECT_MAP.md: un índice compacto del proyecto (archivos, clases y funciones con su primera
línea de docstring). Permite a un agente 'lector' orientarse sin abrir los archivos completos.

Uso:  python tools/mapa_proyecto.py
"""
from __future__ import annotations

import ast
from pathlib import Path

RAIZ = Path(__file__).resolve().parents[1]
EXCLUIR = {".git", "__pycache__", ".pytest_cache", "salida_multijugador", "salida_local", ".venv", "tools"}


def _linea_doc(nodo: ast.AST) -> str:
    doc = ast.get_docstring(nodo) or ""
    return doc.strip().splitlines()[0][:110] if doc else ""


def _firma(f: ast.FunctionDef) -> str:
    args = [a.arg for a in f.args.args]
    return f"{f.name}({', '.join(args)})"


def mapa() -> str:
    out = ["# Mapa del proyecto (autogenerado: `python tools/mapa_proyecto.py`)", ""]
    for ruta in sorted(RAIZ.rglob("*.py")):
        if set(ruta.relative_to(RAIZ).parts) & EXCLUIR:
            continue
        rel = ruta.relative_to(RAIZ).as_posix()
        arbol = ast.parse(ruta.read_text(encoding="utf-8"))
        n = len(ruta.read_text(encoding="utf-8").splitlines())
        cab = _linea_doc(arbol)
        out.append(f"## `{rel}` ({n} líneas)" + (f" — {cab}" if cab else ""))
        for nodo in arbol.body:
            if isinstance(nodo, ast.FunctionDef):
                d = _linea_doc(nodo)
                out.append(f"- `{_firma(nodo)}` L{nodo.lineno}" + (f" — {d}" if d else ""))
            elif isinstance(nodo, ast.ClassDef):
                out.append(f"- clase `{nodo.name}` L{nodo.lineno}")
        out.append("")
    return "\n".join(out)


if __name__ == "__main__":
    (RAIZ / "PROJECT_MAP.md").write_text(mapa(), encoding="utf-8")
    print("PROJECT_MAP.md actualizado")
