---
status: aceptado
date: 2026-11-30
decision-makers: Javier Fernández
---

# La robustez de una estrategia en una llamada

## Contexto y problema

[ADR-0054](0054-robustness-verdict-and-bias-checks.md) pondera los controles en un
veredicto, pero alguien tiene que calcularlos todos sobre la misma estrategia, el mismo
mercado y la misma historia. Faltaban dos piezas:

* **El *walk-forward***: el Sharpe antes de cada corte de la historia y después, y su
  eficiencia (fuera de muestra frente a dentro).
* **Las configuraciones del PBO y del DSR cuando no hay búsqueda.** Una estrategia clásica,
  o una escrita a mano, no tiene pruebas con las que compararla.

CryptoWorld lo resuelve en `run_spec_robustness_suite`, para cualquier estrategia de la
gramática:

* el PBO y el DSR, sobre **vecinos** de la estrategia (`jitter_params`): cada número movido
  hasta un 10 % de su rango;
* un *walk-forward* con la estrategia fija;
* el *bootstrap*, la permutación, el *look-ahead* y el veredicto;
* tres presupuestos: `fast`, `balanced` y `thorough`.

## Factores de decisión

* **Los mismos vecinos que CryptoWorld con la misma semilla**, comprobado.
* **Que el *walk-forward* mida lo que se operaría:** la estrategia, con su historia, en
  cada tramo.
* **Decir de dónde salen las configuraciones.** Los vecinos miden sensibilidad
  paramétrica, no sobreajuste de selección. CryptoWorld lo advierte en un comentario; aquí
  va en el resultado.
* **Una llamada para el `Toolkit`, la API (G3, siguiente paso) y el laboratorio (G4).**

## Opciones consideradas

1. **Vecinos en `analytics/search/` con paridad**, y el *walk-forward* y la suite en el
   dominio (`domain/robustness.py`).
2. **Una rejilla de parámetros** en vez de vecinos aleatorios.
3. **Dejar el PBO y el DSR solo para cuando haya una búsqueda** (G4).

## Decisión

Opción 1. La rejilla crece con el número de parámetros y no es lo que mide CryptoWorld.
Esperar a G4 dejaría sin veredicto a toda estrategia que no salga de una búsqueda.

### Qué hay

* **`analytics/search/neighbours.py`: `neighbour(spec, rng)`.** Cada número de la
  estrategia se mueve hasta un 10 % de su rango de búsqueda:
  * las ventanas de sus indicadores y patrones, y el `lookback` de un patrón;
  * sus barreras, su tamaño y el ADX de su régimen.

  Las condiciones, los operadores, los umbrales y las pendientes no se mueven: cambiarlos
  daría otra estrategia, no una vecina. Los rangos de barreras, tamaño y régimen son los
  de CryptoWorld.
* **`domain/robustness.py`:**
  * `walk_forward(serie, estrategia, splits=4)`. Corta la historia en `splits + 1` tramos.
    Cada tramo se prueba después de todo lo anterior: nada se ajusta, es lo que la historia
    enseñaba antes del corte frente a lo que vino después. `efficiency` es el Sharpe medio
    fuera de muestra sobre el de dentro, con la regla de CryptoWorld cuando el de dentro no
    es positivo.
  * `strategy_robustness(serie, estrategia, budget=…, trials=…, tried=…)`. Calcula todos los
    controles y el veredicto:
    * con `trials` (los backtests de una búsqueda), el PBO y el DSR miden selección;
    * sin ellos, se calculan sobre la estrategia y sus vecinos (`TrialSource.NEIGHBOURS`).
  * `PRESETS`: `fast`, `balanced` y `thorough`, los presupuestos de CryptoWorld.
* **`tk.robustness(símbolo, estrategia, preset=…)`:** la misma preparación que
  `tk.backtest`, con el calentamiento, los costes del mercado y el *funding* (también en
  cada tramo del *walk-forward*).
* **En la API y en la web:** `POST /api/v1/jobs/robustness`, siempre en segundo plano (son
  cientos de backtests). Lo encontrado viaja como códigos que la web traduce. La pantalla
  «Backtest» lo lanza con el presupuesto elegido y «Trabajos» muestra el veredicto.
* **`StrategyRobustness.report(language)`:** el informe bilingüe en Markdown.
  * Primero el veredicto, con la explicación de CryptoWorld, y cada hallazgo con su cifra.
  * Después el Sharpe con su intervalo y el número de configuraciones con que se comparó,
    y de dónde salieron esas configuraciones.
  * Por último, cada control con su cifra, su parte de la puntuación y su peso.

### Diferencias con CryptoWorld, a propósito

* **El tramo fuera de muestra opera con sus indicadores calentados** en las velas anteriores,
  como habría operado en vivo. CryptoWorld lo recompila en frío, así que una media de 150
  velas apenas opera en un tramo de 200.
* **Un tramo sin operaciones no tiene Sharpe:** se excluye de las medias. CryptoWorld lo cuenta
  como 0.
* **Un patrón negado conserva el `lookback` que su negación exige** (tres velas). Es una
  regla de CryptoWorld que su *jitter* olvida, y entonces da vecinos que su validador
  rechazaría. Aquí la tirada se hace igual, así que las siguientes no cambian.
* **La deriva recursiva se mide**, en vez de fijarla en «estable»
  ([ADR-0054](0054-robustness-verdict-and-bias-checks.md)).

### Paridad

* **Cómo se graba.** `just record-parity` saca tres vecinos de cada una de las 67
  estrategias de la paridad de la gramática, con el propio `jitter_params` de CryptoWorld y
  una semilla por estrategia. Son las clásicas y las aleatorias, largas, cortas y de los dos
  lados, con patrones, barreras, tamaño y régimen.
* **Qué exige el test:** con la misma semilla, los mismos 201 vecinos. Son las mismas
  tiradas, en el mismo orden y con el mismo redondeo. Las barreras se recorren en el orden
  en que las genera CryptoWorld (los *stops*, sus múltiplos y la salida por tiempo), no en el
  de su JSON.
* **El *walk-forward* no tiene paridad,** porque calienta el tramo de otra manera. Los tests
  comprueban sus cortes y la regla de la eficiencia.

### Consecuencias

* Buenas:
  * cualquier estrategia tiene veredicto en una llamada, también en un *notebook*;
  * sobre datos SINTÉTICOS:
    * una estrategia de *momentum* sobre retornos autocorrelacionados sale robusta;
    * la misma sobre retornos independientes, no;
  * el resultado dice si el PBO y el DSR midieron selección o solo sensibilidad.
* Malas:
  * **Con vecinos, el PBO y el DSR son optimistas por construcción.** Los vecinos son casi
    copias: rinden parecido y se ordenan parecido. En el ruido SINTÉTICO, el PBO de una
    estrategia perdedora salió 0 y contó como fortaleza. Hasta que el laboratorio (G4)
    aporte las pruebas de su búsqueda, el veredicto se apoya sobre todo en la permutación,
    el *walk-forward* y el *bootstrap*. Lo medirán los mundos nulos.
  * **El coste.** `balanced` son unos 150 backtests (16 vecinos, 120 permutaciones, 8 del
    *walk-forward*) y 40 compilaciones del *look-ahead*: segundos sobre unos cientos de
    velas. En la API irá a la cola.
