---
status: aceptado
date: 2026-12-13
decision-makers: Javier Fernández
---

# Un registro de búsquedas: la N del Laboratorio suma las búsquedas anteriores del mismo mercado

## Contexto y problema

El Laboratorio (ADR-0060) deflacta el Sharpe de sus candidatas por el número de estrategias
que probó la búsqueda: su N. Es lo que separa una estrategia que encontró algo de una que
tuvo suerte entre muchas. Pero la N solo contaba la búsqueda en curso. Buscar siete noches el
mismo mercado con siete semillas son siete búsquedas, y la séptima no se hacía cargo de las
seis anteriores. Con cada búsqueda nueva, la probabilidad de que alguna candidata pase la
puerta por azar crece, y la puerta no lo veía. La nota de metodología ya lo decía en sus
límites: «Cuenta lo que probó esta búsqueda, no lo que se probó antes […]: esas pruebas también
inflan el azar».

CryptoWorld guarda cada ejecución de su generador, pero su deflactor solo lee la ejecución en
curso. La reoptimización nocturna (la pieza siguiente del plan) haría el problema diario.

Hace falta:

* saber cuántas estrategias se probaron antes en el mismo mercado, sin poder borrarlo;
* que la búsqueda siguiente se deflacte también por ellas;
* que quede a la vista, en la API y en la web.

## Factores de decisión

* **Lo probado no se olvida.** Un registro que se puede borrar o reescribir no prueba nada,
  como las incubaciones (ADR-0075) y las llamadas del modelo de dirección (ADR-0071).
* **Conservador ante la duda.** Contar de más sube el listón; contar de menos lo baja. Ante la
  duda, se cuenta de más.
* **Una familia que no dependa de cómo se busca.** El *preset*, la semilla, el lado y el
  periodo cambian la búsqueda, no el mercado en el que se buscó.
* **El núcleo no conoce la base de datos.** El Laboratorio recibe un número; el puerto y sus
  implementaciones viven donde viven los demás (ADR-0029).

## Opciones consideradas

1. **Guardar los retornos de todas las pruebas** y deflactar con todos. Es la deflación
   exacta, pero son miles de series por búsqueda: no cabe y no aporta, porque la varianza
   entre pruebas de una búsqueda ya la estima su muestra.
2. **Guardar solo cuántas pruebas hizo cada búsqueda** y sumar la N de su familia: elegida.
3. **Contar las búsquedas, no las pruebas.** Más simple, pero una búsqueda `thorough` prueba
   diez veces más que una `fast`: la N dejaría de ser lo que dice la nota de metodología.

## Decisión

### En el núcleo

* `laboratory(…, prior_trials=N)`: la puerta deflacta cada candidata por
  `pruebas de esta búsqueda + N`. La varianza entre pruebas sigue siendo la de la muestra de
  esta búsqueda; de las anteriores solo se sabe cuántas fueron. `N` negativo se rechaza.
* `Laboratory.prior_tried` y `Laboratory.deflated_by` (= `tried + prior_tried`), la N.
* `family_symbol(symbol)`: el símbolo sin espacios y en mayúsculas. `btc/usdt` y `BTC/USDT`
  son una familia; `BTC-USD` y `BTC/USDT`, dos.
* `SearchRecord`: lo que se guarda de una búsqueda. Su familia (símbolo y frecuencia), sus
  velas (inicio, tramo final, fin), *preset*, semilla, lado, pruebas, pruebas anteriores,
  rechazadas, candidatas que probó la puerta y los *hashes* de las finalistas.
  `SearchRecord.of(laboratorio, symbol=…, preset=…)` lo construye y se valida al construirse.

### El puerto

`ports/searches.py` define `SearchRegistry`:

* `record`: guarda una búsqueda que terminó, con el reloj del registro.
* `tried`: la suma de las pruebas de una familia del propietario (0 si no hay ninguna).
* `families`: cada mercado buscado, con su número de búsquedas, sus pruebas y la última,
  del buscado más recientemente al más antiguo.
* `list`: las búsquedas más recientes, de un mercado si se pide.

Lo implementan `SqlSearchRegistry` (en `apps/api/persistence/`) e `InMemorySearchRegistry` (en
`tests/support/`). Las dos pasan el mismo contrato.

### La tabla

| Tabla | Clave | Garantías |
|---|---|---|
| `laboratory_searches` | `id` | Seguridad por fila forzada; `append_only`; la aplicación solo tiene `SELECT, INSERT` |

* Las velas se guardan como su etiqueta en UTC sin zona (ADR-0007), con las funciones de
  `persistence/labels.py` que ahora comparten las llamadas del modelo de dirección.
* Las restricciones impiden una fila imposible: cuentas o semilla negativas, un tramo final
  fuera de la historia, un lado desconocido, más finalistas que candidatas o un *hash* que no
  es un *hash*.

### El trabajo y la API

* El trabajo `laboratory` lee la N de su familia **antes** de buscar y guarda la búsqueda
  **después**, con el propietario del trabajo. Una búsqueda que falla o se cancela no se
  guarda: no se seleccionó nada de ella.
* `LaboratoryOut` publica `prior_tried` y `deflated_by`, con la nota `laboratory_trials`.
* `GET /api/v1/laboratory/searches?symbol=&frequency=&limit=` lista los mercados buscados
  (`families`) y las búsquedas más recientes (`searches`). Sin base de datos responde
  `persistence-not-configured` y el Laboratorio funciona como antes, con la N de su búsqueda.
* La semilla de una búsqueda cabe en un entero de 64 bits (`MAX_SEED`).

## Consecuencias

* Buena: buscar el mismo mercado muchas veces ya no fabrica candidatas por azar sin que la
  puerta lo sepa. Cada búsqueda nueva tiene el listón más alto, nunca más bajo.
* Buena: el registro no se puede borrar ni reescribir, ni desde la aplicación ni como dueño de
  la tabla. Lo comprueba un test por sentencia y rol.
* Buena: la reoptimización nocturna puede buscar cada noche sin abaratar la puerta.
* Mala: dos búsquedas a la vez del mismo mercado no se cuentan entre sí. La siguiente cuenta
  las dos.
* Mala: si el *worker* se detiene después de guardar la búsqueda y antes de cerrar el trabajo,
  el reintento la guarda otra vez. Cuenta de más, que es el lado seguro.
* Mala: lo que se probó a mano, fuera del Laboratorio, o con otro nombre del mismo mercado no
  cuenta. La nota de metodología lo dice en sus límites.
* Mala: una familia solo crece. Un mercado muy buscado acaba con un listón que ninguna
  estrategia supera, y eso es lo que dice la estadística: con tantas pruebas, una ventaja
  pequeña no se distingue del azar.
