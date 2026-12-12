---
status: aceptado
date: 2026-12-11
decision-makers: Javier Fernández
---

# Las llamadas y sus desenlaces, en dos tablas que solo admiten `INSERT`

## Contexto y problema

El registro de predicciones (ADR-0070) solo prueba algo si nadie puede retocarlo. Una llamada
es la constancia de lo que dijo el modelo antes de que se supiera qué pasaría. Si una
llamada o su desenlace pudieran cambiarse después, el registro no demostraría nada.

CryptoWorld guarda cada llamada en una fila (`PredictionRecord`) que la resolución
actualiza: el estado, el precio final y el rendimiento se escriben encima. Nada impide
reescribir la llamada ni su desenlace.

ADR-0029 ya da las dos garantías que hacen falta:

* la seguridad a nivel de fila, que aísla a cada propietario;
* los *triggers* de `audit_log`, que rechazan `UPDATE`, `DELETE` y `TRUNCATE` a cualquier
  rol, también al dueño de la tabla.

## Factores de decisión

* **Inmutable desde la base de datos**, no solo desde el código.
* **Un propietario no ve nada de otro**, como en el resto de tablas.
* **Una llamada por vela, modelo y horizonte**: recargar no infla el registro.
* **Barato de consultar**: las pendientes, para el *worker*, y el historial completo, para
  `track_record`.

## Opciones consideradas

1. **Una fila por llamada que la resolución actualiza**, como CryptoWorld. Para evitar que
   se reescriba haría falta un *trigger* a medida que compare columna a columna.
2. **Un *stream* del `audit_log` por propietario.** Inmutable y encadenado, pero las
   pendientes exigen recorrer el *stream* entero.
3. **Dos tablas que solo admiten `INSERT`**: elegida.
   * `prediction_calls`: lo que se llamó.
   * `prediction_outcomes`: cómo acabó.

## Decisión

### El puerto

`ports/predictions.py` define `PredictionStore`:

* `record`: guarda una llamada. La misma vela, modelo y horizonte otra vez devuelve la
  primera, intacta, y dice que no es nueva.
* `settle`: guarda el desenlace definitivo: resuelta, hueco o perdida.
  * Uno pendiente no es un desenlace (`ValueError`).
  * Un segundo desenlace es `OutcomeExistsError`.
  * La llamada de otro propietario no existe (`RecordNotFoundError`).
* `pending`: las llamadas sin desenlace, desde la vela más antigua. Es lo que el *worker*
  resolverá.
* `history`: cada llamada con su desenlace, en el orden en que se hicieron. Es la entrada
  de `track_record`.

Lo implementan `SqlPredictionStore` (en `apps/api/persistence/`) y `InMemoryPredictionStore`
(en `tests/support/`). Las dos pasan el mismo contrato.

### Las tablas

| Tabla | Clave | Garantías |
|---|---|---|
| `prediction_calls` | `id`; única por propietario, símbolo, frecuencia, horizonte, modelo y vela | Seguridad por fila forzada; `append_only`; la aplicación solo tiene `SELECT, INSERT` |
| `prediction_outcomes` | `call_id`, con clave ajena a la llamada **y a su propietario** | Lo mismo; una pendiente no tiene fila |

* Guardar dos veces es un `INSERT … ON CONFLICT DO NOTHING` sobre la clave: sin carreras
  entre dos peticiones a la vez.
* Las restricciones repiten las reglas del dominio:
  * el cierre, finito y positivo;
  * las probabilidades, en [0, 1];
  * la llamada y el veredicto, entre los conocidos;
  * el conjunto conformal, solo con su `alpha`;
  * los cierres, solo si está resuelta;
  * sin vela de llegada si está perdida.
* `NaN` e infinito no pasan: PostgreSQL ordena `NaN` por encima de todo número, así que
  `< 'Infinity'` deja fuera los dos.

### La vela

Se guarda su etiqueta en UTC sin zona horaria y se lee como la etiqueta el dominio
(ADR-0007): una vela intradía con su zona (UTC), una más larga como su sesión. La frecuencia
dice cuál.

`PredictionRecord` lo exige desde ahora: una vela intradía sin zona, o una sesión con zona,
es un error. Así una misma vela tiene una sola clave.

## Consecuencias

* Buena: ni la aplicación ni el dueño de las tablas pueden cambiar una llamada ni su
  desenlace. Lo comprueba un test por cada sentencia y rol.
* Buena: las pendientes son un `LEFT JOIN` sin desenlace, con su índice.
* Mala: borrar el historial de un propietario exige desactivar los *triggers* a mano, como
  en `audit_log`. Es a propósito.
* Mala: una llamada perdida (la serie ya no tiene su vela) es definitiva. Si el proveedor
  vuelve a servirla más tarde, no se resuelve.

## Siguiente

El *worker* resolverá por propietario. Cada llamada guardada encola, para ese propietario, un
trabajo con su hora: el cierre de la vela de llegada. Así ninguna consulta cruza
propietarios. Después vendrán la API, la pantalla y las notas de metodología.

Hecho en [ADR-0074](0074-resolving-the-prediction-record.md), salvo la pantalla.
