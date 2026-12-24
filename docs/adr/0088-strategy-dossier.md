---
status: aceptado
date: 2026-12-23
decision-makers: Javier Fernández
---

# El dosier de una estrategia: lo que se juzgó, medido otra vez, y lo que vino después

## Contexto y problema

El registro de estrategias (ADR-0087) guarda cada finalista del Laboratorio con las cifras con
que se juzgó: su veredicto, su puntuación y su tramo final. Son las cifras de un día. Con
ellas no se sabe:

* si se pueden reproducir: si los datos del proveedor se revisaron, o si la estrategia se
  juzgó con otros costes, las mismas reglas dan otras cifras y nadie lo ve;
* qué ha hecho la estrategia desde que se encontró, en velas que nadie tenía al elegirla.

CryptoWorld lo resuelve con un dosier por estrategia (`get_strategy_dossier.py`,
`StrategyDossierPage`): su ADN, la evidencia guardada, un análisis «fresco» de las últimas
500 velas (la curva de capital y una matriz *walk-forward*) y las cuentas de *paper trading*
que la siguen. Su análisis fresco mezcla las velas con que se eligió con las de después, así
que no separa lo que se vio de lo que no; y si los datos no llegan, sirve el dosier sin esa
parte y lo dice en una nota.

## Factores de decisión

* **Separar lo que vio la búsqueda de lo que no vio.** Las velas de la búsqueda la eligieron y
  son las más favorables; su tramo final no se vio al elegirla, pero sí al juzgarla; solo las
  velas posteriores a la búsqueda no las pudo halagar ninguna selección.
* **Medir el tramo final como lo midió el Laboratorio**, para que con los mismos datos y costes
  salgan las mismas cifras, y decir cuándo no salen.
* **Un juicio, no un vistazo.** «Sigue ganando» es una prueba con su incertidumbre: el PSR
  frente a cero, con un nivel fijado antes de mirar.
* **Lo guardado no cambia.** El dosier se calcula al pedirlo; no reescribe el registro.

## Opciones consideradas

1. **Repetir el análisis fresco de CryptoWorld** (las últimas N velas). Rápido, pero no separa
   lo que eligió a la estrategia de lo que no.
2. **Tres tramos, cada uno su propio *backtest*, y una curva entera para dibujar**: elegida.
3. **Repetir la búsqueda entera** para comprobar que vuelve a salir. Mediría la estabilidad de
   la búsqueda, no la de la estrategia, y tarda minutos; queda fuera.

## Decisión

### En el núcleo

* `strategy_dossier(series, kept, *, holdout_start, search_end, costs, initial_capital,
  funding)` (`domain/dossier.py`), sobre las velas desde la primera de la búsqueda hasta la
  última disponible. Cada tramo es un *backtest* que empieza sin posición en su primera vela,
  con las velas anteriores de la búsqueda como calentamiento de sus indicadores:
  * **búsqueda** (`search`): de la primera vela de la búsqueda a la anterior al tramo final;
  * **tramo final** (`holdout`): exactamente como lo mide el Laboratorio, sobre las velas que
    tenía la búsqueda y operando desde la primera del tramo;
  * **desde la búsqueda** (`since`): de la vela siguiente a la última de la búsqueda a la
    última disponible, si las hay.
* Cada tramo da sus velas, operaciones, rentabilidad neta, la de comprar y mantener, Sharpe,
  caída máxima, PSR frente a cero y las velas que le harían falta para afirmar su ventaja al
  95 % (`min_track_record`). Sin operaciones no hay Sharpe ni PSR: `None`, nunca cero.
* `reproduced`: el tramo final medido otra vez da las mismas operaciones, Sharpe y
  rentabilidad que guardó el registro. Si no, los datos se revisaron o los costes no son los
  de la búsqueda (el registro no los guarda; ADR-0087).
* `evidence` (`ForwardEvidence`), sobre el tramo posterior: `confirmed` con un PSR de al menos
  0,95, `contradicted` con uno de 0,05 o menos (igual de seguro de que no hay ventaja),
  `undecided` entre medias y `unmeasured` sin velas, sin operaciones o sin un Sharpe estimable.
* `curve`: un *backtest* de todas las velas, para dibujar la curva con los tramos marcados.
  Sus cifras no se publican: cada tramo tiene las suyas.
* `tk.dossier(search, strategy, *, as_of, profile, …)` descarga las velas de nuevo desde la
  primera de la búsqueda, con los costes de su mercado como `tk.backtest` (y el *funding* de
  un perpetuo), y la estrategia por su *hash* o como la guardó el registro.
* El puerto `SearchRegistry` añade `search(owner, search_id)`: una búsqueda con sus
  estrategias, o `RecordNotFoundError` si no existe o es de otro propietario.

### En la API y en la web

* `GET /api/v1/laboratory/strategies/{search_id}/{definition_hash}/dossier`: la estrategia
  guardada, su búsqueda (mercado, preset, semilla, N), los tres tramos, `reproduced`,
  `evidence`, la curva y las incubaciones del propietario que la siguen en ese mercado.
* Una página de dosier, enlazada desde «Estrategias guardadas», con sus reglas, la evidencia
  guardada frente a la medida otra vez, los tramos en una tabla junto a la curva, el juicio
  sobre lo que vino después y sus incubaciones.

## Consecuencias

* Buena: lo que encontró el Laboratorio se puede auditar: si sus cifras se reproducen y qué ha
  hecho desde entonces, en velas que no pudo ver nadie al elegirla.
* Buena: el juicio sobre lo que vino después tiene su nivel fijado de antemano y dice cuánto
  falta para decidir; un dosier con pocas velas dice «sin decidir», no «gana».
* Mala: los costes son los del mercado; si la búsqueda se lanzó con otros, el tramo final no se
  reproduce y el dosier lo dice, pero no puede saber cuáles eran.
* Mala: el tramo posterior no es una incubación. No se fijó de antemano con su política: quien
  mira el dosier ya ha elegido qué estrategia mirar. La prueba de verdad sigue siendo incubarla
  (ADR-0074).
* Mala: cada dosier descarga las velas y hace cuatro *backtests* al pedirlo; no se guarda.

## Más información

* ADR-0050 (estrategias como datos), ADR-0052 (PSR y `min_track_record`), ADR-0060 (el
  Laboratorio y su tramo final), ADR-0074 (incubación), ADR-0087 (el registro de
  estrategias).
* CryptoWorld: `backend/src/core/application/use_cases/get_strategy_dossier.py` y
  `frontend/src/pages/StrategyDossierPage.tsx`.
* El juicio de lo posterior (`forward_evidence`) también juzga la cartera de campeonas:
  ADR-0089.
