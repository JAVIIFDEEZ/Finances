---
status: aceptado
date: 2026-12-11
decision-makers: Javier Fernández
---

# El modelo de dirección, contra los *baselines* ingenuos

## Contexto y problema

CryptoWorld predice si el cierre estará más alto dentro de `h` velas
(`predict_price_direction`). Su versión final es honesta en casi todo:

* un conjunto de bosque aleatorio, *gradient boosting* y regresión logística, por voto blando;
* validación *walk-forward* purgada y con embargo;
* la calibración de Platt aprendida fuera de muestra, con un Brier anidado;
* el umbral conformal en lugar de una banda fija;
* la importancia MDA por grupos;
* un veredicto que exige que el intervalo de la ventaja no toque el cero.

El plan lo sitúa en el Laboratorio (§4.8 bis, punto 8, y §4.9), con dos condiciones nuevas:
un **baseline ingenuo obligatorio** (persistencia y clase mayoritaria) y *champion-challenger*
por McNemar. Las piezas de las que depende ya están portadas con paridad: la purga
(ADR-0052), la predicción conformal (ADR-0067) y la importancia MDA (ADR-0068).

Al portarlo aparecieron dos fallos de CryptoWorld.

## Factores de decisión

* **Las mismas cifras que CryptoWorld** donde el cálculo es el mismo.
* **Nunca inventar datos**, tampoco una etiqueta.
* **Batir a quien no sabe nada.** Una ventaja sobre la clase mayoritaria no basta si repetir
  el último movimiento acierta lo mismo.
* **Que la garantía que se anuncia sea verdad.** El umbral conformal solo garantiza su tasa
  de error sobre la puntuación con la que se calibró.

## Opciones consideradas

1. **Copiar `predict_price_direction` tal cual.** Hereda los dos fallos.
2. **Un modelo nuevo (otras variables, otro algoritmo).** Sin paridad posible, y la pregunta
   que importa no es el modelo sino si bate a los ingenuos.
3. **El modelo de CryptoWorld, corregido y obligado a batir a la persistencia**: elegida.

## Decisión

### Dónde vive

`analytics/direction.py`. Los modelos son de `scikit-learn` (el *extra* `ml`), importado solo
al entrenar; el contrato de `lint-imports` lo permite aquí y en el meta-modelo.

* `direction_features`: los dieciséis rasgos de CryptoWorld, con los indicadores ya portados.
* `direction_dataset`: las filas con rasgos **y** desenlace conocidos, con la respuesta de la
  persistencia en cada una.
* `walk_forward`: el conjunto en ventanas expansivas purgadas, con sus respuestas fuera de
  muestra y las caídas de la importancia de cada tramo.
* `assess`: lo que valen esas respuestas (`Assessment`).
* `challenge`: si un aspirante sustituye al campeón (`Challenge`).
* `decide` y `drivers`: la llamada sobre la última vela y qué la empujó.
* `fit_direction`: todo junto (`DirectionModel`), o por qué no hay modelo (`Refusal`).

### Las reglas, como en CryptoWorld

* **Rasgos**: RSI de 14 y 7, histograma del MACD, cierre frente a sus medias de 20 y 50 y
  estas entre sí, ancho de Bollinger (en % de la media) y posición en la banda, ADX,
  estocástico %K, rendimientos de 1, 3 y 10 velas, desviación de 10 rendimientos, rango de la
  vela y cambio del volumen.
* **Tramos**: de tres a seis, tantos como permitan cuarenta filas cada uno. Cada ventana de
  entrenamiento acaba `h` velas más el embargo antes de su tramo. Se salta el tramo cuyo
  entrenamiento solo tiene un desenlace.
* **Conjunto**: bosque (150 árboles, profundidad 6, hojas de 8, clases equilibradas),
  *boosting* por histogramas (80 iteraciones, profundidad 3) y logística estandarizada, por
  voto blando, con semilla 42.
* **Un solo hilo.** Con unos cientos de filas, arrancar hilos cuesta más de lo que ahorra.
  CryptoWorld lo hace con su bosque; aquí, con todo el modelo. En una máquina de cuatro núcleos
  ocupada, el *boosting* tardaba un segundo en responder a 49 filas con cuatro hilos y menos
  de un milisegundo con uno: el modelo entero pasó de 160 s a 3 s. El resultado no cambia.
* **Ventaja**: el acierto frente a la clase mayoritaria, con el intervalo de Wilson al 95 %.
* **Calibración**: Platt aprendido de todas las respuestas fuera de muestra, sin reentrenar
  nada. El Brier se mide con un Platt aprendido en la primera mitad y evaluado en la segunda
  (`brier_nested`). Con mitades de menos de veinte filas o de un solo desenlace, se mide sobre
  el completo y se marca como no anidado.
* **Conformal** (α = 10 %): el umbral se calibra en la primera mitad y su cobertura se mide en
  la segunda, con el recorrido adaptativo. Hace falta un mínimo de sesenta filas.
* **Llamada**: el conjunto conformal (subida, bajada, las dos o ninguna). Sin umbral, una
  banda de ±5 puntos alrededor de un medio.
* **Importancia**: los ocho grupos que más acierto pierden al barajarse fuera de muestra.
* **Impulsores**: los seis rasgos que más mueven la probabilidad del bosque al llevarlos, uno a
  uno, a su mediana.
* **Veredicto**: `edge` si el extremo inferior del intervalo supera a la clase mayoritaria y
  el acierto pasa de un medio; `weak` si el acierto supera a la mayoritaria sin más; `no_edge`
  si no.

### Lo que cambia respecto a CryptoWorld, a propósito

* **Ninguna etiqueta inventada.** CryptoWorld etiqueta cada vela con
  `(close.shift(-h) > close).astype(int)`. En las últimas `h` velas el cierre futuro no
  existe, la comparación da falso y entran en el entrenamiento como «bajada». Su comentario
  dice que las excluye, pero el `dropna` posterior no las ve: el entero ya no es `NaN`.

  El modelo final entrena con la última vela etiquetada «bajada» y luego predice esa misma
  vela. Con el mismo conjunto, en las casetes de Binance, la probabilidad de subida de la
  última llamada:

  | Serie | Sin etiquetas inventadas | Con ellas (CryptoWorld) |
  | --- | ---: | ---: |
  | diaria, 5 velas | 0,85 | 0,67 |
  | diaria, 1 vela | 0,72 | 0,62 |
  | horaria, 5 velas | 0,21 | 0,17 |
  | horaria, 1 vela | 0,32 | 0,27 |

  Es la media de cinco semillas; la semilla mueve menos de tres puntos. Siempre empuja hacia
  abajo: entre cuatro y dieciocho puntos.

  Aquí esas filas quedan fuera: su desenlace es desconocido.
* **La persistencia es obligatoria.** El veredicto `edge` exige, además, batir a la
  persistencia (repetir el movimiento de las últimas `h` velas) en las mismas filas, por
  McNemar al 5 %. Si no, es `weak`. La clase mayoritaria ya está en el intervalo de la
  ventaja. `challenge` aplica la misma regla entre dos modelos cualesquiera: el aspirante solo
  sustituye al campeón si le gana fuera de muestra.
* **El conjunto conformal se decide sobre la probabilidad con la que se calibró.** CryptoWorld
  calibra el umbral con las probabilidades del conjunto y lo aplica a la de Platt, que es otra
  puntuación: su garantía no está medida. Aquí el conjunto lee la del modelo y la calibrada
  se enseña al lado.
* **La llamada es sobre la última vela o no hay llamada.** CryptoWorld predice desde la
  última fila con todos los rasgos conocidos, que puede ser una vela anterior, y la presenta
  como la actual.
* **Sin volumen, no hay rasgo de volumen.** CryptoWorld pone una columna de ceros. Un salto
  desde volumen cero es desconocido, no un cambio de cero.
* **ADX desconocido mientras se calienta.** `ta` le da cero. No afecta a ninguna fila: la
  media de 50 velas se calienta después.
* **Las cifras sin redondear.**

### Paridad

* **Cómo se graba.** `just record-parity` ejecuta `predict_price_direction` de CryptoWorld,
  con su `scikit-learn` 1.5.1, sobre las casetes diaria y horaria de Binance, a cinco velas y
  a una. Graba:
  * sus rasgos;
  * lo que respondió su conjunto en cada tramo y tras la última vela;
  * las caídas de su importancia;
  * lo que respondió su bosque para los impulsores;
  * su resultado.
* **Qué exige el test** (`cryptoworld_direction.json`):
  * los mismos rasgos;
  * las mismas filas salvo las últimas `h`, y que allí esas filas son «bajada»;
  * los mismos tramos y el mismo informe de fuga;
  * a partir de las respuestas de su conjunto: el mismo acierto, la misma mayoritaria, la
    misma ventaja con su intervalo, el mismo AUC, la misma precisión, exhaustividad y F1, el
    mismo Platt, el mismo Brier anidado, el mismo umbral y cobertura conformal y el mismo
    veredicto;
  * a partir de sus caídas, la misma importancia; de su bosque, los mismos impulsores.
  * El modelo propio corre sobre las mismas velas, sin ventaja en ninguna.
* **Los árboles no.** `scikit-learn` 1.9 cambió cómo entran los pesos en el *bootstrap* del
  bosque (ADR-0066).

En las cuatro series, CryptoWorld acierta entre el 48 % y el 56 % fuera de muestra, y ninguna
ventaja sale del intervalo. Su veredicto es `no_edge` en tres y `weak` en una.

## Consecuencias

* Buena: la llamada sobre la última vela ya no está sesgada hacia la bajada.
* Buena: «hay ventaja» significa batir a quien no sabe nada, con la clase mayoritaria y con
  la persistencia.
* Buena: `challenge` deja lista la regla para sustituir un modelo por otro.
* Mala: entrenar cuesta unos segundos (siete conjuntos y un bosque por llamada). Habrá que
  cachear el resultado por serie y horizonte cuando llegue a la API, como hacía CryptoWorld.
* Mala: con unos cientos de filas, el contraste con la persistencia tiene poca potencia. Un
  modelo bueno puede quedarse en `weak`; es el lado seguro.
* Neutra: aún no está en la API ni en la web. Tampoco el registro de predicciones con su
  resolución diferida ni la deriva (`PredictionRecord`); van en sus propios PR.

## Más información

* Marcos López de Prado, *Advances in Financial Machine Learning* (2018), cap. 7: la
  validación purgada.
* John Platt, «Probabilistic Outputs for Support Vector Machines» (1999).
* Quinn McNemar, «Note on the sampling error of the difference between correlated
  proportions or percentages» (1947).
* Thomas Dietterich, «Approximate Statistical Tests for Comparing Supervised Classification
  Learning Algorithms» (1998): McNemar para comparar clasificadores.
* La fase G4, §4.8 bis (punto 8) y §4.9 del plan de integración con CryptoWorld.
