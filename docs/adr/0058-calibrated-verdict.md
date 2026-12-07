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
* **El conjunto de calibración**, `tests/fixtures/synthetic/verdict_calibration.csv.gz`,
  SINTÉTICO y grabado con `just record-calibration` (`scripts/calibrate_verdict.py record`,
  reanudable). Hay una fila por prueba de robustez, con lo que midió cada control y el Sharpe
  verdadero de la estrategia. Es un CSV comprimido: sin comprimir ocupa 1,8 MB, por encima del
  megabyte por fichero del repositorio, y la cabecera no lleva nombre ni fecha, así que la
  misma grabación da los mismos bytes. Sobre la casete diaria de Binance
  (`binance/btc_usdt_1d_2025`, 396 velas):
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

El conjunto tiene 16.160 pruebas en 940 mundos. La tabla completa, con sus intervalos, está en
[la página de la calibración](../guide/calibration.md), que se regenera desde el conjunto
grabado.

**La política elegida da todo el peso a la permutación de la selección.**

| | Calibrada | CryptoWorld |
|---|---|---|
| Pesos | permutación 100 % | PBO 30 %, permutación, DSR y *walk-forward* 20 %, *bootstrap* 10 % |
| Robusta desde | 76 (p ≤ 1/41) | 70 |
| Frágil desde | 2 (p < 0,1) | 45 |

* En la mitad de elección aprueba 315 de las 1.142 pruebas con ventaja (27,6 %); la de
  CryptoWorld, 285 (25,0 %). La mejor alternativa con algo de peso en otro control (un 10 % al
  *walk-forward*) aprueba 298: está a más de un error estándar (15 pruebas), así que ni la regla
  de un error estándar la elegiría.
* Cada punto de peso que se da a otro control resta potencia. En estos mundos, la permutación
  de la selección es la que mejor separa la ventaja de la suerte. Promediarla con controles que
  miden lo mismo con más ruido la diluye.
* **No es un ajuste a la mitad de elección.** En la mitad de comprobación aprueba 276 de 1.135
  pruebas con ventaja (24,3 %), frente a 259 (22,8 %) la de CryptoWorld. Dice «robusta» en
  46 de 4.800 pruebas nulas (0,96 %), frente a 141 (2,94 %). De las 10.604 ponderaciones que
  cumplen el límite, cada una con el umbral que elegiría, ninguna aprueba más ventajas en la
  mitad de comprobación.
* **La política de CryptoWorld no cumple el límite.** En los grupos de «la mejor de una
  búsqueda» llega al 6,0 % (9 de 150; intervalo hasta el 11 %) en la mitad de elección. En la
  de comprobación, al 6,0 % con `thorough` y al 5,3 % con `balanced`, con uno y con tres años.
  La calibrada no pasa del 3,3 % en ningún grupo de la mitad de comprobación. El más alto es
  `fast` con «la mejor»: 5 de 150, intervalo del 1,4 % al 7,6 %.

Lo que se sigue de dar todo el peso a la permutación:

* **La puntuación se lee como su significación:** `100 × (1 − p / 0,1)`. «Robusta» es
  p ≤ 1/41, una prueba al 2,4 %. Es justo lo más que puede dar el presupuesto `fast`, con 40
  permutaciones: robusta si ningún barajado iguala a la estrategia. Con `balanced` (120) admite
  uno, y con `thorough` (250), cinco. **Con menos de 40 permutaciones, el veredicto calibrado
  no puede decir «robusta»**, y un test exige que los tres presupuestos lleguen.
* **Una estrategia inestable pide más.** El descuento del 10 % por inestabilidad recursiva
  (sus indicadores dependen de dónde empieza la historia, como el MACD o el RSI de Wilder)
  hace que necesite p ≤ 1/62. Con `fast` no puede salir robusta; con `balanced`, si ningún
  barajado la iguala, y con `thorough`, si la igualan tres como mucho. Bajar el umbral a 68
  para que `fast` la aprobara rompe el límite del 5 % en algún grupo, así que la calibración
  no lo hace. La potencia publicada ya cuenta con ello: 11 de las 256 pruebas con ventaja
  que llegaron a p = 1/41 con `fast` eran inestables. El *preset* `fast` del Laboratorio
  tampoco las aprueba.
* **Frágil desde 2** es lo que da el índice de Youden: una p por debajo de 0,1. Es un indicio
  que no basta. Por encima de 0,1, sobreajustada.
* **Los demás controles no se pierden.** Se siguen midiendo y el informe los enseña como
  debilidades o fortalezas. El PBO por encima de 0,5 la deja por debajo de robusta, por encima
  de 0,7 la hace sobreajustada, y una fuga de información futura también.
* **Una estrategia que no opera puntúa 0.** Sin operaciones no hay permutación. La política de
  CryptoWorld la puntuaba con el PBO solo, y podía llamar robusta a una estrategia que no operó
  (677 pruebas del conjunto no operaron).

**Cuánta historia hace falta.** Con un año de velas diarias y el presupuesto `balanced`, una
ventaja de Sharpe verdadero entre 1 y 1,5 sale robusta un 14 % de las veces, cada estrategia
sola. Con tres años, un 23 %, y la mejor de la búsqueda, un 48 %. Entre 2 y 3, del 25 % al
58 % cada una, y del 57 % al 100 % la mejor.

**La noche** mide la potencia en un mundo con inercia fuerte (φ = 0,8, presupuesto `fast`).
Ahí, la calibración aprueba las estrategias de tendencia un 21 % de las veces cada una sola,
y un 54 % como la mejor de la búsqueda. Con la de CryptoWorld, un 22 % y un 29 %. El suelo del
test nocturno es la mitad de lo que mide la calibración en esos mismos mundos, y se lee del
conjunto grabado. El primer suelo era un 50 % fijo para los dos procedimientos, y el de cada
estrategia sola nunca lo alcanzó, con ninguna política.

## Consecuencias

* Buena: el umbral de robusta tiene una justificación medible y publicada: el 5 % de falsos
  positivos, exigido grupo a grupo y sin duda.
* Buena: se sabe cuánta ventaja hace falta, y cuánta historia, para que el veredicto la vea.
  Un «frágil» con un año de datos deja de leerse como «no funciona».
* Buena: volver a calibrar (otra serie, otro presupuesto, otro control) es grabar y ejecutar
  `just calibration`; si la política elegida cambia, un test lo dice.
* Mala: la calibración vale para los mundos que conoce: una serie de origen y una forma de
  ventaja. Otra dinámica (saltos, cambios de régimen) puede aprobar más o menos.
* Mala: el conjunto grabado ocupa 384 KB comprimido (1,8 MB sin comprimir) y tarda horas en
  grabarse.
* Neutra: el veredicto de un resultado guardado antes de la calibración no cambia; se lee con
  la política con que se dio.

## Más información

* Wilson, E. B. (1927). *Probable inference, the law of succession, and statistical
  inference*. JASA, 22(158).
* Youden, W. J. (1950). *Index for rating diagnostic tests*. Cancer, 3(1).
* Politis, D. N. y Romano, J. P. (1994). *The stationary bootstrap*. JASA, 89(428).
* Bailey, D. H., Borwein, J., López de Prado, M. y Zhu, Q. J. (2014). *Pseudo-mathematics and
  financial charlatanism*. Notices of the AMS, 61(5).
