---
status: aceptado
date: 2026-12-04
decision-makers: Javier Fernández
---

# El generador genético: buscar estrategias en la gramática, sorteo a sorteo como CryptoWorld

## Contexto y problema

El Laboratorio (G4) busca estrategias en vez de escribirlas a mano. La gramática
([ADR-0050](0050-strategies-as-data.md)) dice qué es una estrategia y los vecinos
([ADR-0055](0055-strategy-robustness-suite.md)) la mueven sin cambiar su estructura. Falta
lo que la busca. CryptoWorld lo tiene repartido en dos módulos:

* `strategy_spec`: `random_spec` (una estrategia legal al azar), `mirror_spec` (la lógica
  contraria) y `catalog_version` (la huella del espacio de búsqueda);
* `strategy_generator`: el cruce, trece operadores de mutación más el de la dirección, y un
  algoritmo genético con torneo, elitismo, inyección de diversidad, islas, hipermutación y
  salón de la fama.

Su algoritmo recibe la función de *fitness* desde fuera, y así debe seguir: el núcleo no
sabe de mercados.

## Factores de decisión

* **Paridad sorteo a sorteo.** Con la misma semilla y el mismo *fitness*, las dos
  plataformas deben hacer la misma búsqueda. Así una ejecución de CryptoWorld se puede
  repetir aquí y sus pruebas se cuentan igual.
* **Contar las pruebas.** El Sharpe deflactado necesita el número de estrategias probadas,
  no el de generaciones.
* **Separar el dominio de la gramática del espacio de búsqueda.** Una estrategia escrita a
  mano puede usar una SMA de 300 velas. El generador explora de 5 a 200, y lo que encuentra
  debe quedarse dentro de lo que se le pidió explorar.
* **Sin dependencias nuevas** en el núcleo.

## Opciones consideradas

1. **Portar el generador de CryptoWorld con paridad**, sobre la forma JSON de la gramática y
   devolviendo `StrategySpec`.
2. **Una librería de algoritmos genéticos** (DEAP, pymoo) con operadores propios.
3. **Otro buscador**: búsqueda aleatoria pura u optimización bayesiana (Optuna).

## Decisión

Opción 1.

* Una librería (2) añade una dependencia y obliga igualmente a escribir los operadores, que
  son de la gramática. Además, su bucle no sortea en el mismo orden, así que la paridad se
  pierde.
* La búsqueda aleatoria (3) es el nulo contra el que se mide un buscador, no el buscador.
* Optuna ajusta parámetros continuos, no la estructura de una estrategia (qué condiciones,
  cómo se combinan, qué lado opera).

### Qué hay

**`analytics/search/generator.py`**

* `random_spec(rng, search)`: una estrategia legal al azar.
  * Cada bloque lleva de una a tres condiciones de los cinco tipos: umbrales el 28 %, cruces
    el 20 %, comparaciones el 20 %, pendientes el 12 % y patrones el 20 %.
  * El 15 % de las condiciones que lo admiten salen negadas.
  * Las barreras, el *sizing* y el filtro de régimen son opcionales.
* `SearchDirection`: el lado que explora la búsqueda.
  * Largo, corto o ambos fijan la dirección.
  * `AUTO` la sortea (37,5 % largo, 37,5 % corto, 25 % ambos) y la deja evolucionar como un
    gen más. Ambos pesa menos porque tiene el doble de bloques y es la familia más fácil de
    sobreajustar.
* `in_search_space(spec)`: si cada número está dentro de su rango de búsqueda. Es lo que
  CryptoWorld comprueba en `validate_spec`.
* `catalogue_version()`: la huella del catálogo y de los operadores.
* `mirror(spec)`: la lógica contraria. Un umbral se refleja dentro del rango de su
  oscilador, los operadores se invierten y cada patrón pasa a su espejo. Lo que no tiene
  lado no cambia: los patrones neutros y los osciladores de intensidad (ADX, ATR %,
  volumen relativo).
* `seeds(search)`: las clásicas orientadas al lado de la búsqueda. Una búsqueda de cortos
  empieza desde sus espejos; una de ambos lados, desde cada clásica con su espejo como lado
  corto. El espejo solo sirve para sembrar: el lado corto de una estrategia no es el espejo
  del largo.

**`analytics/search/genetic.py`**

* `crossover(a, b, rng)`: la entrada de un progenitor y la salida del otro, y lo mismo con
  el lado corto, por separado. Las barreras, el *sizing* y el régimen se heredan de
  cualquiera de los dos. Dos estrategias de distinta dirección no se cruzan.
* `mutate(spec, rng, search)`: los operadores se prueban en orden aleatorio. Gana el primero
  que cambia la estrategia (otro *hash*) y la deja legal y dentro del espacio de búsqueda.
  Los operadores son:
  * mover los parámetros o un umbral;
  * invertir un operador;
  * cambiar un patrón;
  * cambiar cómo combina un bloque, o su `k`;
  * negar;
  * sustituir, añadir o quitar una condición;
  * volver a sortear las barreras, el *sizing* o el régimen;
  * con `AUTO`, cambiar la dirección.
* `evolve(fitness, config, on_generation)`: el bucle, con estos mecanismos:
  * torneo, cruce y mutación, con elitismo y estrategias aleatorias inyectadas en cada
    generación;
  * islas que evolucionan aparte y pasan sus mejores a la siguiente, en anillo;
  * hipermutación cuando el mejor se estanca;
  * salón de la fama con las mejores estrategias distintas que se han visto;
  * telemetría por generación (`Generation`), que es lo que enseñará la pantalla del
    Laboratorio.

  Devuelve `Evolution`. Su campo `evaluations` cuenta las estrategias distintas puntuadas,
  porque el *fitness* se llama una vez por *hash*: es la *N* de la deflación.
* **Un *fitness* que no existe no es un cero.** Si el *fitness* devuelve NaN (por ejemplo,
  una estrategia que no operó), la estrategia queda la última. Cuenta como prueba y no entra
  en la media de su generación.

### Paridad

Hay una fixture nueva, `tests/fixtures/parity/cryptoworld_generator.json`, grabada con
`just record-parity`. Guarda lo que hizo el propio código de CryptoWorld con las 67
estrategias de la paridad de la gramática:

* la huella del catálogo;
* 36 estrategias sorteadas en cada dirección fija;
* el espejo de cada estrategia;
* las semillas de los cuatro modos;
* 536 mutaciones en cadena, cuatro seguidas por estrategia, con su dirección fija y con
  `auto`;
* 134 cruces;
* cuatro búsquedas genéticas completas (una isla y tres, todas las direcciones e
  hipermutación). Usan un *fitness* SINTÉTICO, leído del *hash* de cada estrategia, para que
  las dos plataformas puntúen igual la misma estrategia.

Todo coincide: JSON, *hash*, poblaciones, salón de la fama e historia.

Dos diferencias, deliberadas:

* **Tras una migración, las islas rellenan los duplicados con estrategias de la dirección
  de la búsqueda.** CryptoWorld las rellena siempre con estrategias largas, aunque la
  búsqueda sea de cortos. En las búsquedas grabadas no ocurre.
* **El vecino conserva la ventana que necesita un patrón negado**
  ([ADR-0055](0055-strategy-robustness-suite.md)).
  * El operador que mueve los parámetros reproduce el *jitter* de CryptoWorld
    (`jittered(..., negations=False)`), que puede romper esa regla.
  * El resultado roto se descarta, como lo descarta CryptoWorld, y se prueba el operador
    siguiente.

### Ampliación (09-12-2026): varios objetivos a la vez, NSGA-II

Un *fitness* escalar decide de antemano cuánto retorno vale un punto de *drawdown*. NSGA-II
(Deb et al., 2002) no lo decide: se queda con las estrategias que ninguna otra mejora en
todos los objetivos a la vez, la **frontera de Pareto**, y deja el compromiso a quien elige.
CryptoWorld lo tiene en `strategy_nsga`; se porta con la misma paridad sorteo a sorteo.

**`analytics/search/pareto.py`**

* `dominates(a, b)`: `a` es al menos igual de buena en todo y mejor en algo. Todos los
  objetivos se maximizan; quien llama invierte el signo de lo que minimiza (un *drawdown*).
* `non_dominated_fronts(values)`: la ordenación rápida por frentes. El primero es la
  frontera; el segundo, lo que solo el primero domina, y así sucesivamente.
* `crowding_distance(front, values)`: lo sola que está cada estrategia en su frente. Los
  extremos de cada objetivo valen infinito y nunca se descartan, para que la frontera no se
  encoja.
* `evolve_pareto(objectives, config, on_generation)`: el bucle.
  * Torneo binario: gana el frente más bajo y, en el mismo frente, la más sola.
  * El cruce y la mutación del algoritmo genético de arriba.
  * Selección elitista: padres e hijos juntos, frentes enteros mientras quepan y, del
    primero que no cabe, las más solas.
  * Telemetría por generación (`ParetoGeneration`): cuántos frentes, la frontera entera y
    el mejor valor de cada objetivo.

  Devuelve `ParetoSearch` con la frontera de la última generación. Los objetivos se piden
  una vez por *hash*, así que `evaluations` es la *N* de la deflación, como en `evolve`.

**Paridad** (`tests/fixtures/parity/cryptoworld_pareto.json`). Coinciden con CryptoWorld:

* los frentes y las distancias de cuatro conjuntos SINTÉTICOS de objetivos (de dos a cuatro
  objetivos, uniformes o con pocos niveles para que haya empates);
* cuatro búsquedas completas con objetivos SINTÉTICOS que las dos plataformas calculan
  igual: dos y tres números leídos del SHA-256 del *hash*, dos con empates, y las
  condiciones de entrada frente a las de salida (el test de CryptoWorld). Coinciden la
  frontera final, sus valores, la de cada generación y el número de evaluaciones.

Dos diferencias, deliberadas:

* **Explora el lado que se le pide.** La de CryptoWorld solo busca estrategias largas.
* **Una estrategia sin un valor finito en cada objetivo pierde frente a cualquiera que los
  tenga.** En CryptoWorld un NaN no es ni mejor ni peor que nada, así que podía llegar a la
  frontera. Su Laboratorio lo evitaba devolviendo −99 en las estrategias degeneradas.

Los objetivos que usará el Laboratorio (Sharpe fuera de muestra, *drawdown* y sobreajuste,
como en CryptoWorld) y la pantalla de la frontera llegan con su integración, después de que
se cierre la medida del Laboratorio en mundos nulos.

### Ampliación (13-12-2026): la frontera de lo probado

La búsqueda del Laboratorio sigue siendo escalar: optimiza su puntuación
([ADR-0060](0060-laboratory-fitness-and-gate.md)), que resume en un número cuánto retorno
vale un punto de *drawdown*. Lo que no se veía era ese compromiso. Ahora cada búsqueda
publica, además, la frontera de Pareto de **todo lo que puntuó**, con los tres objetivos del
NSGA-II de CryptoWorld:

1. la media del Sharpe anualizado de los tramos de prueba del *walk-forward*;
2. el peor *drawdown* del *backtest* sobre la historia buscada (más cerca de cero, mejor);
3. lo que el Sharpe perdió fuera de muestra (menos, mejor).

**`analytics/search/pareto.py`**: `pareto_front(objectives)` devuelve las posiciones de lo
que nada domina. Recorre los puntos ordenados de mayor a menor y guarda uno si ningún
miembro de la frontera lo domina. Un test con Hypothesis comprueba que coincide siempre con
el primer frente de `non_dominated_fronts`.

**`domain/laboratory.py`**: `Laboratory.frontier` es una tupla de `FrontierPoint`
(estrategia, puntuación y los tres objetivos), de mejor a peor Sharpe fuera de muestra.

* Se calcula sobre la memoria de la búsqueda (cada *hash* puntuado una vez), no sobre la
  última población: lo que el algoritmo descartó por el camino también es lo probado.
* Quedan fuera las estrategias que el *backtest* rechazó, las que operaron menos que el
  mínimo (con casi ninguna operación su *drawdown* no dice nada; CryptoWorld las puntúa las
  últimas) y las que no tienen un valor finito en cada objetivo.
* No es un veredicto. Todo se mide sobre la historia buscada, sin el tramo final y sin
  deflactar por las pruebas. Cada punto dice si la puerta lo probó; la puerta no cambia.

**API y web**: `LaboratoryOut.frontier` (`ParetoPointOut`, con su nota de metodología
`laboratory_frontier`). La pantalla del trabajo dibuja la frontera sobre dos de sus tres
objetivos, *drawdown* en horizontal y Sharpe en vertical, con las candidatas de la puerta en
su propio color. Al lado, una tabla con los tres: en ese plano, un punto de la frontera puede
parecer batido por otro que es peor en el tercero.

Sigue pendiente un modo NSGA-II del propio Laboratorio, con `evolve_pareto` y estos
objetivos. Este paso solo enseña lo que la búsqueda escalar ya probó.

## Consecuencias

* Buena: la misma semilla y el mismo *fitness* dan la misma búsqueda en las dos
  plataformas, comprobado en cada paso.
* Buena: el número de pruebas sale de la propia búsqueda, listo para el Sharpe deflactado y
  para el registro de experimentos.
* Buena: el espacio de búsqueda es explícito. Su huella (`catalogue_version`) dice cuándo
  dos ejecuciones son comparables.
* Mala: `evolve` optimiza lo que se le dé, también el retorno dentro de muestra. El
  Laboratorio tiene que darle un *fitness* honesto:
  * fuera de muestra;
  * con la *N* del registro;
  * con la puerta de los mundos nulos ([ADR-0056](0056-null-worlds.md)).

  Eso es el paso siguiente de G4 (`services/research.py`), no este módulo.
* Mala: el bucle es Python puro y secuencial. Lo caro es el *fitness* (un *backtest* por
  estrategia), que el Laboratorio podrá paralelizar fuera del bucle.
* Neutra: NSGA-II (varios objetivos a la vez, la frontera de Pareto) llegó después, en la
  ampliación de arriba. La frontera no es un veredicto: cada estrategia suya pasa por la
  misma puerta que las del algoritmo escalar.

## Más información

* Holland, J. H. (1975). *Adaptation in Natural and Artificial Systems*. University of
  Michigan Press.
* Whitley, D., Rana, S. y Heckendorn, R. B. (1999). *The island model genetic algorithm*.
  Journal of Computing and Information Technology, 7(1).
* Deb, K., Pratap, A., Agarwal, S. y Meyarivan, T. (2002). *A fast and elitist
  multiobjective genetic algorithm: NSGA-II*. IEEE Transactions on Evolutionary
  Computation, 6(2).
* Bailey, D. H. y López de Prado, M. (2014). *The deflated Sharpe ratio*. Journal of
  Portfolio Management, 40(5).
