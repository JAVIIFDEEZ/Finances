---
status: aceptado
date: 2026-12-15
decision-makers: Javier Fernández
---

# Valoración *point-in-time*: el precio de cada sesión contra lo ya publicado

## Contexto y problema

La ficha de una acción ya enseña sus cuentas
([ADR-0082](0082-point-in-time-financial-statements.md)), pero no lo que el mercado pagaba
por ellas: ni el PER, ni el EV/EBITDA, ni la rentabilidad por flujo de caja, ni si hoy es cara
o barata frente a su propia historia. Calcularlo exige dos cosas que no teníamos:

* **Qué se sabía cada día.** El PER del 1 de marzo de 2024 no puede usar el beneficio de 2023
  si aún no se había publicado. Los múltiplos trimestrales que sirve Yahoo están fechados al
  cierre del trimestre, no al día en que se conoció la cifra, y cubren pocos puntos.
* **Las acciones en la unidad del precio.** Yahoo ajusta sus precios por *splits*; las acciones
  del balance son las de su fecha. Tras un 7:1, multiplicar un precio ajustado por las acciones
  de antes del *split* da una capitalización siete veces menor. Con el beneficio por acción
  pasa lo mismo: un *split* se lee como una caída del 85 %.

## Factores de decisión

* Nunca usar una cifra antes de que fuera pública; ante la duda, tarde.
* Nada inventado: una partida que falta deja su múltiplo vacío, nunca en cero.
* Un múltiplo con denominador no positivo (pérdidas, patrimonio negativo) no existe: un PER
  negativo ordenaría a la empresa como la más barata.
* El mismo cálculo con precios ajustados o sin ajustar.

## Opciones consideradas

* **Los múltiplos de Yahoo** (`quarterlyPeRatio`…): fechados al cierre del trimestre, sin
  fecha de publicación y vacíos para muchas acciones europeas. Rechazada.
* **Precio sin ajustar por acciones del balance, sin *splits*:** correcto solo si el
  proveedor da precios sin ajustar, que Yahoo no da. Rechazada.
* **Leer los *splits* y calcularlo nosotros** (elegida).

## Decisión

* **Los *splits*, en el puerto de fundamentales.** `FundamentalsProvider.fetch_splits(symbol)`
  devuelve `ShareSplits`: acciones nuevas por cada antigua, por día ex (fechas sin zona,
  crecientes, razones finitas y positivas). Un contrasplit es una razón menor que uno, y una
  ampliación liberada (el *scrip* de SAN.MC, 66:65) también es un *split*. Sin *splits* es un
  registro vacío, no uno desconocido. Yahoo los da en los eventos de su gráfico
  (`range=max`, `interval=3mo`, `events=split`), con el día ex en la zona de su mercado; dos
  el mismo día se multiplican. `MarketDataService.get_splits` los recuerda 24 h, como las
  cuentas, y `tk.splits` es la fachada.
* **`ShareSplits.factor(after, through)`**: cuántas acciones fue cada una entre dos días (los
  *splits* con día ex posterior al primero y no posterior al segundo; todos, sin segundo día).
* **El beneficio por acción, comparable.** `fundamental_ratios(statements, splits)` cuenta las
  acciones de cada periodo como las de hoy. Sin *splits*, como hasta ahora: las presentadas.
* **`valuation(statements, prices, splits)`**, un múltiplo por vela (`MULTIPLES`, 11):
  capitalización, valor de empresa (capitalización + deuda − caja), PER y su inversa,
  precio/valor contable, precio/ventas, EV/EBITDA, EV/ventas, rentabilidad por flujo de caja
  libre, por dividendo y del accionista (dividendos más recompras).
  * Cada vela lee el último periodo publicado **antes** de su sesión: una presentación ese día
    pudo llegar tras el cierre. Si los periodos se publicaron desordenados, cuenta el de
    cierre más reciente entre los ya públicos.
  * Flujos en doce meses: el ejercicio, o cuatro trimestres consecutivos. Saldos, al cierre.
  * Las acciones se pasan a la unidad del precio: con precios ajustados por *splits*, todos
    los posteriores al cierre del periodo; sin ajustar, solo hasta el día de la vela. Unos
    precios ajustados también por dividendos no son lo que pagó el mercado y se rechazan.
  * Cuentas y precios han de ir en la misma divisa; si no, se rechaza (la conversión *as-of*
    queda pendiente).
  * Cada vela dice qué periodo leyó, cuándo se publicó y en qué se basa esa fecha.
* **Su lugar en su historia.** `Valuation.percentile(nombre, years=5)`: la fracción de velas
  de la ventana con un valor igual o menor que el último. Un 0,1 en el PER es más barato que
  nueve sesiones de cada diez.
* `tk.valuation(symbol, period="annual")` lee precios, cuentas y *splits* a la vez. Por
  defecto, ejercicios: los trimestres son más frescos, pero Yahoo deja huecos (los de
  Inditex) y un trimestre que falta deja vacíos los doce meses móviles.

### Consecuencias

* Bueno: un filtro o un *backtest* por valoración no ve beneficios futuros, y un *split* ya no
  cambia la capitalización ni el beneficio por acción.
* Bueno: el contrato de las fuentes de fundamentales comprueba también sus *splits*, con dos
  casetes reales (AAPL, cinco *splits*; SAN.MC, dos ampliaciones liberadas).
* Malo: la capitalización usa las acciones del último cierre publicado, no las de cada día;
  una recompra o una ampliación entre dos cierres se ve en el siguiente.
* Malo: Yahoo guarda unos cuatro ejercicios y cinco trimestres: la historia de los múltiplos
  empieza ahí, y el percentil de cinco años suele medirse sobre menos.
* Malo: las acciones que cotizan en una divisa distinta de la que reportan (algunos ADR) no
  tienen múltiplos hasta convertirlas *as-of* con `FxRates`. Resuelto en
  [ADR-0084](0084-valuation-across-currencies.md).
* Bueno: `GET /api/v1/market/valuation` publica cada sesión con el periodo que leyó, cuándo
  se hizo público y en qué se basa, y el percentil de la última en la ventana pedida (de uno
  a veinte años, contada hacia atrás desde la última sesión, no desde hoy); cada cifra tiene
  su nota de metodología. La pantalla de mercados la muestra en la tarjeta «Valoración» de
  cada acción, con su gráfico, su tabla y la lectura frente a su propia historia (zona barata:
  el quinto más barato de la ventana; zona cara: el más caro), que no es una predicción.
* Bueno: `GET /api/v1/market/fundamentals` cuenta el beneficio por acción en acciones de hoy
  cuando la fuente da los *splits* (`split_adjusted`).
