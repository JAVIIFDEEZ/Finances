---
status: aceptado
date: 2026-12-23
decision-makers: Javier Fernández
---

# Un registro de estrategias: cada búsqueda guarda sus finalistas tal como se juzgaron

## Contexto y problema

El registro de búsquedas (ADR-0076) guarda de cada búsqueda del Laboratorio cuántas
estrategias probó, para que la siguiente del mismo mercado se deflacte también por ellas. De
lo que encontró solo guardaba el *hash* de sus finalistas: doce dígitos que dicen *qué*
estrategia era, pero no *cómo* era ni *cómo* salió.

Con eso no se puede volver a una estrategia encontrada hace una semana: ni probarla otra vez,
ni compararla con las de otro mercado, ni incubarla, ni enseñar su dosier. Tres piezas
pendientes de G4 dependen de ello: el dosier de estrategia, el comparador de estrategias
guardadas y la cartera de campeonas de varios mercados. CryptoWorld guarda sus estrategias en
ficheros JSON que se pueden sobrescribir.

Hace falta:

* guardar la definición de cada finalista, para poder probarla otra vez;
* guardar lo que se midió al juzgarla (veredicto, puntuación, tramo final), sin poder
  cambiarlo después;
* leerlas de vuelta de todos los mercados o de uno, y una por su búsqueda y su *hash*.

## Factores de decisión

* **Lo que se juzgó no se reescribe.** Una estrategia cuyas cifras se pueden retocar después de
  verlas no prueba nada, como las búsquedas (ADR-0076), las incubaciones (ADR-0075) y las
  llamadas del modelo de dirección (ADR-0071).
* **La definición basta para reproducirla.** El *hash* sale de la forma JSON canónica de la
  estrategia (ADR-0050); guardar esa forma permite reconstruirla y comprobar que es la misma.
* **Solo lo que pasó la puerta.** Las rechazadas ya cuentan en la N; guardarlas todas serían
  miles de filas por búsqueda que nadie va a reutilizar, y las «casi aprobadas» (ADR-0078) se
  ven en el resultado de su búsqueda.
* **Las búsquedas anteriores siguen valiendo.** Las que se grabaron sin estrategias no se
  inventan: se quedan con sus *hashes*.

## Opciones consideradas

1. **Guardar el resultado entero del Laboratorio** (JSON en la fila de la búsqueda). Lo guarda
   todo, pero no se puede consultar por estrategia ni validar campo a campo en la base de
   datos, y crece con cada cifra nueva del resultado.
2. **Una tabla de estrategias, de solo inserción, ligada a su búsqueda**: elegida.
3. **Un catálogo de estrategias editable** (nombre, notas, archivar). Útil más adelante, pero
   mezcla lo que se midió, que no debe cambiar, con lo que el usuario decide, que sí; si llega,
   irá en otra tabla que apunte a esta.

## Decisión

### En el núcleo

* `KeptStrategy` (`domain/laboratory.py`): una finalista como la guarda el registro. Su
  estrategia, su posición (`validated` o `candidate`, nunca `rejected`), su *fitness*, la
  puntuación de su veredicto (0-100) y su tramo final: Sharpe, rentabilidad total neta de
  costes y operaciones. `KeptStrategy.of(finalist)` la toma de una finalista; rechaza una que
  no sea robusta.
* Sus reglas: cifras finitas; una pérdida de más del 100 % no existe; sin operaciones no hay
  Sharpe; `validated` exactamente cuando el Sharpe del tramo final es positivo, la misma
  regla que `Finalist.standing`.
* `SearchRecord.strategies`: las finalistas, en el orden de `finalists`, con los mismos
  *hashes*; `SearchRecord.of` las rellena. Una búsqueda grabada antes no tiene ninguna.
* El puerto `SearchRegistry` añade `strategies(owner, *, symbol, frequency, limit)` (de la
  búsqueda más reciente y, dentro de cada una, de la mejor) y `strategy(owner, search_id,
  hash)`, que da `RecordNotFoundError` si no existe o es de otro propietario.
  `StoredStrategy` lleva la estrategia con su búsqueda: mercado, frecuencia, tramo final,
  posición y momento del registro.

### En la API

* Migración `0008`: la tabla `laboratory_strategies`, con `owner_id`, aislamiento por
  propietario (`ddl.owner_isolation`) y solo `INSERT` (`ddl.append_only`). Su clave primaria
  es (búsqueda, posición); un *hash* aparece una vez por búsqueda. La clave ajena apunta a
  (`id`, `owner_id`) de la búsqueda, así que una estrategia no puede colgar de la búsqueda de
  otro propietario. La base de datos repite las reglas del dominio (`CHECK`).
* `SqlSearchRegistry.record` escribe la búsqueda y sus estrategias en la misma transacción.
  Al leerlas, la estrategia se reconstruye desde su JSON y el dominio comprueba que su *hash*
  sigue siendo el de la búsqueda.
* `TRUNCATE` de las búsquedas tiene que nombrar también sus estrategias; ningún rol lo tiene
  permitido.

## Consecuencias

* Buena: lo que encontró el Laboratorio se puede leer de vuelta, de todos los mercados, con las
  cifras con que se juzgó. Es la base del dosier de estrategia, del comparador de estrategias
  guardadas y de la cartera de campeonas.
* Buena: nadie puede mejorar después el tramo final de una estrategia, ni borrarla para que no
  se vea: las dos tablas son de solo inserción.
* Mala: las cifras guardadas son las de un día y unas velas. Una revisión de los datos del
  proveedor no las cambia; volver a probarla da cifras nuevas, que no sustituyen a las
  guardadas.
* Mala: solo se guardan las finalistas. Una estrategia rechazada no se puede recuperar del
  registro; hay que volver a encontrarla.

## Más información

* ADR-0050 (estrategias como datos y su *hash*), ADR-0060 (el Laboratorio), ADR-0076 (el
  registro de búsquedas), ADR-0079 (el libro de estrategias), ADR-0080 (el comparador).
* En la API: `GET /api/v1/laboratory/strategies` y
  `GET /api/v1/laboratory/strategies/{search_id}/{definition_hash}`. En la web, «Estrategias
  guardadas», en el Laboratorio, con «Incubar».
* El dosier de cada estrategia guardada: ADR-0088.
* Pendiente: la cartera de campeonas de varios mercados.
