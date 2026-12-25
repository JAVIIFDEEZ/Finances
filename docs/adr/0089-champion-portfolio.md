---
status: aceptado
date: 2026-12-24
decision-makers: Javier Fernández
---

# La cartera de campeonas: estrategias de varios mercados juntas, juzgadas donde nadie buscó

## Contexto y problema

El Laboratorio busca estrategias mercado a mercado, y el registro (ADR-0087) guarda las que
pasan la puerta. El libro de una búsqueda (ADR-0079) ya junta las estrategias de **un**
mercado y mide su cartera en la reserva. Falta lo que hace una mesa institucional con lo que
ha encontrado: juntar las estrategias de **varios** mercados y ver si su cartera reduce el
riesgo de verdad, es decir, si sus rendimientos no se mueven a la vez.

CryptoWorld lo hace en `strategy_portfolio.py`: toma la campeona de cada activo, repite su
*backtest* sobre las 500 velas más recientes, pasa las curvas a rendimientos diarios, las
une por las fechas comunes y calcula correlaciones, la cartera equiponderada y los pesos de
la paridad de riesgo jerárquica (HRP). Tiene tres problemas:

* decide los pesos y mide la cartera sobre las mismas velas, que además incluyen las que
  eligieron cada estrategia, así que la cifra está halagada dos veces;
* cada curva pasa a rendimientos de día natural (UTC) antes de unirlas, y se cruzan las
  **fechas de los rendimientos**. El rendimiento de una criptomoneda en un sábado o un
  festivo de la bolsa se pierde, en vez de sumarse al de la sesión siguiente, así que las
  cifras de la cartera no son las de sus curvas;
* no distingue divisas ni dice qué supone de ellas.

## Factores de decisión

* **Decidir antes y medir después.** La cartera solo pudo formarse cuando terminó la última
  de sus búsquedas. Los pesos solo pueden usar lo que se sabía entonces; la cifra que cuenta
  es la de las sesiones posteriores.
* **No inventar datos ni perderlos.** Un mercado cerrado es un hueco, nunca un rendimiento de
  cero (CLAUDE.md, ADR-0008), y lo que se movió el otro mercado ese día no desaparece.
* **Ninguna cifra sin su incertidumbre**, como en el libro y en el dosier: Sharpe con su
  intervalo, PSR y sesiones necesarias.
* **Nada que tenga que suponerse sin decirlo**: ni un coste de rebalanceo ni una conversión
  de divisas.
* **La elección es del usuario.** Dos estrategias que son la misma fuente de rendimiento se
  señalan, pero no se descartan.

## Opciones consideradas

1. **Portar `strategy_portfolio.py` tal cual**: los pesos y la medida sobre las mismas velas
   recientes.
2. **Medir cada estrategia solo en su reserva y juntar las reservas.** Las reservas de
   mercados distintos no coinciden en el tiempo, así que casi nunca hay sesiones en común.
3. **Un eje de sesiones compartidas y una fecha de formación**: los pesos se deciden con las
   sesiones hasta el fin de la última búsqueda, y se juzgan en las posteriores.

## Decisión

La opción 3.

### En el núcleo

`domain/champions.py`:

* **Lectura.** El valor de cada estrategia se lee una vez por sesión, tomando el último valor
  de cada fecha de sesión. Esa fecha es la del mercado para las velas intradía y la propia
  vela para las diarias, que ya llevan su sesión (ADR-0039). Las velas semanales o mayores se
  rechazan, porque no hay una lectura por sesión.
* **Sesiones compartidas.** Solo cuentan las sesiones en que operaron **todos** los mercados.
  El movimiento que cruza un festivo cae en la siguiente sesión compartida, sin rellenar
  nada. Los años se anualizan con las sesiones compartidas por año, medidas en el propio
  tramo: unas 252 si hay una bolsa entre los miembros, 365 si solo hay criptomonedas.
* **Formación.** `formed` es la última sesión compartida hasta el día en que terminó la última
  búsqueda.
  * La covarianza se estima con los rendimientos hasta entonces, si hay al menos 20.
  * Los pesos HRP salen de esa covarianza, y también la ratio de diversificación y las
    correlaciones.
  * Lo que hizo la cartera en esa ventana se publica como **en muestra**, porque contiene las
    velas que eligieron cada estrategia.
* **Lo posterior.** El registro que cuenta empieza en `formed`. Se juzga como el dosier
  (ADR-0088): con el PSR frente a cero, 0,95 o más confirma, 0,05 o menos contradice, y entre
  medias no decide. Se juzga la cartera HRP, o la equiponderada si no hay HRP.
* **Dos formas de tenerlas**, como en el libro: a partes iguales (la referencia) y por HRP. El
  capital se reparte una vez al empezar cada ventana y cada estrategia opera su parte sola,
  sin rebalanceo. Así no hay que suponer ningún coste de rebalanceo, y el rendimiento de la
  cartera es exactamente la suma ponderada de los de sus miembros.
* **Divisas.** Cada rendimiento está en la divisa de su mercado, como si la divisa estuviera
  cubierta. No se convierte y se publica la lista de divisas.
* **Misma fuente.** Los pares con |correlación| de al menos 0,7 hasta `formed` se señalan, con
  el umbral del libro, y nunca se descartan.
* **Miembros.** De 2 a 8 estrategias, y cada estrategia de un mercado una sola vez.
* **Campeonas.** `champions(searches)` elige la campeona de cada mercado (símbolo y
  frecuencia): la mejor estrategia **validada** de la búsqueda más reciente que validó alguna.
  Una candidata nunca es campeona.
* **Toolkit.** `tk.champion_portfolio(choices)` mide el dosier de cada estrategia sobre velas
  descargadas de nuevo, con los costes de su mercado, y las junta.

## Consecuencias

* **Buenas:**
  * la cifra que se juzga no la ha halagado ni la selección ni la estimación de los pesos;
  * ni un festivo es un día plano ni se pierde lo que el otro mercado se movió ese día;
  * sin rebalanceo, no hay costes que suponer;
  * la cartera y sus miembros se pueden comparar cifra a cifra.
* **Malas:**
  * si las búsquedas terminaron hace poco, la ventana posterior es corta y casi todo queda
    «sin decidir». Es la respuesta honesta, pero tarda en llegar;
  * con una bolsa entre los miembros, las criptomonedas se leen solo en días hábiles, porque
    sus fines de semana no se comparan;
  * no se modelan ni las divisas ni el coste de rebalancear: una cartera real que rebalancea
    o que no cubre la divisa tendrá otras cifras;
  * cada cartera mide de nuevo el dosier de cada miembro: hasta 8 descargas y 32 *backtests*,
    sin caché.

## Más información

* Libro de una búsqueda: ADR-0079. Registro de estrategias: ADR-0087. Dosier: ADR-0088.
* López de Prado, M. (2016). *Building Diversified Portfolios that Outperform Out of Sample*.
  The Journal of Portfolio Management, 42(4), 59-69.
* Bailey, D. H. y López de Prado, M. (2012). *The Sharpe Ratio Efficient Frontier*. Journal of
  Risk, 15(2).
* En la API, `GET /api/v1/laboratory/portfolio`; en la web, `/laboratory/portfolio`.
* Su seguimiento hacia delante, como una incubación: ADR-0090.
