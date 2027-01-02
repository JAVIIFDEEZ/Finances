---
status: aceptado
date: 2026-12-10
decision-makers: Javier Fernández
---

# Meta-modelo y dimensionado por convicción, solo si la ventaja no es suerte

## Contexto y problema

La triple barrera ([ADR-0065](0065-triple-barrier-labelling.md)) dice qué pasó primero tras
cada entrada. Faltan las otras dos piezas de la fila 34 del plan:

* **El meta-modelo.** La señal de una estrategia (el modelo primario) ya eligió dónde entrar.
  El meta-modelo no repite esa elección: aprende **cuándo acierta** a partir del estado del
  mercado en cada entrada. Es López de Prado (*Advances in Financial Machine Learning*,
  cap. 3.6), y en CryptoWorld es `meta_model.py`.
* **El dimensionado por convicción.** La probabilidad de acierto se convierte en una fracción
  del capital, y se mide fuera de muestra si eso mejora la estrategia. En CryptoWorld es
  `meta_sizing.py`.

Las dos necesitan un bosque aleatorio. El plan (§4.9) pide `scikit-learn` como *extra*
opcional del núcleo, `investinglab[ml]`, igual que `plots` para matplotlib: quien solo quiere
carteras no carga con él.

Al portar `meta_model.py` apareció un problema de fondo. CryptoWorld llama **utilizable** a un
meta-modelo cuya precisión supera la tasa de acierto del primario en dos puntos con cinco
operaciones o más. Sobre sus propias velas graba ocho meta-modelos y llama utilizables a tres.
Con sus propias probabilidades, ninguno de los tres supera a la tasa de acierto del primario
más allá del azar (el valor p, con las operaciones contadas por su unicidad):

| Caso | Operaciones elegidas | Precisión | Tasa del primario | p (unilateral) |
| --- | --- | --- | --- | --- |
| Diario, barreras 2/1/10 | 65 | 36,9 % | 33,7 % | 0,72 |
| Horario, barreras 1/1/5 | 39 | 46,2 % | 42,2 % | 0,48 |
| Horario, barreras 1/1/5, una de cada dos | 7 | 71,4 % | 38,1 % | 0,09 |

## Factores de decisión

* **Las mismas cifras que CryptoWorld** donde el cálculo es el mismo: los rasgos, la partición,
  la purga y la evaluación.
* **Una ventaja no se anuncia si cabe en el azar.** Es la regla de toda la validación de la
  plataforma ([ADR-0052](0052-significance-and-purged-validation.md),
  [ADR-0054](0054-robustness-verdict-and-bias-checks.md)).
* **Fuera de muestra o nada.** Un meta-modelo medido sobre las operaciones con las que aprendió
  siempre mejora, y en falso.
* **Un núcleo ligero.** `scikit-learn` no puede ser una dependencia de quien no lo usa.
* **Las convenciones del motor** ([ADR-0049](0049-backtest-engine.md)): la señal y su tamaño
  se leen al cierre y se ejecutan en la apertura siguiente.

## Opciones consideradas

1. **Copiar `meta_model.py` y `meta_sizing.py` tal cual.** Conserva su regla de «utilizable»,
   que dimensionaría con ruido.
2. **Un modelo propio sin `scikit-learn`** (una regresión logística en NumPy). Sin dependencia
   nueva, pero sin paridad posible y sin el bosque, que captura interacciones entre rasgos.
3. **El bosque de CryptoWorld, con una prueba de significación y las reglas de la plataforma**:
   elegida.

## Decisión

### Dónde vive

* `analytics/metamodel.py`, sobre *arrays* y tablas de rasgos:
  * `market_features(close, high, low, volume)`: el estado del mercado en cada cierre, con lo
    que se sabe en ese cierre. Son los rasgos de CryptoWorld:
    * retornos a 1, 5 y 20 velas;
    * la volatilidad de las 20 anteriores y su cociente con la de 60;
    * la distancia a la media de 50;
    * la caída desde el máximo de 60;
    * el rango de la vela;
    * el volumen frente a su media de 20, si hay volumen.
  * `fit_meta_model(...)` y `train_meta_model(features, labels, hurdle=)`: el modelo y su
    evaluación (`MetaEvaluation`), o por qué no lo hay (`Refusal`).
  * `conviction(model, features, bars, max_fraction=, floor=)`: el tamaño de cada señal.
* `domain/conviction.py`: `conviction_overlay(series, strategy, costs=, trade_from=, config=)`
  lleva todo a una estrategia de la gramática y devuelve un `ConvictionOverlay`:
  * las etiquetas y el meta-modelo;
  * los tamaños;
  * el *backtest* sin y con convicción, sobre el mismo tramo de prueba;
  * o el motivo por el que no se aplicó (`OverlayRefusal`).
* `backtest_strategy(..., conviction=)`: el motor ya dimensionaba por convicción
  ([ADR-0049](0049-backtest-engine.md)); ahora una estrategia de la gramática también.
* `tk.conviction(symbol, strategy, ...)`: lo mismo sobre las velas y el mercado de un activo.

### Las reglas

* **El bosque es el de CryptoWorld:**
  * 200 árboles de profundidad 4;
  * hojas de al menos 10 operaciones;
  * clases equilibradas;
  * cada operación pesa su unicidad media.
* **La partición es temporal, nunca aleatoria**, que entrenaría con el futuro:
  * aprende con el primer 70 % de las operaciones y se juzga con el último 30 %;
  * se purgan las operaciones de entrenamiento cuya salida llega a 10 velas (el embargo) del
    primer día de prueba;
  * se necesitan 40 operaciones para aprender y 10 para juzgar.
* **El acierto es superar los costes.** Una operación acierta si gana más que su ida y vuelta:
  dos veces la comisión y el deslizamiento, más el impuesto.
* **Utilizable** exige tres cosas:
  * que elija al menos 5 operaciones;
  * que su precisión supere en 2 puntos la tasa de acierto de operarlas todas;
  * y que la supere **más allá del azar**: una prueba binomial unilateral al 5 %, con las
    operaciones elegidas contadas por su unicidad. Dos operaciones sobre las mismas velas son
    más o menos una observación.
* **El tamaño:**
  * nada por debajo de una probabilidad de 0,5;
  * por encima, lineal hasta el techo;
  * el techo es la fracción de la propia estrategia: un meta-modelo solo reduce una posición,
    nunca la aumenta ni le da la vuelta.
  * Un meta-modelo no utilizable, o una señal cuyos rasgos aún no se conocen, opera a tamaño
    completo: sin una convicción medida, la señal opera como lo haría sin ella.
* **La medida del dimensionado es fuera de muestra:**
  * la misma estrategia, sin y con convicción;
  * desde la primera vela con la que el meta-modelo no aprendió;
  * con un tramo de al menos 30 velas.
* **No se aplica sin motivo.** El dimensionado se rechaza, y se dice por qué, en estos casos:
  * la estrategia dimensiona por riesgo (`incompatible_sizing`);
  * hay menos de 60 señales (`insufficient_events`);
  * ninguna se pudo etiquetar (`unlabelable`);
  * el meta-modelo no es utilizable (`no_edge`);
  * el tramo de prueba es corto (`short_holdout`).

  Filtrar con ruido es peor que no filtrar.

### El *extra* `ml`

* `investinglab[ml]` instala `scikit-learn>=1.10.0`. El grupo de desarrollo lo incluye, así
  que `uv sync --all-groups` lo trae.
* Un contrato de `import-linter` prohíbe importar `sklearn` en `investinglab` y en
  `investinglab_api`, salvo en `analytics.metamodel`. Ahí se importa de forma diferida, al
  entrenar.
* Sin el *extra*, entrenar es un `ImportError` que dice cómo instalarlo. Importar el módulo no
  falla.

### Lo que cambia respecto a CryptoWorld, a propósito

* **La prueba de significación.** Es el cambio de fondo. Con ella, ninguno de los tres modelos
  que CryptoWorld llama utilizables lo es aquí.
* **Sin operaciones elegidas no hay precisión ni ventaja.** Valen `None`, no cero.
* **Los dos lados.** Un corto se etiqueta como corto ([ADR-0065](0065-triple-barrier-labelling.md)).
  CryptoWorld dimensiona largos.
* **El acierto descuenta los costes.** En CryptoWorld basta un retorno positivo.
* **El tramo de prueba conserva su calentamiento.** Los dos *backtests* operan desde la
  primera vela de prueba con las señales de toda la historia (`trade_from`). CryptoWorld
  recompila las señales solo sobre el tramo de prueba, donde los indicadores vuelven a
  calentar y se pierden las primeras.
* **Un rasgo desconocido no se rellena.** La operación cuyos rasgos aún calientan no entrena ni
  se juzga. CryptoWorld rellena la volatilidad con una posterior (como en la triple barrera).

### Paridad, y lo que no puede tenerla

* **Cómo se graba.** `just record-parity` ejecuta el `meta_model` de CryptoWorld sobre las
  velas diarias y horarias de BTC/USDT, con dos geometrías de barreras y dos cadencias de
  entradas: ocho meta-modelos (`cryptoworld_meta.json`). Graba sus rasgos, sus etiquetas, sus
  pesos, su resultado y las probabilidades de su bosque en el tramo de prueba.
* **Qué exige el test:**
  * los mismos rasgos desde que se conocen: la volatilidad desde la vela 21, su cociente
    desde la 61;
  * las mismas operaciones, la misma partición y la misma purga;
  * sobre las probabilidades del bosque de CryptoWorld, la misma evaluación (precisión,
    tasa de acierto, ventaja y operaciones elegidas) y su misma regla de «utilizable»;
  * que los tres que llama utilizables no superen la prueba de significación.
* **Los árboles no tienen paridad.** `scikit-learn` 1.9 cambió cómo entran los pesos
  (`class_weight` y `sample_weight`) en el *bootstrap* del bosque:
  * de la 1.5.1 a la 1.8.0, las probabilidades son idénticas;
  * en la 1.9.0 y la 1.10.0 difieren hasta en 0,10;
  * sin pesos, los bosques coinciden.

  Por eso CryptoWorld se graba con la 1.5.1 que fija su entorno (`just record-parity` la
  pasa con `--with`), y la evaluación se compara sobre sus probabilidades, no sobre las de un
  bosque nuevo.

### Mundos nulos

Cada noche y en los PR que tocan la triple barrera, el meta-modelo o el dimensionado,
`tests/nightly/test_conviction_null_worlds.py` mide cuántas veces se aplica el dimensionado
donde no hay nada que aprender ([ADR-0056](0056-null-worlds.md)).

* **Los mundos.** Son SINTÉTICOS: 40 caminos aleatorios y 40 *bootstraps* estacionarios de
  los retornos diarios grabados de BTC/USDT, de 3.000 velas cada uno.
  * No caben en los 396 reales: con ellos, ninguna estrategia clásica tiene las 60 señales que
    necesita un meta-modelo.
  * Por eso `null_series` acepta ahora una longitud, como ya hacía `edge_series`. La
    permutación por bloques no puede alargarse, porque solo reordena los movimientos reales.
* **Qué se mide.** En cada mundo, el meta-modelo de cada estrategia clásica. El que no llega a
  entrenarse no cuenta: el dimensionado no se habría podido aplicar.
* **Lo medido** (Wilson al 95 %):

  | Mundo | Meta-modelos | Aplicados | Mejoran | Tasa | IC 95 % |
  | --- | ---: | ---: | ---: | ---: | --- |
  | Camino aleatorio | 222 | 1 | 1 | 0,5 % | 0,1 % a 2,5 % |
  | *Bootstrap* | 212 | 2 | 2 | 0,9 % | 0,3 % a 3,4 % |
  | Momento fuerte (0,8) | 234 | 12 | 10 | 5,1 % | 3,0 % a 8,7 % |

* **Qué exige el test:**
  * en los mundos sin ventaja, un 5 % de aplicaciones como mucho, sin duda;
  * en los de momento, más aplicaciones que sin ventaja, sin duda;
  * y que mejoren la mayoría de las que se aplican. Una puerta cerrada a todo pasaría la
    primera prueba por inútil.
* **La lectura.** La puerta es conservadora: deja pasar muy poco ruido y se abre a una ventaja
  real en una de cada veinte estrategias. Cuando se abre, casi siempre mejora la estrategia.

## Consecuencias

* Buena: el meta-modelo y el dimensionado de CryptoWorld, con las mismas cifras donde el
  cálculo es el mismo.
* Buena: no se dimensiona con ruido. Un meta-modelo solo cambia un tamaño si su ventaja supera
  al azar fuera de muestra.
* Buena: el núcleo sigue sin `scikit-learn`, y el contrato de importaciones lo vigila.
* Mala: los árboles dependen de la versión de `scikit-learn`. Una versión nueva puede mover
  las probabilidades, y la paridad no lo detecta. Los tests propios fijan los resultados que
  importan (qué se rechaza y por qué), no las probabilidades.
* Mala: la prueba de significación necesita muestra. Con cien operaciones de prueba, una
  ventaja real de pocos puntos no se distingue del azar y el dimensionado no se aplica.
* Buena: medido en mundos nulos, como el veredicto. Cada noche se comprueba que no dimensiona
  con ruido y que se abre donde hay ventaja.
* Mala: la potencia es baja. Con un momento fuerte, el dimensionado se aplica a una de cada
  veinte estrategias: es lo que cuesta no dimensionar con ruido.
* Neutra: se pide como trabajo en segundo plano (`POST /api/v1/jobs/conviction`) y se lee en
  la web desde el backtest de una estrategia, con sus notas de metodología (la triple barrera,
  el meta-modelo y el dimensionado). Queda pendiente dentro del Laboratorio como un paso más.

## Más información

* [ADR-0065](0065-triple-barrier-labelling.md) (las etiquetas),
  [ADR-0049](0049-backtest-engine.md) (el motor y su dimensionado por convicción) y
  [ADR-0052](0052-significance-and-purged-validation.md) (purga y embargo).
* Marcos López de Prado, *Advances in Financial Machine Learning* (Wiley, 2018): caps. 3.6
  (meta-etiquetado), 4 (unicidad media y *bootstrap* secuencial), 7 (purga y embargo) y 10
  (tamaño de la apuesta).
* La fase G4, la fila 34 y §4.9 del plan de integración con CryptoWorld.
