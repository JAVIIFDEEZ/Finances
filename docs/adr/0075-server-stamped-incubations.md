---
status: aceptado
date: 2026-12-13
decision-makers: Javier Fernández
---

# Las incubaciones, selladas por el servidor y en una tabla que solo admite `INSERT`

## Contexto y problema

La incubación (ADR-0074) juzga una estrategia por lo que hizo desde que se fijó. Solo es un
registro hacia delante si ese momento es anterior a las velas con que se la juzga. En el
núcleo, `tk.incubation(…, since=…)` acepta el `since` que le den: quien lo llama puede
elegirlo después de ver las velas, y entonces es un *backtest* con otro nombre.

En CryptoWorld, la estrategia se fija al crear su cuenta de papel (`PaperAccount`), con la
hora del servidor. La fila se actualiza después en cada evaluación, y nada impide borrarla y
crear otra cuando el registro va mal.

Para llevar la incubación a la API hace falta:

* un momento de fijación que el cliente no pueda elegir ni cambiar;
* que una estrategia que va mal no se pueda fijar de nuevo para reiniciar su reloj;
* que la política no se pueda aflojar después de ver el registro;
* el veredicto, que descarga velas y opera la estrategia, fuera de la petición.

## Factores de decisión

* **El momento lo pone el servidor**, nunca el cliente.
* **Inmutable desde la base de datos**, no solo desde el código, como las llamadas del modelo
  de dirección (ADR-0071).
* **Lo que se juzga es lo que se fijó**: la definición de la estrategia, no su nombre, que
  puede cambiar de significado si cambia la biblioteca.
* **Nunca menos que la puerta de CryptoWorld**.
* **Un propietario no ve nada de otro.**

## Opciones consideradas

1. **El cliente envía `since` con cada veredicto**, como el núcleo. Sencillo, pero no prueba
   nada: es la opción que la incubación existe para evitar.
2. **Una fila por estrategia que el veredicto actualiza**, como CryptoWorld. Se podría borrar
   o reescribir, y el veredicto cambiaría el registro que lo justifica.
3. **Una tabla que solo admite `INSERT`, sellada por el servidor, y el veredicto como trabajo
   en segundo plano que la lee**: elegida.

## Decisión

### El plan

`IncubationPlan` (en `domain/incubation.py`) es lo que se fija:

* el símbolo y la frecuencia (un día o menos: la puerta lee una equidad diaria);
* la estrategia, como su definición (`StrategySpec`);
* los costes: el perfil del mercado, si paga impuesto, la comisión con su mínimo y el
  deslizamiento;
* el capital inicial;
* la política (`IncubationPolicy`).

El plan se valida al construirlo. `IncubationPolicy.looser_than()` dice en qué pide menos que
la puerta de CryptoWorld; un plan cuya política pide menos en algo se rechaza. Esperar más
días, pedir más operaciones o más evidencia, o tolerar menos degradación es pedir más:

| Requisito | Puerta de CryptoWorld | Una política puede |
|---|---|---|
| Días en marcha | 14 | más |
| Operaciones cerradas | 5 | más |
| Resultado realizado positivo | no | exigirlo |
| Rechazar la degradada | sí | — (siempre) |
| Probar la ventaja | sí | — (siempre) |
| PSR mínimo | 0,95 | más, por debajo de 1 |
| Sharpe de referencia | 0 | más |
| Operaciones antes de juzgar la degradación | 5 | menos |
| Caída que es degradación | 20 % | menos |
| Pérdida que es degradación | 10 % | menos |

### El puerto

`ports/incubations.py` define `IncubationStore`:

* `fix`: fija un plan **ahora**, con el reloj del almacén. La misma estrategia (por el *hash*
  de su definición) en el mismo símbolo y frecuencia devuelve la primera incubación,
  intacta, y dice que no es nueva. Los costes y la política de la segunda no cuentan.
* `get`: una incubación; la de otro propietario no existe (`RecordNotFoundError`).
* `list`: todas las del propietario, de la fijada más recientemente a la más antigua.

Lo implementan `SqlIncubationStore` (en `apps/api/persistence/`) e
`InMemoryIncubationStore` (en `tests/support/`). Las dos pasan el mismo contrato.

### La tabla

| Tabla | Clave | Garantías |
|---|---|---|
| `incubations` | `id`; única por propietario, símbolo, frecuencia y *hash* de la estrategia | Seguridad por fila forzada; `append_only`; la aplicación solo tiene `SELECT, INSERT` |

* La estrategia se guarda como su JSON (`JSONB`) y su *hash* en una columna aparte: la
  clave no depende de cómo ordena PostgreSQL las claves de un objeto JSON.
* Fijar dos veces es un `INSERT … ON CONFLICT DO NOTHING` sobre la clave: sin carreras.
* Las restricciones repiten la puerta: una fila que pide menos no puede existir, la escriba
  quien la escriba. Rechazar la degradada y probar la ventaja no son columnas: siempre están.
* `NaN` e infinito no pasan, con `< 'Infinity'`, como en ADR-0071.

### La API

| Método | Ruta | Qué hace |
|---|---|---|
| POST | `/api/v1/incubations` | Fija una estrategia. `201` con `Location` si es nueva; `200` con la primera si ya estaba fijada en ese mercado |
| GET | `/api/v1/incubations` | Las del propietario, de la más reciente a la más antigua |
| GET | `/api/v1/incubations/{id}` | Una, como se fijó |
| POST | `/api/v1/jobs/incubation` | Encola su veredicto: `202` con `Location` |

* El cuerpo no tiene `fixed_at`: un campo de más es un error (`422`), no se ignora.
* El veredicto solo recibe el `incubation_id`. La API lee la incubación con el propietario de
  la petición y guarda en el trabajo la incubación tal como se fijó. El *worker* no necesita
  el almacén ni puede recibir otra cosa.
* El *worker* la juzga con `tk.incubation(…, since=fixed_at, as_of=ahora)`. El resultado dice
  cada requisito, cumplido o no, lo que falta para cada uno, la evidencia estadística y **la
  última vela juzgada**: si el proveedor dejó de servir velas, el registro es de entonces,
  aunque se juzgue mucho después.

## Consecuencias

* Buena: el momento de fijación lo pone el servidor y nadie lo puede cambiar, ni la
  aplicación ni el dueño de la tabla. Lo comprueba un test por cada sentencia y rol.
* Buena: una estrategia que va mal no se puede volver a fijar para reiniciar su reloj, ni con
  otros costes ni con otra política.
* Buena: la política solo puede pedir más que la puerta, en el dominio, en el esquema de la
  API y en la base de datos.
* Mala: fijar muchas estrategias y quedarse con la que aprueba vuelve a ser una búsqueda. No
  se puede impedir, pero queda a la vista: todas las incubaciones quedan en el registro, que
  no se borra.
* Mala: el símbolo se guarda tal como se escribió: `BTC/USDT` y `btc/usdt` serían dos
  incubaciones. Las dos quedan a la vista con su momento.
* Mala: borrar las incubaciones de un propietario exige desactivar los *triggers* a mano, como
  en `audit_log`. Es a propósito.
