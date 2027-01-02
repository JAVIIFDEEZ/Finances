# Registro de decisiones de arquitectura (ADR)

Cada decisión de arquitectura relevante se documenta como un ADR en formato
[MADR 4](https://adr.github.io/madr/). Los ADR son **inmutables una vez aceptados**: si una
decisión cambia, se crea un ADR nuevo que la sustituye (`Superseded by ADR-XXXX`) y se
actualiza el estado del antiguo.

| ADR | Título | Estado |
|-----|--------|--------|
| [0001](0001-record-architecture-decisions.md) | Registrar las decisiones de arquitectura con MADR | Aceptado |
| [0002](0002-hexagonal-monorepo-with-independent-core.md) | Monorepo con núcleo hexagonal como paquete independiente | Aceptado |
| [0003](0003-python-quality-toolchain.md) | Toolchain de calidad de Python | Aceptado |
| [0004](0004-language-policy.md) | Política de idioma | Aceptado |
| [0005](0005-documentation-with-zensical.md) | Documentación con Zensical y mkdocstrings | Aceptado |
| [0006](0006-strict-input-validation.md) | Validación estricta de las series de entrada | Aceptado |
| [0007](0007-time-representation.md) | Representación temporal: UTC en intradía y etiquetas de sesión en diario | Aceptado |
| [0008](0008-alignment-without-artificial-fill.md) | Alineación de calendarios sin relleno artificial | Aceptado |
| [0009](0009-point-in-time-economic-series.md) | Series macroeconómicas bitemporales (*point-in-time*) | Aceptado |
| [0010](0010-multi-provider-ingestion.md) | Ingesta multifuente: puertos, registro, routing con *fallback* y lotes | Aceptado, ampliado por [0026](0026-ecb-reference-rates-and-identifier-routing.md) |
| [0011](0011-parquet-duckdb-cache.md) | Caché de datos de mercado en Parquet consultada con DuckDB | Aceptado, ampliado por [0019](0019-bounded-memory-and-incremental-cache.md) |
| [0012](0012-resilient-http-client.md) | Cliente HTTP común: reintentos, cuotas e higiene de secretos | Aceptado, ampliado por [0022](0022-same-origin-redirects-and-error-hygiene.md); su párrafo sobre Yahoo, sustituido por [0025](0025-yahoo-chart-adapter-and-cassettes.md) |
| [0013](0013-risk-metrics-and-portfolio-engine.md) | Métricas de riesgo, correlaciones y motor de valoración de carteras | Aceptado, ampliado por [0021](0021-union-calendar-annualisation-and-portfolio-memo.md) |
| [0014](0014-currency-conversion-and-risk-free-rate.md) | Conversión de divisas *as-of* y tipo libre de riesgo por divisa | Aceptado, ampliado por [0020](0020-risk-free-rate-conventions.md) y [0026](0026-ecb-reference-rates-and-identifier-routing.md) |
| [0015](0015-data-quality-diagnostics.md) | Diagnóstico de calidad de datos con calendarios oficiales | Aceptado |
| [0016](0016-monte-carlo-engine.md) | Motor Monte Carlo vectorizado con rebalanceo dentro de cada trayectoria | Aceptado, ampliado por [0017](0017-bilingual-reports-and-charts.md), [0019](0019-bounded-memory-and-incremental-cache.md) y [0024](0024-goal-based-planning.md) |
| [0017](0017-bilingual-reports-and-charts.md) | Informes Markdown bilingües, gráficos de informe y delegación diferida del dominio | Aceptado |
| [0018](0018-toolkit-facade-and-local-data.md) | Fachada Toolkit, datos locales y trazabilidad de los módulos | Aceptado |
| [0019](0019-bounded-memory-and-incremental-cache.md) | Memoria acotada en la simulación y caché incremental verificada | Aceptado |
| [0020](0020-risk-free-rate-conventions.md) | Tipo libre de riesgo en TAE según la convención de cada serie | Aceptado |
| [0021](0021-union-calendar-annualisation-and-portfolio-memo.md) | Anualización con el calendario unión y memoria del historial de la cartera | Aceptado |
| [0022](0022-same-origin-redirects-and-error-hygiene.md) | Redirecciones dentro del origen y errores sin credenciales | Aceptado |
| [0023](0023-portfolio-optimization.md) | Optimización de carteras: objetivos, estimadores y resolución | Aceptado |
| [0024](0024-goal-based-planning.md) | Planificación por objetivos: planes de ahorro con Monte Carlo mensual | Aceptado |
| [0025](0025-yahoo-chart-adapter-and-cassettes.md) | Yahoo Finance con el endpoint *chart* y pruebas con casetes grabadas | Aceptado |
| [0026](0026-ecb-reference-rates-and-identifier-routing.md) | El BCE como fuente oficial de divisas y tipos del euro, con enrutado por identificadores | Aceptado |
| [0027](0027-stateless-analytics-api.md) | API REST sin estado sobre el Toolkit, con Problem Details y contrato OpenAPI versionado | Aceptado |
| [0028](0028-institutional-web-app.md) | Web institucional: Next.js, cliente tipado desde el contrato OpenAPI y gráficos con paleta validada | Aceptado |
| [0029](0029-relational-persistence-and-owners.md) | Persistencia relacional con propietario en cada tabla y registro *append-only* | Aceptado |
| [0031](0031-flow-holding-rates-and-universes.md) | Flujo por vela, tipos de mantenimiento y universos *point-in-time* como tipos hermanos | Aceptado |
| [0032](0032-crypto-venues-on-the-shared-http-client.md) | *Venues* cripto con adaptadores propios sobre `HttpClient`, sin ccxt para leer datos | Aceptado |
| [0034](0034-technical-indicators-in-numpy.md) | Indicadores técnicos propios en NumPy y pandas, con las definiciones de `ta` | Aceptado |
| [0035](0035-causal-price-patterns.md) | Patrones de precio como sucesos causales, con un solo vocabulario | Aceptado |
| [0036](0036-price-structure-with-confirmation-times.md) | Estructura de precio con su momento de confirmación | Aceptado |
| [0037](0037-conventional-indicator-readings.md) | Lecturas convencionales de los indicadores | Aceptado |
| [0038](0038-signal-panel-and-timeframe-confluence.md) | Panel de reglas por estilo y confluencia entre marcos temporales | Aceptado |
| [0039](0039-price-chart-workspace.md) | Espacio de gráficos de precio: paneles sobre las mismas velas | Aceptado |
| [0040](0040-asset-card-with-pillars.md) | Ficha de activo: pilares por clase de activo, sin veredicto fusionado | Aceptado |
| [0041](0041-binance-funding-from-public-dumps.md) | Funding de Binance desde sus volcados públicos verificados | Aceptado |
| [0042](0042-positioning-as-a-dataset.md) | Posicionamiento en derivados como conjunto de datos propio, ampliable por *venue* | Aceptado |
| [0043](0043-verified-published-files-cache.md) | Caché en disco de los ficheros publicados con su *checksum*, por versión y verificada al leer | Aceptado |
| [0044](0044-order-book-depth-by-bands.md) | Profundidad del libro de órdenes por bandas alrededor del precio, con historia | Aceptado |
| [0045](0045-market-reference-snapshots.md) | Datos de referencia de un mercado como fotos fechadas, no como series | Aceptado |
| [0046](0046-background-jobs-on-postgresql.md) | Trabajos en segundo plano con Procrastinate sobre el mismo PostgreSQL | Aceptado |
| [0047](0047-source-heartbeat.md) | Latido de las fuentes de datos | Aceptado |
| [0048](0048-tracing-with-opentelemetry.md) | Trazas con OpenTelemetry, opcionales y apagadas por defecto | Aceptado |
| [0049](0049-backtest-engine.md) | Motor de backtest: relleno a la apertura siguiente, costes por mercado y paridad con CryptoWorld | Aceptado |
| [0050](0050-strategies-as-data.md) | Estrategias como datos: la gramática de CryptoWorld, validada y con paridad | Aceptado |
| [0051](0051-market-cost-profiles.md) | Perfiles de costes por mercado, con sus fuentes, sus fechas y lo que suponen | Aceptado |
| [0052](0052-significance-and-purged-validation.md) | La incertidumbre de cada cifra y la validación purgada | Aceptado |
| [0053](0053-robustness-of-a-selection.md) | La robustez de una selección | Aceptado |
| [0054](0054-robustness-verdict-and-bias-checks.md) | El veredicto de robustez y los detectores de sesgo | Aceptado |
| [0055](0055-strategy-robustness-suite.md) | La robustez de una estrategia en una llamada | Aceptado |
| [0056](0056-null-worlds.md) | Los mundos nulos: cuántas veces aprueba el veredicto lo que no tiene ventaja | Aceptado |
| [0057](0057-methodology-as-code.md) | Metodología como código: una nota por cifra, y un test que la exige | Aceptado |
| [0058](0058-calibrated-verdict.md) | El veredicto calibrado: pesos y umbrales elegidos en mundos de verdad conocida | Aceptado |
| [0059](0059-genetic-strategy-search.md) | El generador genético: buscar estrategias en la gramática, sorteo a sorteo como CryptoWorld | Aceptado |
| [0060](0060-laboratory-fitness-and-gate.md) | El Laboratorio: una puntuación fuera de muestra, la puerta del veredicto y un tramo final intacto | Aceptado |
| [0062](0062-copying-a-leader.md) | Copiar a un líder: sus operaciones publicadas como señales, y lo que se pierde por el camino | Aceptado |
| [0063](0063-retest-cascade.md) | La cascada de *retests*: de qué depende el resultado de una estrategia | Aceptado |
| [0064](0064-parameter-space-permutation.md) | SPP: la mediana de todo el espacio de parámetros, no su mejor punto | Aceptado |
| [0065](0065-triple-barrier-labelling.md) | Triple barrera y meta-etiquetado: qué pasó primero tras cada entrada | Aceptado |
| [0066](0066-meta-model-and-conviction-sizing.md) | Meta-modelo y dimensionado por convicción, solo si la ventaja no es suerte | Aceptado |
| [0067](0067-conformal-prediction-sets.md) | Predicción conformal: decir «no sé» con una tasa de error elegida | Aceptado |
| [0068](0068-out-of-sample-cluster-importance.md) | Importancia MDA por grupos, fuera de muestra | Aceptado |
| [0069](0069-direction-model-with-naive-baselines.md) | El modelo de dirección, contra los *baselines* ingenuos | Aceptado |
| [0070](0070-prediction-record-and-live-drift.md) | El registro de predicciones: cada llamada, resuelta en su vela, y la deriva como prueba | Aceptado |
| [0071](0071-append-only-prediction-store.md) | Las llamadas y sus desenlaces, en dos tablas que solo admiten `INSERT` | Aceptado |
| [0072](0072-strategy-library-and-builder.md) | La biblioteca de estrategias publicadas y el creador, en la misma gramática | Aceptado |
| [0073](0073-trade-tape-session-vwap-and-large-trades.md) | La cinta de operaciones: velas desde las operaciones, VWAP de sesión y operaciones grandes | Aceptado |
| [0074](0074-incubation-forward-record.md) | La incubación: el registro hacia delante antes del dinero real | Aceptado |
| [0075](0075-server-stamped-incubations.md) | Las incubaciones, selladas por el servidor y en una tabla que solo admite `INSERT` | Aceptado |
| [0076](0076-search-registry.md) | Un registro de búsquedas: la N del Laboratorio suma las búsquedas anteriores del mismo mercado | Aceptado |
| [0077](0077-nightly-reoptimisation.md) | Reoptimización nocturna: vigilar un mercado y buscarlo cada noche con una semilla nueva | Aceptado |
| [0078](0078-near-misses.md) | Casi aprobadas: la única cosa que dejó fuera a una candidata, y por cuánto | Aceptado |
| [0079](0079-strategy-book-and-portfolio.md) | El libro del Laboratorio: variantes, correlaciones y la cartera HRP medida en el tramo final | Aceptado |
| [0080](0080-strategy-comparison.md) | El comparador de estrategias: la diferencia de Sharpe emparejada y la corrección de Holm | Aceptado |
| [0081](0081-jobs-survive-a-stopped-worker.md) | Los trabajos sobreviven a un *worker* parado: devolverlos a la cola, un carril para los largos | Aceptado |
| [0082](0082-point-in-time-financial-statements.md) | Estados financieros *point-in-time*: el día en que cada periodo se hizo público | Aceptado |
| [0083](0083-point-in-time-valuation.md) | Valoración *point-in-time*: el precio de cada sesión contra lo ya publicado | Aceptado |
| [0084](0084-valuation-across-currencies.md) | Valoración entre divisas: las cuentas al fixing de cada sesión | Aceptado |
| [0085](0085-sec-edgar-as-first-reported.md) | SEC EDGAR: las cuentas tal como se presentaron, con su día | Aceptado |
| [0086](0086-issuer-profile.md) | Perfil del emisor: quién es, dónde está y qué ha presentado | Aceptado |
| [0087](0087-strategy-registry.md) | Un registro de estrategias: cada búsqueda guarda sus finalistas tal como se juzgaron | Aceptado |
| [0088](0088-strategy-dossier.md) | El dosier de una estrategia: lo que se juzgó, medido otra vez, y lo que vino después | Aceptado |
| [0089](0089-champion-portfolio.md) | La cartera de campeonas: estrategias de varios mercados juntas, juzgadas donde nadie buscó | Aceptado |
| [0090](0090-portfolio-incubation.md) | Incubar una cartera: varias estrategias fijadas juntas y juzgadas hacia delante | Aceptado |
| [0091](0091-hand-picked-portfolio.md) | Elegir a mano los miembros de una cartera, nunca sus pesos | Aceptado |
| [0092](0092-portfolio-family.md) | Cada cartera fijada cuenta: el PSR que se pide sube con las carteras de su propietario | Aceptado |
| [0093](0093-live-prediction-scoring.md) | Puntuar las predicciones en vivo: habilidad frente a la tasa base, fiabilidad y lo que rinde seguirlas | Aceptado |
| [0094](0094-backtest-against-holding.md) | Un backtest frente a mantener su instrumento: alfa con error HAC, beta, rendimiento activo, años y caídas | Aceptado |
| [0095](0095-incubation-against-its-backtest.md) | La incubación frente a su backtest y frente a mantener: lo que prometía, lo que rinde y lo que añade al mercado | Aceptado |
| [0096](0096-portfolio-against-its-backtest.md) | Una cartera en incubación frente a su backtest y frente a mantener sus instrumentos | Aceptado |

## Cómo añadir un ADR

1. Copia [`template.md`](template.md) como `NNNN-titulo-en-kebab-case.md` con el siguiente número.
2. Rellénalo en español; los nombres técnicos se mantienen en inglés.
3. Añádelo a esta tabla y a la navegación de `zensical.toml`.
4. Inclúyelo en el mismo PR que implementa la decisión.
