---
status: aceptado
date: 2026-11-29
decision-makers: Javier Fernández
---

# La robustez de una selección

## Contexto y problema

[ADR-0052](0052-significance-and-purged-validation.md) da a cada Sharpe su incertidumbre. No
responde a otra pregunta: ¿cuánto de ese Sharpe explica la búsqueda que lo encontró? Probar
más configuraciones sube el mejor Sharpe aunque ninguna tenga ventaja: es el *teorema de la
estrategia falsa* de Bailey y López de Prado. Un 2 hallado entre cinco pruebas y uno hallado
entre cinco mil no son la misma afirmación.

CryptoWorld lo tenía en `backtest_robustness`:

- el Sharpe máximo esperado sin ventaja;
- el número efectivo de pruebas;
- el Sharpe deflactado (DSR);
- la probabilidad de sobreajuste (PBO);
- los caminos combinatorios;
- el *bootstrap* de operaciones;
- un test de permutación.

Devuelve diccionarios redondeados con frases en español. Su permutación aplana cada vela
(apertura = cierre, máximo y mínimo a ±0,1 %), y un backtest fallido puntúa 0.

## Factores de decisión

* **Las mismas cifras que CryptoWorld**, comprobadas contra su código, como en G1-G3.
* **Nunca una cifra inventada.** Una prueba que no operó no tiene Sharpe: no es un cero.
* **Medir lo mismo en el mundo permutado que en el real.** Si las velas cambian de forma, la
  permutación no mide solo el orden.
* **Cálculo puro en `analytics`; en el dominio, sobre `BacktestResult` y `StrategySpec`.**

## Opciones consideradas

1. **Portar a `analytics/validation/robustness.py`** con *dataclasses* sin redondear y paridad.
   El test de permutación va al dominio, porque necesita la serie, la estrategia y su mercado.
2. **Dejarlo para el laboratorio (G4).**
3. **Una librería** (`mlfinlab`, `pypbo`).

## Decisión

Opción 1. El laboratorio de G4 lo usará, y tiene que estar comprobado antes. Una librería
no daría las cifras de CryptoWorld, que son las que hay que conservar durante la migración,
y añadiría una dependencia para un solo módulo de cálculo.

### Qué hay

* **En `analytics/validation/robustness.py`:**
  * `expected_max_sharpe` y su curva: el máximo esperado de `N` pruebas sin ventaja,
    `√V·[(1 − γ)·Z(1 − 1/N) + γ·Z(1 − 1/(N·e))]`;
  * `effective_trials`: las pruebas agrupadas por correlación (enlace simple), para que una
    búsqueda genética que explora un vecindario no cuente como miles de intentos;
  * `deflated_sharpe_ratio`: el PSR contra ese máximo;
  * `probability_of_backtest_overfitting`: el PBO por validación cruzada combinatoria
    simétrica (CSCV);
  * `combinatorial_paths`: el Sharpe de cada combinación de `k` bloques;
  * `bootstrap_trades`: las operaciones remuestreadas, para el reparto del resultado y de la
    caída.
* **En el dominio:**
  * `BacktestResult.paths()` y `BacktestResult.bootstrap()`, con los bloques y las
    operaciones del propio backtest;
  * `deflated_sharpe(seleccionado, pruebas, tried=…)` y `overfitting(resultados)`, que
    alinean los retornos en las velas comunes;
  * `permutation_test(serie, estrategia, costs=…)`: ¿necesita la estrategia el orden en que
    ocurrió su historia?
* **En el `Toolkit`,** `tk.permutation_test(símbolo, estrategia, …)`: el mismo backtest que
  `tk.backtest`, con su calentamiento, los costes de su mercado y su *funding*, y después
  sobre cada permutación.

### El test de permutación

* **Se baraja la vela entera.** Se permutan los retornos de cierre a cierre; cada vela lleva
  consigo su apertura, su máximo y su mínimo, como fracciones de su cierre, y su volumen. Si
  una vela abría en el cierre anterior, en la permutación también.
* **Precios ajustados**, los que opera el backtest.
* **Las fechas no se mueven.** El calendario, las comisiones, el impuesto, el *funding* y el
  préstamo de cada día son los mismos: solo cambia el orden de los movimientos.
* **`p = (k + 1)/(n + 1)`**, con `k` las permutaciones que puntúan al menos lo observado.
  Una ventaja que viene del orden puntúa bien solo en el orden real. Un Sharpe que la
  estrategia encuentra en casi cualquier barajado es la deriva y la volatilidad del
  periodo, no una ventaja.
* **Lo que no tiene Sharpe:**
  * si la estrategia no opera en la historia real, no hay nada que probar y su `p` es `None`;
  * una permutación en la que no opera no ganó nada. Como en el PBO, cuenta como cero para
    ordenar: supera a una estrategia que pierde y no a una que gana. Se cuenta en
    `untraded`.

### Diferencias con CryptoWorld, a propósito

* **Sin redondeo ni frases.**
* **El número de pruebas del DSR cuenta las que no operaron.** El comentario de CryptoWorld lo
  pide («siguen contando en N»), pero su código, sin un recuento declarado, toma N de las
  que operaron. Aquí N es el de todas las pruebas dadas; su varianza sale solo de las que
  tienen Sharpe. El test de paridad compara sus cifras dándole las pruebas que operaron, y
  otro test fija lo nuestro.
* **La permutación conserva la forma de cada vela**, en vez de aplanarla, y no inventa un
  Sharpe de 0 donde el backtest no lo tiene.

### Paridad

* **Cómo se graba.** `just record-parity` ejecuta `backtest_robustness` de CryptoWorld. La
  receta añade `optuna==3.6.1`, que el módulo importa. Graba:
  * el máximo esperado y sus curvas;
  * familias de pruebas SINTÉTICAS, con grupos, una constante y una independiente;
  * el DSR de la prueba 30 y de la 0, con y sin recuento declarado (3 000);
  * el PBO de familias SINTÉTICAS sin ventaja y con una ventaja real, con 10 y 6 bloques;
  * los caminos sobre 8 bloques de los retornos diarios de la casete de Binance (k = 2, 3, 4);
  * el *bootstrap* de 60 operaciones SINTÉTICAS, que coincide simulación a simulación: el
    mismo generador de NumPy con la misma semilla.
* **Qué exige el test:** cada cifra dentro del redondeo con que CryptoWorld la publica.
  Coinciden los 34 casos.

### Lo que no entra

* **SPP** (*system parameter permutation*): la mediana de un espacio de parámetros. Necesita
  el espacio de parámetros del laboratorio y va a G4 con él, como dice el plan.
* **La API y la web** van con el informe de veredicto (G3-4). La permutación cuesta cientos de
  backtests y será un trabajo en segundo plano.

### Consecuencias

* Buenas:
  * una selección puede decir cuánto de su Sharpe explica la búsqueda, y si sobrevive a
    barajar su historia;
  * los tests comprueban, sobre datos SINTÉTICOS:
    * que una estrategia de *momentum* sobre retornos autocorrelacionados supera a todas
      sus permutaciones;
    * que sobre retornos independientes no lo hace;
    * que la permutación conserva el calendario, la forma de cada vela y el último cierre;
  * los tests de propiedades comprueban que más pruebas nunca bajan el máximo esperado, que
    el DSR es una probabilidad que una búsqueda más amplia rebaja, que el PBO es una
    proporción de sus `C(S, S/2)` particiones y que el *bootstrap* nunca pierde más que todo.
* Malas:
  * **El test de permutación es caro:** un backtest por permutación (unas 40 por medio
    segundo sobre 300 velas). En la API irá a la cola.
  * **La permutación destruye toda dependencia temporal**, también la volatilidad agrupada.
    Una estrategia que solo explota esos regímenes también la supera, y eso es una ventaja de
    orden, no un fallo. Los mundos nulos de G3 (permutación por bloques, *bootstrap*
    estacionario) separan los dos casos.
  * **El enlace simple puede encadenar** pruebas poco parecidas entre sí a través de
    intermedias. Es lo que hace CryptoWorld, y se mantiene por la paridad.

### Ampliación (13-12-2026): el percentil frente al nulo

El p-valor dice lo raro que sería el resultado si el orden de la historia no importara, pero
no enseña el nulo con el que se compara. G4 pide ver la estrategia **marcada en su nulo** y
que una estrategia propia salga con su percentil.

* **`PermutationTest.percentile`**: la proporción de barajados a los que supera,
  `1 - k/n`, con el mismo `k` que el p-valor. Por eso los dos cuentan igual un barajado sin
  operaciones, como no ganar nada, y se cumple `p = (n·(1 - percentil) + 1)/(n + 1)`. El
  p-valor no cambia: el recuento sale de la misma función (`_at_least`), y la paridad con
  CryptoWorld sigue intacta.
* **El nulo se publica**: `PermutationOut` añade `percentile`, `rivals` y `null`, el mejor
  Sharpe de cada barajado que operó, ordenado. Los resultados guardados antes se leen sin
  ellos (valores por defecto).
* **Cada candidata del Laboratorio lleva su prueba** (`gated[].permutation`). Su nulo es el
  mejor de todo lo que la puerta muestreó en cada barajado (los rivales del *reality check*),
  no ella sola.
* **La web lo dibuja.** «Frente a su nulo», en la robustez de una estrategia y en el
  resultado del Laboratorio (con un selector de candidata), enseña el histograma del nulo
  con la estrategia marcada, su percentil, el p-valor y cuántos barajados hubo. El informe
  Markdown escribe el percentil junto al p-valor. La nota de metodología `permutation_null`
  dice qué no es: no es la probabilidad de que haya ventaja, y con `n` barajados avanza a
  saltos de `1/n`.
