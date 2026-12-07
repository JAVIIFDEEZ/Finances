---
status: aceptado
date: 2026-11-30
decision-makers: Javier Fernández
---

# El veredicto de robustez y los detectores de sesgo

## Contexto y problema

G3 termina con un veredicto: ROBUSTA, FRÁGIL o SOBREAJUSTADA, con la incertidumbre de cada
cifra al lado. [ADR-0052](0052-significance-and-purged-validation.md) y
[ADR-0053](0053-robustness-of-a-selection.md) dan las cifras: el PSR, el DSR, el PBO, la
permutación y el *bootstrap*. Falta lo que las junta y dos comprobaciones previas:

* **Que las señales no lean el futuro.** Si lo leen, ninguna otra cifra vale nada.
* **Que los indicadores no dependan de dónde empieza el histórico.** Una EMA o el RSI de
  Wilder arrastran su valor inicial. Si no han convergido cuando la estrategia empieza a
  operar, sus primeras señales dependen de un dato arbitrario.

CryptoWorld lo tenía en dos módulos:

* `backtest_bias` detecta el *look-ahead* y la inestabilidad recursiva;
* `backtest_report` pondera los diagnósticos en una puntuación de 0 a 100 y un veredicto,
  con frases en español.

## Factores de decisión

* **El mismo veredicto que CryptoWorld**, comprobado contra su código.
* **Un control que no pudo medir no aprueba.** Si no se comprobó nada, no hay «limpio».
* **Números y códigos en el núcleo;** las frases, bilingües, son de los informes.
* **Que lo comprobado sea lo que se opera:** la estrategia desde la primera vela que opera,
  con el calentamiento que tuvo.

## Opciones consideradas

1. **Portar a `analytics/validation/`** (`bias.py` y `verdict.py`) con paridad, y aplicar
   los detectores a una estrategia en el dominio (`strategy_bias`).
2. **Un veredicto propio**, con pesos calibrados.
3. **Solo las cifras, sin veredicto.**

## Decisión

Opción 1. Calibrar los pesos necesita los mundos nulos, que son la siguiente pieza de G3.
Sin veredicto, el plan no se cumple: quien no es estadístico necesita una lectura.

### Qué hay

* **`analytics/validation/bias.py`:**
  * `detect_lookahead`: recalcula las señales con el histórico truncado en una muestra de
    posiciones y las compara con las de la serie entera;
  * `recursive_drift`: arranca el indicador 30, 60 y 90 velas más tarde y mide cuánto se
    separa en las mismas fechas.

  Las dos reciben funciones, para poder comprobar cualquier señal o indicador, y dicen
  cuántas posiciones comprobaron.
* **`analytics/validation/verdict.py`:** `robustness_verdict(pbo=…, dsr=…, walk_forward=…,
  profit_share=…, p_value=…, leaky=…, unstable=…)`. Pesa:
  * el PBO, un 30 %;
  * la permutación, el DSR y el *walk-forward*, un 20 % cada uno;
  * el *bootstrap*, un 10 %.

  Los pesos se renormalizan sobre los controles medidos. Tres salvaguardas mandan sobre la
  media:
  * un PBO por encima del 50 % la limita a 64 (nunca robusta), y por encima del 70 %, a 44;
  * la inestabilidad recursiva resta un 10 %;
  * el *look-ahead* la limita a 15 y la hace sobreajustada.

  Devuelve los componentes y lo encontrado como códigos (`Finding`): debilidades, la más
  importante primero, y fortalezas.
* **En el dominio, `strategy_bias(serie, estrategia, trade_from=…)`:**
  * el *look-ahead* de las señales de los dos lados, fundidas (largo ±1, corto ±4), como el
    `_leak_probe` de CryptoWorld;
  * la deriva de cada indicador que lee la estrategia, medida desde la primera vela que
    opera: donde está lista, o `trade_from` si es posterior.

### Diferencias con CryptoWorld, a propósito

* **Si no se comprobó nada, el detector no dice «limpio».** CryptoWorld devuelve
  `is_leaky: False` y una nota; aquí `leaky` es `None`, y el veredicto no lo cuenta ni a
  favor ni en contra. Igual con la deriva.
* **La deriva de un oscilador centrado en cero** (MACD, ROC, TRIX) se mide contra su nivel
  medio en la ventana (`relative_to="level"`), no contra cada valor: cerca de un cruce por
  cero, una diferencia mínima salía como una deriva del 800 %. La opción por defecto
  sigue siendo la de CryptoWorld, la que comprueba la paridad.
* **La deriva se aplica a la estrategia.** La suite de CryptoWorld para estrategias de la
  gramática la fija en «estable» sin medirla. Aquí se mide desde la primera vela operada.
  En una serie SINTÉTICA:
  * sin calentamiento, el RSI(14) de `rsi_reversal` deriva un 31 %;
  * con 300 velas previas, nada. `tk.backtest` trae 400 días antes de `start`.
* **Las frases** son de los informes (G3, siguiente paso); el núcleo da códigos.

### Paridad

* **Cómo se graba.** `just record-parity` ejecuta `backtest_bias` y `backtest_report` sobre
  cierres SINTÉTICOS:
  * una señal causal y dos que leen velas posteriores (el cierre siguiente y una media
    centrada), con tres muestreos;
  * una media de ventana y dos recursivas (una EMA y la de Wilder), con tres
    calentamientos;
  * el veredicto de 241 conjuntos SINTÉTICOS de diagnósticos, con cada control medido o no,
    y los umbrales mismos entre los valores.
* **Las frases de CryptoWorld se traducen a códigos** en el grabador. Si CryptoWorld dice
  algo nuevo, la grabación falla en vez de inventar un código.
* **Qué exige el test:** la puntuación, el veredicto, los hallazgos en su orden y los
  componentes, iguales. Las derivas, dentro de su redondeo. Coinciden los 260 casos.
* **Además,** ninguna de las 62 estrategias de la paridad que se pueden operar en velas
  diarias lee el futuro: el compilador y los patrones son causales.

### Lo que viene después

* **Para el veredicto completo de una estrategia faltan** el *walk-forward* con la
  estrategia fija (eficiencia fuera de muestra frente a dentro) y el vecindario de
  configuraciones que da el PBO y el DSR cuando no hay búsqueda.
* **Después,** la llamada única (`tk.robustness`) y el informe bilingüe con la API y la web.
* **Los mundos nulos** medirán cuántas veces sale ROBUSTA una estrategia sin ventaja.

### Consecuencias

* Buenas:
  * cualquier señal o indicador se puede comprobar, también los que no son de la gramática;
  * el veredicto es el de CryptoWorld, y su porqué se lee en códigos que la web y los
    informes traducen;
  * los tests de propiedades comprueban:
    * que la puntuación decide el veredicto salvo con *look-ahead*;
    * que un PBO mayor nunca puntúa más;
    * que un DSR mayor o un p-valor menor nunca puntúan menos;
    * que un PBO por encima del 50 % nunca es robusto.
* Malas:
  * **Los pesos y los umbrales son heurísticos**, los de CryptoWorld, no calibrados. Los
    mundos nulos dirán su tasa de falsos positivos, y se publicará. *Saldado por el
    [ADR-0058](0058-calibrated-verdict.md): la política por defecto se elige en mundos de
    verdad conocida, y la de CryptoWorld queda para la paridad.*
  * **El detector de *look-ahead* es una muestra.** Una fuga que solo aparezca en ciertas
    velas puede escaparse; la muestra por defecto (40) es la de CryptoWorld.
