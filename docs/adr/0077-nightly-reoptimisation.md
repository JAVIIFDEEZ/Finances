---
status: aceptado
date: 2026-12-13
decision-makers: Javier Fernández
---

# Reoptimización nocturna: vigilar un mercado y buscarlo cada noche con una semilla nueva

## Contexto y problema

Una estrategia que fue robusta se degrada cuando el mercado cambia de régimen. CryptoWorld
responde reoptimizando: `reoptimize_strategies` vuelve a pasar el generador genético cada
noche por los activos que el usuario sigue, y `fill_strategy_stable` busca los que no tienen
una estrategia validada reciente. En Finances, el Laboratorio solo busca cuando alguien lo
pide, y no hay forma de decirle «busca este mercado cada noche».

Desde [ADR-0076](0076-search-registry.md), cada búsqueda de un mercado deflacta por las
anteriores: buscar cada noche ya no abarata la puerta. Falta lo que lanza esas búsquedas.

## Factores de decisión

* Cada búsqueda nocturna tiene que contar en la *N* de su mercado, como cualquier otra. Por
  eso tiene que ser un trabajo del Laboratorio normal, visible en «Trabajos».
* La base de datos aísla a cada propietario con seguridad a nivel de fila forzada
  ([ADR-0029](0029-relational-persistence-and-owners.md)): sin un propietario fijado, una
  transacción no ve ninguna fila. Un barrido nocturno no puede listar las vigilancias de
  todos sin saltarse ese aislamiento.
* Cada noche cuesta CPU (una búsqueda rápida tarda alrededor de un minuto, una exhaustiva
  mucho más). Una noche no debe amontonarse sobre la anterior si esta no ha terminado.
* Un *worker* que se pierde o una base de datos que falla un momento no deben romper la
  vigilancia en silencio, ni lanzar la misma búsqueda dos veces.
* La hora la decide quien despliega: la vela diaria de los mercados que le importan tiene que
  estar cerrada.

## Opciones consideradas

* **Una tarea periódica de Procrastinate que recorre todas las vigilancias.** Es lo que hace
  CryptoWorld con Celery beat. Necesita ver las filas de todos los propietarios: un rol que se
  salte la seguridad a nivel de fila, o una tabla global con los propietarios que vigilan.
  Ambas debilitan el aislamiento que el resto de tablas cumple.
* **Una cadena por vigilancia.** Al crearla se encola su primera noche, con el propietario en
  los argumentos de la tarea, como la resolución de las llamadas de dirección
  ([ADR-0071](0071-append-only-prediction-store.md)). Cada noche encola la siguiente.
* **Un programador externo (cron del sistema)** que llame a la API. Es otra pieza que
  desplegar y vigilar, y la API no tiene autenticación hasta F7.

## Decisión

Una cadena por vigilancia, sobre la cola que ya existe.

### La vigilancia

`laboratory_watches` guarda, por propietario, cada mercado vigilado: su familia (el símbolo
normalizado y la frecuencia, como en el registro de búsquedas), los parámetros del Laboratorio
salvo la semilla y las fechas, cuándo toca la siguiente noche, cuándo se lanzó la última, su
trabajo, y cuántas noches lanzó y cuántas se saltó. Es configuración, no un experimento: se
cambia y se borra. Crearla, cambiarla y borrarla queda en el `AuditLog`, en la misma
transacción. Los experimentos (las búsquedas) siguen en su registro, que no se borra.

Hay una vigilancia por mercado y frecuencia. Vigilar otra vez el mismo mercado sustituye sus
parámetros y conserva su calendario.

### Cada noche

La tarea `investinglab.reoptimize` (cola `watches`) recibe el propietario y la vigilancia. En
una sola transacción, con la fila de la vigilancia bloqueada:

1. si la vigilancia ya no existe, termina, y con ella la cadena;
2. si el trabajo de la noche anterior sigue en cola o ejecutándose, se salta esta noche y lo
   cuenta;
3. si no, encola un trabajo `laboratory` del propietario con los parámetros de la vigilancia y
   una semilla nueva (`secrets`), sobre toda la historia disponible: la vela de hoy entra;
4. encola la noche siguiente, a la hora `INVESTINGLAB_API_NIGHTLY_AT` (UTC, las 01:00 por
   defecto), con un *queueing lock* por vigilancia: nunca hay dos noches esperando.

Todo o nada: si algo falla, no hay trabajo, ni anotación, ni noche siguiente, y Procrastinate
reintenta la tarea con espera exponencial. Si un *worker* se pierde a mitad, la tarea vuelve a
la cola como los trabajos. El reintento encuentra en cola el trabajo que ya se encoló y se
salta la noche: la misma búsqueda nunca sale dos veces.

Si el *worker* estaba parado a la hora, la noche se lanza cuando arranca, una sola vez: la
siguiente se calcula desde ese momento, sin ponerse al día con las noches perdidas.

Vigilar de nuevo un mercado vuelve a encolar su cadena si se había perdido (una cola vaciada a
mano, por ejemplo). Si ya hay una noche esperando, no hace nada.

### En el núcleo y la API

* `WatchStore` (`ports/watches.py`), con su contrato en memoria y en PostgreSQL, y
  `next_night(now, at)`: la primera vez que el reloj marca `at` después de `now`.
* `GET`, `POST` y `DELETE` en `/api/v1/laboratory/watches`. Sin base de datos responden
  `persistence-not-configured`.

## Lo que no se porta de CryptoWorld

* `fill_strategy_stable`, que elige solo qué buscar (las listas de seguimiento y los activos
  de más capitalización). Aquí se vigila lo que el usuario pide.
* La «campeona» por activo y la deduplicación por *hash*: el registro guarda los finalistas de
  cada noche, y una estrategia se compromete incubándola
  ([ADR-0074](0074-incubation-forward-record.md)).
* `_direction_for_pair`, que deduce el lado de las estrategias guardadas: el lado lo elige
  quien vigila.

## Consecuencias

* Buena: un mercado vigilado se busca cada noche con sus datos nuevos sin que nadie lo pida.
  Cada búsqueda es un trabajo normal: se ve, se cancela y cuenta en la *N*.
* Buena: el aislamiento por propietario no tiene excepciones. Ninguna tarea ve las filas de
  otro.
* Buena: una noche que falla se reintenta, y un reintento nunca duplica una búsqueda.
* Mala: cada noche suma pruebas a la *N* del mercado, así que la puerta se endurece noche tras
  noche. Una vigilancia que no encuentra nada en semanas es una respuesta, no un fallo.
* Mala: si la cola se pierde, la cadena también. La web avisa de una vigilancia cuya noche
  lleva tiempo pasada, y vigilarla otra vez la rearma.
* Mala: una hora para todos los mercados. A la 01:00 UTC las bolsas europeas y americanas han
  cerrado y la vela diaria cripto también, pero un mercado asiático puede estar abierto.
