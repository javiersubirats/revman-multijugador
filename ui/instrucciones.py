# Idea original: Francesc Paloma · Edición y desarrollo: Javier Subirats
# Licencia: CC BY-NC-ND 4.0 (https://creativecommons.org/licenses/by-nc-nd/4.0/)
"""Guías de uso del simulador (texto Markdown, sin dependencias de Streamlit).

* ``instrucciones_gm_md``: guía completa para el Game Master.
* ``instrucciones_jugador_md``: guía específica para los jugadores (con la parte del turno 1).
"""
from __future__ import annotations

from engine.demand import CAPACIDAD_MAXIMA, DEMANDA_BASE_DEFAULT
from ui.credits import linea_texto

NOMBRES = {"UX": "Air Europa", "FR": "Ryanair", "U2": "easyJet", "VY": "Vueling"}
CASK_EUR_ASIENTO = {"UX": 0.0770, "U2": 0.0695, "VY": 0.0590, "FR": 0.0415}
DISTANCIA_KM = 1200


def _coste_vuelo(op: str) -> float:
    return CASK_EUR_ASIENTO[op] * DISTANCIA_KM * CAPACIDAD_MAXIMA


def _tabla_costes() -> str:
    filas = ["| Compañía | Coste por vuelo | Ingreso/pasajero para cubrir costes (100 % ocupación) | (80 % ocupación) |", "|---|---|---|---|"]
    for op in ("UX", "U2", "VY", "FR"):
        c = _coste_vuelo(op)
        filas.append(
            f"| {NOMBRES[op]} ({op}) | {c:,.0f} € | {c / CAPACIDAD_MAXIMA:,.0f} € | {c / CAPACIDAD_MAXIMA / 0.8:,.0f} € |".replace(",", ".")
        )
    return "\n".join(filas)


# --------------------------------------------------------------------------- Game Master
def instrucciones_gm_md(total_turnos: int = 10, demanda_base: float = DEMANDA_BASE_DEFAULT) -> str:
    return f"""
# Guía completa del Game Master

## 1. Qué es este juego
Es un simulador de **Revenue Management** por turnos. Cuatro aerolíneas compiten por los mismos pasajeros en
una semana de vuelos: **Air Europa (UX)**, **Ryanair (FR)**, **easyJet (U2)** y **Vueling (VY)**. Cada jugador dirige
una compañía y, en cada turno, decide **a qué precio** vende y **cuántos asientos** deja abiertos. Al terminar
los {total_turnos} turnos gana quien obtiene el **mayor beneficio neto** (ingresos menos costes).

La idea que debe quedar clara al final: **vender barato y pronto llena el avión, pero deja sin plazas a los pasajeros
de negocio que reservan tarde y pagan mucho más**. Ganar exige segmentar precios, proteger inventario y subir el precio
a medida que se acerca la salida.

## 2. Antes de la clase (checklist)
1. **Define los PINs** en *Secrets* de Streamlit (`REVMAN_GM_PIN`, `REVMAN_PIN_UX`, `REVMAN_PIN_FR`, `REVMAN_PIN_U2`,
   `REVMAN_PIN_VY`). Si usas los PINs por defecto verás un aviso en rojo: cámbialos en *Configuración de sala*.
2. **Haz una partida de prueba** con las cuatro compañías en IA (marca *Controlado por IA* en cada una y ejecuta los turnos) y
   revisa los informes finales. Después **reinicia la partida**.
3. **Reparte los accesos:** la URL de la app, la compañía de cada jugador y su PIN.
4. Decide el **número de turnos** y la **demanda base** (ver apartado 7) y pulsa *Guardar configuración de sala*.
5. Si la clase se reparte en varios días, **descarga el backup** al terminar cada sesión (ver apartado 8).

## 3. El tablero: qué se está vendiendo
* Cada compañía opera **17 vuelos** a la semana en la misma ruta (unos {DISTANCIA_KM:,} km) con aviones de **{CAPACIDAD_MAXIMA} asientos**.
* Los vuelos forman una matriz de **3 franjas** (Mañana, Medio día, Tarde) × **7 días** (Lun–Dom) = 21 celdas, de las que
  4 están **bloqueadas** (no se opera): Medio día del martes y del miércoles, Tarde del sábado y Mañana del domingo.
* Cada **celda** es un vuelo con su propio precio y su propio límite de ventas.
* Cada **turno** representa una etapa del periodo de ventas anticipadas. Los pasajeros que compran en un turno se acumulan:
  un avión que se llena en el turno 3 ya no puede vender más en el resto.

## 4. Qué decide cada jugador en cada turno
| Decisión | Dónde | Reglas |
|---|---|---|
| **Precio** de cada celda | Matriz de 3×7 | Número entero ≥ 0 €. |
| **AU** de cada celda | Matriz de 3×7 | De 1 a {CAPACIDAD_MAXIMA}. Máximo de asientos que se pueden vender **en este turno** en ese vuelo. |
| **Precio de asiento** | Un único valor | De 0,00 a 15,00 € (pasos de 0,50). Ingreso auxiliar por pasajero que elige asiento. |

Hay un desplegable *Rellenar la matriz: precio y AU, solo precio o solo AU* para fijar de golpe un valor en todas las
casillas (precio y AU a la vez, solo el precio o solo el AU) y luego ajustar celda a celda. Cada jugador envía su jugada
**una sola vez** por turno.

## 5. Glosario de conceptos
* **AU (Authorization Unit):** límite de plazas que la compañía autoriza vender en ese vuelo durante el turno. Con AU bajo se
  guarda inventario para turnos posteriores; con AU alto se vende todo lo que pida el mercado.
* **Pick-up:** pasajeros captados en el turno en una celda.
* **Ocupación (LF, *load factor*):** asientos vendidos acumulados / {CAPACIDAD_MAXIMA}. Se muestra por celda y como media.
* **Rev. tiquet / Rev. total:** ingresos por billetes / ingresos por billetes más ancillaries (precio de asiento).
* **IM (ingreso medio):** ingreso total acumulado de la celda dividido por los pasajeros acumulados. Es el *yield* de la celda.
* **Yield:** ingreso medio por pasajero. **Ocupación × yield** determina los ingresos.
* **Ancillaries:** ingresos auxiliares. Aquí, el precio de asiento multiplicado por la proporción de pasajeros que lo elige (65 %).
* **CASK:** coste por asiento-kilómetro disponible. El coste de cada vuelo es CASK × {DISTANCIA_KM:,} km × {CAPACIDAD_MAXIMA} asientos y se paga
  **tanto si el avión va lleno como vacío**. El coste total de la partida se reparte a partes iguales entre los turnos.
* **Ocupación de equilibrio:** ocupación mínima para cubrir costes con el yield conseguido.
* **Curva de reservas:** cómo se reparte la demanda a lo largo de los turnos.
* **Segmentos:** *ocio* (muy sensible al precio, reserva pronto) y *negocio* (poco sensible, reserva tarde, valora la calidad).
* **Celdas pico / flojas:** las franjas y días con más demanda (por ejemplo, viernes por la tarde, lunes por la mañana) son menos
  sensibles al precio y reservan antes; las flojas son más elásticas.
* **Opción exterior:** alternativa de no volar (tren, coche, no viajar). Si todos suben los precios, el mercado total se contrae.

## 6. Cómo se calcula la demanda (para que sepas explicarlo)
1. Cada celda tiene una **demanda potencial** que depende de su peso (franja y día) y de la demanda base.
2. Se reparte entre **ocio (58 %)** y **negocio (42 %)**, cada uno con su curva de reservas: el ocio compra sobre todo en los
   primeros turnos y el negocio en los últimos.
3. Cada compañía tiene un **atractivo** en cada segmento: depende de su **calidad percibida** y de su **precio** (incluido el
   precio de asiento) frente al precio de referencia de la celda. El precio de referencia es más alto los viernes, los domingos
   y por la tarde, y para negocio es bastante mayor que para ocio.
4. La demanda captada por el mercado depende de la **opción exterior** y se reparte entre compañías según su atractivo.
5. Si una compañía llega a su **AU** o llena el avión, la demanda que no puede atender **solo se recupera en parte** en las demás;
   el resto se pierde.
6. Se añade un **ruido aleatorio** pequeño (±7 %), reproducible con la semilla de la partida.

Calidad percibida: UX es la más fuerte en negocio, FR la más débil en negocio pero competitiva en ocio; U2 y VY son intermedias.

## 7. Configuración de la sala
En el panel del Game Master, en el desplegable *Configuración de sala, PINs y operadores IA*:
* **Clave Game Master / PIN de cada compañía:** acceso de cada persona.
* **Total de turnos (1–30):** por defecto 10. Con menos turnos hay menos margen para reaccionar; con más, la partida dura más.
* **Demanda base por celda** (por defecto {demanda_base:,.0f}): controla la **escasez de mercado**. Con valores altos hay más demanda
  que plazas y los precios altos se toleran; con valores bajos sobran plazas y la guerra de precios es más dura.
  Recomendación: déjala en {DEMANDA_BASE_DEFAULT:,.0f} la primera vez.
* **Gráfica de precios medios visible para los jugadores** (interruptor en la fila de botones de arriba): muestra, al final del panel
  de datos T-1, la evolución del precio medio ofertado de las cuatro compañías. Por defecto está visible; apágala si quieres que los
  jugadores decidan sin ver la tendencia de la competencia. Se aplica al instante.
* **Controlado por IA (por compañía):** esa compañía juega sola. Útil si faltan jugadores o para pruebas.
* **Guardar configuración de sala:** aplica los cambios sin reiniciar el turno actual.
* **Reiniciar partida desde Turno 1:** borra el historial y empieza de cero con la configuración indicada.

Costes de cada compañía y rentabilidad mínima (referencia para valorar los resultados):

{_tabla_costes()}

Esto explica por qué FR puede ganar con precios bajos y UX necesita yields altos (negocio) para ser rentable.

## 8. Backup y restauración
Si usas un alojamiento gratuito, el disco puede reiniciarse si la app queda inactiva. En el desplegable *Backup y Restauración de Partida*:
* **Descargar backup de partida (.json):** guárdalo al terminar cada sesión (contiene el estado completo, incluidos los PINs).
* **Cargar archivo de backup** y **Restaurar partida desde archivo:** recupera la partida en el turno en que estaba.

## 9. Cómo conducir cada turno
1. **Estado de recepción:** ves qué compañías han enviado su jugada (o si son IA).
2. Espera a que lleguen todas. Si alguien se retrasa, puedes marcar **Completar operadores pendientes con IA si faltan**.
3. Si un jugador se equivocó al enviar, pulsa **Desbloquear [compañía]** para que pueda enviar otra jugada.
4. Pulsa **Ejecutar Turno N**. Se calcula la demanda, los ingresos y se avanza al turno siguiente.
5. Pide a los jugadores que pulsen **Actualizar estado**. Verán los resultados del turno anterior (T-1).
6. **Refrescar** actualiza tu panel sin ejecutar nada.

**Cronómetro:** en la parte superior de todas las pantallas (también la tuya) hay un cronómetro con el **tiempo del turno** y el
**tiempo total de la partida**. Se pone a cero al ejecutar cada turno. Con **⏱ Reiniciar cronómetro del turno** puedes
ponerlo a cero a mano (por ejemplo, tras una pausa); el tiempo total no se reinicia. Al terminar la partida se congela.

Tiempo orientativo: 5–8 minutos por turno (usa el cronómetro para marcar el ritmo). En el último turno, al ejecutarlo, la partida se cierra y se generan los informes.

## 10. Qué explicar a los jugadores antes de empezar
* El **objetivo**: mayor **beneficio neto** al final, no solo mayores ingresos ni mayor ocupación.
* Las **reglas de decisión**: precio entero ≥ 0 €, AU de 1 a {CAPACIDAD_MAXIMA}, precio de asiento de 0 a 15 €, un envío por turno.
* Los **conceptos**: AU, pick-up, ocupación, IM/yield, ancillaries (apartado 5).
* Que hay **dos tipos de cliente** y que reservan en momentos distintos.
* Qué ven y qué **no** ven: ven los precios de la competencia y sus propios resultados del **turno anterior**; los **costes y el beneficio**
  no se muestran hasta el final de la partida.
* Que habrá un **informe final** con aciertos, fallos y mejoras para cada uno.
* Cómo entrar: en la barra lateral, elegir su compañía en *Selecciona tu rol* e introducir su PIN en *PIN de acceso*.
* Evita dar pistas sobre la estrategia ganadora: se descubre jugando y se comenta en el debate final.

## 11. Informes finales
Al cerrarse el último turno:
* Cada jugador ve **su informe**: posición, qué ocurrió, aciertos, posibles fallos y puntos de mejora.
* Tú ves el **ranking**, el informe de cada jugador y los **errores comunes** para comentar en clase.
* **Descargar todos los informes (.md)** los guarda en un archivo.
* **Redactar con IA** (opcional, solo si hay clave configurada) pide a un modelo pequeño que mejore la redacción con una sola llamada
  para toda la sala.

Preguntas para el debate final: ¿Quién llenó los aviones demasiado pronto? ¿Quién subió el precio al final? ¿Qué diferencias hubo
entre celdas pico y flojas? ¿Por qué ganó (o perdió) la compañía de menor coste?

## 12. Problemas frecuentes
* **El jugador no entra (pide el PIN):** revisa el PIN en *Configuración de sala, PINs y operadores IA* y que haya elegido su compañía en *Selecciona tu rol*.
* **Un jugador no ve el turno nuevo:** debe pulsar *Actualizar estado*.
* **Jugada enviada por error:** usa *Desbloquear*.
* **La app se reinició y se perdió la partida:** restaura el último backup.
* **El turno no se ejecuta:** faltan jugadas; espera o marca *Completar operadores pendientes con IA*.

---
{linea_texto()}
""".strip()


# --------------------------------------------------------------------------- Jugadores
_PERFIL = {
    "UX": "Eres **Air Europa**: producto de servicio completo, el más valorado por el cliente de negocio. Tus costes son los más altos, "
          "así que necesitas yields elevados para ser rentable.",
    "FR": "Eres **Ryanair**: costes mínimos y un producto muy básico. Compites bien por precio en ocio; tienes poca tracción en negocio.",
    "U2": "Eres **easyJet**: low cost con producto intermedio. Equilibras ocio y negocio con márgenes ajustados.",
    "VY": "Eres **Vueling**: low cost con identidad propia, buen equilibrio entre coste y producto y buena tracción en negocio de corta distancia.",
}


def instrucciones_jugador_md(op_code: str, total_turnos: int = 10, turno1: bool = True) -> str:
    nombre = NOMBRES.get(op_code, op_code)
    parte_t1 = (
        f"""
## Tu primer turno: qué hacer ahora
1. **Lee esta guía** (son 3 minutos).
2. En la parte de abajo verás una **matriz de 3 franjas × 7 días**. Cada casilla es un vuelo de {nombre}.
3. Rellena el **precio** y el **AU** de cada casilla y el **precio de asiento**. Puedes usar *Rellenar la matriz* para fijar de
   golpe el precio y el AU, solo el precio o solo el AU de todas las casillas, y luego ajustar casilla a casilla.
4. Pulsa **Enviar jugada Turno 1**. Solo puedes enviar una vez; si te equivocas, avisa al Game Master.
5. Espera a que el Game Master **ejecute el turno** y pulsa **Actualizar estado**.

**En el turno 1 aún no hay datos:** no verás resultados ni precios de la competencia. Decide con tu criterio y piensa que el turno 1 es
**el inicio de una venta de {total_turnos} turnos**, no el único.
"""
        if turno1
        else ""
    )
    return f"""
# Cómo se juega · {nombre}

## Tu misión
{_PERFIL.get(op_code, "")}

Dirigirás tu compañía durante **{total_turnos} turnos**. Gana quien consiga el **mayor beneficio neto** al final
(ingresos menos costes). No basta con llenar los aviones: hay que llenarlos **al mejor precio posible**.
{parte_t1}
## Cómo funciona el juego
* Cada compañía opera **17 vuelos** semanales (3 franjas × 7 días, con 4 casillas bloqueadas que aparecen en gris), con
  aviones de **{CAPACIDAD_MAXIMA} asientos**. Cuatro compañías compiten por los mismos pasajeros.
* Cada turno es una **etapa de venta anticipada**. Los billetes que vendes se acumulan: un avión lleno ya no vende más.
* Hay **dos tipos de cliente**: *ocio* (muy sensible al precio, compra pronto) y *negocio* (paga más, compra tarde y valora la
  calidad). Los vuelos de lunes por la mañana o de viernes por la tarde atraen más demanda y menos sensible al precio.
* Si todas las compañías suben mucho los precios, parte de los clientes **renuncian a volar**: el mercado se encoge.
* Cada vuelo tiene un **coste fijo**: se paga vaya lleno o vacío. Los costes y el beneficio **no los verás hasta el final**.

## Qué decides en cada turno
| Decisión | Regla |
|---|---|
| **Precio** de cada casilla | Número entero, 0 € o más. |
| **AU** de cada casilla | De 1 a {CAPACIDAD_MAXIMA}: máximo de asientos que vendes **en este turno** en ese vuelo. |
| **Precio de asiento** | De 0,00 a 15,00 €: ingreso extra por pasajero que elige asiento. |

## Conceptos clave
* **AU:** tu límite de venta del turno. Un AU bajo guarda asientos para turnos futuros; uno alto vende todo lo que pida el mercado.
* **Pick-up:** pasajeros que has captado en el turno.
* **Ocupación:** asientos vendidos acumulados sobre {CAPACIDAD_MAXIMA}.
* **IM (ingreso medio):** lo que has ingresado de media por pasajero en esa casilla.
* **Rev. tiquet / Rev. total:** ingresos por billetes / por billetes y asientos.
* **Ancillaries:** ingresos extra (aquí, el precio de asiento).

## Qué esperar después de enviar
1. Tu jugada queda **bloqueada y enviada** al Game Master.
2. Cuando todas las compañías han enviado, el Game Master **ejecuta el turno**.
3. Pulsa **Actualizar estado**: pasas al siguiente turno y ves lo ocurrido en el turno anterior (**T-1**):
   * tus asientos, ingresos y ocupación acumulada;
   * los **precios de la competencia** en T-1;
   * tus tablas por casilla: precios, AU, pick-up, ocupación, IM e ingresos.

   Estos datos de T-1 aparecen **a la izquierda de tu pantalla** (con el pick-up y la ocupación arriba del todo) para que los
   tengas a la vista mientras decides en la matriz de la derecha. Si el Game Master lo permite, al final de ese panel verás una
   **gráfica con la evolución del precio medio de todas las compañías**. **Cada columna se desplaza por separado**: puedes bajar los
   datos de T-1 sin mover tu matriz, y al revés.
4. Con esa información decide el siguiente turno. Repite hasta el último turno.
5. Al terminar recibirás un **informe personal** con lo que ocurrió, tus posibles fallos y puntos de mejora, y verás el
   ranking final con costes y beneficios.

## Pistas de método (sin desvelar la solución)
* **Mira la competencia:** si eres mucho más barato o mucho más caro que los demás, pregúntate por qué.
* **No todas las casillas valen lo mismo:** ¿tiene sentido el mismo precio un martes a mediodía que un viernes por la tarde?
* **Piensa en el calendario de ventas:** ¿conviene vender todo al principio o dejar plazas para el final?
* **Si una casilla se llena pronto, quizá estabas demasiado barato.** Si se queda vacía, quizá estabas demasiado caro.
* Revisa tu **ocupación** y tu **IM** cada turno antes de decidir el siguiente.

---
{linea_texto()}
""".strip()


def resumen_turno1_md(op_code: str) -> str:
    """Resumen corto que se muestra siempre en la pantalla del turno 1."""
    return (
        "**Antes de jugar tu primer turno:** tu objetivo es el mayor **beneficio neto** al final de la partida. "
        f"En cada casilla fijas **precio** (entero ≥ 0 €) y **AU** (1–{CAPACIDAD_MAXIMA}), y un **precio de asiento** (0–15 €). "
        "Envías una vez, esperas a que el Game Master ejecute el turno y pulsas **Actualizar estado** para ver los resultados."
    )
