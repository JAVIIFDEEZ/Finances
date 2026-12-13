---
status: aceptado
date: 2026-12-12
decision-makers: Javier Fernández
---

# La cinta de operaciones: velas desde las operaciones, VWAP de sesión y operaciones grandes

## Contexto y problema

Se pidió analizar el repositorio «CryptoPulse Stream» e integrar en Finances sus funciones más
importantes. El enlace llegó acortado por LinkedIn, y la red de la nube no deja abrirlo, así
que el análisis parte de lo que el propio proyecto describe. Es una plataforma de *streaming*
cripto orientada a eventos:

* un *broker* Redpanda (compatible con Kafka, sin JVM);
* un motor asíncrono en Python (asyncio, orjson y NumPy) que calcula sobre cada operación:
  * el VWAP continuo de la sesión;
  * velas OHLCV de un minuto construidas a partir de las operaciones;
  * las órdenes «ballena», de más de 100.000 dólares;
* tablas MergeTree de ClickHouse particionadas por día, comprimidas con Gorilla, DoubleDelta y
  ZSTD, que se escriben en micro-lotes (1.000 eventos o cada 2 segundos);
* una pasarela FastAPI con historia por REST y distribución por WebSocket en menos de 50 ms;
* una web Next.js con gráficos de TradingView a 60 FPS.

Anuncia 112.000 eventos por segundo con una latencia p50 de 8,55 µs.

Finances ya tenía el flujo de cada vela (ADR-0031): el volumen, el valor negociado, el
número de operaciones y la compra agresora, y con ellos el VWAP de cada vela, el *delta* y el
CVD. No tenía las operaciones mismas. Sin ellas no hay VWAP dentro de la vela, ni velas de
otra frecuencia que la del *venue*, ni forma de ver una orden grande. La fase G11 del plan
(*orderflow*) ya pedía el VWAP, las *big trades*, un colector y un WebSocket hacia la web.

## Factores de decisión

* **Nunca inventar datos.** Una ventana sin operaciones es un hecho. Una vela construida con
  la mitad de sus operaciones, no lo es.
* **Sin infraestructura nueva** que la aplicación no necesite. Finances guarda las series en
  Parquet con DuckDB y el estado en PostgreSQL. No hay un *daemon* de Docker en la nube.
* **Tests sin red**, con casetes de respuestas reales (ADR-0025).
* **Una fuente sin clave**, al alcance de la red del entorno.

## Opciones consideradas

1. **Copiar su arquitectura**: un *broker*, una base de datos de series y un WebSocket.
   Supone tres servicios más que desplegar y vigilar, para un uso personal que pide ventanas
   bajo demanda, no un flujo continuo. Sus cifras de rendimiento no se pueden reproducir: un
   p50 de 8,55 µs no incluye el paso por el *broker*.
2. **Quedarse con las velas del *venue***. Su flujo ya da el VWAP de cada vela, pero no la
   sesión vela a vela, ni otras frecuencias, ni las órdenes grandes.
3. **Un dominio de cinta y un adaptador REST de operaciones agregadas**, con el resto en el
   núcleo: elegida.

## Decisión

### La cinta

`domain/tape.py` define `TradeTape`: todas las operaciones que un *venue* imprimió en una
ventana `[start, end)`, con su precio, tamaño, identificador, lado agresor y número de
*fills*. La ventana, su **cobertura**, forma parte del dato:

* **Velas** (`bars`, `flow`): una vela intradía se construye solo si la cobertura la contiene
  de la apertura al cierre; un minuto sin operaciones no tiene precio y no aparece. El flujo
  cuenta *fills* si el *venue* los da, igual que sus velas.
* **VWAP de sesión** (`vwap`): el precio medio pagado desde que abrió la sesión, ponderado por
  tamaño, con su desviación típica ponderada (las bandas son `vwap ± k·sigma`). La sesión es
  un día en la zona horaria del mercado (UTC si nunca cierra) o un periodo intradía. Si la
  cinta empieza con la sesión ya abierta, la columna `since` lo dice: es el VWAP desde el
  inicio de la cinta, no el de la sesión. El cálculo, en `analytics/vwap.py`, centra los
  precios en el primero de cada sesión para no perder los céntimos de un precio de 100.000.
* **Órdenes de un mismo *taker*** (`prints`): una orden que barre varios niveles imprime una
  operación por nivel, en el mismo instante y del mismo lado. Con `consolidate`, esas
  operaciones consecutivas se unen en una sola, cuyo precio es su VWAP. Es una aproximación:
  dos *takers* del mismo lado en el mismo milisegundo se unirían también.
* **Operaciones grandes** (`large_trades`): las que alcanzan un umbral en la divisa de
  cotización (100.000 es la «ballena» de un par en dólares), o un percentil de las de la propia
  ventana, que no necesita divisa pero es relativo a ella. El resultado dice cuántas fueron, su
  valor, su peso sobre el total y su desequilibrio comprador menos vendedor.

### La fuente: las operaciones agregadas de Binance

`adapters/providers/binance/trades.py` lee `/api/v3/aggTrades` de `data-api.binance.vision`,
sin clave:

* busca la primera operación de hora en hora, porque una llamada acotada por tiempo abarca una
  hora como mucho, y sigue por identificador (`fromId`), que ni salta ni repite;
* la API guarda unos dos años y responde una lista vacía para una ventana anterior, igual que
  para una hora sin operaciones. Antes de dar por tranquila una hora, el adaptador pide la
  operación más antigua que se guarda y rechaza la ventana si empieza antes;
* la cinta termina como muy tarde 10 segundos antes de pedirla (`SETTLE`);
* 60 llamadas como máximo: un minuto movido de BTC/USDT son unas 1.600 operaciones, así que
  una ventana más cargada se pide en trozos.

El puerto es `TradeTapeProvider` (`Dataset.TRADES`), y la petición, `TradesRequest`, con
instantes y no días. El registro la enruta como el resto de datos por *venue*, el servicio la
recuerda 15 minutos y rechaza una cinta que no sea la ventana pedida, y el `Toolkit` la ofrece
como `tk.trades("BTC/USDT")`, por defecto con los últimos 15 minutos.

### Qué se toma de CryptoPulse y qué no

| Pieza de CryptoPulse | En Finances | Fase |
| --- | --- | --- |
| VWAP continuo de la sesión | `TradeTape.vwap`, con bandas y el `since` de cada valor (hecho) | G11 (adelantado) |
| Velas OHLCV de un minuto desde las operaciones | `TradeTape.bars` y `flow`, solo con velas completas (hecho) | G11 (adelantado) |
| Órdenes «ballena» de más de 100.000 dólares | `large_trades`, por dinero o por percentil, uniendo las órdenes que barren niveles (hecho) | G11 (adelantado) |
| Historia por REST | `GET /market/trades`, con las notas `session_vwap` y `large_trades` (hecho) | G11 (adelantado) |
| Gráfico de la cinta | La cinta en la pantalla de mercados: velas de un minuto con el VWAP y sus bandas, las grandes órdenes marcadas en su vela, el delta por minuto y las últimas órdenes (hecho) | G11 (adelantado) |
| Distribución por WebSocket | El colector de G11 (`apps/collector`) y el WebSocket hacia la web (§10.3 del plan maestro) | G11 |
| Redpanda y micro-lotes | No: un solo proceso colector no necesita un *broker* | — |
| ClickHouse con compresión por columnas | No: los agregados del colector irán a Parquet, como el resto de series | — |
| Gráficos de TradingView | No: la web usa ECharts con su paleta validada (ADR-0039) | — |
| Cifras de rendimiento | No se reproducen ni se citan como propias | — |

## Consecuencias

* Buenas:
  * cualquier par de Binance tiene sus operaciones a un comando, con velas de cualquier
    frecuencia intradía, el VWAP de la sesión y las órdenes grandes;
  * la cobertura impide confundir un hueco con una ventana tranquila;
  * la web la vuelve a pedir cada minuto: sin WebSocket, es casi en directo, no en directo.
* Malas:
  * la REST de Binance llega a unos dos años, y una ventana de mucha actividad necesita
    muchas llamadas: una hora de BTC/USDT supera las 60;
  * unir las órdenes que barren niveles es una aproximación.
* Deuda:
  * la historia anterior está en los volcados diarios de `aggTrades`, de decenas de MB por día
    y par: se leerán con la caché de ficheros publicados (ADR-0043) cuando haga falta;
  * un segundo *venue* (Kraken, Coinbase u OKX) entraría como un caso más del contrato.

## Más información

* ADR-0031 (el flujo por vela), ADR-0039 (el gráfico de precio), ADR-0043 (los ficheros
  publicados), ADR-0044 (la profundidad del libro).
* Plan de integración, G11 (*orderflow*), y plan maestro, §10.3 (tiempo real).
* Documentación de Binance de `GET /api/v3/aggTrades`.
