---
status: aceptado
date: 2026-12-09
decision-makers: Javier Fernández
---

# Copiar a un líder: sus operaciones publicadas como señales, y lo que se pierde por el camino

## Contexto y problema

Se pidió analizar un repositorio público de bots de Solana
(`mortdeus/solana-copy-sniper-mev-trading-bot`) y copiarlo o integrarlo. El repositorio
contiene:

* tres bots en Node.js:
  * un *sniper* de lanzamientos de pump.fun y Raydium por gRPC;
  * un *copy trader* de carteras;
  * un *sniper* por WebSocket de Helius;
* un *sniper* en Rust sobre los *shreds* de Jito.

Todos firman con una clave privada leída del entorno y compran con Jupiter o con servicios de
envío rápido (Jito, Nozomi, 0slot, NextBlock).

La revisión, hecha sin instalar ni ejecutar nada, encontró motivos para no confiar en él:

* **Dependencias que no usa el código.**
  * `web3-fb`: npm la ha retirado (404).
  * `pump-swap-core-v1`, sin repositorio.
  * `require` y `fs` como paquetes de npm. `fs` es un marcador de seguridad de npm.

  Ningún fichero las importa. Lo único que una dependencia así puede hacer es ejecutarse al
  instalarse, y es el patrón conocido de los repositorios de bots de cripto que roban la
  clave de la cartera.
* **Un binario precompilado.** `json-rpc-client/target/release/*.rlib` no se puede auditar.
* **Un embudo de venta.** El README anuncia un VPS y un contacto de Telegram que vende el
  código «rápido», y uno de los ficheros de compra solo dice *contact to dev*.
* **Licencias que se contradicen.** La licencia es BSD-3 a nombre de otro autor de 2018, y
  `Cargo.toml` declara Apache-2.0.
* **Lo que hace con dinero real.** Comprar en el primer bloque de un lanzamiento y adelantarse
  a otros con prioridad de envío. El MEV de tipo *sandwich*, que el nombre anuncia, gana a
  costa de las órdenes de otros.

Lo que sí tiene valor es una pregunta: **¿cuánto habría ganado copiando a alguien?** Es la
promesa de cualquier *copy trading*, y casi nunca se mide con honestidad. Cuando el líder
publica, el copiador ya va tarde. Paga sus propios costes. Y al líder se le eligió por lo
bien que le fue en ese mismo periodo.

## Factores de decisión

* **Seguridad.** No se ejecuta ni se copia código de un repositorio así. Nada de claves
  privadas en la plataforma sin una decisión expresa del dueño (D1 del plan: la ejecución real,
  solo en su cuenta, en `apps/trader`, apagada por defecto).
* **Point-in-time.** Una operación no se puede copiar antes de publicarse: un bloque tarda
  segundos; un Form 4, días; un 13F, semanas.
* **Multiactivo (D8).** Copiar a un líder sirve igual para una cartera de Solana, un
  consejero de una cotizada o un fondo.
* **El mismo motor.** La copia es un *backtest* más
  ([ADR-0049](0049-backtest-engine.md)), con los costes del mercado
  ([ADR-0051](0051-market-cost-profiles.md)).
* **No inventar.** Lo que el registro no permite copiar se cuenta, no se rellena.

## Opciones consideradas

1. **Clonar los bots** y ejecutarlos: descartada por seguridad, por el dinero real y por el
   daño a terceros del MEV.
2. **Portar el *sniper* y el *copy trader*** a Python con ejecución real: es la fase G7, que
   exige el OMS con sus garantías y la decisión del dueño. No se hace ahora.
3. **Medir lo que daría copiar** a un líder sobre cualquier activo, con sus operaciones como
   llegaron: elegida.

## Decisión

`domain/copying.py`, `tk.copy_leader(...)` y `POST /api/v1/backtests/copy`.

* **El registro del líder** (`LeaderLog`). Cada operación lleva:
  * cuándo se hizo y cuándo se publicó (con zona horaria, y nunca publicada antes de
    hacerse);
  * el sentido, la cantidad y el precio;
  * de dónde viene (`source`).
* **Las señales** (`copy_signals`).
  * Cada operación se copia a la apertura de la primera vela que empieza en o después de su
    publicación; con retraso, *n* velas más tarde. Su señal va en la vela anterior, porque el
    motor rellena en la apertura siguiente.
  * Una vela intradía empieza en su etiqueta. Una diaria, no antes de la medianoche de su
    mercado: puede llegar una sesión tarde, nunca antes de tiempo.
  * Las velas más gruesas que la diaria se rechazan: se fechan por su última sesión y
    abrieron antes de lo publicado en su periodo.
* **Lo que se copia.** El sentido, no el tamaño: largo mientras la posición publicada del
  líder está abierta.
  * Una compra abre (o reabre, tras un stop).
  * Cerrar la posición sale; una venta parcial no cambia nada.
  * Las ventas de más de lo que el registro muestra se cuentan aparte (`unmatched_sales`).
* **Lo que ganó el líder**, a sus precios: sus idas y vueltas encadenadas, y la abierta al
  último cierre.
* **La diferencia**, en tres piezas que suman exactamente:
  * las velas: el líder menos la copia sin retraso ni costes;
  * los costes: esa copia menos la misma con los costes del mercado;
  * el retraso: con costes, la copia sin retraso menos la de *n* velas.
* **Lo que no se pudo copiar**, contado:
  * fuera de las velas (`outside`);
  * sin apertura posterior (`uncopied`);
  * a un precio fuera de su vela (`off_range`, o `None` si no hay máximos ni mínimos).

Las tres cifras tienen su nota de metodología (`copy_leader`, `copy_gap`, `copy_coverage`).

## Consecuencias

* Buena: la pregunta del *copy trading* se contesta con las mismas reglas que cualquier
  *backtest*:
  * sin mirar al futuro;
  * con los costes de su mercado;
  * diciendo cuánto cuesta cada vela de espera.
* Buena: sirve para cualquier líder cuyas operaciones se publiquen, con su retraso real.
* Mala: copiar el sentido y no el tamaño simplifica a un líder que entra y sale por partes.
* Mala: el resultado del líder es antes de sus costes y sin dividendos (los precios de sus
  operaciones no los llevan).
* Neutra: la fuente on-chain llega con G9.
  * Un adaptador de solo lectura para Solana (RPC público: firmas de una dirección y sus
    transacciones).
  * Las velas de un pool (GeckoTerminal), con sus casetes.
  * El contenedor de la nube bloquea hoy esos dominios: hay que permitirlos para grabar las
    casetes.
* Fuera de alcance, salvo decisión expresa del dueño:
  * firmar transacciones;
  * comprar lanzamientos en el primer bloque;
  * cualquier forma de MEV que gane a costa de otras órdenes.

## Más información

* La revisión del repositorio y el reparto de sus piezas por fases están en el plan de
  integración, en «Piezas de un repositorio externo: bots de Solana».
* [ADR-0049](0049-backtest-engine.md) (motor), [ADR-0051](0051-market-cost-profiles.md)
  (costes) y [ADR-0057](0057-methodology-as-code.md) (metodología).
