# Calibración del veredicto de robustez

El veredicto pesa cinco controles en una puntuación de 0 a 100 y dice «robusta», «frágil» o «sobreajustada» según dónde caiga ([ADR-0054](../adr/0054-robustness-verdict-and-bias-checks.md)). Sus pesos y sus umbrales no son una opinión: se eligen sobre 16.160 pruebas de robustez en 940 mundos SINTÉTICOS cuya verdad se conoce, y se miden sobre la mitad de los mundos con la que no se eligieron ([ADR-0058](../adr/0058-calibrated-verdict.md)). Esta página la genera `just calibration`; no se edita a mano.

## Cómo se elige

* **Mundos nulos** (paseo aleatorio, *bootstrap* estacionario y permutación de bloques de los retornos sin media de BTC/USDT diario): no hay nada que encontrar, así que toda «robusta» es un falso positivo.
* **Mundos con memoria**: el mismo *bootstrap* más una deriva que sigue a la media de los últimos 20 retornos (inercia) o va contra ella (reversión). El Sharpe verdadero de cada estrategia en cada mundo se mide en caminos largos del mismo mundo; desde 1,0 es una ventaja que merece encontrarse.
* **«Robusta» es una prueba al 5 %.** Entre las 10.626 ponderaciones de los cinco controles en pasos de 0,05, y para cada una el umbral más bajo cuya tasa de falsos positivos no pasa del 5 % sin duda (el extremo alto de su intervalo de Wilson) en cada presupuesto, procedimiento y longitud, gana la que aprueba más ventajas.
* **«Frágil» pesa igual los dos errores:** empieza donde la parte de ventajas que pasa menos la de pruebas nulas que pasa es máxima (la J de Youden).
* **Las salvaguardas siguen siendo reglas:** un PBO por encima de 0,5 la deja por debajo de «robusta», por encima de 0,7 por debajo de «frágil», y una fuga de información futura la hace «sobreajustada».

## La política

| Control | Calibrada | CryptoWorld |
| :--- | ---: | ---: |
| PBO (1 - PBO) | 0 % | 30 % |
| Sharpe deflactado | 0 % | 20 % |
| Walk-forward | 0 % | 20 % |
| Bootstrap de operaciones | 0 % | 10 % |
| Permutación | 100 % | 20 % |
| Robusta desde | 76 | 70 |
| Frágil desde | 2 | 45 |

Un control con peso 0 no cuenta en la puntuación, pero se sigue midiendo: el informe lo enseña como debilidad o fortaleza, y las salvaguardas del PBO y de la fuga de información futura se aplican igual.

## Falsos positivos: lo que aprueba sin ventaja (396)

Pruebas en mundos nulos de 396 velas (la mitad de comprobación). El límite es el 5 %: lo cumple si el extremo alto del intervalo no lo pasa.

| Presupuesto | Procedimiento | Pruebas | Calibrada | IC 95 % | CryptoWorld |
| :--- | :--- | ---: | ---: | :--- | ---: |
| `fast` | cada una | 1.050 | 0,7 % (7/1050) | 0,3 % a 1,4 % | 2,7 % (28/1050) |
| `fast` | la mejor | 150 | 3,3 % (5/150) | 1,4 % a 7,6 % | 4,7 % (7/150) |
| `balanced` | cada una | 1.050 | 0,9 % (9/1050) | 0,5 % a 1,6 % | 2,4 % (25/1050) |
| `balanced` | la mejor | 150 | 1,3 % (2/150) | 0,4 % a 4,7 % | 5,3 % (8/150) |
| `thorough` | cada una | 1.050 | 1,1 % (12/1050) | 0,7 % a 2,0 % | 2,8 % (29/1050) |
| `thorough` | la mejor | 150 | 1,3 % (2/150) | 0,4 % a 4,7 % | 6,0 % (9/150) |

## Falsos positivos: lo que aprueba sin ventaja (1188)

Pruebas en mundos nulos de 1.188 velas (la mitad de comprobación). El límite es el 5 %: lo cumple si el extremo alto del intervalo no lo pasa.

| Presupuesto | Procedimiento | Pruebas | Calibrada | IC 95 % | CryptoWorld |
| :--- | :--- | ---: | ---: | :--- | ---: |
| `balanced` | cada una | 1.050 | 0,7 % (7/1050) | 0,3 % a 1,4 % | 2,6 % (27/1050) |
| `balanced` | la mejor | 150 | 1,3 % (2/150) | 0,4 % a 4,7 % | 5,3 % (8/150) |

## Potencia: lo que aprueba cuando hay ventaja (396)

Pruebas en mundos con memoria de 396 velas, por el Sharpe verdadero de la estrategia probada. Las que pierden (Sharpe verdadero por debajo de 0) son también falsos positivos si se aprueban.

| Sharpe verdadero | Presupuesto | Procedimiento | Pruebas | Calibrada | CryptoWorld |
| :--- | :--- | :--- | ---: | ---: | ---: |
| por debajo de 0 | `fast` | la mejor | 3 | 33,3 % (1/3) | 0,0 % (0/3) |
| por debajo de 0 | `fast` | cada una | 400 | 0,2 % (1/400) | 0,2 % (1/400) |
| por debajo de 0 | `balanced` | la mejor | 3 | 33,3 % (1/3) | 0,0 % (0/3) |
| por debajo de 0 | `balanced` | cada una | 400 | 0,2 % (1/400) | 0,2 % (1/400) |
| por debajo de 0 | `thorough` | la mejor | 3 | 33,3 % (1/3) | 0,0 % (0/3) |
| por debajo de 0 | `thorough` | cada una | 400 | 0,2 % (1/400) | 0,5 % (2/400) |
| 0,5 a 1,0 | `fast` | la mejor | 16 | 6,2 % (1/16) | 12,5 % (2/16) |
| 0,5 a 1,0 | `fast` | cada una | 100 | 6,0 % (6/100) | 11,0 % (11/100) |
| 0,5 a 1,0 | `balanced` | la mejor | 16 | 12,5 % (2/16) | 12,5 % (2/16) |
| 0,5 a 1,0 | `balanced` | cada una | 100 | 14,0 % (14/100) | 10,0 % (10/100) |
| 0,5 a 1,0 | `thorough` | la mejor | 16 | 18,8 % (3/16) | 12,5 % (2/16) |
| 0,5 a 1,0 | `thorough` | cada una | 100 | 17,0 % (17/100) | 8,0 % (8/100) |
| 1,0 a 1,5 | `fast` | la mejor | 55 | 14,5 % (8/55) | 18,2 % (10/55) |
| 1,0 a 1,5 | `fast` | cada una | 100 | 18,0 % (18/100) | 20,0 % (20/100) |
| 1,0 a 1,5 | `balanced` | la mejor | 55 | 12,7 % (7/55) | 21,8 % (12/55) |
| 1,0 a 1,5 | `balanced` | cada una | 100 | 14,0 % (14/100) | 19,0 % (19/100) |
| 1,0 a 1,5 | `thorough` | la mejor | 55 | 20,0 % (11/55) | 25,5 % (14/55) |
| 1,0 a 1,5 | `thorough` | cada una | 100 | 20,0 % (20/100) | 20,0 % (20/100) |
| 1,5 a 2,0 | `fast` | la mejor | 7 | 42,9 % (3/7) | 14,3 % (1/7) |
| 1,5 a 2,0 | `fast` | cada una | 40 | 10,0 % (4/40) | 7,5 % (3/40) |
| 1,5 a 2,0 | `balanced` | la mejor | 7 | 42,9 % (3/7) | 14,3 % (1/7) |
| 1,5 a 2,0 | `balanced` | cada una | 40 | 7,5 % (3/40) | 10,0 % (4/40) |
| 1,5 a 2,0 | `thorough` | la mejor | 7 | 42,9 % (3/7) | 14,3 % (1/7) |
| 1,5 a 2,0 | `thorough` | cada una | 40 | 10,0 % (4/40) | 12,5 % (5/40) |
| 2,0 a 3,0 | `fast` | la mejor | 23 | 56,5 % (13/23) | 30,4 % (7/23) |
| 2,0 a 3,0 | `fast` | cada una | 80 | 17,5 % (14/80) | 13,8 % (11/80) |
| 2,0 a 3,0 | `balanced` | la mejor | 23 | 56,5 % (13/23) | 39,1 % (9/23) |
| 2,0 a 3,0 | `balanced` | cada una | 80 | 25,0 % (20/80) | 22,5 % (18/80) |
| 2,0 a 3,0 | `thorough` | la mejor | 23 | 65,2 % (15/23) | 43,5 % (10/23) |
| 2,0 a 3,0 | `thorough` | cada una | 80 | 27,5 % (22/80) | 22,5 % (18/80) |
| ≥ 3,0 | `fast` | la mejor | 9 | 55,6 % (5/9) | 33,3 % (3/9) |
| ≥ 3,0 | `fast` | cada una | 20 | 20,0 % (4/20) | 20,0 % (4/20) |
| ≥ 3,0 | `balanced` | la mejor | 9 | 55,6 % (5/9) | 55,6 % (5/9) |
| ≥ 3,0 | `balanced` | cada una | 20 | 10,0 % (2/20) | 15,0 % (3/20) |
| ≥ 3,0 | `thorough` | la mejor | 9 | 55,6 % (5/9) | 55,6 % (5/9) |
| ≥ 3,0 | `thorough` | cada una | 20 | 10,0 % (2/20) | 15,0 % (3/20) |

## Potencia: lo que aprueba cuando hay ventaja (1188)

Pruebas en mundos con memoria de 1.188 velas, por el Sharpe verdadero de la estrategia probada. Las que pierden (Sharpe verdadero por debajo de 0) son también falsos positivos si se aprueban.

| Sharpe verdadero | Presupuesto | Procedimiento | Pruebas | Calibrada | CryptoWorld |
| :--- | :--- | :--- | ---: | ---: | ---: |
| por debajo de 0 | `balanced` | la mejor | 1 | 0,0 % (0/1) | 0,0 % (0/1) |
| por debajo de 0 | `balanced` | cada una | 156 | 0,0 % (0/156) | 0,6 % (1/156) |
| 0,5 a 1,0 | `balanced` | la mejor | 8 | 50,0 % (4/8) | 62,5 % (5/8) |
| 0,5 a 1,0 | `balanced` | cada una | 48 | 22,9 % (11/48) | 20,8 % (10/48) |
| 1,0 a 1,5 | `balanced` | la mejor | 21 | 47,6 % (10/21) | 66,7 % (14/21) |
| 1,0 a 1,5 | `balanced` | cada una | 48 | 22,9 % (11/48) | 27,1 % (13/48) |
| 1,5 a 2,0 | `balanced` | la mejor | 6 | 33,3 % (2/6) | 33,3 % (2/6) |
| 1,5 a 2,0 | `balanced` | cada una | 24 | 45,8 % (11/24) | 29,2 % (7/24) |
| 2,0 a 3,0 | `balanced` | la mejor | 10 | 100,0 % (10/10) | 60,0 % (6/10) |
| 2,0 a 3,0 | `balanced` | cada una | 24 | 58,3 % (14/24) | 45,8 % (11/24) |

## Cuántos datos hacen falta

Con un año de velas diarias, el error de un Sharpe anualizado es de alrededor de 1: una ventaja modesta no se distingue de la suerte, la valide quien la valide. Con el presupuesto `balanced`, la misma ventaja con un año y con tres:

| Sharpe verdadero | Procedimiento | Velas: 396 | Velas: 1.188 |
| :--- | :--- | ---: | ---: |
| por debajo de 0 | la mejor | 33,3 % (1/3) | 0,0 % (0/1) |
| por debajo de 0 | cada una | 0,2 % (1/400) | 0,0 % (0/156) |
| 0,5 a 1,0 | la mejor | 12,5 % (2/16) | 50,0 % (4/8) |
| 0,5 a 1,0 | cada una | 14,0 % (14/100) | 22,9 % (11/48) |
| 1,0 a 1,5 | la mejor | 12,7 % (7/55) | 47,6 % (10/21) |
| 1,0 a 1,5 | cada una | 14,0 % (14/100) | 22,9 % (11/48) |
| 1,5 a 2,0 | la mejor | 42,9 % (3/7) | 33,3 % (2/6) |
| 1,5 a 2,0 | cada una | 7,5 % (3/40) | 45,8 % (11/24) |
| 2,0 a 3,0 | la mejor | 56,5 % (13/23) | 100,0 % (10/10) |
| 2,0 a 3,0 | cada una | 25,0 % (20/80) | 58,3 % (14/24) |
| ≥ 3,0 | la mejor | 55,6 % (5/9) | — |
| ≥ 3,0 | cada una | 10,0 % (2/20) | — |

## Los mundos con memoria

El Sharpe verdadero de cada estrategia clásica en cada mundo con memoria, medido en 16 caminos de 4.000 velas.

| Mundo | Estrategia | Sharpe verdadero |
| :--- | :--- | ---: |
| inercia φ = 0,8 | `bollinger_bounce` | -3,06 |
| inercia φ = 0,8 | `donchian_breakout` | 3,37 |
| inercia φ = 0,8 | `ema_trend` | 2,73 |
| inercia φ = 0,8 | `macd_crossover` | 0,85 |
| inercia φ = 0,8 | `rsi_reversal` | -2,81 |
| inercia φ = 0,8 | `sma_crossover` | 2,89 |
| inercia φ = 0,8 | `trend_pullback` | -2,42 |
| inercia φ = 0,7 | `bollinger_bounce` | -2,12 |
| inercia φ = 0,7 | `donchian_breakout` | 2,37 |
| inercia φ = 0,7 | `ema_trend` | 1,98 |
| inercia φ = 0,7 | `macd_crossover` | 0,70 |
| inercia φ = 0,7 | `rsi_reversal` | -1,89 |
| inercia φ = 0,7 | `sma_crossover` | 2,07 |
| inercia φ = 0,7 | `trend_pullback` | -1,64 |
| inercia φ = 0,6 | `bollinger_bounce` | -1,46 |
| inercia φ = 0,6 | `donchian_breakout` | 1,65 |
| inercia φ = 0,6 | `ema_trend` | 1,25 |
| inercia φ = 0,6 | `macd_crossover` | 0,63 |
| inercia φ = 0,6 | `rsi_reversal` | -1,27 |
| inercia φ = 0,6 | `sma_crossover` | 1,47 |
| inercia φ = 0,6 | `trend_pullback` | -1,14 |
| inercia φ = 0,5 | `bollinger_bounce` | -0,99 |
| inercia φ = 0,5 | `donchian_breakout` | 1,14 |
| inercia φ = 0,5 | `ema_trend` | 0,98 |
| inercia φ = 0,5 | `macd_crossover` | 0,49 |
| inercia φ = 0,5 | `rsi_reversal` | -0,84 |
| inercia φ = 0,5 | `sma_crossover` | 1,00 |
| inercia φ = 0,5 | `trend_pullback` | -0,76 |
| reversión φ = -1,0 | `bollinger_bounce` | 1,15 |
| reversión φ = -1,0 | `donchian_breakout` | -1,53 |
| reversión φ = -1,0 | `ema_trend` | -1,43 |
| reversión φ = -1,0 | `macd_crossover` | -1,06 |
| reversión φ = -1,0 | `rsi_reversal` | 0,30 |
| reversión φ = -1,0 | `sma_crossover` | -0,69 |
| reversión φ = -1,0 | `trend_pullback` | 0,40 |
| reversión φ = -2,0 | `bollinger_bounce` | 1,37 |
| reversión φ = -2,0 | `donchian_breakout` | -2,18 |
| reversión φ = -2,0 | `ema_trend` | -1,95 |
| reversión φ = -2,0 | `macd_crossover` | -1,63 |
| reversión φ = -2,0 | `rsi_reversal` | 0,20 |
| reversión φ = -2,0 | `sma_crossover` | -0,94 |
| reversión φ = -2,0 | `trend_pullback` | 0,30 |
