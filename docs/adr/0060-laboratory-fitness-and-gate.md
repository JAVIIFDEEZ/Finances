---
status: aceptado
date: 2026-12-07
decision-makers: Javier Fernández
---

# El Laboratorio: una puntuación fuera de muestra, la puerta del veredicto y un tramo final intacto

## Contexto y problema

El generador genético ([ADR-0059](0059-genetic-strategy-search.md)) busca lo que se le pida.
Hay que decidir tres cosas:

* con qué puntuación ordena las estrategias;
* qué tiene que superar una estrategia para darla por buena;
* cómo se cuenta lo que se probó.

Una búsqueda que puntúa el retorno dentro de muestra encuentra las estrategias que mejor se
ajustan a su historia, que son las que menos probabilidades tienen de funcionar después.

CryptoWorld lo resuelve en dos piezas:

* `strategy_evaluation.evaluate_fitness`: el Sharpe fuera de muestra de un *walk-forward*,
  neto de costes, con penalizaciones;
* `generate_strategies`: reserva el último tramo de la serie, registra las pruebas, pasa a
  las mejores por su *gating* y relanza la búsqueda si no llena el cupo.

## Factores de decisión

* **Nada de retorno dentro de muestra** en lo que decide la búsqueda.
* **La *N* real.** El Sharpe deflactado necesita cuántas estrategias se probaron, no cuántas
  se guardaron.
* **No inventar.**
  * Una estrategia que no operó fuera de muestra no tiene Sharpe: su puntuación no existe.
    No vale cero.
  * Una estrategia que el *backtest* rechaza no se midió, así que no cuenta como prueba.
* **Una sola puerta.** Finances ya tiene un veredicto de robustez
  ([ADR-0054](0054-robustness-verdict-and-bias-checks.md)), con su tasa de falsos positivos
  medida en mundos nulos ([ADR-0056](0056-null-worlds.md)). Un segundo juego de umbrales
  duplicaría la decisión.
* **Paridad** de lo que se porta tal cual.
* **Coste.** Una búsqueda hace cientos de *walk-forwards*.

## Opciones consideradas

1. **La puntuación de CryptoWorld, con el veredicto de Finances como puerta.**
2. **La puntuación y el *gating* de CryptoWorld.** Este *gating* son umbrales fijos: PBO ≤ 0,5,
   eficiencia *walk-forward* ≥ 0,4, percentil 5 del Monte Carlo > 0 y un mínimo de operaciones.
3. **Solo multiobjetivo** (NSGA-II, la frontera de Pareto) desde el principio.

## Decisión

Opción 1.

* La 2 tendría dos veredictos que pueden contradecirse. Además, sus umbrales no se han medido
  en mundos sin ventaja, y los del veredicto sí.
* La 3 no da una sola puntuación con la que ordenar el *gating*. NSGA-II llegará como otro
  modo de búsqueda, con la misma puerta.

### La puntuación (`analytics/search/fitness.py`)

`fitness(...)` recibe lo que midieron el *walk-forward* y el *backtest* y devuelve la
puntuación con cada término:

```
Sharpe fuera de muestra
  − 0,5 × lo que el Sharpe pierde de antes a después de cada corte
  − hasta 1 punto por operar menos que el objetivo
  − 0,02 por cada unidad de capital negociada por encima de 30
  − parsimonia × cada condición por encima de 3
  − 3 puntos si opera menos que el mínimo
```

* **Los objetivos de operaciones salen del número de cortes**
  (`trade_targets(splits)`). El mínimo es 4 operaciones por tramo y el objetivo, 10 por
  tramo: con cuatro cortes, 16 y 40. Es la regla de potencia de CryptoWorld. Con un número
  fijo, un histórico largo pediría seis operaciones por tramo, y la búsqueda derivaría hacia
  estrategias que operan una vez al mes.
* **La complejidad cuenta los dos lados.** Una estrategia de ambos lados ajusta el doble de
  condiciones a la misma historia.
* **Sin Sharpe fuera de muestra, la puntuación es `NaN`.** El algoritmo genético la deja la
  última y no la mete en la media de la generación.

### La puntuación sobre una serie (`domain/laboratory.py`)

`strategy_fitness(series, strategy, ...)` corre dos cosas:

* el *walk-forward* de Finances ([ADR-0055](0055-strategy-robustness-suite.md)), con la
  estrategia fija;
* el *backtest* del histórico entero, con el mercado: costes, *funding* y préstamo.

Las cifras que entran en la puntuación difieren de CryptoWorld a propósito:

* Los tramos de prueba operan con los indicadores ya calentados con las velas anteriores.
  CryptoWorld los recompila en frío.
* Un tramo sin operaciones no tiene Sharpe y no entra en la media. CryptoWorld lo cuenta
  como cero.

Si el *backtest* rechaza la estrategia, `strategy_fitness` no lanza el error: devuelve el
motivo en `refused`. Ocurre, por ejemplo, con un *sizing* por riesgo sin *stop*:
CryptoWorld lo trata en silencio como «todo el capital», y Finances se niega a inventar un
tamaño. También ocurre con una columna que la serie no tiene.

### El Laboratorio (`laboratory(series, config, ...)`)

1. **El último 20 % de la serie queda fuera.** Ni la búsqueda ni la puerta lo ven.
   * Hacen falta al menos 300 velas, y el tramo final tiene al menos 30.
   * Es el `_partition` de CryptoWorld.
2. **La búsqueda** puntúa cada estrategia distinta una sola vez: hay una memoria por *hash*
   compartida entre rondas.
3. **Las pruebas.** Cada estrategia que se pudo *backtestear* es una prueba.
   * `tried` las cuenta todas: es la *N*.
   * Una muestra uniforme (un reservorio de 300, el algoritmo R) aporta la varianza de los
     Sharpe y la matriz del PBO.
   * Una muestra de las mejores subestimaría esa varianza, y con ella el umbral del Sharpe
     deflactado.
   * Las rechazadas se cuentan aparte (`refused`) y no son pruebas.
4. **La puerta es el veredicto.** Las candidatas pasan por `strategy_robustness` en orden de
   puntuación, primero el salón de la fama y luego la población final.
   * Recibe la muestra de pruebas, la *N* y el salón de la fama como rivales de la
     selección.
   * `strategy_robustness` admite ahora `rivals` aparte de `trials`. Los rivales entran en el
     *walk-forward* y en la permutación de la selección; las pruebas, en el PBO y la
     deflación.
   * Aprueba lo que el veredicto da por **robusto**, con la política del veredicto.
   * Cada ronda tiene su cupo de intentos (`attempts`).
5. **Las rondas.** Si no hay bastantes robustas, la búsqueda vuelve a empezar con otra
   semilla (`semilla + 1009 × ronda`), como en CryptoWorld, y conserva lo ya puntuado.
6. **El tramo final** se opera una vez por candidata, con los indicadores calentados en las
   velas anteriores. Da tres estados (`Standing`):
   * **validada**: robusta, y gana (Sharpe > 0) en el tramo final;
   * **candidata**: robusta, pero el tramo final no la confirma (pierde o no opera);
   * **rechazada**: no es robusta.

   CryptoWorld llama «candidata» también a la rechazada. Aquí se separan.

Una búsqueda que vende en corto (corto, ambos o automática) en un mercado que no se puede
vender en corto se rechaza antes de empezar. De otro modo, el *backtest* rechazaría las
estrategias una a una y la búsqueda no encontraría nada sin decir por qué.

Los *presets* `fast`, `balanced` y `thorough` son los de CryptoWorld:

| | `fast` | `balanced` | `thorough` |
|---|---|---|---|
| Población | 24 | 40 | 60 |
| Generaciones | 8 | 15 | 25 |
| Islas | 1 | 2 | 3 |
| Cortes | 3 | 4 | 4 |
| Finalistas | 3 | 5 | 6 |
| Intentos | 6 | 12 | 18 |
| Rondas | 1 | 2 | 3 |
| Permutaciones | 40 | 120 | 250 |
| Simulaciones | 200 | 400 | 800 |

La parsimonia es 0,03 en los tres.

`tk.laboratory(symbol, ...)` lo corre sobre las velas y el mercado de un símbolo, con los
costes de su perfil y el *funding* de su perpetuo.

### Paridad

La fixture nueva es `tests/fixtures/parity/cryptoworld_fitness.json`. Guarda lo que dio el
propio `evaluate_fitness` de CryptoWorld para las 67 estrategias de la paridad de la
gramática, sobre las velas diarias, con tres y cuatro cortes: la puntuación y cada término.

Dados esos términos, `fitness` da la misma puntuación en los 134 casos, dentro del redondeo
a cuatro decimales de CryptoWorld. Coinciden también:

* la complejidad de cada estrategia;
* los objetivos de operaciones de uno a seis cortes.

Los casos cubren todas las penalizaciones: estrategias degeneradas, pérdida fuera de
muestra, rotación por encima de 30 y más de tres condiciones.

### Lo que no se porta, y por qué

* **El muestreo por bloques** (`block_sampling`). CryptoWorld lo tiene apagado por defecto
  porque su propia comprobación falló. El orden que daba se correlacionaba +0,10 con el del
  histórico entero (Spearman), cuando el criterio era 0,5.
* **El refinado de finalistas por vecinos, la validación en otros activos, la cascada de
  *retests* y el *sizing* por convicción.** Son pasos posteriores de G4, con la misma
  puerta. El libro sin correlaciones llegó después (abajo).

### Ampliación (09-12-2026): el libro sin correlaciones

Cinco estrategias que pasan la puerta pueden ser cinco formas de escribir la misma ventaja:
sus retornos se mueven juntos, y tenerlas todas es tener una cinco veces. CryptoWorld lo
resuelve con `decorrelate_finalists`; se porta con paridad en `analytics/search/book.py`.

* `decorrelated_book(returns, scores, threshold=0.7)` recorre las estrategias de mayor a
  menor puntuación y conserva cada una solo si su correlación con todas las ya conservadas
  queda por debajo del umbral, en valor absoluto. Una que se mueve al revés que otra es la
  misma fuente.
* **Lo apartado no se tira.** Cada estrategia correlacionada queda como **variante** de la
  primera conservada con la que choca, con la correlación. Pasó la misma puerta; elegir
  entre las dos (por *drawdown*, por operaciones, por rotación) es del usuario.
* **Un par que no se puede medir no choca.** Con menos de 20 velas en común, una serie
  plana (no operó) o un valor que falta, no hay prueba de que sean la misma estrategia.
  `Book.unmeasured` cuenta esos pares.
* Las series se comparan desde su inicio, hasta la más corta de las dos, como en
  CryptoWorld: el Laboratorio les dará los retornos por vela de la zona de evolución, todas
  sobre las mismas velas.

**Paridad** (`tests/fixtures/parity/cryptoworld_book.json`): tres familias SINTÉTICAS de
retornos, con tres fuentes, seis clones con ruido (algunos invertidos), una plana, una
demasiado corta y una con menos velas. Cada una se corre con umbrales de 0,5, 0,7 y 0,9, y
una familia tiene un empate de puntuación. Coinciden las conservadas y su orden, las
variantes de cada una y su correlación (al redondeo de tres decimales de CryptoWorld).

Una diferencia: una puntuación que no existe (NaN) va la última. En CryptoWorld, un NaN no
es mayor ni menor que nada, así que su sitio en la ordenación depende de dónde estuviera.

Su integración en el Laboratorio (el libro de sus validadas, con el umbral en la
configuración y las variantes en la pantalla) va después de cerrar la medida en mundos
nulos, que toca los mismos ficheros.

### Ampliación (12-12-2026): el Laboratorio entero en mundos nulos

El criterio de cierre de G4 pide que, en mundos sin ventaja, menos del 5 % de las ejecuciones
del Laboratorio acaben con alguna estrategia aprobada, en todos los *presets*. Hasta ahora
solo se medía el veredicto sobre estrategias dadas. El Laboratorio elige las suyas: busca
cientos, pasa las mejores por la puerta y se queda con las robustas. Su error es el de todo
el procedimiento, y solo se mide corriendo el procedimiento entero.

* **La unidad es la ejecución**, como en el experimento del 6 de agosto de CryptoWorld. Una
  ejecución sobre un mundo nulo es un falso positivo si la puerta llama robusta a alguna
  estrategia, porque no había nada que encontrar.
* **El tramo final se cuenta aparte.** Una estrategia *validada* es una robusta que además
  ganó en el tramo final. Es la segunda defensa; una ejecución que rescata sigue siendo una
  ejecución cuya puerta se equivocó.
* **Qué hay:**
  * `domain/laboratory_null_worlds.py`: `laboratory_null_run`, el Laboratorio sobre un mundo
    nulo con su semilla, y `LaboratoryFalsePositives`, la tasa con su intervalo de Wilson,
    la de validadas aparte, y si queda por encima o por debajo del 5 % sin duda.
  * `tests/nightly/test_laboratory_null_worlds.py` (marcador `laboratory`,
    `just laboratory-null-worlds <preset>`): mundos SINTÉTICOS de la casete diaria de
    Binance, por turnos paseo aleatorio, *bootstrap* estacionario y permutación por bloques.
    Las ejecuciones van en paralelo, una por núcleo, y cada mundo tiene su semilla.
  * Un trabajo por *preset* en `null-worlds.yml`. En los PR solo corre `fast`; `balanced` y
    `thorough`, cada noche y a mano. Falla si la tasa pasa del 5 % sin duda y publica lo que
    midió.
* **El coste.** En este contenedor, con cuatro procesos a la vez, sobre las 396 velas de la
  casete: `fast` tarda unos 35 s por ejecución; `balanced`, de 7 a 10 minutos; `thorough`,
  más de una hora. Por eso cada noche se miden 75, 30 y 8 mundos. Con 75 ejecuciones limpias
  todo el intervalo queda por debajo del 5 %; con 30 u 8, la medida solo puede decir que
  la tasa pasa del límite, no que quede por debajo.

**Lo que midió la primera vez** (12-12-2026, en este contenedor, 396 velas diarias, sin costes)

| *Preset* | Ejecuciones | Con alguna robusta | Tasa | IC 95 % | Con alguna validada |
|---|---:|---:|---:|---|---:|
| `fast` | 30 | 0 | 0 % | 0 % a 11,4 % | 0 |
| `balanced` | 24 | 1 | 4,2 % | 0,7 % a 20,2 % | 0 |
| `thorough` | 2 | 2 | 100 % | 34,2 % a 100 % | 2 |

Las pruebas de coste, con otras semillas, añadieron dos ejecuciones de `balanced` (una con
cinco robustas y una validada) y la segunda de `thorough` de la tabla.

* **`fast` no aprueba nada**, y eso dice poco: con 40 permutaciones, la estrategia elegida
  tiene que ganar a todos los barajados del mejor de sus rivales (p = 1/41, justo el umbral
  calibrado, [ADR-0058](0058-calibrated-verdict.md)), y una inestable no puede salir
  robusta. Es una puerta muy estrecha, y su potencia en el Laboratorio está sin medir.
* **`balanced` está en el límite** y la medida no decide: con las dos ejecuciones de las
  pruebas de coste, 2 de 26 (7,7 %, de 2,1 % a 24,1 %).
* **`thorough` no cumple.** Sus dos ejecuciones aprobaron estrategias, y una de ellas
  validó seis en el tramo final de un paseo aleatorio. Es lo que anunciaban las
  consecuencias de abajo: con un salón de la fama de 24 y casi 3.000 pruebas, la
  permutación de la selección compara con muy poco de lo que se buscó.
* **El criterio de cierre de G4 no se cumple todavía.** El remedio es el anotado abajo:
  rivales tomados de la muestra de pruebas, con el mejor Sharpe de cada barajado calculado
  una vez por ejecución. Va en su propio cambio, y después se vuelve a medir.

## Consecuencias

* Buena: lo que decide la búsqueda es fuera de muestra y neto de costes, y su fórmula es la
  de CryptoWorld, comprobada término a término.
* Buena: la *N* sale de la propia búsqueda. La deflación y el PBO usan una muestra uniforme
  de todo lo probado, no las mejores.
* Buena: una sola puerta, el veredicto, cuya tasa de falsos positivos ya se mide.
* Mala: **la permutación de la selección no repite la búsqueda en cada barajado**.
  * Puntúa el salón de la fama, que son las mejores de una búsqueda de cientos de pruebas.
  * Subestima la suerte de haber elegido la mejor, así que una estrategia sin ventaja puede
    salir robusta.
  * La primera ejecución sobre una serie SINTÉTICA sin ventaja (un GBM de 800 velas) lo
    enseña: tres de seis candidatas salieron robustas y ninguna se validó en el tramo final.
  * El tramo final es la primera defensa. La segunda es medir el Laboratorio entero en
    mundos nulos, que es el criterio de cierre de G4: menos del 5 % de ejecuciones con un
    falso positivo en cada *preset*. Medido el 12-12-2026 (la ampliación de arriba), no se
    cumple con `thorough`. El remedio está identificado: rivales tomados de la muestra de pruebas, con su mejor Sharpe por barajado
    calculado una vez por ejecución.
* Mala: el coste. En este contenedor, y con otros cuatro procesos en paralelo, `fast` sobre
  800 velas diarias SINTÉTICAS tardó unos 50 s: 14 s la búsqueda y unos 6 s por candidata en
  la puerta. `balanced` tarda minutos.
  * El *walk-forward* revalida la serie en cada corte; es casi la mitad del tiempo.
  * Por eso el Laboratorio correrá como trabajo en segundo plano
    ([ADR-0046](0046-background-jobs-on-postgresql.md)), que es el paso de la API.
* Neutra: la puerta usa la política que use el veredicto. Si cambian sus pesos, cambia lo que
  aprueba el Laboratorio sin tocar este código.

## Más información

* Bailey, D. H., Borwein, J., López de Prado, M. y Zhu, Q. J. (2014). *Pseudo-mathematics
  and financial charlatanism: the effects of backtest overfitting on out-of-sample
  performance*. Notices of the AMS, 61(5).
* Masters, T. (2018). *Testing and Tuning Market Trading Systems*. Apress (la permutación de
  la selección).
* Vitter, J. S. (1985). *Random sampling with a reservoir*. ACM Transactions on Mathematical
  Software, 11(1).
