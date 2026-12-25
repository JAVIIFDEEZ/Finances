---
status: aceptado
date: 2026-12-10
decision-makers: Javier Fernández
---

# Triple barrera y meta-etiquetado: qué pasó primero tras cada entrada

## Contexto y problema

Una regla de salida fija («vende cuando el RSI cruce 70») responde a la pregunta equivocada.
Lo que hay que saber de una entrada es **qué llegó primero**: el objetivo, el *stop* o el final
del tiempo concedido sin ninguno de los dos. Es la triple barrera de López de Prado (*Advances
in Financial Machine Learning*, cap. 3), y es la base del meta-modelo del Laboratorio. Un
modelo primario (la señal de una estrategia) decide la dirección; el meta-modelo aprende
**cuándo acierta**, y su probabilidad dimensiona la apuesta.

CryptoWorld la tiene en `labeling.py`:

* la volatilidad realizada antes de cada vela;
* la triple barrera, a múltiplos de esa volatilidad;
* los pesos por unicidad media;
* el meta-etiquetado;
* el tamaño de la apuesta.

Sobre esa base, `meta_model.py` entrena un bosque aleatorio y `meta_sizing.py` lo lleva al
dimensionado por convicción. El plan la sitúa en la fila 34 (`analytics/labeling.py`, G4). Es
la primera de las tres piezas: el meta-modelo necesita `scikit-learn` y va en un PR aparte
(`investinglab[ml]`, §4.9 del plan).

## Factores de decisión

* **Las mismas etiquetas que CryptoWorld**, entrada a entrada, salvo lo que choque con una
  regla de la plataforma.
* **Nunca inventar datos.** Ni una volatilidad que no se puede medir, ni un final que los datos
  no muestran.
* **Cortos de verdad.** El motor de Finances opera largos y cortos
  ([ADR-0049](0049-backtest-engine.md)).
* **Las mismas convenciones que el motor:** las barreras se llenan a su precio dentro de la
  vela, y si una vela toca las dos, gana el *stop*.

## Opciones consideradas

1. **Copiar `labeling.py` tal cual.** Rellena la volatilidad de las primeras velas con una
   medida después y da por agotado el horizonte de lo que los datos cortaron.
2. **La versión de `mlfinlab`** (volatilidad exponencial, barreras en fechas). Otros números,
   sin paridad posible, y una dependencia más.
3. **El cálculo de CryptoWorld, con lo que no se sabe sin etiquetar**, y con la geometría de
   cada lado: elegida.

## Decisión

### Dónde vive

`analytics/labeling.py`, funciones puras sobre *arrays* y posiciones de velas:

* `realized_volatility(close, window)`: la desviación típica muestral de los `window`
  retornos **anteriores** a cada vela. Deja fuera el de la propia vela, como CryptoWorld.
* `triple_barrier(close, high, low, entries=, sides=, barriers=)`: devuelve `BarrierLabels`
  con la salida, el resultado (`Outcome.TARGET`, `STOP` o `TIME`) y los precios de cada
  entrada, y cuántas no se etiquetaron y por qué (`warming`, `flat`, `unresolved`).
* `average_uniqueness(entries, exits)`: el peso de cada etiqueta.
* `meta_labels(labels, hurdle=)`: `MetaLabels`, el acierto de cada operación y su peso.
* `bet_size(probability, max_fraction, floor)`: de la probabilidad de acierto a la fracción
  del capital.

### Las reglas

* `Barriers`: el objetivo y el *stop* a `profit_mult` y `stop_mult` volatilidades de la
  entrada, y la barrera vertical `horizon` velas después. Por defecto, las de CryptoWorld:
  2, 1, 10 y una ventana de 20.
* La entrada es el cierre de su vela. Desde la siguiente se mira el máximo y el mínimo de cada
  vela, el *stop* primero.
* El objetivo y el *stop* se llenan a su precio; el tiempo, al cierre de la vela vertical.
* La unicidad cuenta la concurrencia de la vela de entrada a la de salida, ambas incluidas (el
  *snippet* 4.1 de López de Prado y CryptoWorld).
* Bajo el suelo de convicción (0,5) el tamaño es cero. Por encima crece lineal hasta
  `max_fraction`: el Kelly completo apuesta de más cuando la probabilidad es estimada.

### Lo que cambia respecto a CryptoWorld, a propósito

* **Sin volatilidad antes de tener una ventana.** CryptoWorld rellena las primeras velas con la
  primera volatilidad que mide, que usa retornos posteriores a ellas, y cuenta un retorno de
  cero antes del primer cierre. Aquí esas velas no tienen volatilidad y su entrada no se
  etiqueta: se cuenta en `warming`.
* **Una entrada cuyo horizonte pasa del final de los datos** sin tocar una barrera queda sin
  resolver (`unresolved`). CryptoWorld la etiqueta como agotada al último cierre, con un
  horizonte que no se cumplió.
* **El corto tiene su geometría.** Su objetivo queda debajo y su *stop* encima, cada uno con su
  múltiplo. CryptoWorld etiqueta todo como largo y solo cambia el signo. Con múltiplos
  distintos, eso intercambia el objetivo y el *stop* de un corto; y si una vela toca las dos
  barreras, le da al corto su objetivo en lugar de su *stop*.
* **El acierto puede exigir superar un umbral** (`hurdle`): los costes de ida y vuelta, por
  ejemplo. Una operación que gana menos de lo que paga no acierta.
* **Las cifras sin redondear.** CryptoWorld redondea a seis decimales.
* **Entradas válidas o error.** Unas entradas desordenadas, fuera de la serie o con un lado
  que no es 1 ni −1 son un `ValueError`, no se saltan en silencio.

### Paridad

* **Cómo se graba.** `just record-parity` ejecuta el `labeling` de CryptoWorld sobre las velas
  diarias y horarias de BTC/USDT (`cryptoworld_labeling.json`).
* **Qué se graba:**
  * la volatilidad con ventanas de 20 y 60;
  * la triple barrera con tres geometrías (la suya por defecto, una simétrica y una ancha),
    primero con todas las velas como entradas y luego con un sorteo de una de cada cuatro;
  * la unicidad y el meta-etiquetado de cada caso;
  * el tamaño de la apuesta en una rejilla de probabilidades.
* **Qué exige el test:**
  * la misma volatilidad desde la vela `window + 1`;
  * en cada entrada etiquetada aquí, la misma salida y el mismo resultado, con los mismos
    precios, volatilidad y retorno dentro de su redondeo;
  * que las entradas que solo etiqueta CryptoWorld sean las de las dos primeras diferencias;
  * la misma unicidad de sus propias etiquetas;
  * los mismos aciertos;
  * el mismo tamaño de apuesta.
  * Con barreras simétricas, un corto es el espejo de un largo salvo donde una vela toca las
    dos: ahí gana el *stop* de cada lado. Pasa en 18 de 374 entradas diarias.

## Consecuencias

* Buena: las etiquetas que necesita el meta-modelo, con las convenciones del motor y los
  mismos números que CryptoWorld donde los dos saben la respuesta.
* Buena: no se etiqueta lo que no se sabe. Un meta-modelo no aprende de horizontes cortados
  por el final de los datos.
* Buena: sirve para cortos, que el Laboratorio ya genera.
* Mala: se etiquetan menos entradas que en CryptoWorld: las `vol_window + 1` primeras velas y
  las del final sin resolver.
* Neutra: la usa el meta-modelo ([ADR-0066](0066-meta-model-and-conviction-sizing.md)). Sus
  barreras se piden con el dimensionado por convicción (`POST /api/v1/jobs/conviction`), y la
  web enseña cuántas señales tocaron antes cada una, con su nota de metodología.

## Más información

* [ADR-0049](0049-backtest-engine.md) (motor: barreras dentro de la vela, cortos y dimensionado
  por convicción) y [ADR-0052](0052-significance-and-purged-validation.md) (particiones
  purgadas, que el meta-modelo necesitará).
* Marcos López de Prado, *Advances in Financial Machine Learning* (Wiley, 2018): caps. 3
  (triple barrera y meta-etiquetado), 4 (unicidad media) y 10 (tamaño de la apuesta).
* La fase G4 y la fila 34 del plan de integración con CryptoWorld.
