---
status: aceptado
date: 2026-12-12
decision-makers: Javier Fernández
---

# Resolver el registro de predicciones: una tarea por propietario y momento

## Contexto y problema

El registro de predicciones (ADR-0070) apunta cada llamada del modelo de dirección sobre la
última vela terminada, y el almacén *append-only* (ADR-0071) la guarda. Faltaban tres piezas:

* que el trabajo `direction` guardara su llamada;
* que alguien volviera a por ella cuando cerrase la vela de la que habla;
* leer el historial y lo que vale en la API.

CryptoWorld resuelve con una tarea periódica (`resolve_predictions`) que recorre las
pendientes de todos los usuarios. Aquí cada transacción declara a su propietario y la
seguridad a nivel de fila no deja ver lo ajeno (ADR-0029): una tarea que cruce propietarios
tendría que saltarse esa garantía.

## Factores de decisión

* **Ninguna consulta cruza propietarios.**
* **Ninguna llamada guardada se queda sin nadie que vuelva a por ella.**
* **No preguntar antes de tiempo ni sin fin**: un mercado que cierra de noche o el fin de
  semana no sabe a qué hora exacta estará su vela.
* **Idempotente**: dos ejecuciones sobre las mismas llamadas no duplican nada.

## Opciones consideradas

1. **Una tarea periódica para todos**, como CryptoWorld. Cruza propietarios.
2. **Un trabajo visible del propietario** (`JobRepository.submit`) por llamada. Llenaría la
   pantalla de trabajos de entradas que esperan días, y su API no programa a una hora.
3. **Una tarea de Procrastinate por propietario y momento**, programada (`schedule_at`):
   elegida.

## Decisión

* **Guardar.** El trabajo `direction` recibe el almacén y el propietario en su contexto. Si
  la llamada es sobre la última vela (`DirectionForecast.record`), la guarda con
  `PredictionStore.record(…, resolve_at=…)` y su resultado trae su id en `recorded`. La misma
  vela, modelo y horizonte otra vez es la misma llamada y no programa nada.
* **Programar.** Guardar una llamada nueva encola, **en la misma transacción**, la tarea
  `investinglab.resolve_predictions` del propietario en la cola `predictions`, programada para
  `next_attempt`. Su *queueing lock* es el propietario y el momento: pedir dos veces el mismo
  momento encola una tarea. El aplazamiento va dentro de un *savepoint* del propio psycopg,
  para que un candado ya tomado no deshaga la llamada.
* **Cuándo.** `due` es el primer momento en que la vela de llegada puede haber cerrado:
  `horizon + 1` periodos tras la apertura de la vela llamada (una sesión abre a medianoche
  UTC; un mes dura al menos 28 días). La primera consulta es `due` más cinco minutos. Si
  sigue pendiente, se repite en una rejilla de una vela desde ese momento, entre una hora y
  un día. La rejilla es fija, así que dos ejecuciones piden el mismo momento.
* **Resolver.** La tarea lee las pendientes del propietario y descarga una vez cada símbolo y
  frecuencia desde la primera vela llamada (`Toolkit.resolve_calls`), sobre los cierres
  ajustados. Guarda los desenlaces finales y programa una sola tarea para el más temprano de los
  `next_attempt` de las que siguen pendientes. Una fuente caída deja las suyas pendientes: no
  es un desenlace. Un desenlace que otra ejecución ya guardó se deja como está.
* **Leer.** `GET /api/v1/predictions` (con `symbol` opcional) devuelve las llamadas en el
  orden en que se hicieron, con su desenlace, acierto, cobertura y, si están pendientes,
  `due`, y el registro de aciertos de `track_record`. Dos notas nuevas:
  `prediction_record` y `prediction_drift`.

## Consecuencias

* Buena: cada transacción sigue siendo de un solo propietario.
* Buena: una llamada y la tarea que la resolverá se escriben juntas o no se escriben.
* Buena: muchas llamadas sobre la misma vela piden una sola tarea.
* Mala: si la tarea falla al reprogramarse, las pendientes de ese propietario esperan a la
  siguiente llamada nueva. Procrastinate guarda la tarea fallida y su error.
* Mala: en un mercado que cierra, la primera consulta llega antes de que exista la vela.
  Cuesta una descarga al día por símbolo mientras esté pendiente.
* Mala: una vela que el proveedor no sirve nunca deja su llamada pendiente para siempre, con
  una consulta al día.

## Siguiente

La pantalla propia para pedir el modelo y seguir sus llamadas, y meterlo en el Laboratorio
como un modelo más.
