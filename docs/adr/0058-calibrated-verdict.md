---
status: aceptado
date: 2026-12-04
decision-makers: Javier Fernández
---

# El veredicto calibrado: pesos y umbrales elegidos en mundos de verdad conocida

## Contexto y problema

El veredicto de robustez ([ADR-0054](0054-robustness-verdict-and-bias-checks.md)) resume
cinco controles en una puntuación de 0 a 100 con los pesos y los umbrales de CryptoWorld:
PBO 30 %, permutación, Sharpe deflactado y *walk-forward* 20 % cada uno, *bootstrap* 10 %;
robusta desde 70 y frágil desde 45. Son heurísticos. Los mundos nulos
([ADR-0056](0056-null-worlds.md)) miden uno de sus dos errores: cuántas veces dice «robusta»
donde no hay ventaja. Nada medía el otro: cuántas veces deja pasar una ventaja que sí existe.
Sin los dos, no se puede decir si 70 es un buen umbral ni si el PBO merece el 30 %. Era deuda
técnica declarada en el ADR-0054 y en la nota de metodología del veredicto.

## Factores de decisión

* **Verdad conocida.** Solo en un mundo construido se sabe si una estrategia tiene ventaja y
  cuánta: los datos reales no pueden calibrar un detector de ventaja.
* **El límite de falsos positivos es una restricción, no un objetivo.** El 5 % de los mundos
  nulos se exige en cada grupo (presupuesto, procedimiento y longitud) y al extremo superior
  de su intervalo de Wilson; dentro de esa restricción, la mayor potencia.
* **Sin sobreajustar la calibración.** Una calibración que elige entre diez mil ponderaciones
  es una búsqueda: sus cifras se publican sobre mundos que no vio.
* **Barata de repetir.** Grabar las pruebas cuesta horas; volver a puntuarlas con otros pesos,
  segundos. Lo caro se hace una vez.
* **Paridad intacta.** La paridad con CryptoWorld compara su veredicto, con su política.

## Opciones consideradas

1. **Grabar los diagnósticos de cada prueba en mundos nulos y con memoria, y elegir pesos y
   umbrales por búsqueda exhaustiva con validación en una mitad aparte.**
2. **Ajustar una regresión logística** de «tiene ventaja» sobre los cinco controles.
3. **Dejar los pesos de CryptoWorld** y solo publicar su tasa de falsos positivos y su
   potencia.

## Decisión

Opción 1. La regresión logística (2) optimiza la verosimilitud, no la potencia con un límite
de falsos positivos por grupo, y sus coeficientes pueden ser negativos o no sumar uno, de modo
que la puntuación dejaría de leerse como una media de controles. La opción 3 deja el umbral
sin justificar: medir sin decidir no salda la deuda.

### Qué hay

* **`VerdictPolicy`** (`analytics/validation/verdict.py`): los pesos, los umbrales y los
  topes del veredicto en un objeto validado (los pesos suman uno y los topes dejan a la
  estrategia por debajo de lo que niegan). Hay dos: `CALIBRATED`, la política por defecto, y
  `CRYPTOWORLD`, la de CryptoWorld, para la paridad. Cada veredicto lleva la suya y la API la
  sirve (`VerdictOut.policy`, `weights`, `robust_from`, `fragile_from`); uno guardado antes de
  la calibración se lee con la de CryptoWorld.
* **`Diagnostics`**: lo que midió cada control, sin pesar. `StrategyRobustness` lo guarda y su
  veredicto sale de él, así que cualquier política puede volver a juzgarlo.
* **Mundos con memoria** (`edge_returns`, `edge_series`): el ruido es un mundo nulo
  (*bootstrap* estacionario sin media) y cada retorno arrastra `φ` veces la media de las 20
  velas anteriores. Con `φ > 0` hay inercia y ganan las estrategias de tendencia; con `φ < 0`,
  reversión y ganan las de vuelta a la media. Es estacionario para `-20 < φ < 1`.
  `edge_sharpes` mide el Sharpe verdadero de cada estrategia en 16 trayectorias de 4.000
  velas: la verdad contra la que se cuenta la potencia.
* **El conjunto de calibración**, `tests/fixtures/synthetic/verdict_calibration.csv`, SINTÉTICO
  y grabado con `just record-calibration` (`scripts/calibrate_verdict.py record`, reanudable).
  Hay una fila por prueba de robustez, con lo que midió cada control y el Sharpe verdadero de
  la estrategia. Sobre la casete diaria de Binance (`binance/btc_usdt_1d_2025`, 396 velas):
  * 100 mundos nulos de cada tipo y 40 con memoria por cada `φ` en {0,5; 0,6; 0,7; 0,8; -1; -2},
    con los tres presupuestos y los dos procedimientos;
  * mundos de tres años (1.188 velas) con el presupuesto `balanced`, para medir cuántos datos
    hacen falta: 150 nulos de cada tipo (paseo aleatorio y *bootstrap*) y 25 con memoria por
    cada `φ` en {0,5; 0,6; 0,7; -1}.

  Cada mundo tiene su semilla (`[20261204, crc32(plan), índice]`): la grabación se repite
  idéntica.

  **Cuántos mundos nulos.** Un grupo necesita al menos 73 pruebas nulas para poder enseñar un
  5 % sin duda. Con ninguna aprobada, el extremo superior de Wilson es `z² / (n + z²)`, y no
  baja del 5 % hasta `n = 73` (`null_tests_needed`). La mejor de una búsqueda da una prueba
  por mundo, así que es el grupo más pequeño. Cada grupo tiene 150 pruebas nulas en cada
  mitad, el doble del mínimo, para que quepa algún falso positivo. La primera grabación tenía
  25 mundos nulos largos de cada tipo: 26 pruebas en la mitad de elección, y ninguna política
  podía cumplir el límite. Ahora `calibrate` rechaza un grupo así antes de buscar, y un test
  exige el mínimo al plan de grabación.
* **La calibración** (`analytics/validation/calibration.py`, `domain/calibration.py`):
  * recorre los pesos en pasos del 5 % (10.626 ponderaciones), vectorizada: la puntuación
    vectorial coincide bit a bit con la escalar (incluida la suma compensada de `sum`), y un
    test de Hypothesis lo comprueba;
  * para cada ponderación, el umbral de robusta es el más bajo cuyo extremo superior de Wilson
    de falsos positivos no pasa del 5 % en ningún grupo, contando solo los mundos nulos;
  * gana la que más aprueba donde el Sharpe verdadero es 1 o más, con el umbral tan alto como
    conserve esa potencia; en empate, la de menos falsas alarmas y luego la más cercana a pesos
    iguales;
  * frágil es el umbral que maximiza el índice de Youden (aprobadas con ventaja menos aprobadas
    sin ella) por debajo de robusta;
  * los topes pasan a ser relativos: un PBO alto deja la puntuación justo por debajo de
    robusta o de frágil.

  Se elige con los mundos de índice par y se mide con los impares.
* **`just calibration`** comprueba que `CALIBRATED` es lo que la calibración elige sobre el
  conjunto grabado (si no, imprime la política que debe escribirse) y regenera
  `domain/calibration_measured.py` y [la página de la calibración](../guide/calibration.md).
  Un test exige que los tres estén al día.
* **Lo que se publica.** `GET /api/v1/methodology/calibration` sirve las dos políticas y lo
  que cada una aprueba en la mitad de comprobación, por presupuesto, procedimiento, longitud y
  banda de Sharpe verdadero, con sus intervalos. La pantalla de metodología lo enseña en la
  nota `verdict_calibration` (tablas, un gráfico de potencia con su tabla y cuántos datos
  hacen falta), y la de robustez enseña los pesos y umbrales con que se dio cada veredicto.
* **La noche** ([ADR-0056](0056-null-worlds.md)) mide también la potencia en un mundo con
  inercia: falla si todo el intervalo queda por debajo de un mínimo, como falla si los falsos
  positivos superan el 5 % sin duda.

### La medida

La tabla completa, con sus intervalos, está en [la página de la calibración](../guide/calibration.md),
que se regenera desde el conjunto grabado.

## Consecuencias

* Buena: el umbral de robusta tiene una justificación medible y publicada: el 5 % de falsos
  positivos, exigido grupo a grupo y sin duda.
* Buena: se sabe cuánta ventaja hace falta, y cuánta historia, para que el veredicto la vea.
  Un «frágil» con un año de datos deja de leerse como «no funciona».
* Buena: volver a calibrar (otra serie, otro presupuesto, otro control) es grabar y ejecutar
  `just calibration`; si la política elegida cambia, un test lo dice.
* Mala: la calibración vale para los mundos que conoce: una serie de origen y una forma de
  ventaja. Otra dinámica (saltos, cambios de régimen) puede aprobar más o menos.
* Mala: el conjunto grabado ocupa unos megabytes en el repositorio y tarda horas en grabarse.
* Neutra: el veredicto de un resultado guardado antes de la calibración no cambia; se lee con
  la política con que se dio.

## Más información

* Wilson, E. B. (1927). *Probable inference, the law of succession, and statistical
  inference*. JASA, 22(158).
* Youden, W. J. (1950). *Index for rating diagnostic tests*. Cancer, 3(1).
* Politis, D. N. y Romano, J. P. (1994). *The stationary bootstrap*. JASA, 89(428).
* Bailey, D. H., Borwein, J., López de Prado, M. y Zhu, Q. J. (2014). *Pseudo-mathematics and
  financial charlatanism*. Notices of the AMS, 61(5).
