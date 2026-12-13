---
status: aceptado
date: 2026-12-10
decision-makers: Javier Fernández
---

# Predicción conformal: decir «no sé» con una tasa de error elegida

## Contexto y problema

El clasificador de dirección de CryptoWorld se callaba dentro de una banda fija: con una
probabilidad de subida entre 0,45 y 0,55 decía NEUTRAL. Ese 0,05 estaba elegido a mano, sin
atarlo a nada medible. Decidía cuántas veces habla la herramienta, y por tanto cuántas veces
se equivoca cuando habla.

CryptoWorld lo sustituyó por **predicción conformal** (`conformal.py`). Se fija la tasa de
error que se tolera, α, y el umbral se calcula para que, a la larga, la etiqueta verdadera
esté en el conjunto devuelto el 1 − α de las veces. El plan la sitúa en la fila 21
(`analytics/conformal.py`, G4). La necesitará el modelo de dirección (§4.9), que es el
siguiente paso.

La garantía clásica es de muestra finita y exige **intercambiabilidad**, que una serie de
precios no cumple. Por eso CryptoWorld añade la **inferencia conformal adaptativa** de Gibbs y
Candès: el nivel se corrige tras cada resultado, α_{t+1} = α_t + γ (α − error_t). La garantía
es más débil: el error medio converge a α a largo plazo, sea cual sea la distribución o su
estabilidad. Para T observaciones, su cota es α + (1 + γ) / (γ T).

Al portarla apareció un fallo: la versión adaptativa de CryptoWorld no cumple esa cota.

## Factores de decisión

* **Las mismas cifras que CryptoWorld** donde el cálculo es el mismo.
* **Que la garantía que se anuncia sea verdad.** Es lo único que separa este umbral de la
  banda elegida a mano.
* **Un control que no puede medir no aprueba.** Sin calibración suficiente no hay umbral.

## Opciones consideradas

1. **Copiar `conformal.py` tal cual.** Hereda el fallo del nivel adaptativo.
2. **Una librería (MAPIE, crepes).** Otra dependencia, sin paridad posible y sin la versión
   adaptativa para clasificación binaria tal como la usa CryptoWorld.
3. **El cálculo de CryptoWorld, con el nivel adaptativo de Gibbs y Candès**: elegida.

## Decisión

### Dónde vive

`analytics/conformal.py`, NumPy puro y sin `scikit-learn`:

* `nonconformity(probabilities, labels)`: cuánta probabilidad **no** dio el modelo a la
  etiqueta que resultó cierta.
* `calibrate(scores, alpha)`: el umbral (`Threshold`), o `None` con menos de 30 puntuaciones.
* `prediction_set(probability, q_hat)`: el conjunto (`PredictionSet`) y lo que dice
  (`Answer`):
  * **una etiqueta** (`decided`): una dirección;
  * **las dos** (`both`): el modelo no las distingue, y lo dice;
  * **ninguna** (`empty`): el caso no se parece a nada de lo que vio al calibrarse. Un conjunto
    vacío es información, no un error.
* `coverage(probabilities, labels, q_hat)`: cuántas veces estuvo la etiqueta verdadera en su
  conjunto, y lo grandes que fueron los conjuntos. Una cobertura del 90 % con conjuntos de dos
  etiquetas se consigue sin saber nada.
* `adaptive_coverage(probabilities, labels, scores, alpha, gamma)`: el recorrido adaptativo,
  con el nivel de cada observación.

### Las reglas

* El cuantil es la puntuación `⌈(n + 1)(1 − α)⌉`-ésima, no la `⌈n (1 − α)⌉`-ésima: la
  corrección de muestra finita.
* Si ese índice se sale de la muestra (menos de 1/α − 1 puntuaciones), el umbral es 1 y
  todo conjunto lleva las dos etiquetas (`degenerate`). Es lo que esa muestra permite.
* Los conjuntos se deciden en el espacio de las puntuaciones (`1 − p ≤ q`), nunca como
  `p ≥ 1 − q`. La resta pierde los empates exactos: con probabilidades cuantizadas, a
  CryptoWorld le costó quince puntos de cobertura.
* Por defecto, α = 10 %, γ = 0,01 y un mínimo de 30 puntuaciones, como en CryptoWorld.

### Lo que cambia respecto a CryptoWorld, a propósito

* **El nivel adaptativo cumple su cota.** CryptoWorld tiene dos fallos en el recorrido
  adaptativo:
  * Cuando el nivel pide un cuantil fuera de la muestra (por debajo de 1/(n + 1)), toma la
    mayor puntuación de la calibración. Pero `calibrate` acepta las dos etiquetas en ese mismo
    caso.
  * Además, no deja bajar el nivel de 0,0001.

  Si el modelo empeora más allá de todo lo que vio al calibrarse, los dos fallos se suman: el
  conjunto sigue fallando y el suelo se traga parte de cada fallo. Con un modelo que se da la
  vuelta tras la calibración (SINTÉTICO, α = 10 %):

  | Observaciones | Umbral fijo | CryptoWorld adaptativo | Finances | Cota de Gibbs y Candès |
  | ---: | ---: | ---: | ---: | ---: |
  | 300 | 73 % | 31 % | 13 % | 44 % |
  | 1.000 | 71 % | 27 % | 11 % | 20 % |
  | 3.000 | 71 % | 26 % | 10 % | 13 % |

  Aquí, fuera de la muestra el conjunto lleva las dos etiquetas, y el nivel no tiene suelo:
  por debajo de cero también las lleva. El techo, 1 − 0,0001, se mantiene. Solo puede dejar
  el error por debajo de α, que es el lado seguro.
* **Sin calibración suficiente, `None`.** No hay un diccionario con `available: False`, y el
  recorrido adaptativo tampoco existe.
* **Entradas válidas o error.** Son un `ValueError`, no se truncan ni se saltan:
  * una probabilidad fuera de [0, 1];
  * una etiqueta que no es 0 ni 1;
  * una puntuación no finita;
  * dos listas de distinta longitud.
* **Las cifras sin redondear.** CryptoWorld redondea el umbral a seis decimales y los
  porcentajes a dos.

### Paridad

* **Cómo se graba.** `just record-parity` ejecuta el `conformal` de CryptoWorld sobre
  probabilidades y resultados SINTÉTICOS, grabados con él (`cryptoworld_conformal.json`).
  Hay ocho casos:
  * un modelo con algo de acierto, a tres tasas de error;
  * uno con probabilidades cuantizadas, cuyo umbral cae en un empate exacto;
  * uno muy acertado, cuyo umbral queda por debajo de un medio: los conjuntos vacíos;
  * uno que se da la vuelta tras la calibración;
  * una calibración demasiado pequeña para la tasa pedida y una demasiado corta.
* **Qué exige el test:**
  * las mismas puntuaciones, el mismo umbral y el mismo conjunto en cada probabilidad, con
    su umbral redondeado;
  * la misma cobertura;
  * el mismo recorrido adaptativo en los seis casos que no salen de la muestra.
  * En los dos que salen (el que se da la vuelta y la calibración pequeña), conjuntos de dos
    etiquetas fuera de la muestra, conjuntos mayores y un error menor o igual.

## Consecuencias

* Buena: el umbral de «no sé» sale de una tasa de error, no de una constante.
* Buena: la garantía adaptativa es la que dice el artículo. Un cambio de régimen se absorbe
  ensanchando los conjuntos, y se ve en la deriva del nivel.
* Buena: no necesita `scikit-learn`. Sirve para cualquier clasificador binario que dé una
  probabilidad.
* Mala: tras un cambio de régimen, los conjuntos crecen hasta casi dos etiquetas. Es el precio
  de no equivocarse más de lo pedido, y hay que enseñarlo así: «no sé» más a menudo.
* Neutra: aún no la usa nadie. El modelo de dirección (§4.9) la usará para decidir cuándo
  calla, en su propio PR.

## Más información

* Isaac Gibbs y Emmanuel Candès, «Adaptive Conformal Inference Under Distribution Shift»,
  *NeurIPS* 2021: la actualización del nivel y la cota del error medio.
* Anastasios Angelopoulos y Stephen Bates, «A Gentle Introduction to Conformal Prediction and
  Distribution-Free Uncertainty Quantification» (2021): el cuantil de muestra finita.
* La fase G4, la fila 21 y §4.9 del plan de integración con CryptoWorld.
