# Idea original: Francesc Paloma · Edición y desarrollo: Javier Subirats
# Licencia: CC BY-NC-ND 4.0 (https://creativecommons.org/licenses/by-nc-nd/4.0/)
"""Guías de RevMan Red (Game Master y analistas)."""
from __future__ import annotations

from engine.formato import num

def reglas_md(red=None) -> str:
    """Reglas de la red; con ``red`` se describen sus rutas, alianzas y conectantes reales."""
    if red is None:
        rutas = ("- **Rutas:** PAR-MAD (1.200 km, 180 plazas, 17 vuelos/semana por aerolínea: UX, FR, U2, VY) y MAD-EZE "
                 "(10.050 km, 299 plazas, 1 vuelo nocturno diario: UX, IB, SL, AR).")
        mercados = "- **Tres mercados (OD)** con demanda independiente y su propio precio y AU: PAR-MAD, MAD-EZE y PAR-EZE vía MAD (conectante)."
        alianzas = "- **Alianzas:** UX-UX, VY-IB, FR-SL y U2-AR. Cada alianza tiene tres analistas, uno por OD. El resultado de la alianza es la suma de ingresos menos costes."
    else:
        def desc(rid):
            r = red.red.ruta(rid)
            return (f"{rid} ({num(r.distancia_km)} km, {r.plazas} plazas, {r.n_vuelos} vuelos/semana por aerolínea: "
                    f"{', '.join(red.red.aerolineas_de_ruta(rid))})")

        rutas = "- **Rutas cortas:** " + "; ".join(desc(r) for r in red.cortos) + ".\n- **Rutas de largo radio:** " + "; ".join(desc(r) for r in red.largos) + "."
        con = "; ".join(f"{o} ({rs} + {rl})" for o, (rs, rl) in red.conectores.items())
        mercados = (f"- **{len(red.ods)} mercados (OD)** con demanda independiente y su propio precio y AU. "
                    f"Conectantes vía MAD: {con}.")
        alianzas = (f"- **Alianzas:** {', '.join(a.nombre for a in red.red.alianzas)}. Cada alianza tiene {len(red.ods)} analistas, "
                    "uno por OD. El resultado de la alianza es la suma de ingresos menos costes.")
    return f"""\
## Cómo funciona la red
{rutas}
{mercados}
{alianzas}
- **Conectante:** cada pasajero ocupa una plaza del tramo corto y otra del largo. Por la tarde no hay conexión con la salida nocturna, así que esas casillas no se deciden. La disposición a pagar de la mañana es menor que la del mediodía.
- **Asignación de plazas:** en cada vuelo, la demanda captada se asigna **del precio más barato al más caro**, respetando la capacidad. Un precio bajo en un conectante o en un tramo seco compite con tus compañeros de alianza por las mismas plazas.
- **AU:** son los asientos que autorizas a vender a ese precio. No puedes poner más AU que plazas libres; si un vuelo se llena, ya no admite AU.
- **Vuelo completo de la competencia:** su casilla desaparece del precio medio de la competencia en T-1; si todos están llenos verás «completo».
- **Costes:** se cargan el día de la salida, es decir, al cerrar la partida. Durante el juego solo se acumulan ingresos.
- **Clasificación:** los analistas solo la ven al final. El Game Master ve una clasificación provisional con costes estimados.
- **Premios intermedios (solo reconocimiento):** mejor aerolínea de cada ruta, mejor RASK relativo, mejor gestor de capacidad (menos ingreso desplazado en largos y conectantes; desempate por ingresos relativos a su mercado) y mejor OD conectante (mayor yield relativo con volumen mínimo).
"""


REGLAS = reglas_md()


def instrucciones_gm_md(total_turnos: int = 10, red=None) -> str:
    return f"""# Guía del Game Master · RevMan Red

La partida dura **{total_turnos} turnos**. Cada turno cada analista envía precios y AU.

## Antes de empezar
1. Entra con el rol *Game Master* y el PIN (variable `REVMAN_GM_PIN` o el generado).
2. Reparte los PIN de cada analista (expander «Claves de acceso»).
3. Decide si los analistas pueden ver la ocupación acumulada de los vuelos punto a punto de su alianza (expander «Opciones»).

## Cada turno
1. Mira el cronómetro y la tabla de jugadas recibidas.
2. Pulsa **Ejecutar turno** cuando estén todas, o marca «Completar con IA» para rellenar las pendientes.
3. Si hace falta, **Reiniciar cronómetro del turno** vuelve a poner a cero el tiempo del turno.
4. Para simular una **crisis o un crecimiento**, abre «Demanda por mercado (crisis / crecimiento)» y cambia el % de cada mercado (100 % = normal; 70 % = crisis; 120 % = crecimiento) o aplica el mismo % a todos. Se aplica desde el turno que vas a ejecutar y queda registrado.

## Qué ve cada uno
- Los analistas ven su T-1: su precio, pick-up, ocupación acumulada y el precio de cada competidor. El ingreso desplazado solo aparece en el resumen final. No ven la clasificación.
- Tú ves además la clasificación provisional con costes estimados.

{reglas_md(red)}
## Al terminar
Aparecen los resultados, los premios y los informes de texto (por analista, por alianza y del Game Master). Descarga una copia JSON si quieres reanudar otro día.
"""


def instrucciones_analista_md(alianza: str, od_nombre: str, total_turnos: int = 10, red=None) -> str:
    return f"""# Guía del analista · {alianza} · {od_nombre}

Gestionas el precio y los AU de **{od_nombre}** para tu alianza durante **{total_turnos} turnos**.

## Qué haces en cada turno
1. Mira los datos del turno anterior (T-1) y la evolución de precios.
2. Edita las dos matrices: precio (€) y AU por franja y día. Las casillas sin vuelo no se pueden editar.
3. Puedes rellenar toda la matriz de golpe (precio y AU, solo precio o solo AU) y luego afinar casilla a casilla.
4. Pulsa **Enviar jugada**. Puedes cambiarla hasta que el Game Master ejecute el turno.

## Ideas de partida
- Los precios suelen subir a medida que se acerca la salida; un precio plano deja dinero sobre la mesa.
- Si un vuelo se llena, estás rechazando demanda que habría pagado más: protege plazas.
- Coordina con tus compañeros de alianza: compartís plazas.

{reglas_md(red)}"""
