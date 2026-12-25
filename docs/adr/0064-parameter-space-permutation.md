---
status: aceptado
date: 2026-12-10
decision-makers: Javier Fernández
---

# SPP: la mediana de todo el espacio de parámetros, no su mejor punto

## Contexto y problema

Un optimizador devuelve el mejor resultado de lo que probó, y ese máximo arrastra la suerte de
la muestra. La *System Parameter Permutation* (SPP) de Dave Walton responde con la **mediana**
de todas las combinaciones de parámetros: nadie la eligió por buena. La brecha entre el mejor y
la mediana mide cuánto del resultado venía de haber acertado el parámetro. Una ventaja rinde
parecido en todo el vecindario y la brecha es pequeña; una estrategia sobreajustada vive en un
pico estrecho y la brecha es grande.

CryptoWorld la tiene en `backtest_robustness.system_parameter_permutation`:

* una rejilla de cuatro valores por parámetro;
* todas las combinaciones, con un submuestreo regular si pasan de 120;
* la mediana, el cuartil, el percentil 5, la fracción positiva y la brecha con el mejor.

La calcula sobre sus cinco estrategias clásicas, cada una con los rangos que declara. Una
estrategia de la gramática ([ADR-0050](0050-strategies-as-data.md)) no declara rangos: el
plan dejó SPP para G4 porque necesita el espacio de parámetros del Laboratorio.

## Factores de decisión

* **Los mismos números que CryptoWorld** en sus clásicas, combinación a combinación, salvo lo
  que choque con una regla de la plataforma.
* **Un espacio que tenga sentido para cualquier estrategia de la gramática**, no solo para las
  clásicas.
* **Una prueba que no operó no tiene Sharpe**: cuenta, pero nunca como un cero.
* **El mismo mercado en cada combinación** que en el *backtest* de la estrategia.

## Opciones consideradas

1. **Solo las clásicas, con los rangos de CryptoWorld.** Dejaría fuera lo que encuentra el
   Laboratorio, que es lo que más lo necesita.
2. **Los números que mueven los vecinos** ([ADR-0055](0055-strategy-robustness-suite.md)).
   Dejaría fuera los umbrales, que CryptoWorld sí recorre (la sobreventa y la sobrecompra del
   RSI son parámetros de su espacio).
3. **Todo número que sortea el generador, en su rango de búsqueda**, con las lecturas iguales
   atadas: elegida. Es el espacio del Laboratorio y, en las clásicas, reproduce los espacios
   de CryptoWorld con sus propios rangos.

## Decisión

### Dónde vive

* **`analytics/validation/parameter_space.py`:** lo que solo necesita números.
  * `GridAxis` y `parameter_grid`: la rejilla de CryptoWorld, con los valores enteros
    redondeados y sin repetir. Si pasa del tope, se queda con una muestra de combinaciones
    sin construir el producto: una estrategia de la gramática puede tener millones (abajo).
  * `parameter_spread`: lo que dicen los Sharpe. Da la mediana, el cuartil, el percentil 5,
    la fracción positiva, el mejor, la brecha y el optimismo (la brecha sobre el tamaño del
    mejor).
* **`domain/parameter_space.py`:**
  * `parameter_axes`: el espacio de una estrategia (abajo).
  * `with_values`: la estrategia con otros valores en esos ejes.
  * `parameter_permutation`: el *backtest* de cada combinación. Devuelve una
    `ParameterPermutation` con la rejilla, las estrategias, sus Sharpe y el resumen. También
    trae el Sharpe de la estrategia tal cual, su brecha con la mediana y su percentil en el
    espacio.
* **`tk.parameter_permutation(...)`:** SPP sobre las velas y el mercado de un activo, como
  `tk.retests`.

### El espacio de una estrategia de la gramática

* **Los parámetros de cada indicador**, en el rango del catálogo.
  * Dos lecturas con los mismos parámetros se mueven juntas: son el mismo indicador leído dos
    veces. Ejemplos: la línea y la señal del MACD, las dos bandas de Bollinger, el mismo RSI
    para entrar y para salir.
  * También se atan dos lecturas que la estrategia eligió iguales, como una SMA(20) y una
    EMA(20).
* **El umbral de cada oscilador, las velas de cada pendiente y los parámetros y la ventana de
  cada patrón.** Un patrón negado conserva la ventana que su negación necesita.
* **Sus barreras, su dimensionado y el ADX de su régimen.**

Se puede pasar otro espacio (`axes`), por ejemplo los rangos que una clásica declara en
CryptoWorld.

### Las reglas

* Cuatro valores por parámetro y hasta 120 combinaciones: las de la suite de robustez de
  CryptoWorld.
* **Una rejilla mayor que el tope se muestrea al azar**, con semilla: combinaciones
  distintas, todas igual de probables, en el orden del producto. CryptoWorld toma la
  combinación en la posición `int(i · tamaño / tope)` del producto, y ese paso regular mueve
  en bloque los parámetros profundos. Medido con diez parámetros de cuatro valores y 120
  combinaciones:
  * los parámetros tercero, quinto, séptimo y noveno valen siempre lo mismo, y el cuarto,
    sexto, octavo y décimo también (correlación 1);
  * cada parámetro por separado sí recorre sus cuatro valores casi por igual.

  Su mediana es la de una diagonal del espacio, no la del espacio. En sus clásicas, con tres
  parámetros como mucho, apenas se nota; en lo que encuentra el Laboratorio, sí. Su paso
  sigue disponible (`Subsample.REGULAR`) para la paridad.
* Cada combinación se prueba con los mismos costes, capital, *funding*, préstamo y primera
  vela operable que la estrategia.
* SPP **informa**: no entra en el veredicto ni en la puerta del Laboratorio.

### Lo que añade Finances

* **Una combinación que no es una estrategia** no se prueba y se cuenta aparte (`refused`).
  Puede rechazarla la gramática (la misma SMA a los dos lados de un cruce) o el *backtest*.
* **Una combinación que no operó** no tiene Sharpe. Cuenta entre las combinaciones y no es
  positiva, pero no entra en la mediana ni en los percentiles. CryptoWorld la cuenta como un
  cero.
* **El optimismo de un mejor de cero** no está definido (`None`). CryptoWorld publica un 0.
* **La estrategia frente a su espacio:** su Sharpe, su brecha con la mediana y la fracción de
  combinaciones por debajo. CryptoWorld solo compara el mejor de la rejilla.
* **El sorteo de una rejilla grande**, en lugar de su paso regular (arriba).

### Paridad

* **Cómo se graba.** `just record-parity` ejecuta el `system_parameter_permutation` de
  CryptoWorld sobre las velas diarias de BTC/USDT, con los costes de su suite (10 pb de
  comisión y 5 de deslizamiento). Envuelve su `run_backtest_full` para anotar los parámetros
  y el Sharpe de cada combinación.
* **Qué se graba:** sus cinco clásicas con espacio de parámetros, cada una con tres rejillas:
  la de su suite (4 valores, hasta 120), una submuestreada (5 valores, hasta 20) y el tope
  por defecto de la función (3 valores, hasta 250).
* **Qué exige el test** (`cryptoworld_spp.json`):
  * la misma rejilla, en el mismo orden, con su paso regular (`Subsample.REGULAR`);
  * el mismo resumen a partir de sus propios Sharpe, dentro de su redondeo;
  * cada clásica escrita en la gramática, con los ejes de `parameter_axes` (que atan sus
    lecturas como sus espacios) y sus rangos: el mismo Sharpe en cada combinación, a 1e-9.
    Coinciden 191 de 324.
  * Donde ninguna combinación cierra al final de los datos ni deja de operar (MACD y EMA), el
    resumen entero es el de CryptoWorld.
* **Las diferencias, a propósito, y cómo las trata el test:**
  * *Una posición abierta al final.* Aquí se cierra con sus costes antes del último retorno
    ([ADR-0049](0049-backtest-engine.md)); allí no. Esas combinaciones se comparan por si
    operaron.
  * *Una combinación que no operó* es `None` aquí y un 0 allí.
  * *Bollinger.* La clásica de CryptoWorld toca la banda y la de la gramática la cruza. El
    test la escribe con una comparación, que es lo que hace la suya.

## Consecuencias

* Buena: la estimación de lo que rinde una estrategia deja de ser su mejor punto, con las
  mismas reglas que CryptoWorld en sus clásicas.
* Buena: sirve para cualquier estrategia de la gramática, con el espacio que busca el
  Laboratorio, y la sitúa en él.
* Buena: hasta 120 *backtests*. Cabe en el Laboratorio para sus finalistas.
* Mala: 120 combinaciones de un espacio de millones son una muestra. La mediana no está
  elegida, pero tiene el error de cualquier muestra, y otra semilla da otra.
* Mala: con el sorteo, una rejilla mayor que el tope no da las mismas combinaciones que
  CryptoWorld. Es a propósito y el test lo comprueba con su paso.
* Neutra: sin umbral ni calibración. Usarla como filtro exige medirla antes en mundos nulos
  ([ADR-0056](0056-null-worlds.md)).
* Neutra: se pide como trabajo en segundo plano (`POST /api/v1/jobs/parameter-space`) y se
  lee en la web desde el backtest de una estrategia, con sus notas de metodología. Queda
  pendiente pasársela al Laboratorio para sus finalistas.

## Más información

* [ADR-0055](0055-strategy-robustness-suite.md) (vecinos y suite de robustez),
  [ADR-0063](0063-retest-cascade.md) (cascada de *retests*) y
  [ADR-0050](0050-strategies-as-data.md) (gramática).
* Dave Walton, *Know Your System! Turning Data Mining from Bias to Benefit through System
  Parameter Permutation* (NAAIM, 2014).
* La fase G4 del plan de integración con CryptoWorld.
