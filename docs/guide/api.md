# API REST

La API expone el núcleo por HTTP para la web y para cualquier cliente. Es una capa fina: valida
la petición, llama al núcleo y devuelve JSON ([ADR-0027](../adr/0027-stateless-analytics-api.md)).

```bash
uv run just api                      # http://127.0.0.1:8000/docs (Swagger) y /redoc
curl "http://127.0.0.1:8000/api/v1/market/bars?symbol=SAN.MC&start=2024-01-01"
curl "http://127.0.0.1:8000/api/v1/market/flow?symbol=BTC/USDT&start=2026-10-01"
curl "http://127.0.0.1:8000/api/v1/market/holding-rates?symbol=BTC/USDT:USDT&kind=funding"
curl "http://127.0.0.1:8000/api/v1/market/positioning?symbol=BTC/USDT:USDT&interval=4h"
curl "http://127.0.0.1:8000/api/v1/market/book-depth?symbol=BTC/USDT:USDT&start=2026-11-14"
curl "http://127.0.0.1:8000/api/v1/market/trades?symbol=BTC/USDT&minutes=15&min_notional=100000"
curl "http://127.0.0.1:8000/api/v1/market/snapshot?currency=EUR"
curl "http://127.0.0.1:8000/api/v1/market/caps?top=10"
curl "http://127.0.0.1:8000/api/v1/market/venues?symbol=BTC/USDT:USDT&dataset=positioning"
curl "http://127.0.0.1:8000/api/v1/market/technical?symbol=EURUSD=X&start=2026-01-01&name=RSI&name=MFI"
curl "http://127.0.0.1:8000/api/v1/market/patterns?symbol=BTC/USDT&interval=1h&start=2026-11-01"
curl "http://127.0.0.1:8000/api/v1/market/confluence?symbol=SAN.MC&frame=1d&frame=1w&frame=1mo"
```

## Endpoints

| Método | Ruta | Qué devuelve |
|--------|------|--------------|
| GET | `/health/live`, `/health/ready` | Estado, versión, proveedores registrados, estado de la base de datos y *workers* en marcha (`workers`: los que enviaron su latido en los últimos 30 s; `null` sin base de datos) |
| GET | `/api/v1/providers` | Capacidades de cada proveedor (datos, frecuencias, cuotas, historia, tipos de mantenimiento) y su `canary`, la petición con la que el *worker* lo comprueba (`null` si no se comprueba) |
| GET | `/api/v1/sources` | Lo último que vio el *worker* de cada fuente ([ADR-0047](../adr/0047-source-heartbeat.md)): cuándo la comprobó, si respondió y en cuánto, el instante de su último dato, el error, cuándo respondió por última vez y cuántas veces seguidas ha fallado. Necesita base de datos |
| GET | `/api/v1/modules`, `/api/v1/modules/{slug}` | Módulos del máster y su trazabilidad (`language=es\|en`) |
| GET | `/api/v1/methodology` | Cómo se calcula cada cifra y qué campos de las respuestas explica cada nota (`language=es\|en`; [Metodología](methodology.md)) |
| GET | `/api/v1/methodology/calibration` | Los pesos y umbrales del veredicto de robustez, calibrados y los de CryptoWorld, y cuántas veces aprueba cada uno en mundos sintéticos de verdad conocida: falsos positivos y potencia por presupuesto, procedimiento, longitud y Sharpe verdadero ([Calibración del veredicto](calibration.md); [ADR-0058](../adr/0058-calibrated-verdict.md)) |
| GET | `/api/v1/market/bars` | Barras de un instrumento con metadatos, procedencia y estadísticos |
| GET | `/api/v1/market/flow` | Flujo de las mismas barras: volumen y, si la fuente dice quién agredió, *delta* y CVD |
| GET | `/api/v1/market/technical` | Indicadores técnicos del catálogo (todos, o los `name` pedidos) sobre las mismas barras, ya calentados en `start`; los que necesitan una columna que la serie no tiene van en `unavailable` con las columnas que faltan |
| GET | `/api/v1/market/card` | Ficha del instrumento ([ADR-0040](../adr/0040-asset-card-with-pillars.md)): los pilares de su clase de activo (técnico, riesgo, fundamentales en acciones, derivados en cripto, calidad de datos), cada uno con sus cifras como datos (`key`, `value`, `unit`), su *score* si es direccional y su `issue` si no se pudo leer; y los que su clase no tiene. Sin veredicto fusionado |
| GET | `/api/v1/market/profile` | Perfil del emisor ([ADR-0086](../adr/0086-issuer-profile.md)): nombre, identificadores (`cik`, `ein`…), sector e industria con su esquema (`SIC`, `SIC division`, `yahoo`), cierre del ejercicio (`MM-DD`), constitución y sede, categoría ante el regulador, *tickers* y bolsas, nombres anteriores con sus fechas y las últimas `filings` presentaciones (0 ≤ n ≤ 100, 20 por defecto), de la más reciente, cada una con su formulario, día de presentación, momento de aceptación, periodo, apartados y enlace. Una foto de hoy: solo los nombres anteriores y las presentaciones llevan fecha. Un índice, una divisa o una cripto no tienen emisor: 404 `data-not-found` |
| GET | `/api/v1/market/fundamentals` | Cuentas del emisor de una acción *point-in-time* ([ADR-0082](../adr/0082-point-in-time-financial-statements.md)): por ejercicio (`period=annual`) o trimestre (`quarterly`), las partidas como se presentaron (`null` si no se presentó), el día en que se hizo público y en qué se basa (`filed`, `retrieved`, `deadline`) y sus 19 ratios (el BPA, en acciones de hoy si la fuente da los *splits*: `split_adjusted`); con `known_on`, solo los periodos públicos ese día. Un fondo, un índice o una cripto no tienen cuentas: 404 `data-not-found` |
| GET | `/api/v1/market/valuation` | Múltiplos de valoración de una acción en cada sesión, *point-in-time* ([ADR-0083](../adr/0083-point-in-time-valuation.md)): capitalización, valor de empresa, PER, precio/valor contable, precio/ventas, EV/EBITDA, EV/ventas y las rentabilidades por beneficio, flujo libre, dividendo y al accionista, cada sesión con el último periodo publicado antes de ella y con las acciones contadas en la unidad del precio a través de sus *splits*; `years` (0 < años ≤ 20, 5 por defecto) es la ventana de la historia y del percentil de la última sesión, contada desde la última sesión; `end`, la última sesión. Un múltiplo con denominador no positivo o sin su partida es `null`. Si cotiza en otra divisa que la de sus cuentas, cada cifra se convierte con el fixing de su sesión ([ADR-0084](../adr/0084-valuation-across-currencies.md)): `reporting_currency`, `conversion` (par y fuente) y el `fx_rate` de cada sesión; `shares_per_unit` (0 < n ≤ 1000, 1 por defecto) son las acciones que representa un recibo de depósito (TSM: 5), que la fuente no publica. Un fondo, un índice o una cripto: 404 `data-not-found`; sin fixings con que convertir sus cuentas: 422 |
| GET | `/api/v1/market/confluence` | Panel de once reglas y tendencia de fondo en cada marco (`frame` repetible: 15m, 30m, 1h, 4h, 1d, 1w, 1mo; diario, semanal y mensual por defecto): recuentos, neto, netos de las reglas de tendencia y de giro por separado, y por qué no se lee un marco; con la alineación ponderada, el acuerdo y el veredicto |
| GET | `/api/v1/market/structure` | Soportes y resistencias con sus toques, el más cercano de cada lado, divergencias RSI/precio con la vela que las confirmó y el *swing* de Fibonacci, a la última vela; `basis` dice si salen de máximos y mínimos o de los cierres |
| GET | `/api/v1/market/patterns` | Patrones de precio (velas, liquidez y estructura, sesión, zonas de Fibonacci): de cada uno, familia, dirección de su definición, velas marcadas, la última y si está activo; cada suceso, y los que la serie no admite con lo que les falta (columnas o barras intradía) |
| GET | `/api/v1/market/holding-rates` | Funding, comisión de préstamo o coste de financiación (`kind`), con su intervalo y lo acumulado |
| GET | `/api/v1/market/positioning` | Interés abierto y ratios long/short de un perpetuo en una venue ([ADR-0042](../adr/0042-positioning-as-a-dataset.md)), de 5 minutos a un día (`interval`; 30 días por defecto): una lista de instantes (inicio de cada periodo) y una columna por campo que la venue publica, con su primer y último valor, mínimo y máximo; el periodo en curso no se incluye y una foto que falta es `null` |
| GET | `/api/v1/market/book-depth` | Profundidad del libro de órdenes por bandas alrededor del precio ([ADR-0044](../adr/0044-order-book-depth-by-bands.md)), de 5 minutos a un día (`interval`; 7 días por defecto, 92 como mucho en Binance): una lista de instantes y, por banda (±0,2 % … ±5 %), lo que hay para comprar y para vender en cantidad y, si el *venue* lo da, en valor, con el desequilibrio y la liquidez de cada instante y sus últimos valores; un hueco es `null` |
| GET | `/api/v1/market/trades` | La cinta de un par ([ADR-0073](../adr/0073-trade-tape-session-vwap-and-large-trades.md)): sus últimos `minutes` minutos de operaciones (15 por defecto, 30 como mucho), que acaban al empezar el minuto en curso o en `end`. Devuelve las velas (`interval`: 1m o 5m) que la ventana cubre enteras, con el delta y el VWAP de la sesión tras su última operación. Devuelve también el VWAP final, su sigma y a cuántas sigmas está el último precio, con `since`, que dice si empezó al abrir la sesión (`anchor`: 1d, 4h, 1h o `tape`) o con la ventana. Incluye las grandes órdenes, por valor (`min_notional`) o por percentil (`percentile`, 99 por defecto), con su cuota y su desequilibrio, y las `recent` últimas órdenes. Una ventana más antigua de lo que guarda la *venue* es un 404 |
| GET | `/api/v1/market/snapshot` | Foto del mercado de una clase de activo (`asset_class`, cripto hoy) en una divisa ([ADR-0045](../adr/0045-market-reference-snapshots.md)): capitalización total, volumen y cambio de 24 horas (`null` si la fuente solo lo da en otra divisa), cuántos activos sigue y la cuota de los mayores, con lo que queda fuera (`others`). Fechada con el instante en que la fuente la calculó; no es una serie |
| GET | `/api/v1/market/caps` | Los `top` mayores activos de ese mercado por capitalización (1 a 250; 20 por defecto), cada uno con su precio, capitalización, volumen, oferta y cuándo se actualizó; lo que la fuente no da es `null`. No sirve como universo histórico |
| GET | `/api/v1/market/venues` | Venues que sirven el funding (`dataset=holding_rates`), el posicionamiento (`positioning`), la profundidad del libro (`book_depth`) o las operaciones una a una (`trades`) de un instrumento, en el orden en que se preguntan: las interfaces las listan de aquí, así una venue nueva aparece sola |
| POST | `/api/v1/market/compare` | Rendimiento base 100, caídas, métricas y correlación de varios |
| GET | `/api/v1/market/quality` | Diagnóstico de calidad frente al calendario oficial |
| GET | `/api/v1/rates/risk-free` | Tipo libre de riesgo conocido cada día hábil |
| GET | `/api/v1/economic/series` | Una serie económica con la fecha de publicación de cada valor (`FNG`, €STR…; `mode` elige las *vintages*) |
| GET, POST | `/api/v1/portfolios` | Carteras guardadas: listar (paginado por cursor) y guardar |
| GET, PUT, DELETE | `/api/v1/portfolios/{id}` | Leer, sustituir y borrar una cartera guardada (con versión) |
| POST | `/api/v1/portfolios/validate` | Validación de pesos sin descargar nada |
| POST | `/api/v1/portfolios/analytics` | Historia, métricas, caídas, correlación y contribución al riesgo |
| POST | `/api/v1/portfolios/report` | Informe Markdown (`language=es\|en`) |
| POST | `/api/v1/simulations` | Monte Carlo: abanico, histograma final, VaR/CVaR con intervalos |
| POST | `/api/v1/optimizations` | Pesos óptimos y frontera eficiente |
| POST | `/api/v1/plans` | Plan de ahorro: probabilidad de éxito y aportación necesaria |
| POST | `/api/v1/jobs/simulations` | Monte Carlo en segundo plano, hasta 200 000 trayectorias: `202` con el trabajo en cola y su `Location` ([ADR-0046](../adr/0046-background-jobs-on-postgresql.md)) |
| POST | `/api/v1/backtests` | Una estrategia (como datos o el nombre de una de la biblioteca) sobre un instrumento, con los costes de su mercado: cifras frente a mantener, *equity*, costes por tipo, el perfil con lo que supone y lo que no modela, y las operaciones ([ADR-0050](../adr/0050-strategies-as-data.md), [ADR-0051](../adr/0051-market-cost-profiles.md)) |
| POST | `/api/v1/backtests/compare` | De dos a cuatro estrategias sobre las mismas velas y con los mismos costes, comparadas por pares: la correlación de sus retornos, la diferencia de sus Sharpe con su intervalo (la prueba emparejada de Ledoit y Wolf) y su p-valor corregido por Holm para todos los pares a la vez (`level`, 5 % por defecto). `leader` es la que supera a todas las demás más allá del ruido, o `null` si las velas no la distinguen; `most_diversifying`, el par menos correlacionado; los pares que no se pueden medir (una estrategia que no operó) se cuentan en `untested` ([ADR-0080](../adr/0080-strategy-comparison.md)) |
| POST | `/api/v1/backtests/copy` | Copiar a un líder: sus operaciones con cuándo se publicaron, copiadas en la primera apertura después y con 0 a *n* velas de retraso, con los costes del mercado. Lo que ganó el líder a sus precios, lo que le quitan las velas, los costes y cada vela de espera, y las operaciones que no se pudieron copiar, contadas ([ADR-0062](../adr/0062-copying-a-leader.md)) |
| POST | `/api/v1/jobs/backtests` | El mismo backtest en segundo plano: `202` con el trabajo en cola; la estrategia y el perfil se comprueban antes de encolarlo |
| POST | `/api/v1/jobs/robustness` | La robustez de una estrategia ([ADR-0055](../adr/0055-strategy-robustness-suite.md)), siempre en segundo plano. La petición es la de un backtest más un `preset` (`fast`, `balanced`, `thorough`). El resultado trae el backtest, la puntuación y el veredicto, lo encontrado como códigos (`high_pbo`, `not_significant`…) y las cifras de cada control. `trials` dice si el PBO y el DSR salen de una búsqueda o de vecinos. `permutation` trae, además del p-valor, el percentil frente a su nulo (`percentile`, la proporción de barajados a los que supera), cuántas estrategias más puntuó cada barajado (`rivals`) y el nulo (`null`: el mejor Sharpe anualizado de cada barajado que operó, ordenado; [ADR-0053](../adr/0053-robustness-of-a-selection.md)) |
| POST | `/api/v1/jobs/retests` | La cascada de *retests* de una estrategia ([ADR-0063](../adr/0063-retest-cascade.md)), siempre en segundo plano: la petición de un backtest más `noise_runs` (1 a 50; 10 por defecto) y `seed`. Unos treinta *backtests*: historias con ruido, inicio más tarde, operaciones perdidas, parámetros vecinos y estabilidad en el tiempo, cada uno con su cifra y su umbral, y el resultado por régimen de volatilidad. Cada *check* es `true`, `false` o `null` (no pudo medir); `survived` es `false` si alguno suspende y `null` si alguno no midió. El progreso avanza retest a retest |
| POST | `/api/v1/jobs/parameter-space` | SPP de una estrategia ([ADR-0064](../adr/0064-parameter-space-permutation.md)), siempre en segundo plano: la petición de un backtest más `points` (valores por número, 2 a 8; 4 por defecto), `max_combos` (2 a 400; 120 por defecto) y `seed`. Mueve cada número que busca el Laboratorio dentro de su rango y prueba cada combinación con el mismo mercado. El resultado trae los números (`axes`, con su rango, su valor y su valor en la mejor), el Sharpe de cada combinación (`null` si no operó), las rechazadas, y lo que dicen: la mediana, el cuartil, el percentil 5, la fracción positiva, la mejor, la brecha y el optimismo, frente al Sharpe de la estrategia y su posición. Una estrategia sin números que mover devuelve un espacio vacío |
| POST | `/api/v1/jobs/conviction` | Dimensionado por convicción de una estrategia ([ADR-0065](../adr/0065-triple-barrier-labelling.md), [ADR-0066](../adr/0066-meta-model-and-conviction-sizing.md)), siempre en segundo plano: la petición de un backtest más las barreras (`profit_mult` y `stop_mult`, en volatilidades, hasta 10; 2 y 1 por defecto; `horizon`, en velas, de 1 a 250; 10 por defecto) y la `seed` del bosque. Etiqueta cada señal de entrada con la triple barrera, entrena el meta-modelo y lo juzga en las operaciones que no vio. El resultado trae las etiquetas (cuántas tocaron antes el objetivo, el stop o el tiempo, cuántas no se etiquetaron y por qué, y cuántas batieron su coste), el meta-modelo con su evaluación frente a tomarlas todas (exactitud, precisión, ventaja y p-valor, con sus umbrales) y, solo si es utilizable, el tamaño de cada señal y el backtest con y sin convicción desde la primera vela que no vio, con su Sharpe. Si no, `refusal` dice por qué (`insufficient_events`, `unlabelable`, `no_edge`, `short_holdout`, `incompatible_sizing`) y no se dimensiona nada |
| POST | `/api/v1/jobs/laboratory` | El Laboratorio ([ADR-0060](../adr/0060-laboratory-fitness-and-gate.md)), siempre en segundo plano: una búsqueda genética de estrategias sobre un instrumento con los costes de su mercado (`preset` `fast`, `balanced` o `thorough`; `direction`, `seed`). El resultado trae lo que probó (`tried`), lo que habían probado antes las búsquedas del mismo símbolo y frecuencia (`prior_tried`, [ADR-0076](../adr/0076-search-registry.md)) y su *N*, la suma de las dos (`deflated_by`); cada generación, las candidatas que pasaron por la puerta con su veredicto, su Sharpe deflactado (`deflated`, con las pruebas hechas cuando se juzgó), lo único que dejó fuera de «robusta» a una rechazada, si fue una sola cosa (`near_miss`: la puntuación, el PBO o la inestabilidad, con lo medido, lo exigido y el margen; [ADR-0078](../adr/0078-near-misses.md)), su prueba de permutación frente a lo que muestreó la puerta (`permutation`, con su percentil y su nulo), su clasificación (`validated`, `candidate`, `rejected`) y cómo les fue en el último 20 % que la búsqueda no vio, y las mejores que encontró: hipótesis, nunca recomendaciones. `luck` es la suerte de buscar: la varianza del Sharpe por periodo de las pruebas que tienen uno, el mejor que se espera sin ventaja con su *N* (`expected`) y solo con sus pruebas (`alone`), y la curva para cada *N* hasta la suya (`curve`). `frontier` es la frontera de lo probado ([ADR-0059](../adr/0059-genetic-strategy-search.md)): las estrategias que ninguna otra puntuada mejora a la vez en Sharpe fuera de muestra (`out_of_sample`), *drawdown* máximo (`max_drawdown`, una fracción no positiva) y Sharpe perdido fuera de muestra (`overfit_gap`), con su puntuación y si la puerta la probó (`gated`), de mejor a peor Sharpe; se mide sobre la historia buscada y no es un veredicto. `book` es el libro de estrategias ([ADR-0079](../adr/0079-strategy-book-and-portfolio.md)): las robustas que ganan de formas distintas (`members`, con lo que hizo cada una sola en el tramo final) y las apartadas como variantes de una de ellas (`variants`, con su correlación), la matriz de correlaciones de los miembros en la búsqueda y, con dos o más, las dos formas de tenerlas juntas: a partes iguales (`equal`) y por paridad de riesgo jerárquica (`hrp`), con los pesos decididos sobre la historia buscada, su número efectivo de apuestas (`effective_bets`) y su ratio de diversificación (`diversification`), y su rendimiento y *drawdown* en el tramo final; cada registro del tramo final lleva su `significance`, como un backtest: el Sharpe con su intervalo al 95 %, el PSR, el historial mínimo y las velas |
| GET | `/api/v1/strategies` | La biblioteca: las siete clásicas y las reglas publicadas (tortugas, Connors, Faber, Bollinger…), cada una con su familia, su origen, lo que aproxima y su JSON ([ADR-0072](../adr/0072-strategy-library-and-builder.md)) |
| POST | `/api/v1/jobs/directions` | El modelo de dirección sobre un símbolo, siempre en segundo plano ([ADR-0069](../adr/0069-direction-model-with-naive-baselines.md)): ¿cerrará más alto dentro de `horizon` velas (1 a 60; 5 por defecto)? Se entrena con las velas ajustadas recién descargadas si el periodo llega a hoy. El resultado trae la llamada sobre la última vela, con su probabilidad y su conjunto conformal (`alpha`, hasta 0,5), y lo que valen sus respuestas fuera de muestra: acierto con su intervalo frente a la clase mayoritaria, persistencia por McNemar, AUC, Brier, cobertura conformal, tramos e importancia por grupos. Si no hay modelo, `refusal` dice por qué (`few_bars`, `few_rows`, `one_class`, `no_test`). Una llamada sobre la vela de hoy se guarda en el registro del propietario y se resuelve cuando cierra su vela de llegada; `kept` dice cuál es y desde cuándo puede resolverse ([ADR-0070](../adr/0070-prediction-record-and-live-drift.md), [ADR-0071](../adr/0071-append-only-prediction-store.md)) |
| GET | `/api/v1/predictions` | El registro de predicciones del propietario, de la más reciente a la más antigua (`limit` hasta 500; `symbol` para uno solo): cada llamada como se hizo (vela, probabilidad, veredicto, lo prometido, su conjunto conformal) y su desenlace (`pending`, `resolved`, `gap`, `lost`), con si acertó y si el conjunto lo cubría. Necesita base de datos |
| GET | `/api/v1/predictions/track-record` | Lo que valen sus llamadas en vivo: los aciertos de las que no se solapan frente a lo prometido (p-valor exacto), por veredicto, por símbolo y en el tiempo, la cobertura de sus conjuntos frente a 1 - alfa y la deriva (`insufficient`, `ok`, `watch`, `drift`). Necesita base de datos |
| GET | `/api/v1/laboratory/searches` | Las búsquedas del Laboratorio ([ADR-0076](../adr/0076-search-registry.md)): cada mercado buscado (`families`: símbolo, frecuencia, búsquedas y estrategias probadas entre todas, la N con que se deflactará la siguiente) y las búsquedas más recientes (`searches`), de un mercado si se pide (`symbol`, `frequency`; `limit`, 1 a 500, 100 por defecto). Las guarda el *worker* cuando termina cada una; ninguna se cambia ni se borra. Necesita base de datos |
| GET | `/api/v1/laboratory/strategies` | Las estrategias que guardaron las búsquedas del Laboratorio ([ADR-0087](../adr/0087-strategy-registry.md)): de la búsqueda más reciente y, dentro de cada una, de la mejor. Cada una con su búsqueda (`search_id`, mercado, frecuencia, tramo final), su puesto (`rank`), su definición (`strategy`, `definition_hash`) y las cifras con que se juzgó: situación (`validated` o `candidate`), puntuación en la búsqueda, robustez (0-100) y su tramo final (Sharpe, rentabilidad neta y operaciones). De un mercado si se pide (`symbol`, `frequency`; `limit`, 1 a 500, 200 por defecto). Ninguna se cambia ni se borra. Necesita base de datos |
| GET | `/api/v1/laboratory/strategies/{search_id}/{definition_hash}` | Una estrategia guardada, por su búsqueda y su *hash*; `404` si ninguna búsqueda del propietario la guardó |
| GET | `/api/v1/laboratory/strategies/{search_id}/{definition_hash}/dossier` | El dosier de una estrategia guardada ([ADR-0088](../adr/0088-strategy-dossier.md)): las velas se descargan de nuevo desde la primera de su búsqueda y se opera, con los costes de su mercado, en tres tramos (`periods`): las velas de la búsqueda, su tramo final medido como lo midió el Laboratorio y las velas desde que terminó la búsqueda. De cada tramo, sus velas, operaciones, rentabilidad neta, la de comprar y mantener, Sharpe, caída máxima, PSR y las velas que le harían falta para afirmar su ventaja. `reproduced` dice si el tramo final da las cifras guardadas; `evidence`, si las velas posteriores confirman su ventaja (`confirmed`, PSR de 0,95 o más), la contradicen (`contradicted`, 0,05 o menos), no deciden (`undecided`) o no se pueden medir (`unmeasured`). Con la estrategia y su búsqueda, la curva de todas las velas (`equity`) y las incubaciones del propietario que la siguen en ese mercado. `404` si ninguna búsqueda del propietario la guardó; `422` si las velas ya no cubren su búsqueda. Necesita base de datos |
| GET | `/api/v1/laboratory/portfolio` | Estrategias guardadas de varios mercados juntas ([ADR-0089](../adr/0089-champion-portfolio.md)): las que se piden en `strategy` (`search_id:definition_hash`, de dos a ocho) o, sin ninguna, las campeonas (`champions`), la mejor validada de la búsqueda más reciente de cada mercado que validó alguna. Cada una se mide con su dosier y su valor se lee una vez por sesión; solo cuentan las sesiones en que operaron todos los mercados (`sessions`). La cartera se forma (`formed`) en la última sesión compartida hasta el fin de la última búsqueda: hasta ahí salen las correlaciones (`correlation`), las parejas que son la misma fuente (`same_source`, \|correlación\| desde `threshold`) y los pesos a partes iguales (`equal`) y por HRP (`hrp`), cada uno con lo que hizo antes (`in_sample`, halagado) y después (`forward`), su diversificación y su curva. `evidence` juzga lo de después de la cartera `held` por su PSR, como el dosier. De cada estrategia, lo que hizo sola, su divisa (sin convertir) y si reproduce su tramo final. `404` si ninguna búsqueda del propietario guardó una de ellas; `422` si no son de dos a ocho distintas, si no hay dos mercados con campeona o si no comparten sesiones suficientes. Necesita base de datos |
| GET | `/api/v1/laboratory/watches` | Los mercados que el Laboratorio vuelve a buscar cada noche ([ADR-0077](../adr/0077-nightly-reoptimisation.md)): la hora de cada noche (`nightly_at`, en UTC) y, por mercado, sus parámetros, la próxima noche, la última, la búsqueda que lanzó, las noches que buscó y las que se saltó porque la anterior aún no había terminado. Necesita base de datos |
| POST | `/api/v1/laboratory/watches` | Vigilar un mercado: lo que pide `/jobs/laboratory` sin semilla ni fechas. Cada noche, a `INVESTINGLAB_API_NIGHTLY_AT` (01:00 UTC por defecto), el *worker* lanza una búsqueda con una semilla nueva sobre toda su historia; su *N* suma las de antes, así que solo crece. Responde `201` y su `Location`; si ya se vigilaba, cambia sus parámetros, mantiene su noche y responde `200`. Necesita base de datos y un *worker* |
| GET | `/api/v1/laboratory/watches/{watch_id}` | Un mercado vigilado; uno ajeno o que no existe es `not-found` |
| DELETE | `/api/v1/laboratory/watches/{watch_id}` | Dejar de vigilarlo (`204`): la noche siguiente no busca nada; las búsquedas que ya hizo se quedan en el registro |
| POST | `/api/v1/incubations` | Fijar una estrategia para incubarla ([ADR-0074](../adr/0074-incubation-forward-record.md), [ADR-0075](../adr/0075-server-stamped-incubations.md)): el símbolo, la estrategia (nombre o definición; se guarda su definición), la frecuencia (un día o menos), los costes del mercado, el capital y la `policy`, que solo puede pedir más que la puerta de CryptoWorld (14 días, 5 operaciones, PSR de 0,95, caída del 20 %, pérdida del 10 %). `fixed_at` lo pone el servidor y el cliente no puede enviarlo. Nada se fija si no se podrá juzgar: un símbolo sin velas responde `404` (o `503` si las fuentes no responden) y un mercado sin perfil de costes propio, `422` (se nombra uno con `profile`). `201` con `Location` si es nueva; la misma estrategia en el mismo símbolo y frecuencia responde `200` con la primera, intacta: su reloj no se reinicia. Necesita base de datos |
| GET | `/api/v1/incubations` | Las incubaciones del propietario, de la fijada más recientemente a la más antigua. Ninguna se cambia ni se borra. Necesita base de datos |
| GET | `/api/v1/incubations/{id}` | Una incubación tal como se fijó. Necesita base de datos |
| POST | `/api/v1/jobs/incubation` | El veredicto de una incubación, siempre en segundo plano: solo `incubation_id`; la API la lee con el propietario de la petición y el trabajo la guarda tal como se fijó. Opera la estrategia desde la primera vela que abrió tras `fixed_at`, con sus costes, y la juzga: cada requisito cumplido o no (`min_days`, `min_trades`, `not_decayed`, `profitable`, `statistical_edge`), lo que falta (días y operaciones), la vela en que se degradó, su resultado realizado con su divisa (`currency`), la evidencia de su equidad diaria (PSR, días medidos, historial mínimo y días que faltan, o `beyond_horizon` si a este ritmo no converge en un año) y la última vela juzgada. Una que no es del propietario responde `404` y no encola nada |
| POST | `/api/v1/portfolio-incubations` | Fijar una cartera de estrategias para incubarla ([ADR-0090](../adr/0090-portfolio-incubation.md)): de dos a ocho miembros (`members`), cada uno con su símbolo, su estrategia (nombre o definición), su frecuencia (un día o menos), los costes de su mercado y su peso (`weight`; los pesos suman uno), más el capital y una `policy` que solo puede pedir más que la puerta de CryptoWorld. Cada estrategia entra una vez por mercado y frecuencia. `fixed_at` lo pone el servidor. Nada se fija si algún miembro no se podrá juzgar: sin velas, `404` (o `503`); sin perfil de costes para su mercado, `422`. `201` con `Location` si es nueva; los mismos miembros y pesos, en cualquier orden y con otros costes o capital, responden `200` con la primera, intacta: su reloj no se reinicia. Necesita base de datos |
| GET | `/api/v1/portfolio-incubations` | Las carteras que incuba el propietario, de la fijada más recientemente a la más antigua. Ninguna se cambia ni se borra. Necesita base de datos |
| GET | `/api/v1/portfolio-incubations/{id}` | Una cartera tal como se fijó. Necesita base de datos |
| POST | `/api/v1/jobs/portfolio-incubation` | El veredicto de una cartera, siempre en segundo plano: solo `portfolio_id`. Cada miembro opera su parte sola desde la primera vela de su mercado que abrió tras `fixed_at`, con sus costes y sin reequilibrar; la cartera es la suma de sus valores en las sesiones en que operaron todos los mercados, y se juzga con la misma puerta que una estrategia: cada requisito, lo que falta, las sesiones compartidas, el año (las sesiones del mercado con menos), el rendimiento total, la evidencia de sus rendimientos diarios, su valor sesión a sesión (`value`) y lo que hizo cada miembro solo (`members`, sin puerta). La divisa solo se da si todos los miembros comparten una. Una cartera que no es del propietario responde `404` y no encola nada |
| GET | `/api/v1/strategies/classics` | Las siete estrategias clásicas, con su JSON y su *hash* |
| GET | `/api/v1/strategies/grammar` | La gramática del creador de estrategias: indicadores con sus columnas, parámetros por defecto y rango de la búsqueda, y patrones con su familia y si necesitan velas intradía |
| POST | `/api/v1/strategies/check` | Comprobar una estrategia sin operarla: su forma canónica, su *hash* y los indicadores que lee; una mal formada responde `422` con el campo que falla |
| GET | `/api/v1/cost-profiles` | Los perfiles de costes: comisiones con su fuente y su fecha, impuestos, supuestos y lo no modelado |
| GET | `/api/v1/jobs` | Trabajos del propietario, del más reciente al más antiguo (paginado por cursor; sin parámetros ni resultado) |
| GET, DELETE | `/api/v1/jobs/{id}` | Leer un trabajo (estado, progreso, etapa y, al terminar, resultado o error; `Retry-After` mientras no termina) y borrar uno terminado |
| POST | `/api/v1/jobs/{id}/cancel` | Cancelar: uno en cola, al momento; uno en marcha, en su siguiente aviso de progreso |

Una cartera se describe en el cuerpo:

```json
{
  "name": "Núcleo",
  "holdings": [
    {"symbol": "SAN.MC", "weight": 0.4},
    {"symbol": "ITX.MC", "weight": 0.3},
    {"symbol": "IBE.MC", "weight": 0.3}
  ],
  "base_currency": "EUR",
  "rebalance": {"kind": "periodic", "frequency": "1mo"},
  "start": "2019-01-01"
}
```

## Convenciones

* **Fechas ISO 8601.** Las barras diarias y superiores llevan la fecha de sesión
  (`2024-03-01`); las intradía, el instante UTC de apertura (`2024-03-04T08:00:00Z`).
* **`null` antes que inventar.** Una cifra indefinida (una columna que el proveedor no da, un
  ratio sin datos suficientes) es `null`, nunca 0.
* **Decimales.** Rentabilidades, volatilidades y tipos van en tanto por uno (`0.05` = 5 %).
* **`X-Request-ID`.** Cada respuesta lo lleva. Envía el tuyo para correlacionar con los logs y,
  si las trazas están encendidas, con el *span* de la petición
  ([Observabilidad](observability.md)).
* **Límites** (`INVESTINGLAB_API_*`): 25 instrumentos, 20 000 trayectorias y 2 520 periodos
  de horizonte por petición, por defecto.
* **Contrato.** `apps/api/openapi.json` es el documento OpenAPI versionado. Si cambias la API,
  regenera el fichero con `uv run just openapi`; un test lo exige.
* **Cada cifra, con su nota.** Todo campo numérico de una respuesta es una cifra con su nota de
  [metodología](methodology.md) (`FIGURES`, en `schemas/methodology.py`) o se declara por qué no
  lo es (`NOT_FIGURES`: un dato de la fuente, una entrada devuelta, un identificador, el estado
  del servicio o un punto de una serie). Un test recorre todas las respuestas y lo exige
  ([ADR-0057](../adr/0057-methodology-as-code.md)).

## Carteras guardadas y versiones

Necesitan base de datos ([guía de persistencia](persistence.md)). Cada cartera guardada tiene
una **versión**, que viaja en la cabecera `ETag`. Para cambiarla o borrarla hay que citar la
versión leída en `If-Match`; así, dos pestañas no se pisan los cambios en silencio.

```bash
curl -i -X POST http://127.0.0.1:8000/api/v1/portfolios -H "Content-Type: application/json" \
  -d '{"name": "Núcleo", "holdings": [{"symbol": "SAN.MC", "weight": 1}]}'
# 201 Created · ETag: "1" · Location: …/api/v1/portfolios/<id>

curl -i -X PUT http://127.0.0.1:8000/api/v1/portfolios/<id> -H 'If-Match: "1"' \
  -H "Content-Type: application/json" -d '{"name": "Núcleo v2", "holdings": […]}'
# 200 OK · ETag: "2"        (412 si alguien la cambió antes; 428 sin If-Match)
```

El campo `portfolio` de la respuesta es el mismo cuerpo que aceptan los análisis: se puede
enviar tal cual a `/api/v1/portfolios/analytics`. Solo se guardan carteras válidas (las mismas
reglas que `/portfolios/validate`) y el nombre es único por propietario.

## Trabajos en segundo plano

Lo que no cabe en una petición se envía como **trabajo** y lo ejecuta un *worker*
(`uv run just worker`, con la base de datos configurada; ver la
[guía de persistencia](persistence.md#trabajos-en-segundo-plano)).

```bash
curl -i -X POST http://127.0.0.1:8000/api/v1/jobs/simulations -H "Content-Type: application/json" \
  -d '{"portfolio": {"name": "Núcleo", "holdings": [{"symbol": "SAN.MC", "weight": 1}]}, "n_paths": 100000}'
# 202 Accepted · Location: …/api/v1/jobs/<id> · Retry-After: 1

curl -i http://127.0.0.1:8000/api/v1/jobs/<id>
# 200 OK · {"status": "running", "progress": 0.42, "stage": "simulating", …} · Retry-After: 1
# …y al terminar: {"status": "succeeded", "result": {…}}   (lo mismo que /api/v1/simulations)
```

* **Estados:** `queued` → `running` → `succeeded`, `failed` o `cancelled`.
* **Etapas** de una simulación: `loading` (descarga la historia), `simulating` (con `progress`
  de 0 a 1) y `summarising`.
* **Límites al enviar.** Se comprueban al enviar, no en el *worker*: hasta 200 000 trayectorias
  (`INVESTINGLAB_API_MAX_JOB_PATHS`), el horizonte máximo y el límite de memoria del dominio
  (trayectorias × horizonte ≤ 20 millones).
* **Un trabajo fallido** lleva `error` con `type`, `title` y `detail`, del mismo vocabulario que
  los errores de abajo (`data-not-found`, `invalid-request`, `job-interrupted`…).

## Errores

Todos los errores siguen [RFC 9457](https://www.rfc-editor.org/rfc/rfc9457)
(`application/problem+json`):

```json
{
  "type": ".../docs/guide/api.md#data-not-found",
  "title": "Data not found",
  "status": 404,
  "detail": "Data unavailable for 'NOPE.XX': every provider failed: ...",
  "instance": "urn:request:3f1c...",
  "attempts": [{"provider": "yahoo", "error": "SymbolNotFoundError", "message": "..."}]
}
```

### invalid-request

`422`. La petición no cumple el esquema (`errors` indica dónde), supera un límite o rompe una
regla del dominio: pesos que no suman 1, fechas invertidas, cartera con divisas mezcladas
sin `base_currency`, restricciones de optimización imposibles…

### not-found

`404`. La ruta o el recurso (por ejemplo, un módulo) no existen.

### data-not-found

`404`. Ningún proveedor tiene el instrumento o la serie pedidos, o ninguno los sirve para esa
petición: el flujo de un par de divisas (no tiene volumen), el funding fuera de la historia
que guarda el *venue*… Reintentar no cambia nada. `attempts` lista cada proveedor consultado y
su respuesta.

### data-unavailable

`503`. Los proveedores capaces de servir los datos fallaron (red, cuota, respuesta
malformada). Si el fallo es transitorio, la respuesta lleva `Retry-After`.

### name-conflict

`409`. Ya tienes un registro con ese nombre.

### version-conflict

`412`. El registro cambió desde la versión citada en `If-Match`. `current_version` y la
cabecera `ETag` dicen cuál es la actual: léelo de nuevo y repite el cambio.

### precondition-required

`428`. Un cambio o un borrado llegó sin `If-Match`.

### persistence-not-configured

`503`. El endpoint guarda datos y la API funciona sin base de datos
(`INVESTINGLAB_API_DATABASE_URL`). El resto de la API no se ve afectado.

### persistence-unavailable

`503`. La base de datos no responde. La respuesta lleva `Retry-After`.

### job-state

`409`. El trabajo no está en un estado que permita el cambio: cancelar uno terminado o borrar
uno sin terminar (cancélalo antes). `job_status` dice en qué estado está.

### job-interrupted

No es una respuesta HTTP, sino el `error` de un trabajo: su *worker* desapareció tres veces
mientras lo ejecutaba (se mató el proceso, se quedó sin memoria). Parar el *worker* a propósito
no cuenta: el trabajo vuelve a la cola en la etapa `paused` y empieza de nuevo con el siguiente
([ADR-0081](../adr/0081-jobs-survive-a-stopped-worker.md)). Envíalo de nuevo; si se repite con
el mismo trabajo, puede faltar memoria.

### timeout

`504`. La petición tardó demasiado.

### http-error

Otros errores HTTP, como `405` cuando el método no existe (la cabecera `Allow` indica cuáles
sí).

### internal-error

`500`. Fallo inesperado del servidor. La respuesta no incluye detalles internos; cita su
`instance` al reportarlo.
