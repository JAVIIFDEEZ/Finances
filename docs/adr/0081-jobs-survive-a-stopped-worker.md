---
status: aceptado
date: 2026-12-14
decision-makers: Javier Fernández
---

# Los trabajos sobreviven a un *worker* parado: devolverlos a la cola, un carril para los largos

## Contexto y problema

Una búsqueda exhaustiva del Laboratorio sobre SAN.MC estuvo horas «En marcha 47 %» y acabó
en `job-interrupted`: «The worker stopped 3 times while running it». Detrás de ella, otros
trabajos esperaron en cola todo ese tiempo. Medimos la causa:

* **El latido no se bloquea.** Una búsqueda «rápida» sobre 26 años de velas diarias
  SINTÉTICAS tarda 82 s en un hilo y el bucle del *worker* se retrasa como mucho 10 ms. El
  latido de Procrastinate (cada 10 s; perdido a los 30 s) no tiene ahí su problema.
* **`just dev` mataba el *worker*.** En Windows, Procrastinate no instala ningún manejador de
  señales y `scripts/dev.py` terminaba el árbol con `taskkill /F`. En Linux y macOS le daba
  10 s, menos que los 30 que el *worker* concede a sus trabajos. Cada vez que se paraba
  `just dev`, el trabajo en marcha quedaba huérfano. Al arrancar otra vez, volvía a la cola
  como un intento perdido. Al tercero, `job-interrupted`, y cada reinicio empezaba de cero.
* **Una parada ordenada también fallaba el trabajo.** El *runner* registraba como
  `job-interrupted` cualquier trabajo cancelado porque su *worker* se paraba.
* **Un equipo que se suspende** vuelve con su latido atrasado. La tarea que cada minuto
  devuelve a la cola los trabajos de *workers* perdidos podía devolver los del propio proceso,
  que siguen vivos.
* **Un solo carril.** Con `INVESTINGLAB_API_WORKER_CONCURRENCY=2`, dos búsquedas largas
  dejaban a todo lo demás esperando.
* **Los errores no ayudaban.** La web enseñaba el título y el detalle en inglés de la API,
  sin decir qué hacer, y «… – …» cuando no se habían dado fechas.

## Factores de decisión

* Parar el *worker* a propósito no debe costar nada a un trabajo: ni un intento ni el
  resultado.
* Un *worker* que desaparece de verdad (proceso matado, falta de memoria) sigue contando, para
  que un trabajo que mata a su *worker* no se repita sin fin.
* Un trabajo largo no debe retener a los cortos.
* Un error debe decir, en el idioma de quien lo lee, qué pasó y qué hacer.

## Opciones consideradas

* **Subir `MAX_ATTEMPTS`.** Retrasa el fallo pero no lo evita, y cada reinicio sigue
  empezando de cero.
* **Devolver el trabajo a la cola al parar, y un carril aparte para los largos** (elegida).
* **Un proceso por trabajo largo.** Lo resolvería todo, pero duplica la gestión de procesos que
  Procrastinate ya hace. Se deja para cuando el Laboratorio reparta su cálculo entre núcleos.

## Decisión

* **`JobRepository.release`.** Un trabajo cuyo *worker* se para a propósito vuelve a `queued`,
  en la etapa `paused`. Se descuenta su intento y se borra su progreso. Su entrada de
  Procrastinate vuelve a la cola con `RESUME_AFTER_STOP`, la estrategia de reintento de la
  tarea que ejecuta los trabajos. Esa estrategia solo reintenta lo que una parada abortó
  (`CancelledError`). Si su dueño había pedido cancelarlo, termina cancelado. El cambio queda en
  el `AuditLog` como `job.released`.
* **`job-interrupted` solo para los *workers* que desaparecen.** Un trabajo que empieza por
  cuarta vez tras tres desapariciones falla. Su detalle nombra las causas: proceso matado,
  equipo suspendido o falta de memoria.
* **Los trabajos de este proceso no se dan por perdidos.** Un *middleware* del *worker*
  (`track_running`) apunta en `RUNNING_HERE` los trabajos que corren en el proceso, y
  `retry_stalled` se los salta. Tras suspender el equipo, su latido llega tarde pero no se ha
  perdido.
* **Dos carriles.** Las búsquedas y baterías de *backtests* (`laboratory`, `robustness`,
  `retests`, `parameter_space`) van a la cola `long-jobs`, con su propio *worker* de
  Procrastinate en el mismo proceso (`INVESTINGLAB_API_WORKER_LONG_CONCURRENCY`, 1 por
  defecto). Lo demás sigue en `jobs` con `INVESTINGLAB_API_WORKER_CONCURRENCY`.
* **Parada ordenada en todas las plataformas.** El *worker* instala sus propios manejadores:
  Ctrl+C y `SIGTERM`; en Windows, Ctrl+C y Ctrl+Break. `just dev` pide la parada con
  Ctrl+Break en Windows y con `SIGTERM` en los demás sistemas, y le da 45 s antes de forzarlo:
  30 s para que acaben sus trabajos y el resto para devolverlos a la cola. Mientras, lo dice.
* **Un carril que se para solo vuelve a arrancar.** Si pierde la conexión con la base de
  datos, se reinicia tras una pausa que crece de 5 s a 60 s, en vez de terminar el *worker*.
* **La web traduce y aconseja.** Cada tipo de error tiene su título y su «Qué hacer» en español
  y en inglés. El detalle de la API queda plegado como «Detalle técnico». «Volver a lanzarlo»
  solo aparece donde repetirlo puede acabar de otra forma: no tras `invalid-request` ni
  `data-not-found`. Un trabajo devuelto a la cola aparece como «En pausa». El periodo sin
  fechas se lee «Toda la historia disponible».

### Consecuencias

* Bueno: parar `just dev`, reiniciar el *worker* o suspender el equipo ya no hace fallar un
  trabajo, y una búsqueda larga no retiene a los demás.
* Bueno: la prueba de las señales corre en la CI de Windows (`test_startup.py`).
* Malo: un trabajo devuelto a la cola vuelve a empezar desde cero. El Laboratorio guardará su
  avance entre generaciones para reanudarse desde ahí, en un cambio aparte.
* Malo: cada proceso del *worker* cuenta como dos en `workers` de `/health/ready`, uno por
  carril. La web solo distingue «ninguno» de «alguno».
* Neutral: los dos carriles comparten el GIL. Hasta que el Laboratorio reparta su cálculo entre
  procesos, una búsqueda y un trabajo corto a la vez van algo más lentos que por separado.
