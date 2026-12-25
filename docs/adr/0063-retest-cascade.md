---
status: aceptado
date: 2026-12-09
decision-makers: Javier Fernández
---

# La cascada de *retests*: de qué depende el resultado de una estrategia

## Contexto y problema

La suite de robustez ([ADR-0055](0055-strategy-robustness-suite.md)) contesta si el resultado
de una estrategia sobrevive a la búsqueda que la encontró: el PBO, el Sharpe deflactado, el
*walk-forward*, la permutación. No contesta **de qué depende**. Un resultado puede ser
significativo y vivir, aun así, de los precios exactos que ocurrieron, de dónde se cortó la
historia, de haber capturado todas las operaciones o de un buen trimestre.

CryptoWorld lo mide con `retest_cascade`, los *retests* de StrategyQuant, en
`strategy_evaluation` y `regime`. Cada prueba ataca una forma distinta de sobreajuste:

* **Ruido en los precios:** cada precio se mueve con un *shock* normal de un cuarto del rango
  medio de una vela, diez veces. El pasado es una realización de un proceso; una ventaja
  aguanta velas ligeramente distintas y un ajuste a la curva vivía de sus máximos y mínimos.
* **Arranque desplazado:** la historia empieza 5, 11, 23 o 37 velas más tarde.
* **Operaciones omitidas:** se pierde al azar un 10 % de las operaciones, 200 veces.
* **Sensibilidad paramétrica:** once vecinos de la estrategia
  ([ADR-0055](0055-strategy-robustness-suite.md)).
* **Estabilidad temporal:** el beneficio de diez periodos iguales. Si uno solo explica casi
  todo, fue una racha; ningún *walk-forward* que promedie tramos lo enseña.
* **Rendimiento por régimen de volatilidad:** cada vela es tranquila, normal o turbulenta,
  según su volatilidad realizada y con histéresis.

## Factores de decisión

* **Los mismos números que CryptoWorld**, comprobados vela a vela, salvo lo que choque con
  una regla de la plataforma.
* **Un control que no pudo medir no aprueba** ([ADR-0054](0054-robustness-verdict-and-bias-checks.md)).
  CryptoWorld da por superada una prueba que no pudo ejecutar.
* **Nunca inventar datos.** Un retorno que no existe no es un cero. Una vela sin
  volatilidad no tiene régimen.
* **El mismo mercado en cada prueba:** costes, *funding*, préstamo y calentamiento, como
  cualquier *backtest*.

## Opciones consideradas

1. **Añadir los *retests* al veredicto** ([ADR-0054](0054-robustness-verdict-and-bias-checks.md)).
   Cambiaría lo que mide la calibración ([ADR-0058](0058-calibrated-verdict.md)), y obligaría
   a regrabarla y a medirlos antes en mundos nulos.
2. **Una cascada aparte, que informa y no filtra**, como en CryptoWorld: elegida.

## Decisión

### Dónde vive

* **`analytics/validation/retests.py`:** lo que solo necesita números.
  * `skipped_trades`: los totales de las operaciones con un 10 % perdidas al azar.
  * `temporal_stability`: el beneficio de cada periodo.
  * `volatility_regimes` y `regime_performance`: el régimen de cada vela y el resultado en
    cada uno.
  * `noise_amplitude` y `noisy_bars`: el ruido de un precio y una tirada de velas con ruido.
* **`domain/retests.py`:** lo que vuelve a hacer el *backtest*, sobre una `PriceSeries` y
  con su mercado.
  * `noise_test`, `starting_bar_test` y `parameter_sensitivity`.
  * `retest_cascade`, que lo junta en una `RetestCascade` con sus *checks* y si sobrevive.
* **`tk.retests(...)`:** la cascada sobre las velas y el mercado de un activo, como
  `tk.robustness`.

### Las reglas (las de CryptoWorld)

* **Ruido:** 10 historias; la escala es un cuarto del rango medio de una vela (o del
  movimiento medio de cierre a cierre, sin rangos).
  * El cierre se mueve con un *shock* y el máximo y el mínimo con él; la apertura, con otro.
  * Máximo y mínimo se rehacen como envolvente de la vela, y ningún precio baja de una
    milmillonésima.
  * Aprueba si el Sharpe es positivo en el 60 % de las historias.
* **Arranque:** se corta la historia; los indicadores se calientan otra vez desde el nuevo
  comienzo. Un arranque que deja menos de 60 velas que operar se salta. Aprueba con el 60 %
  positivo.
* **Operaciones omitidas:** necesita cinco operaciones. Aprueba si el 60 % de las tiradas
  gana.
* **Sensibilidad:** once vecinos con la misma semilla que CryptoWorld. Aprueba con la mitad
  positiva.
* **Estabilidad:** necesita tres velas por periodo. Aprueba si el mejor periodo da menos de la
  mitad del beneficio y la mitad de los periodos gana.
* **Regímenes:** volatilidad de los 20 retornos anteriores; umbrales en los cuantiles 0,33 y
  0,67 de la propia serie; salir de un régimen exige pasar el umbral en un 10 %.
* La cascada **informa**: no ordena ni filtra.

### Lo que añade Finances

* **Tres respuestas, no dos.** Cada *check* es `True`, `False` o `None` (no pudo medir).
  `survived` es `False` si falló uno, `None` si ninguno falló pero alguno no midió y `True`
  solo si todos aprobaron.
* **Una estrategia que no operó en la historia real no tiene nada que reprobar.** Sin Sharpe,
  no hay ruido, arranque, sensibilidad, estabilidad ni reparto por régimen. CryptoWorld le
  da un Sharpe de 0 y la suspende en estabilidad.
* **Una prueba que no operó** no tiene Sharpe: cuenta entre las pruebas, no es positiva y no
  entra en ninguna media.
* **Un vecino que el *backtest* rechaza** no se prueba y se cuenta (`rejected`). Su sorteo se
  hace igual, así que los siguientes no se mueven.
* **El calentamiento, con `trade_from`:** al desplazar el arranque, la primera vela operada
  se mueve lo mismo, y el calentamiento conserva su longitud.
* **El mercado en cada prueba.** Los costes de cada día, el *funding* y el préstamo viajan con
  sus fechas: el ruido cambia los precios, no lo que costaba mantener la posición.
* **Fracciones, no porcentajes,** y las cifras sin redondear.

### Paridad

* **Cómo se graba.** `just record-parity` ejecuta la cascada de CryptoWorld sobre las velas
  diarias grabadas de BTC/USDT, con sus costes por defecto (10 pb de comisión y 5 de
  deslizamiento). Envuelve su `_segment_backtest` para anotar cada *backtest* que hace:
  * el Sharpe, las operaciones y si cerró al final de los datos;
  * la suma de los precios que recibió.
* **Qué se graba:**
  * siete estrategias del fichero de estrategias: largos, cortos y en los dos sentidos, con
    y sin barreras y dimensionado;
  * las piezas puras sobre operaciones, retornos y cierres SINTÉTICOS.
* **Qué exige el test** (`cryptoworld_retests.json`):
  * las velas con ruido, con las mismas sumas;
  * el Sharpe de cada historia con ruido, de cada arranque y de cada vecino, a 1e-9;
  * cada resumen dentro del redondeo con que CryptoWorld lo publica;
  * los *checks* de las siete cascadas.
* **Las diferencias, a propósito, y cómo las trata el test:**
  * *Una posición abierta al final.* Aquí se cierra con sus costes antes del último retorno
    ([ADR-0049](0049-backtest-engine.md)); allí no. Esas pruebas se comparan por si operaron,
    no por su Sharpe. Las demás, 154 de 182, se comparan una a una.
  * *Una prueba que no pudo medir* (menos de cinco operaciones) es `None`, no aprobada.
  * *Un Sharpe sin dispersión* (un régimen que la estrategia pasó fuera de mercado) es `None`,
    no 0.
  * *La primera volatilidad.* CryptoWorld cuenta un primer retorno de 0 que no existe y
    llama «normal» a las velas sin volatilidad. Aquí la primera volatilidad espera a tener
    retornos reales, y esas velas no tienen régimen. Con el primer cierre repetido, las
    volatilidades son las mismas.
  * *La media y la desviación de los arranques.* CryptoWorld las calcula sobre Sharpes ya
    redondeados a tres decimales; el test admite los dos redondeos.

## Consecuencias

* Buena: se sabe de qué depende un resultado, con las mismas reglas que CryptoWorld y sin
  aprobar lo que no se pudo medir.
* Buena: unos treinta *backtests* por estrategia. Cabe en el Laboratorio para sus
  finalistas.
* Mala: la cascada no está calibrada. Sus umbrales (60 % y 50 %) son los de CryptoWorld, no
  los elegidos en mundos de verdad conocida como los del veredicto
  ([ADR-0058](0058-calibrated-verdict.md)).
* Neutra: no entra en el veredicto ni en la puerta del Laboratorio. Llevarla allí exige
  medirla antes en mundos nulos ([ADR-0056](0056-null-worlds.md)).
* Neutra: se pide como trabajo en segundo plano (`POST /api/v1/jobs/retests`) y se lee en
  la web desde el backtest de una estrategia, con una nota de metodología por cifra. Queda
  pendiente pasársela al Laboratorio para sus finalistas.

## Más información

* [ADR-0055](0055-strategy-robustness-suite.md) (vecinos), [ADR-0049](0049-backtest-engine.md)
  (motor) y [ADR-0054](0054-robustness-verdict-and-bias-checks.md) («un control que no puede
  medir no aprueba»).
* La fase G4 del plan de integración con CryptoWorld.
