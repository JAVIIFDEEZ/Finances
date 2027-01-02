---
status: aceptado
date: 2026-12-13
decision-makers: Javier Fernández
---

# El comparador de estrategias: la diferencia de Sharpe emparejada y la corrección de Holm

## Contexto y problema

La pregunta de un *desk* no es si una estrategia es buena, sino a cuál de varias se le da el
capital. CryptoWorld responde con `compare_strategies.py`: pone de dos a cuatro estrategias
guardadas lado a lado, con su evidencia almacenada, una nueva ejecución sobre datos recientes y
la correlación de sus retornos diarios. Después nombra «la mejor» en cada dimensión: la de más
*fitness*, la de más retorno en el *holdout*, la de más retorno reciente. También señala la
pareja que más diversifica.

Una clasificación siempre tiene una primera, aunque la distancia sea ruido. Dos Sharpe de 1,4 y
0,9 sobre 250 velas no dicen que la primera estrategia sea mejor. Comparar sus dos intervalos
tampoco basta, porque desperdicia lo que comparten: dos estrategias sobre el mismo mercado
están correlacionadas, y esa correlación reduce el error de su diferencia.

## Factores de decisión

* Que «A supera a B» solo se afirme cuando la diferencia no es ruido, con su intervalo.
* Que la prueba aguante lo que tienen los mercados: colas gruesas, heterocedasticidad y
  autocorrelación.
* Que comparar varias parejas no multiplique las afirmaciones falsas.
* Reutilizar el motor de *backtest*, los costes de cada mercado y la correlación del libro
  ([ADR-0079](0079-strategy-book-and-portfolio.md)).

## Opciones consideradas

* **La clasificación de CryptoWorld**: la primera de cada dimensión, sin incertidumbre.
* **Jobson y Korkie con la corrección de Memmel (2003)**: la prueba clásica de dos Sharpe
  emparejados. Supone rendimientos normales e independientes en el tiempo.
* **Ledoit y Wolf (2008)**: el método delta sobre las medias y los segundos momentos sin centrar
  de las dos series, con una covarianza robusta a la heterocedasticidad y a la autocorrelación
  (HAC). Recomiendan un *kernel* espectral cuadrático preblanqueado y, con muestras cortas, un
  *bootstrap* estudentizado por bloques.
* Para varias parejas: **Benjamini-Hochberg**, que acota la proporción de afirmaciones falsas,
  o **Holm (1979)**, que acota la probabilidad de cualquiera.

## Decisión

Ledoit y Wolf en su forma HAC, con Holm (`analytics/validation/comparison.py`):

* **`sharpe_difference(a, b)`**: la diferencia de los dos Sharpe anualizados sobre las velas
  que ambas tienen, con su error estándar, su intervalo y su p-valor bilateral.
  * El *kernel* es el de Bartlett con el retardo de Newey y West (1994),
    `floor(4·(T/100)^(2/9))`, y el factor `T/(T - 4)` de Ledoit y Wolf.
  * La diferencia se expresa con la desviación muestral, la misma de los Sharpe que se
    publican al lado, para que cuadre con ellos. Es un cambio de escala, así que el
    estadístico no cambia.
  * Si una de las dos series no se mueve, o si las dos se mueven como una sola, devuelve
    `None`: no hay incertidumbre que medir.
* **`holm(p_values)`**: los p-valores ajustados y los que sobreviven. «A supera a B» es una
  afirmación sobre la que se actúa, así que se acota la probabilidad de que haya alguna falsa
  en la comparación, no su proporción.
* **`compare_strategies(results)`** (`domain/comparison.py`): de dos a cuatro *backtests* de un
  mismo instrumento y frecuencia, sin repetir estrategia. Para cada pareja da la correlación
  (medida como la mide el libro), la diferencia y el p-valor ajustado. Además:
  * una estrategia **lidera** solo si supera a todas las demás y todas esas diferencias
    sobreviven a la corrección; si no, no hay líder, y esa es la respuesta;
  * la pareja **que más diversifica** es la de menor correlación absoluta, como en
    CryptoWorld.
* **`tk.compare(symbol, strategies)`**: hace un *backtest* de cada estrategia sobre una sola
  descarga de las velas, con los mismos costes del mercado y el mismo calentamiento que
  `tk.backtest`.

Las pruebas miden la prueba sobre retornos SINTÉTICOS:

* su **tamaño**: con el mismo Sharpe verdadero, rechaza cerca del 5 % de las veces;
* que con rendimientos persistentes la covarianza HAC hace falta, porque sin ella se rechaza
  de más;
* la **cobertura** del intervalo;
* su **potencia**;
* que sin memoria su error coincide con el de Jobson y Korkie con la corrección de Memmel.

## Lo que no se porta de CryptoWorld

* **Las estrategias guardadas** y su evidencia almacenada: Finances aún no las guarda, y
  la comparación se hace sobre las definiciones que se le dan. Queda pendiente con el
  registro de estrategias.
* **La nueva ejecución sobre datos recientes de otros mercados y marcos**: aquí todas operan
  un instrumento y una frecuencia, sobre las mismas velas. Comparar entre mercados exige
  alinear calendarios y divisas.
* **Los «mejores» por dimensión sin incertidumbre.** Las cifras de cada estrategia se publican
  con la significación de un *backtest* ([ADR-0052](0052-significance-and-purged-validation.md)),
  y solo la diferencia emparejada decide.

## Consecuencias

* Buena: la comparación no nombra una ganadora que los datos no sostienen.
* Buena: el error de cada diferencia aprovecha la correlación de las dos estrategias, y la
  covarianza HAC aguanta colas gruesas y autocorrelación.
* Mala: con pocas velas casi nunca hay líder. Es la respuesta honesta, pero se puede leer
  como «no sirve».
* Mala: si las estrategias salieron de una búsqueda sobre las mismas velas, la comparación
  está dentro de la muestra. El nulo de la búsqueda y el tramo final del Laboratorio siguen
  siendo los que juzgan una selección.
* Neutral: la forma HAC es la prueba asintótica. El *bootstrap* de Ledoit y Wolf, mejor con
  muestras cortas, queda como mejora posible.
