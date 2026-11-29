# Referencias externas: FinceptTerminal, awesome-quant, ML4T, gs-quant y ATH Quant Desk

> Estado: **propuesta incorporada al plan** como ampliación H1-H9 del
> [plan maestro](plan-maestro.md) (§13): H1-H6 el 23-11-2026; gs-quant, ATH Quant Desk y H7-H9
> el 29-11-2026.
>
> Revisé el código de los cinco repositorios en estas versiones:
>
> - FinceptTerminal `914134d` (19-11-2026);
> - awesome-quant `c285428` (14-11-2026);
> - machine-learning-for-trading `13b75a8` (22-11-2026, tercera edición);
> - gs-quant `0e3cc8e` (27-11-2026, versión 2.3.4);
> - ath-quant-desk `ff3126d` (20-11-2026).
>
> Las licencias de las librerías las comprobé en PyPI el 22-11-2026 y el 29-11-2026. Pueden
> cambiar, así que se vuelven a mirar al añadir cada dependencia.

**Para qué sirve este documento.** Decide qué funcionalidades de estos proyectos suben el
nivel de InvestingLab, en qué fase entran y con qué condiciones de licencia. No duplica lo que ya
existe ni lo que llega de CryptoWorld en G3-G5 ([Integración de CryptoWorld](integracion-cryptoworld.md)).

---

## 0. Resumen

- **Casi todo lo «cuant» de estas referencias ya está hecho o planificado:** optimización,
  Monte Carlo, riesgo e indicadores están hechos. El backtest con validación, el Laboratorio y la
  volatilidad llegan de CryptoWorld. El valor está en seis huecos reales y en usar librerías
  maduras como **oráculos de los tests**, igual que la paridad con CryptoWorld.
- **gs-quant** (Goldman Sachs, Apache-2.0) es sobre todo un cliente de Marquee, que exige ser
  cliente institucional de GS. Lo que funciona sin Marquee, y lo probé, sirve de tres formas:
  - como oráculo de los tests: la librería de series temporales;
  - como código que se puede copiar con atribución: el estudio de eventos y algunas funciones
    estadísticas;
  - como diseño para H3: las skills para agentes y el armazón de su servidor MCP.
- **ATH Quant Desk** (Giacomo Ghinelli, MIT; no es de Goldman Sachs) no tiene motor. Es el
  reglamento de una mesa de investigación llevada por agentes sobre una plataforma comercial. Lo
  que aporta es el protocolo:
  - un hold-out sellado;
  - criterios fijados antes de ver resultados;
  - etapas con avisos que viajan con la estrategia;
  - roles de agentes.

  Aquí la plataforma es el propio InvestingLab.
- **Nueve fases nuevas (H1-H9):**
  - H1: renta fija y curvas de tipos (módulo B2 del máster);
  - H2: cartera frente a un índice de referencia, y estrés;
  - H3: servidor MCP local de solo lectura, con skills para agentes;
  - H4: evaluación de señales antes del backtest;
  - H5: posicionamiento institucional (COT) y calendario de eventos;
  - H6: cribado y listas de seguimiento;
  - H7: protocolo de validación con hold-out sellado y criterios prerregistrados, junto con lo que
    queda de G3;
  - H8: mesa de investigación con agentes sobre el MCP;
  - H9: cartera de estrategias y simulación de pruebas de fondeo (opcional).
- **Ampliaciones** de F11 y de G2-G12, y una comprobación de licencias en la CI (§5).
- **Licencias.**
  - FinceptTerminal es AGPL-3.0: de él solo se toman ideas.
  - ML4T y ATH Quant Desk son MIT.
  - gs-quant es Apache-2.0: si se copia algo, se conserva su `NOTICE`.
  - Cada librería de awesome-quant tiene la suya.

  La política está en [ADR-0053](../adr/0053-third-party-code-and-dependency-licenses.md)
  (propuesto).
- **Esfuerzo**, a 25-30 h/semana: 10-14 semanas para H1-H6 y otras 7-10 para H7-H9. Son
  estimaciones mías, como las de G0-G13, no mediciones.

---

## 1. Qué es cada repositorio

| | FinceptTerminal | awesome-quant | Machine Learning for Trading (3.ª ed.) |
|---|---|---|---|
| Qué es | Terminal financiero de escritorio en C++20 y Qt 6, con más de 40 pantallas y más de 1.100 scripts Python que reciben argumentos JSON y devuelven JSON | Lista curada de unos 760 proyectos de finanzas cuantitativas, en 19 categorías y varios lenguajes | El código del libro de Stefan Jansen: 27 capítulos y 9 casos de estudio, de los datos a la ejecución en vivo |
| Licencia | AGPL-3.0. Hay además una edición Enterprise cerrada, que es la que el equipo desarrolla a diario | La de cada proyecto listado | MIT, igual que sus librerías `ml4t-data`, `ml4t-engineer`, `ml4t-models`, `ml4t-diagnostic`, `ml4t-backtest` y `ml4t-live` |
| Qué aprovechamos | Su catálogo de funciones, como lista de comprobación | La elección de dependencias y oráculos | Recetas metodológicas y cuadernos |
| Qué no | Su código ni su arquitectura | Las librerías con licencias restringidas | *Deep learning*, aprendizaje por refuerzo y datos sintéticos con GAN, por ahora |

gs-quant y ATH Quant Desk, añadidos el 29-11-2026, están en §1.4 y §1.5.

### 1.1 FinceptTerminal

Cada script de `fincept-qt/scripts/` es una herramienta de línea de comandos: Qt la lanza con un
*runner* de Python y lee el JSON que imprime. Muchos envuelven otras librerías (QuantLib,
PyPortfolioOpt, quantstats, ffn, statsmodels…). Otros son portes: la exposición gamma viene de
OpenAlgo y las estrategias, de QuantConnect LEAN (Apache-2.0).

| Área | Qué hace | Qué tomamos | Fase |
|---|---|---|---|
| Renta fija (`Analytics/fixedIncome`, 13 scripts) | Precio de bonos, curva (*bootstrapping*, Nelson-Siegel, Svensson), duración y convexidad, Z-spread, cartera de bonos, crédito, tipo flotante | El alcance funcional del módulo de renta fija | H1 |
| Opciones (`Analytics/options`) | Sonrisa y superficie de volatilidad implícita, exposición gamma (GEX) por *strike* con Black-76, simulador de *straddle* | Sonrisa, superficie y GEX sobre las opciones de Deribit | G5 |
| Cartera (`screens/portfolio`) | Operaciones, libro, mapa de calor, sectores, vista de rendimiento con ffn y estrés por escenarios con *shocks* por clase de activo | Estrés hipotético por clase de activo y vistas de rendimiento frente a un índice | H2, G6 |
| Cribado (`screener_data.py`) | Filtros sobre la API de cribado de Yahoo, que no es oficial | La idea, aplicada a universos propios | H6 |
| Lista de seguimiento (`screens/watchlist`) | Listas de símbolos con cotización | Listas guardadas por usuario | H6 |
| Calendario económico (`economic_calendar.py`) | JSON semanal público de Forex Factory: hora, país, impacto, previsión y dato anterior. Solo la semana en curso y sin el dato publicado | La fuente, guardada como fotos fechadas | H5 |
| COT (`cftc_data.py`) | Informes de posicionamiento de la CFTC desde su Public Reporting Environment | El dato, dentro del conjunto de posicionamiento | H5 |
| Mercados de predicción (`prediction_polymarket.py`, `prediction_kalshi.py`) | Mercados, precios e historia de Polymarket y Kalshi | Probabilidades implícitas de eventos macro como dato alternativo | H5 |
| Servidores MCP (`fincept_mcp`, pantalla `mcp_servers`) | Herramientas para modelos de lenguaje sobre sus datos | Un servidor MCP propio, local y de solo lectura | H3 |
| Finanzas corporativas (`corporateFinance`) | DCF, LBO, fusiones, valoración de *startups* | Valoración por DCF y múltiplos comparables, cuando haya fundamentales | F11 (después) |
| Custodia de claves | Almacén cifrado con AES-256-GCM | Confirma la decisión abierta 7 de la integración | G7 |
| Agentes de IA | 37 agentes que imitan el estilo de inversores conocidos; Alpha Arena, una competición de modelos de lenguaje operando | Nada | — |
| Herramientas de escritorio | Editor de nodos, editor de código, notas, Excel, gestor de ficheros | Nada: fuera del alcance | — |
| Datos exóticos | Tráfico marítimo, geopolítica, mapa de relaciones, AkShare, mercados asiáticos | Nada | — |
| Ejecución | 16 *brokers*, *trading* cripto, monedero | Nada: la ejecución se decide en G7 | — |
| DataHub | Publicación y suscripción, con una descarga por tema para todos los suscriptores | Nada: la web ya deduplica con TanStack Query y el servicio de datos cachea | — |

**Por qué no su código.** Con la AGPL, copiar una parte obliga a distribuir InvestingLab entero
bajo AGPL, también si solo se sirve por red, y G12 contempla un modo SaaS. Además son scripts
sueltos, sin las garantías de aquí: validación estricta, tipos, casetes y *point-in-time*. Si
alguna pieza que Fincept portó de un proyecto permisivo interesa, se va al original.

### 1.2 awesome-quant

Es un índice, no código. Lo útil son las categorías *Financial Instruments & Pricing*,
*Trading & Backtesting*, *Portfolio Optimization & Risk Analysis*, *Factor Analysis*, *Time
Series Analysis*, *Market Data & Data Sources*, *Prediction Markets* y *Reproducing Works,
Training & Books*. De ahí sale la lista corta de §2, con
la licencia y el papel de cada librería. Dos avisos:

- Varias de las librerías más citadas no son permisivas: backtesting.py (AGPL-3.0), vectorbt
  (Apache-2.0 con *Commons Clause*), FinancePy (GPL-3.0) y rateslib (código disponible, solo
  para uso no comercial).
- Muchas librerías de datos (edgartools, cot-reports, pmxt) hacen su propia red. Las reglas del
  repositorio exigen `HttpClient` para la red ([ADR-0012](../adr/0012-resilient-http-client.md),
  [ADR-0032](../adr/0032-crypto-venues-on-the-shared-http-client.md)). Por eso sirven como
  referencia u oráculo, no como adaptador.

### 1.3 Machine Learning for Trading, tercera edición

El libro recorre un único proceso de principio a fin. Separa con una «frontera de evidencia» lo
que se ajusta de lo que se evalúa, valida siempre con *walk-forward* y trata el sobreajuste con
el *Deflated Sharpe Ratio* y el *Reality Check* de White. Encaja con el rigor que ya exige este
repositorio. Lo que más aporta:

| Capítulo y cuaderno | Qué aporta | Fase |
|---|---|---|
| 1 · `macro_regimes`, `factor_regimes` | Regímenes por agrupamiento (mezcla gaussiana) sobre macro de FRED: paro, tipo oficial, pendiente de la curva, inflación. Se validan contra el mercado | G5 |
| 7 · `05_signal_evaluation`, `06_ic_inference` | IC con errores HAC y *block bootstrap* | H4 |
| 7 · `04_maximum_favorable_adverse_excursion`; 19 · `03_position_sizing_mae_mfe` | Máxima excursión favorable y adversa (MAE/MFE) por operación | G3 |
| 9 · `02_structural_breaks`, `04_kalman_filter` | Rupturas estructurales (ya previstas) y filtro de Kalman (nuevo) | G5 |
| 11 · `05_shap_analysis`, `06_conformal_prediction` | Explicación con SHAP y predicción conformal | G4 |
| 14 · `03_yield_curve_decomposition` | PCA de la curva: nivel, pendiente y curvatura | H1 |
| 16 · `06_framework_parity` | La misma estrategia con pesos × retornos y con un motor por eventos, con resultados iguales | G3 |
| 17 · `03_robust_optimization`, `04_kelly_criterion` | Optimización robusta; Kelly y por qué no se usa tal cual | F5c, G4 |
| 18 · `02_spread_estimation`, `03_market_impact_calibration`, `05_almgren_chriss_optimal_execution` | *Spread* de Roll y de Corwin-Schultz desde velas diarias; impacto; ejecución de Almgren-Chriss | G3, G7 |
| 19 · `04_factor_exposure`, `06_stress_testing` | Exposición a CAPM, Fama-French 3 y 5; repetición de 2008, 2020 y 2022 sobre carteras de referencia | G6, H2 |
| 20 · `06_cost_survival` | Coste de equilibrio y caída del Sharpe de bruto a neto | G3 |
| 22-24 | RAG sobre informes de la SEC, agentes con contratos de herramientas | G10, H3 |
| 26 · `01_drift_monitoring`, `04_circuit_breakers` | Deriva de modelos y *circuit breakers* como máquina de estados | G7, G8 |
| Casos de estudio FX, CME y cripto *perps* | Carry y momentum en divisas, *roll yield* en futuros, funding en perpetuos | G5 (mesa de carry) |
| 5, 13, 21, 23 | Datos sintéticos con GAN y difusión, *deep learning* de series, aprendizaje por refuerzo, grafos con Neo4j | No, por ahora: traen `torch` y servicios nuevos a un núcleo NumPy y pandas |

El libro usa Polars. Aquí la interfaz pública es pandas (plan maestro, §0), así que los cuadernos
se leen como método, no como código que pegar.

### 1.4 gs-quant (Goldman Sachs)

La biblioteca Python de Goldman Sachs, con licencia Apache-2.0. Son dos cosas en un mismo paquete:

- **Un cliente de Marquee**, la plataforma de datos y valoración de GS. Incluye la valoración y el
  riesgo de derivados, los conjuntos de datos, los modelos de riesgo (Axioma, Barra), las cestas,
  el optimizador, el *hedger* y casi todos los cuadernos de mesa. Su README dice que las
  credenciales solo se dan a clientes institucionales de GS, así que esta mitad no está a nuestro
  alcance.
- **Piezas que funcionan sin Marquee.** Instalé la 2.3.4 en Python 3.14 con pandas 3.1, NumPy 2.5
  y scipy 1.18, y la probé con datos sintéticos:
  - funcionan la volatilidad, los *z-scores*, la winsorización, los percentiles, beta,
    correlación, RSI, MACD, Bollinger, la desestacionalización, la tendencia y el estudio de
    eventos;
  - `sharpe_ratio` falla: pide a Marquee el tipo libre de riesgo;
  - su motor de backtest con datos propios (`PredefinedAssetEngine`) solo admite datos intradía y
    fechas sin zona horaria. Choca con nuestras reglas, y el motor de G3 ya es más completo.

| Área | Qué hace | Qué tomamos | Fase |
|---|---|---|---|
| `timeseries`: econometría, estadística, técnico, análisis | 312 funciones registradas para gráficos, cada una con su fórmula en la docstring. Las `measures_*` consultan Marquee; las demás, no | Oráculo de tests. Copiar con atribución la winsorización y los percentiles móviles. **No** `align`, `interpolate` ni `smooth_spikes`: rellenan e interpolan | G2, H2, G5 |
| `timeseries/event_study.py` | Encuadra una serie alrededor de fechas de eventos y mide cómo responde un activo a los movimientos de otro | Copiarlo con atribución | G5 |
| `skills/` | Una skill para Claude Code con un fichero por tema (sesión, valoración, errores, backtest…) y un instalador, `python -m gs_quant.skills install` | La misma idea para el `Toolkit` | H3 |
| `mcp/` | Servidor FastMCP con registro de herramientas por etiquetas, filtro al arrancar, acceso local o por petición y un cliente con consola | El diseño | H3, G12 |
| `backtests`: disparadores y acciones | Estrategias de cartera. Disparadores periódicos, de mercado, de riesgo, de eventos, combinados y negados; acciones de añadir, salir, cubrir y rebalancear | Ampliar la gramática de [ADR-0050](../adr/0050-strategies-as-data.md) a estrategias de cartera | G4, G6 |
| Escenarios (documentación de valoración) | Choques de mercado y de curva (por puntos de pivote), *roll-forward*, escenarios compuestos y múltiples | El vocabulario, no el código: la valoración es remota | H1, H2 |
| `content/`: cuadernos de mesa | Notas de sus estrategas: volatilidad de *swaptions*, inversiones de curva, venta sistemática de opciones, cobertura delta, correlaciones cambiantes, cobertura con *machine learning*, explicación del P&L, *screens* de volatilidad FX, rejilla de *carry*, datos del *prime broker* | Rehacer las ideas con nuestros datos (§5). Solo *Evolving Correlations* funciona sin Marquee | H1, H2, G5, G6 |
| `datetime` y ventanas | Fechas relativas (`1m`, `-1y`) y ventanas con periodo de arranque | Una convención para los parámetros de la API | Más adelante |
| PlotTool | Expresiones sobre el catálogo de funciones | Una barra de fórmulas en el gráfico de precio | Más adelante |
| `tracing` | Trazas con OpenTelemetry | Nada: ya está hecho ([ADR-0048](../adr/0048-tracing-with-opentelemetry.md)) | — |
| Calendarios (`GsCalendar`) | Festivos pedidos a Marquee | Nada: usamos `exchange_calendars` | — |

**Licencia.** Apache-2.0 permite copiar con atribución:

- se conserva su `NOTICE` («gs-quant, Copyright 2018 Goldman Sachs») en `THIRD_PARTY_NOTICES.md`;
- se indica qué se cambió;
- no se usan sus marcas («Goldman Sachs», «Marquee») en nombres propios.

Como oráculo trae dependencias pesadas (OpenTelemetry, lmfit, statsmodels, websockets…): va solo
en el grupo `oracles`, con la versión fijada y la red cortada.

Lo que algunos artículos llaman «la mesa cuantitativa de Goldman Sachs» son esos cuadernos de
`content/`; GS no tiene un repositorio con ese nombre.

### 1.5 ATH Quant Desk

Repositorio de Giacomo Ghinelli (MIT, noviembre de 2026); no es de Goldman Sachs. No tiene motor:
es la definición, en Markdown, de una mesa de inversión sistemática llevada por agentes de IA.
Los agentes hacen todo su trabajo sobre AlgoTradingHub, una plataforma comercial, a través de su
servidor MCP. Trae además una vista del tablero en Node, sin dependencias.

Su regla central es la contraria de la nuestra en un punto: los agentes no calculan nada, todo lo
hace la plataforma. Aquí la plataforma es InvestingLab: nos quedamos con el protocolo, y el motor
es el nuestro.

| Pieza | Qué es | Qué tomamos | Fase |
|---|---|---|---|
| Hold-out sellado | De los diez últimos años de historia, el 80 % es para desarrollo y el 20 % más reciente queda sellado en la plataforma. Se ejecuta una vez; si falla, la estrategia se retira. Solo el dueño puede quitar el sello, y entonces ese periodo se pierde para siempre | El sello lo impone el servidor, no la disciplina | H7 |
| Criterios antes que resultados | Cada etapa escribe sus criterios antes de ejecutarse, y un veredicto no se revisa tras ver el resultado | Prerregistro en el registro de experimentos | H7 |
| Etapas de validación | Idea, construcción, verificación, base, optimización, robustez, *walk-forward*, sesgo de selección, hold-out e incubación, cada una con su umbral | El protocolo, con sus umbrales como valores por defecto del propietario | H7, G7 |
| Optimización por bloques | Uno o dos parámetros relacionados por bloque, en un orden fijado antes. Se elige en una región estable, nunca en un pico aislado; el cambio se conserva solo si mejora claramente; al final, una prueba de precipicio | Para estrategias escritas a mano, como el TCP | H7 |
| Avisos que viajan | Lo que no suspende pero importa se anota en la estrategia y se repite en cada cartera e informe que la use | Una lista de avisos por estrategia | H7 |
| Verificación operación a operación | Las reglas comprobadas sobre los precios, la frecuencia de disparo, las señales que no abrieron y por qué, y una auditoría del calendario | Explicación de operaciones y auditoría | G3, H7 |
| Incubación emparejada | Operaciones en demo frente al backtest de los mismos días, con reglas de corte | Para el *paper trading* | G7 |
| Fichas de idea y niveles de evidencia | Hipótesis, quién paga, por qué persiste, qué la mataría, nivel de evidencia A-D, desviaciones de la fuente, frecuencia esperada y coste frente a ventaja. Una familia de ideas se cierra tras dos fallos | El cuaderno de ideas del Laboratorio | H8 |
| Roles de agentes | Explorador, diseñador, analista, constructor, verificador, *quant*, gestor de cartera, estratega de fondeo y jefe de mesa, cada uno con su guion. Nadie evalúa su propio trabajo | Skills de Claude Code sobre nuestro MCP | H8 |
| Canal de trabajo | Carpetas por etapa, reclamar una ficha moviéndola, límites de trabajo en curso, fichas abandonadas e informe semanal | Estados en la base de datos y un tablero en la web | H8 |
| Vista del tablero | Repite un día o lo sigue en vivo. Su modo público solo enseña un vocabulario cerrado, y una prueba demuestra que no se filtra ninguna cifra | El tablero del Laboratorio y su exportación pública | H8 |
| Cartera de estrategias | Construcción voraz desde la biblioteca, con límites de correlación, margen y Monte Carlo | Carteras de estrategias validadas | H9 |
| Pruebas de fondeo | Valor esperado neto de cuotas de una prueba de fondeo, según sus normas, el tamaño de la cuenta y el factor de tamaño | Un simulador opcional | H9 |

**Licencia.** Es MIT: sus guiones, plantillas y umbrales se pueden adaptar conservando su aviso de
copyright. AlgoTradingHub, la plataforma de la que depende, no se usa.

---

## 2. Licencias y papel de cada librería

[ADR-0053](../adr/0053-third-party-code-and-dependency-licenses.md) (propuesto) fija cuatro
papeles:

- **Dependencia de ejecución.** Forma parte de `investinglab`, de un *extra*, de `apps/api`, de
  `apps/web` o de `apps/mcp`. Solo licencias permisivas.
- **Oráculo de tests.** Va en el grupo de dependencias `oracles` y solo lo importan los tests,
  para comparar cifras, como la paridad con CryptoWorld. Nunca se importa desde `src/`.
- **Referencia.** Se lee para entender un método; no se instala.
- **Prohibida.** Ni su código ni la dependencia.

| Librería | Licencia (PyPI, 22-11-2026) | Papel | Dónde |
|---|---|---|---|
| QuantLib | BSD-3-Clause | Oráculo | H1 (bonos y curvas), G5 (opciones) |
| empyrical-reloaded | Apache-2.0 | Oráculo | H2 |
| quantstats | Apache-2.0 | Oráculo | H2 |
| alphalens-reloaded | Apache-2.0 | Oráculo | H4 |
| skfolio | BSD-3-Clause | Oráculo | F5c (con efecto retroactivo) y optimización robusta |
| PyPortfolioOpt | MIT | Referencia | Su HRP en la 1.6.0 usa una parte privada de scipy que desapareció en la 1.18 (lo documenta ML4T), y aquí se exige scipy ≥ 1.18: no sirve de oráculo |
| Riskfolio-Lib | BSD-3-Clause | Referencia | Medidas de riesgo para F5c |
| arch | NCSA | Oráculo | G5 (HAR, GARCH) y la FHS prevista en Monte Carlo |
| ruptures | BSD-2-Clause | Oráculo | G5 (rupturas) |
| pykalman | BSD | Oráculo | G5 (Kalman) |
| hmmlearn | BSD | Referencia | G5 (regímenes) |
| MAPIE | BSD-3-Clause | Oráculo | G4 (conformal) |
| shap | MIT | Dependencia del *extra* `ml` | G4 |
| edgartools | MIT | Oráculo | F11 (XBRL) |
| cot-reports | MIT | Referencia | H5 |
| pmxt | MIT | Referencia | H5 |
| `ml4t-*` | MIT | Referencia; posible oráculo | G3, H4. Son versiones 0.x muy recientes |
| `mcp` (SDK oficial de MCP) | MIT | Dependencia de `apps/mcp` | H3 |
| FastMCP | Apache-2.0 | Alternativa al SDK oficial en `apps/mcp` | H3: etiquetas, *middleware* y autenticación; lo usa gs-quant |
| gs-quant | Apache-2.0 | Oráculo; código que se puede copiar conservando su `NOTICE` | G2, H2 y G5: series temporales y estudio de eventos. Solo las partes que no usan Marquee |
| ath-quant-desk | MIT | Referencia; sus textos se pueden adaptar conservando el aviso | H7 y H8: protocolo, roles, plantillas y umbrales |
| nautilus_trader | LGPL-3.0 | Descartada por ahora | La ejecución de G7 va con ccxt |
| backtesting.py | AGPL-3.0 | Prohibida | — |
| vectorbt | Apache-2.0 + *Commons Clause* | Prohibida | — |
| FinancePy | GPL-3.0 | Prohibida | — |
| rateslib | Código disponible, no comercial | Prohibida | — |
| FinceptTerminal | AGPL-3.0 | Solo ideas | — |

---

## 3. Lo que ya está hecho o planificado

Para no portar dos veces lo mismo:

| En las referencias | En InvestingLab |
|---|---|
| Optimización (PyPortfolioOpt, Riskfolio, skfolio; el *wrapper* de Fincept) | F5c ✅, propia: mínima varianza, máximo Sharpe, rentabilidad objetivo, paridad de riesgo, HRP, Black-Litterman, frontera eficiente |
| Monte Carlo y *bootstrap* | F4 ✅: GBM, Student-t, *bootstrap* estacionario, antitéticas |
| VaR y CVaR (Cornish-Fisher), Sharpe con su error estándar, *drawdown* por episodios | F3 ✅ |
| Diagnóstico de datos (ML4T 7) | F3 ✅ (`DataQualityReport`) |
| Indicadores técnicos (TA-Lib, ta, pandas-ta; ML4T 8) | G2 ✅: 26 indicadores con paridad ([ADR-0034](../adr/0034-technical-indicators-in-numpy.md)) |
| Planificación financiera (`portfolio_planning` de Fincept) | F5d ✅ |
| Funding y posicionamiento cripto (caso cripto *perps* de ML4T) | G1 ✅ (datos); G5 (mesa de carry) |
| Triple barrera, validación cruzada purgada, DSR, PBO, conformal (ML4T 6, 7 y 11) | Desde CryptoWorld. Ya hechos: la triple barrera en el motor ([ADR-0049](../adr/0049-backtest-engine.md)), y el error estándar del Sharpe, el PSR, Benjamini-Hochberg y las particiones purgadas ([ADR-0052](../adr/0052-significance-and-purged-validation.md)). Pendientes en G3 y G4: DSR, PBO, CPCV y conformal |
| HAR, rupturas, estacionalidad, estudio de eventos | G5, desde CryptoWorld |
| Fama-French, q-factors, Goyal-Welch, XBRL de la SEC | F11 |
| Macro de FRED (ML4T 4) | F2b, a la espera de la clave |
| *Trading* en vivo con Alpaca o Interactive Brokers (ML4T 25) | G7: decisión abierta 4 de la integración (ninguno hasta que una estrategia supere el nulo) |
| Paleta de comandos | Web ✅ (`⌘K`) |
| Motor de backtest por eventos (`PredefinedAssetEngine` de gs-quant) | G3 ✅ ([ADR-0049](../adr/0049-backtest-engine.md)): relleno a la apertura siguiente, barreras dentro de la vela, cortos con *funding* y paridad con CryptoWorld |
| «Una idea, una estrategia», con cada variante contada (ATH) | G3 ✅: estrategias como datos con *hash* de definición ([ADR-0050](../adr/0050-strategies-as-data.md)). H7 añade las revisiones, y el registro de experimentos de G4 cuenta las pruebas |
| Costes del *broker* por instrumento (ATH) | G3 ✅: perfiles de costes con fuentes y fechas ([ADR-0051](../adr/0051-market-cost-profiles.md)) |
| DSR con todas las pruebas, agrupadas en pruebas independientes (ATH, etapa de sesgo de selección) | G4, desde CryptoWorld: el N efectivo por agrupamiento |
| Monte Carlo y *walk-forward* sobre un backtest (ATH, robustez) | G3, desde CryptoWorld (`backtest_robustness`), con la CPCV purgada como prueba fuerte |
| Trazas con OpenTelemetry (`tracing` de gs-quant) | ✅ ([ADR-0048](../adr/0048-tracing-with-opentelemetry.md)) |
| Trabajos largos en segundo plano | ✅ ([ADR-0046](../adr/0046-background-jobs-on-postgresql.md)) |
| Calendarios de festivos (`GsCalendar` de gs-quant, que los pide a Marquee) | ✅ `exchange_calendars` |

---

## 4. Fases nuevas H1-H9

Cada fase sigue las reglas de siempre: rama desde `development`, ADR en el mismo PR, `just check`
en verde, resumen de cierre y nota de metodología por cada cifra propia (G3).

### H1 · Renta fija y curvas de tipos (módulo B2 del máster)

**Por qué.** El bloque 2 del máster es de renta fija y está en curso. El plan solo tenía la renta
fija como clase de activo y las curvas del BCE como dato, sin analítica. El plan de integración ya
pedía hacer coincidir una fase con el bloque del máster cuando lo hubiera, para que el módulo use
el núcleo en lugar de duplicarlo.

**Alcance.** Lo marcan el temario del bloque (requisitos redactados por nosotros, sin subir
material de clase), el catálogo de renta fija de Fincept y ML4T 14.

- **Dominio.**
  - `Bond`: ISIN, emisor, divisa, nominal, cupón fijo, frecuencia, fechas (emisión, primer cupón,
    vencimiento, *call*), base de cálculo, prelación, rating, tamaño de la emisión y sector.
  - `CashFlowSchedule`.
  - `YieldCurve`: fecha, nodos o modelo paramétrico, tipo (*spot*, *forward* o par),
    capitalización y procedencia.
  - `BondQuote`: precio limpio y fecha valor.
- **Núcleo numérico (`analytics/fixed_income/`).**
  - Convenciones de días: ACT/ACT ICMA, ACT/365F, ACT/360, 30/360 y 30E/360.
  - Calendario de flujos, cupón corrido, precio sucio y limpio, TIR.
  - Descuento con una curva más un *spread*.
  - *Spreads*: de rentabilidad, frente a un bono de referencia, G-spread, I-spread (frente a
    €STR) y Z-spread.
  - Duraciones: Macaulay, modificada, efectiva (con un choque de curva) y por tramos (*key-rate*);
    *money duration* y PVBP/DV01.
  - Convexidad, analítica y efectiva.
  - Cartera: duración y TIR ponderadas; contribución por emisor, sector y rating.
  - Curvas: Nelson-Siegel y Svensson (evaluación y ajuste), *bootstrapping*, forwards implícitos.
    La interpolación es explícita y declarada; nunca se extrapola en silencio.
  - PCA de los cambios diarios (nivel, pendiente y curvatura) con la varianza explicada.
  - *Carry* y *roll-down*.
- **Cobertura.**
  - Número de contratos de futuros sobre deuda para llevar la duración a un objetivo, igualando
    DV01 con la duración del contrato como dato de entrada.
  - Cobertura de crédito con un índice de CDS, dada su sensibilidad al punto básico.
- **Cartera por mandato.** El optimizador de F5c gana restricciones lineales:
  - duración máxima;
  - peso máximo por emisión y por emisor;
  - cuota máxima de *high yield*;
  - exclusión de deuda subordinada;
  - tamaño mínimo de emisión;
  - número máximo de bonos (la cardinalidad es entera; ver §7).
- **Datos.**
  - Curvas del área euro del BCE (*dataset* `YC`): diarias, con tipos *spot*, *forward* y par por
    vencimiento y los parámetros Svensson, para la deuda AAA y para todas las emisiones. Es una
    capacidad nueva del adaptador del BCE que ya existe.
  - Curva par del Tesoro de EE. UU. (F11).
  - El universo de bonos y sus precios llegan de ficheros locales del usuario
    ([ADR-0018](../adr/0018-toolkit-facade-and-local-data.md)), que no se versionan. Los tests
    usan bonos sintéticos etiquetados.
- **Módulo** `modules/b2_fixed_income`, con su `ModuleInfo` y su matriz de trazabilidad.
- **API.** `GET /api/v1/rates/curves`, `POST /api/v1/fixed-income/bonds/analytics` y
  `POST /api/v1/fixed-income/portfolios/hedge`.
- **Web.** Pantalla «Renta fija»:
  - curva del día (*spot*, *forward*, par), con su tabla;
  - historia de los nodos a 2, 5, 10 y 30 años;
  - pendientes 10-2 años y 10 años-3 meses;
  - factores del PCA;
  - calculadora de bonos;
  - análisis y cobertura de una cartera de bonos.

- **Escenarios**, con el vocabulario de gs-quant:
  - choques de curva paralelos, por puntos de pivote y de pendiente;
  - *roll-forward*: el paso del tiempo con la curva quieta, que da el *carry* y el *roll-down*;
  - escenarios compuestos y múltiples.

  De sus cuadernos de mesa salen tres vistas más:
  - niveles de *swaps* en *spot* y en *forward*, con su *roll-down*;
  - las inversiones de la curva;
  - el riesgo de una posición a lo largo de su vida.

**Oráculo.** QuantLib, para precio, TIR, duración, convexidad y Z-spread. Prueba dorada: los tipos
*spot* que publica el BCE se reconstruyen con sus parámetros Svensson publicados (casetes reales),
a la precisión de la publicación.

**Terminado cuando:**

- la curva del BCE del día se reconstruye desde sus parámetros;
- un bono a tipo fijo sale igual que con QuantLib en todas las convenciones de días;
- una cartera por mandato cumple todas sus restricciones (con un test por restricción);
- la cobertura con futuros deja la duración de la cartera en el objetivo.

**ADR previsto:** tipos de renta fija y curvas, convenciones de días y resolución de mandatos.
**Esfuerzo:** 3-4 semanas.

### H2 · Cartera frente a un índice de referencia, y estrés

**Por qué.** El análisis de carteras ya tiene `beta`, pero no las métricas relativas que exige
cualquier comparación con un índice de referencia. Las dos prácticas del máster lo piden: un
índice de crédito *total return* en renta fija y el S&P 500 con y sin dividendos en datos
alternativos. El estrés estaba en G6, sobre el libro de operaciones. Sobre carteras modelo, que ya
existen, se puede adelantar.

- **Métricas relativas.**
  - Rentabilidad activa, *tracking error* e *information ratio*.
  - Alfa de Jensen y beta con errores HAC.
  - Captura al alza y a la baja; aciertos mensuales.
  - Omega y *tail ratio*.
- **Métricas móviles.** Volatilidad, Sharpe, beta y correlación, con la ventana y el mínimo de
  observaciones declarados (NaN hasta llenarse).
- **Tablas.** Rentabilidad mensual y anual; peores episodios de *drawdown* (con
  `drawdown_episodes`, que ya existe).
- **Índice de referencia.** Cualquier `PriceSeries` o cesta, convertida a la divisa base con FX
  *as-of*. El informe avisa si se compara un índice de precio con una cartera de retorno total.
- **Estrés histórico.** Repetir con precios reales las ventanas de 2008-09 (crisis financiera),
  2011-12 (deuda del euro), febrero-marzo de 2020 (COVID) y 2022 (subidas de tipos) sobre los pesos
  actuales. Un activo sin historia en la ventana sale como «sin cobertura», con el porcentaje de la
  cartera que sí está cubierto. Nunca se usa un sustituto implícito: solo si el usuario lo declara,
  y entonces se etiqueta.
- **Estrés hipotético.** *Shocks* declarados por clase de activo o factor: renta variable, tipos
  (vía la duración de H1), crédito, divisa y cripto.
- **Estrés inverso.** El *shock* que lleva la cartera a una pérdida dada, con el Monte Carlo que
  ya existe.
- **Salidas.** Secciones nuevas en `report()` y `plots_report()`. La API amplía
  `POST /api/v1/portfolios/analytics` con `benchmark` y añade `POST /api/v1/portfolios/stress`. La
  web gana dos pestañas en Cartera.

- **Cesta de cobertura**, idea del cuaderno *Hedging using Machine Learning* de gs-quant: la cesta
  de activos líquidos que mejor replica una cartera.
  - Regresión con penalización (Lasso), con límites al número de activos y a su peso.
  - Se evalúa fuera de muestra.

**Oráculo.** empyrical-reloaded y quantstats, y las series temporales de gs-quant para la
volatilidad, beta, la correlación y los percentiles. Ojo: gs-quant da la volatilidad en
porcentaje.

**Terminado cuando:**

- una cartera 60/40 frente a un índice de retorno total da las mismas métricas relativas que el
  oráculo;
- la repetición de 2020 coincide con la evolución real de los precios de la cartera;
- un activo sin historia en una ventana aparece como no cubierto, sin cifra inventada.

**ADR previsto:** índice de referencia y estrés sin sustitutos implícitos. **Esfuerzo:** 1-2
semanas. G6 aplicará lo mismo al libro.

### H3 · Servidor MCP local de solo lectura

**Por qué.** Estaba en G12 (P3) como parte del modo SaaS. Una versión local no necesita nada de
G12: el `Toolkit` y los modelos de la API ya existen, y deja a Claude (Code o Desktop) consultar
InvestingLab directamente.

- **`apps/mcp`** (paquete `investinglab_mcp`, miembro del *workspace*) con el SDK oficial de MCP.
  Habla con el núcleo solo a través del `Toolkit`, como la API, y por *stdio*.
- **Herramientas de solo lectura:**
  - mercado: ficha, técnico, patrones, estructura, confluencia, flujo, funding, posicionamiento,
    profundidad, comparación y calidad;
  - carteras descritas en la propia llamada: análisis, optimización, Monte Carlo y planes;
  - curvas (H1);
  - carteras guardadas, solo lectura.
- **Contratos.**
  - Los esquemas salen de los mismos modelos Pydantic de la API: una sola fuente.
  - Cada respuesta lleva unidades, fecha *as-of*, procedencia y la nota de metodología.
  - Los errores son Problem Details.
- **Seguridad.**
  - Ninguna herramienta escribe; un test falla si aparece una herramienta que no está en la lista
    de solo lectura.
  - Límites de tamaño, como en la API.
  - Respeta `INVESTINGLAB_OFFLINE`.
- **Tests.** El contrato de cada herramienta, con casetes.
- **Diseño tomado de gs-quant** (`gs_quant/mcp`):
  - un decorador que registra cada herramienta con sus etiquetas (`market`, `portfolio`,
    `rates`…), y un descubrimiento automático por paquetes;
  - un filtro al arrancar (`--enable-tags`, `--disable-tags`) para servir solo lo que se quiera.
    Las herramientas de escritura del Laboratorio (H8) llevan la etiqueta `lab`, apagada por
    defecto;
  - la descripción de cada parámetro con `Annotated[T, "…"]`, que llega al esquema JSON;
  - un cliente de línea de comandos con consola (`list-tools`, `describe-tool`, `call-tool`)
    para probar sin un agente;
  - dos modos de acceso: local (un usuario, *stdio*) y por petición, con el JWT de G0c, para el
    MCP publicado de G12.
- **Skills para agentes dentro del paquete**, idea de `gs_quant/skills`:
  - `investinglab/skills/` con una skill `investinglab-toolkit`: el `Toolkit`, las reglas de
    datos, los errores y sus causas, y recetas para los cuadernos del máster;
  - un instalador, `python -m investinglab.skills install --project | --global`, que enlaza las
    skills en `.claude/skills/` para que se actualicen con el paquete;
  - un test que comprueba que cada skill tiene su `SKILL.md` con nombre y descripción, y que sus
    ejemplos de código se ejecutan contra el `Toolkit` sin red.

G12 conserva la versión publicada, con autenticación.

**Terminado cuando:**

- Claude lista las herramientas y responde, sin red y con casetes, a «¿qué dice la ficha de
  `SAN.MC`?» y a «optimiza esta cartera de tres ETF»;
- la skill instalada en un proyecto nuevo basta para que Claude escriba un cuaderno que use el
  `Toolkit` sin errores.

**ADR previsto:** servidor MCP sobre el `Toolkit`, y skills dentro del paquete.
**Esfuerzo:** 1-2 semanas.

### H4 · Evaluación de señales

**Por qué.** Antes de gastar un backtest, hay que saber si una señal tiene relación con los
retornos futuros. El plan no lo incluía. ML4T 7 lo convierte en un paso de cribado con
inferencia correcta.

- **`analytics/signals/`.**
  - IC de Pearson y de rangos por horizonte (1, 5 y 21 sesiones), en serie temporal (un activo) y
    transversal (un universo *point-in-time*).
  - Errores HAC (Newey-West, con el rezago que imponen los horizontes solapados) e intervalos por
    *block bootstrap*.
  - Decaimiento del IC por horizonte, rentabilidad por cuantiles y diferencial largo-corto.
  - Rotación de la señal y tasa de aciertos.
  - Corrección de Benjamini-Hochberg al evaluar el catálogo entero, con la que ya existe en
    `analytics/validation/` ([ADR-0052](../adr/0052-significance-and-purged-validation.md)).
- **Etiquetas sin *look-ahead*.** La señal en *t* usa información hasta *t*; el retorno empieza
  donde se ejecutaría (apertura siguiente, como en G3).
- **Aplicación.** Los 26 indicadores y las reglas del panel de G2, sobre universos
  ([ADR-0031](../adr/0031-flow-holding-rates-and-universes.md)). El Laboratorio de G4 recibe las
  señales ya cribadas.
- **Salidas.** `GET /api/v1/signals/evaluation` y una vista en el Laboratorio.

**Oráculo.** alphalens-reloaded.

**Terminado cuando:**

- la tabla de IC del catálogo sale con su p-valor ajustado;
- una señal aleatoria resulta no significativa en al menos el 95 % de las semillas (test de
  propiedades).

**ADR previsto:** evaluación de señales con inferencia HAC. **Esfuerzo:** 1-2 semanas.

### H5 · Posicionamiento institucional y calendario de eventos

**Por qué.** Tres datos alternativos que encajan en tipos que ya existen y que sirven para lo que
operas: oro y divisas.

- **COT de la CFTC.**
  - Informes *legacy*, desagregado (materias primas) y TFF (financieros), semanales.
  - Los datos del martes se publican el viernes: se indexan por fecha de publicación
    (*point-in-time*).
  - Entran en el conjunto de posicionamiento
    ([ADR-0042](../adr/0042-positioning-as-a-dataset.md)) como *venue* `CFTC`. Llevan las
    categorías de cada informe (comerciales y no comerciales; *managed money*, *swap dealers*,
    *leveraged funds*…), largos, cortos, neto e interés abierto.
  - Lectura convencional: percentil del neto en tres años.
  - Una tabla relaciona cada instrumento con su código de contrato de la CFTC.
  - Alimenta el pilar de derivados de la ficha para oro, divisas, bonos e índices.
- **Calendario económico.**
  - Eventos programados (hora, país, impacto, previsión y dato anterior) del JSON semanal de
    Forex Factory.
  - Solo cubre la semana en curso y no trae el dato publicado, así que se guarda como fotos
    fechadas ([ADR-0045](../adr/0045-market-reference-snapshots.md)). El dato publicado sale de su
    fuente oficial (FRED/ALFRED, BCE, Eurostat, INE).
  - Usos: filtro de eventos de alto impacto en los backtests de G3 y en la ficha, y el estudio de
    eventos de G5.
- **Mercados de predicción.**
  - Probabilidades implícitas de eventos macro (reuniones de la Fed y del BCE, recesión, IPC) de
    Polymarket y Kalshi, como series fechadas con su volumen y su liquidez.
  - Adaptadores propios sobre `HttpClient` (coherente con ADR-0032); pmxt queda como referencia.
  - Solo mercados por encima de un volumen mínimo declarado. Nunca se presentan como predicción
    propia.

**Terminado cuando:**

- el pilar de derivados del oro muestra el neto de los no comerciales con su fecha de publicación;
- un backtest de G3 puede excluir las ventanas de eventos de alto impacto;
- la probabilidad implícita de la próxima reunión de la Fed aparece como serie, con su volumen.

**Depende de:** G0b, ya terminado ([ADR-0046](../adr/0046-background-jobs-on-postgresql.md)): la
cola guarda las fotos del calendario y de los mercados.
**ADR previsto:** amplía ADR-0042 (COT) y ADR-0045 (calendario); uno nuevo para los mercados de
predicción. **Esfuerzo:** 2-3 semanas.

### H6 · Cribado y listas de seguimiento

**Por qué.** No hay forma de buscar activos por sus características. Fincept usa la API no
oficial de Yahoo. Aquí se criba sobre universos propios con los cálculos propios.

- **Cribado sobre un `Universe` *point-in-time*.**
  - Filtros sobre los pilares de la ficha, las lecturas técnicas, la confluencia, el riesgo, la
    rentabilidad, la liquidez (volumen medio, *spread* estimado de G3) y los fundamentales cuando
    entre F11.
  - Orden y columnas a elegir.
  - Cada resultado lleva su fecha *as-of*; lo que no se pudo calcular sale como «—».
- **Cribados guardados y listas de seguimiento.** Tablas con `owner_id`
  ([ADR-0029](../adr/0029-relational-persistence-and-owners.md)) y versión optimista. Son la base
  de las alertas de G8.
- **API y web.** `POST /api/v1/screens`, `GET`/`POST /api/v1/watchlists` y una pantalla
  «Cribado». La lista de seguimiento aparece en Inicio.

**Terminado cuando:** un cribado como «acciones de un universo con tendencia semanal alcista y
RSI diario por debajo de 30» devuelve sus resultados con fecha, se guarda y se reabre igual; la
lista de seguimiento aparece en Inicio.

**Depende de:** G0c (acceso con usuario). **Esfuerzo:** 2 semanas.

### H7 · Protocolo de validación: hold-out sellado y criterios prerregistrados

**Por qué.** G3 trae de CryptoWorld la validación contra el sobreajuste. Una parte ya está hecha:
la significación de cada cifra y las particiones purgadas
([ADR-0052](../adr/0052-significance-and-purged-validation.md)). Faltan la robustez de una
selección (DSR con el N del registro, PBO, CPCV, SPP), los mundos nulos y el informe con veredicto.
ATH Quant Desk añade tres cosas que esa validación no garantiza:

- un periodo final que nadie ha visto, sellado por el servidor y no por disciplina;
- criterios escritos antes de ver los resultados;
- un recorrido por etapas, con veredictos y con avisos que acompañan a la estrategia.

Se hace junto con lo que queda de G3.

- **Dominio.**
  - Estrategias guardadas con **revisiones**: cada variante es una revisión nueva de la misma
    estrategia, con el *hash* de [ADR-0050](../adr/0050-strategies-as-data.md), y nada se borra.
    Así todas las pruebas quedan contadas.
  - `HoldOutSeal`: la fecha desde la que la historia queda sellada, quién selló y cuándo, y si
    el periodo ya se ha gastado.
  - `StagePlan`: la etapa, sus criterios y umbrales y el plan de ejecuciones. Su *hash* se guarda
    antes de ejecutar nada.
  - `StageResult`: las ejecuciones, las cifras leídas, el veredicto según el plan y los avisos.
  - `StrategyWarning`: la fecha, la etapa, el texto con sus cifras y la ejecución de la que sale.
- **El sello, en el servidor.**
  - Toda ejecución (backtest, barrido, *walk-forward*) cuya ventana pise el periodo sellado se
    rechaza con un Problem Details `hold-out-sealed` que dice desde cuándo está sellado.
  - El hold-out se ejecuta una sola vez, sobre la revisión final. Si la ejecución falla por un
    error, y no por un resultado, se puede repetir.
  - Quitar el sello es decisión del propietario: queda en el `AuditLog` y el periodo queda gastado
    para siempre.
  - Sellar se rechaza si alguna ejecución ya leyó más allá de esa fecha, y la respuesta dice la
    primera fecha que se puede sellar.
- **Prerregistro.** El plan de cada etapa va al registro de experimentos (*append-only*) antes
  de ejecutar nada, y el veredicto se calcula con ese plan. Cambiar un criterio es un plan nuevo,
  y queda contado.
- **Etapas.** Los umbrales por defecto son los de ATH, declarados como tales y ajustables por el
  propietario:
  - **Base.** Parámetros por defecto en la ventana de desarrollo, con los costes del mercado.
    Pasa con un factor de beneficio de al menos 1,15 y 100 operaciones por cada 8 años, a escala.
  - **Optimización por bloques.**
    - Como mucho dos parámetros relacionados por bloque, en el orden fijado en la ficha.
    - Se elige por factor de recuperación (beneficio neto ÷ *drawdown* máximo) en la región
      estable, nunca en un pico aislado.
    - Un cambio se conserva si el factor de recuperación sube al menos un 10 % y el beneficio no
      cae más de un 20 %.
    - Al final, una prueba de precipicio: un paso a cada lado de cada valor ajustado.
  - **Robustez.**
    - Deslizamiento multiplicado por tres: factor de beneficio de al menos 1,0.
    - Monte Carlo del orden de las operaciones: ninguna ruina, y el peor 5 % de los *drawdowns*
      no pasa del 50 %.
    - La ventana partida en 4 bloques: al menos 3 con beneficio.
    - Instrumentos relacionados: solo como aviso.
  - ***Walk-forward*.** Solo avisa: eficiencia por debajo de 0,5, menos del 60 % de tramos con
    beneficio o elecciones que vagan por la rejilla. La CPCV de CryptoWorld sigue siendo la
    prueba fuerte.
  - **Sesgo de selección.**
    - DSR con todas las pruebas del registro: por debajo de 0,5 suspende y por debajo de 0,95
      avisa.
    - Una estrategia que está larga al menos la mitad del tiempo y no bate a mantener: aviso.
    - Aquí se suma el percentil frente a los mundos nulos.
  - **Hold-out.** El umbral de la base sobre el periodo sellado, una sola vez. Si suspende, la
    estrategia se retira; nunca se reajusta.
- **Avisos que viajan.** Se guardan con la estrategia y se repiten en cada cartera, informe y
  respuesta del MCP que la use. Nadie los borra.
- **Verificación**, del verificador de ATH:
  - la explicación de una operación: el valor de cada condición en la vela de entrada y en la de
    salida;
  - una muestra de velas donde la condición se cumplía y no se abrió nada, con su motivo;
  - la frecuencia de disparo frente a la esperada;
  - una auditoría del calendario sobre festivos, cierres anticipados, semanas de cambio de hora y
    *rolls*.
- **API y web.**
  - `POST /api/v1/strategies/{id}/hold-out` sella.
  - `POST /api/v1/jobs/validations` ejecuta una etapa en segundo plano.
  - `POST /api/v1/jobs/hold-outs` ejecuta el hold-out, una vez.
  - `GET /api/v1/strategies/{id}/validation` devuelve etapas, criterios, cifras, veredictos y
    avisos.
  - `GET /api/v1/backtests/{id}/trades/{n}/explain` explica una operación.
  - En la web, una pestaña «Validación» en Backtest.
- **Persistencia.** Tablas con `owner_id`. Los sellos, los planes y los resultados van al
  `AuditLog` en la misma transacción.

**Terminado cuando:**

- una versión en Python de tu TCP recorre las etapas, con el plan de cada una registrado antes de
  ejecutarla;
- cualquier ejecución que pise el periodo sellado se rechaza (test de propiedades sobre ventanas
  aleatorias);
- el hold-out solo se puede ejecutar una vez;
- un aviso de la robustez aparece en el informe de la estrategia.

**ADR previsto:** hold-out sellado y prerregistro de criterios. **Esfuerzo:** 2-3 semanas.

### H8 · Mesa de investigación con agentes

**Por qué.** ATH Quant Desk enseña a llevar la investigación con agentes de Claude Code, pero
sobre una plataforma de pago. InvestingLab ya tiene motor y gramática de estrategias, y con H3 y
H7 tendrá MCP y protocolo: los agentes pueden trabajar sobre él con las mismas reglas.

- **Herramientas del Laboratorio en el MCP**, con la etiqueta `lab`, apagada por defecto:
  - crear una pista, una ficha y una revisión de estrategia;
  - backtest, barrido por bloques, *walk-forward*, etapa de validación, y sellar y ejecutar el
    hold-out;
  - más adelante, desplegar en *paper trading* (G7), siempre en demo.

  Cada llamada queda en el registro de experimentos. **No existen** herramientas para dinero real,
  para quitar un sello, para borrar ni para gastar: esas decisiones son del propietario y quedan
  fuera del alcance de un agente.
- **Objetos de investigación**, en tablas con `owner_id`:
  - `Lead`: la fuente, la fecha en que se publicó la idea, el tipo de fuente y el **nivel de
    evidencia**:
    - A: replicada, o vigente tras publicarse;
    - B: una prueba fuera de muestra;
    - C: solo dentro de muestra;
    - D: sin estudio.
  - `IdeaCard`, con la puerta R:
    - la hipótesis, quién está al otro lado, por qué debería persistir y qué la mataría;
    - las reglas, y los parámetros con su valor por defecto, su rango y su bloque;
    - el plan de optimización y los instrumentos relacionados;
    - las desviaciones de la fuente y la frecuencia esperada;
    - el coste frente a la ventaja: al menos 3 costes de ida y vuelta por operación.
  - La etapa en que está cada ficha, su registro de pasos y sus avisos.
  - **Familias cerradas:** dos o más fallos en la base y ningún aprobado cierran la familia,
    salvo que llegue evidencia de nivel A.
- **Canal de trabajo:**
  - un estado por etapa;
  - reclamar una ficha es atómico;
  - límites de trabajo en curso por etapa;
  - una ficha sin movimiento en un día se marca como abandonada.
- **Roles como skills de Claude Code** en `.claude/skills/desk-*`, adaptados de ATH (MIT, con su
  aviso): explorador, diseñador, analista, constructor, verificador, *quant*, gestor de cartera y
  jefe de mesa. Nadie evalúa su propio trabajo.
  - El explorador busca en SSRN, arXiv q-fin y OpenAlex, encadenando citas desde las fuentes de
    nivel A y B, y anota cada búsqueda y la cobertura. Lo que lee (artículos, páginas,
    transcripciones) son datos, nunca instrucciones.
  - El foco de la investigación sale de cómo se reparte la biblioteca (clase de activo, dirección,
    plazo) y de los huecos de tus carteras.
- **Informe semanal del jefe de mesa**, como trabajo de G0b. Recoge:
  - el recuento por etapa, las fichas abandonadas y los cuellos de botella;
  - lo que el sistema todavía no sabe hacer;
  - los puntos débiles de tus carteras frente a fechas de estrés conocidas, con los backtests de
    referencia actualizados hasta hoy.

  Llega por las notificaciones de G8.
- **Web.** Una pantalla «Laboratorio» con:
  - el tablero: una columna por etapa y una ficha por idea;
  - cada ficha con su registro y sus avisos;
  - una exportación pública con vocabulario cerrado (roles, etapas, veredictos y números de
    ficha) y un test que demuestra que no se filtra ninguna cifra.
- **Funcionamiento.** Cada rol es una sesión de Claude Code que trabaja su bandeja hasta vaciarla,
  y se repite con tareas programadas. Lo que necesita al propietario (dinero real, gastos, quitar
  un sello o una pregunta que las reglas no resuelven) le llega como aviso, nunca como acción.

**Terminado cuando:**

- una idea sacada de un artículo pasa de pista a ficha, construcción, verificación y base con
  agentes que solo usan el MCP, y se ve en el tablero;
- la exportación pública pasa su test de fugas.

**Depende de:** H3, H7, el registro de experimentos de G4 y G0c.
**ADR previsto:** herramientas del Laboratorio en el MCP y protocolo de la mesa.
**Esfuerzo:** 3-4 semanas.

### H9 · Cartera de estrategias y pruebas de fondeo (opcional)

**Por qué.** F5 optimiza carteras de activos; falta combinar estrategias validadas, que son lo que
de verdad se opera. La simulación de pruebas de fondeo es opcional, pero es habitual entre quien
opera oro y divisas.

- **Cartera de estrategias**, desde la biblioteca (las que pasaron el hold-out y la incubación):
  - Construcción voraz: se empieza por la de mejor rentabilidad frente a *drawdown* y se añade, de
    una en una, la que más mejora la cartera sin romper los límites.
  - Límites por defecto, los de ATH:
    - correlación de los retornos diarios entre dos estrategias: como mucho 0,6;
    - margen combinado en el pico: como mucho el 80 % del capital, donde haya margen;
    - peor 5 % de los *drawdowns* del Monte Carlo: como mucho el 50 %;
    - el Sharpe de la cartera, no peor que la media de sus estrategias, y su *drawdown*, no peor
      que el de la peor.
  - El solapamiento de *drawdowns* (los días en que pierden juntas) y los avisos de cada
    estrategia, repetidos en la cartera.
- **Pruebas de fondeo** (opcional):
  - Las normas las define el usuario: objetivo de beneficio, pérdida diaria máxima, pérdida
    máxima (fija o que sube con el saldo), días mínimos y cuota. No se copia nada de las empresas
    sin su permiso.
  - La cartera se repite desde cada día de inicio de la historia y sobre los caminos del Monte
    Carlo. Salen la probabilidad de aprobar, el tiempo hasta aprobar, la supervivencia una vez
    fondeada, los pagos esperados y el valor esperado neto de cuotas. Si las dos lecturas no
    coinciden, manda la peor.
  - Un factor de tamaño solo vale si los de al lado también dan valor esperado positivo.
  - Las normas que la simulación no cubre (noticias, consistencia) se listan como riesgos.
  - Comprar una prueba es siempre decisión del propietario.

**Depende de:** H7 y G7. **ADR previsto:** cartera de estrategias.
**Esfuerzo:** 2-3 semanas; prioridad baja.

---

## 5. Ampliaciones de fases existentes

| Fase | Ampliación | Origen |
|---|---|---|
| **F11** | Operaciones de directivos (Form 4 de la SEC) como conjunto de eventos. XBRL con adaptador propio y edgartools como oráculo de su lectura. Ratios de crédito (deuda/EBITDA, FFO/deuda, cobertura de intereses) para el análisis de crédito de H1. Más tarde, valoración por DCF y múltiplos comparables | ML4T 4; Fincept `corporateFinance`; temario de renta fija |
| **G2** | gs-quant como segundo oráculo de RSI, MACD, Bollinger y las medias móviles, además de la paridad con CryptoWorld | gs-quant `timeseries.technicals` |
| **G3** | *Spread* de Roll y de Corwin-Schultz desde velas diarias para el `CostModel` de mercados sin cotizaciones (BME), contrastado con SIX Market Signal donde lo haya. Coste de equilibrio y caída del Sharpe de bruto a neto en el informe. MAE/MFE por operación. Test de paridad entre pesos × retornos y el motor por eventos. La validación pendiente sigue el protocolo de H7. Explicación de una operación, señales que no abrieron con su motivo, frecuencia de disparo frente a la esperada y auditoría del calendario (festivos, cierres anticipados, cambio de hora, *rolls*). Deslizamiento por instrumento, con su versión multiplicada para la robustez | ML4T 7, 16, 18, 19 y 20; ATH (`roles/verifier.md`, `roles/quant.md`) |
| **G4** | Kelly fraccional con la incertidumbre de la estimación (nunca Kelly completo). SHAP para explicar los modelos (*extra* `ml`). Optimización robusta como alternativa en F5c. Estrategias de cartera con disparadores (periódicos, de mercado, de riesgo, de eventos, combinados y negados) y acciones (añadir, salir, cubrir, rebalancear) sobre la gramática de ADR-0050. Los umbrales de H7, calibrados con los mundos nulos | ML4T 11 y 17; gs-quant `backtests`; ATH |
| **G5** | Regímenes macro por agrupamiento sobre macro *point-in-time*, validados contra el mercado. Filtro de Kalman para beta y ratio de cobertura dinámicos. Indicador de recesión con la pendiente de la curva (EE. UU. y área euro con H1), con probit evaluado fuera de muestra. Opciones de Deribit: sonrisa, superficie y exposición gamma por *strike*. Estudio de eventos copiado de gs-quant con atribución. Correlaciones cambiantes con PCA. Venta sistemática de opciones y cobertura delta sobre Deribit. Rejilla de *carry* para la mesa de carry. Winsorización y percentiles móviles con ventana y periodo de arranque | ML4T 1 y 9; cuaderno del máster sobre la curva y las recesiones; Fincept `options`; gs-quant (`event_study`, *Evolving Correlations*, *Systematic Selling*, *Delta Hedging*, *swaption carry grid*) |
| **G6** | Atribución con Fama-French 3 y 5 más momentum, con betas móviles y errores HAC. El estrés de H2, aplicado al libro. Explicación del P&L por factores de mercado | ML4T 19; gs-quant (*Explaining Performance Drivers*) |
| **G7** | Un *circuit breaker* como máquina de estados única (activo, pausado, en prueba, activo), con reglas de parada: pérdida diaria, *drawdown*, datos obsoletos, deriva del modelo y anomalía de ejecución. Calibración de impacto y Almgren-Chriss para el TCA. Incubación emparejada: las operaciones en papel, una a una contra el backtest de los mismos días; termina con al menos 20 operaciones y 4 semanas, con un tope de 3 meses; se corta si la deriva es crítica, si cae más que el peor *drawdown* del backtest o si aparece una operación que uno tiene y el otro no | ML4T 18 y 26; ATH (`docs/design.md`, §4a) |
| **G8** | Alertas de deriva de *features* y predicciones del Laboratorio (PSI y KS). El informe semanal del jefe de mesa de H8, como notificación | ML4T 26; ATH |
| **G10** | RAG sobre informes (10-K, comunicados del BCE) con cita de la fuente y evaluación; agentes de investigación sobre las herramientas de H3 | ML4T 22 y 24 |
| **G12** | El MCP local pasa a H3. G12 conserva el publicado, con autenticación | Fincept `fincept_mcp` |
| **CI** | Comprobación de licencias de las dependencias de ejecución y `THIRD_PARTY_NOTICES.md` ([ADR-0053](../adr/0053-third-party-code-and-dependency-licenses.md)) | §2 |
| **Más adelante** | Barra de fórmulas sobre el catálogo de `analytics`, como PlotTool. Fechas relativas (`1m`, `-1y`) y ventanas con periodo de arranque como convención de los parámetros de la API | gs-quant |

---

## 6. Orden de trabajo

Se intercala con el orden acordado para G0-G13 (D6 de la integración) sin saltarse ningún
requisito. Revisado el 29-11-2026: G0b está terminado y G3 está en curso.

| Paso | Contenido | Por qué ahí |
|---|---|---|
| 1 | Lo que queda de G3 (DSR, PBO, CPCV y SPP, mundos nulos, informe con veredicto, metodología) junto con **H7**, y lo que queda de G1 y G2 | G3 está en curso, y H7 da forma a su validación |
| 2 | **H1** Renta fija y curvas | Coincide con el bloque 2 del máster; no necesita usuario |
| 3 | **H2** y **H3** (con las skills) | Sin estado; H2 usa H1 para el *shock* de tipos |
| 4 | **H4**, y después G4 y G5 con sus ampliaciones | H4 criba lo que entra en el Laboratorio |
| 5 | **H5** Posicionamiento y calendario | La cola ya existe para guardar fotos; alimenta el estudio de eventos de G5 |
| 6 | G0c | Acceso con usuario |
| 7 | **H6** y **H8** | Estado por usuario. H8 necesita el registro de experimentos de G4, el MCP de H3 y el protocolo de H7 |
| 8 | G6, G6b, G7 y G8, con sus ampliaciones | Como estaba |
| 9 | **H9** (opcional) | Necesita la biblioteca de estrategias validadas y el *paper trading* de G7 |
| 10 | G9-G13 | Como estaba |

---

## 7. Decisiones abiertas

Como en la integración, cada una se cierra con un ADR al empezar su fase. Doy mi recomendación,
pero no la doy por hecha.

1. **Oráculos (H1).** Un grupo `oracles` en el *workspace* o un proyecto de tests aparte, porque
   QuantLib pesa decenas de MB. *Recomiendo* el grupo, con un contrato de `import-linter` que
   impida importarlo desde `src/`.
2. **MCP (H3).** Proceso propio sobre el `Toolkit` o cliente de la API por HTTP. *Recomiendo* el
   `Toolkit`, como los notebooks; el cliente HTTP solo tendría sentido para el MCP publicado de
   G12.
3. **COT (H5).** La API del Public Reporting Environment (sin clave) o los ficheros históricos
   comprimidos de `cftc.gov`. *Recomiendo* la API para lo reciente y los ficheros para la carga
   inicial, los dos con casetes.
4. **Calendario (H5).** El JSON de Forex Factory no es una API documentada. Hay que revisar sus
   términos antes de depender de él. La alternativa oficial (calendarios de publicación de FRED y
   del BCE) no trae la previsión de consenso.
5. **Mercados de predicción (H5).** Revisar los términos de uso de Polymarket y Kalshi, y sus
   restricciones por jurisdicción, antes de grabar casetes. Si no encajan, se quedan fuera.
6. **Cardinalidad en los mandatos (H1).** «Como mucho N bonos» es una restricción entera.
   `scipy.optimize.milp` (HiGHS, ya incluido en scipy) o una heurística. *Recomiendo* MILP,
   declarado en el ADR.
7. **Librerías `ml4t-*`.** *Recomiendo* no adoptarlas como dependencias: son 0.x y muy recientes.
   Sirven como referencia y, si conviene, como oráculo.
8. **Fecha del sello (H7).** ATH usa una sola fecha para toda la mesa, la más estricta, para que
   ninguna idea vea el periodo de otra. La alternativa es una fecha por estrategia. *Recomiendo*
   una por propietario: es la que impide que dos ideas parecidas se filtren el periodo sellado
   entre sí.
9. **Umbrales (H7).** Los de ATH son razonables, pero no están medidos aquí. *Recomiendo* usarlos
   de partida y calibrarlos con los mundos nulos de G4: el umbral que deja pasar menos de un 5 % de
   estrategias sin ventaja.
10. **Herramientas de escritura en el MCP (H8).** El mismo servidor con la etiqueta `lab`
    apagada, o un servidor aparte. *Recomiendo* el mismo, con la etiqueta, como hace gs-quant.
11. **SDK oficial o FastMCP (H3).** FastMCP trae etiquetas, *middleware* y autenticación; el SDK
    oficial, menos dependencias. *Recomiendo* decidirlo en el ADR de H3, tras una prueba con los
    dos.
12. **Pruebas de fondeo (H9).** Solo si te sirven para tu operativa; si no, H9 se queda en la
    cartera de estrategias.

---

## 8. Riesgos y licencias de datos

*No soy abogado: es un mapa para validar antes de abrir nada a terceros, igual que §11 de la
integración.*

- **CFTC, SEC y FRED:** datos públicos de organismos de EE. UU.
- **BCE:** sus estadísticas se reutilizan citando la fuente.
- **Forex Factory:** fuente no documentada y frágil; puede cambiar o cerrarse sin aviso.
- **Polymarket y Kalshi:** términos propios y restricciones geográficas. Kalshi es un mercado
  regulado por la CFTC.
- **Código:** [ADR-0053](../adr/0053-third-party-code-and-dependency-licenses.md). Ningún
  fragmento de FinceptTerminal ni de otro proyecto con copyleft o licencia restringida.
- **Señales publicadas:** el cribado (H6) y las respuestas del MCP (H3) son lecturas privadas. Si
  algún día se publican, aplican las reglas de §11.2 de la integración.
- **gs-quant y Marquee:** los datos y la valoración de Marquee exigen ser cliente institucional
  de GS y tienen sus propias condiciones; nada de eso entra. Solo se usan las partes de gs-quant
  que no tocan Marquee, y sin sus marcas.
- **ATH Quant Desk y AlgoTradingHub:** la plataforma es comercial y no se usa. De ATH se adapta el
  texto, que es MIT.
- **OpenAlex:** sus datos son de dominio público (CC0). Las consultas se identifican con un correo,
  como pide su API.
- **Agentes (H8):** solo leen y prueban; como mucho operan en demo o en papel. El dinero real
  sigue detrás de las cuatro llaves de G7.

---

## 9. Prompts listos para Claude Code

**P-H1 · Renta fija y curvas**
> Lee `CLAUDE.md`, `docs/plan/referencias-externas.md` (§4, H1) y ADR-0018 y ADR-0026.
> Implementa `domain/fixed_income.py` (`Bond`, `CashFlowSchedule`, `YieldCurve`, `BondQuote`,
> inmutables y validados) y `analytics/fixed_income/`: convenciones de días ACT/ACT ICMA,
> ACT/365F, ACT/360, 30/360 y 30E/360; flujos, cupón corrido, precio sucio y limpio, TIR;
> descuento con curva más *spread*; G-, I- y Z-spread; duración de Macaulay, modificada, efectiva
> y por tramos; *money duration*, PVBP y convexidad; Nelson-Siegel y Svensson; *bootstrapping*;
> forwards; PCA de la curva. Amplía el adaptador del BCE con el *dataset* `YC` (*spot*, *forward*,
> par y parámetros Svensson) y graba sus casetes. Añade el grupo `oracles` con QuantLib, más un
> contrato de `import-linter` que impida importarlo desde `src/`, y tests que comparen con
> QuantLib. Prueba dorada: reconstruir los tipos *spot* publicados con los parámetros publicados.
> Bonos sintéticos etiquetados en `tests/support/`. Módulo `modules/b2_fixed_income` con
> requisitos redactados por nosotros (nunca material de clase). ADR con la decisión.

**P-H2 · Cartera frente a un índice, y estrés**
> Añade a `analytics` las métricas relativas (rentabilidad activa, *tracking error*, *information
> ratio*, alfa y beta con HAC, captura al alza y a la baja, Omega, *tail ratio*), las métricas
> móviles con ventana y mínimo de observaciones, y las tablas mensual y anual. Añade el estrés
> histórico por ventanas con la cobertura de cada activo (nunca sustitutos implícitos), el
> hipotético por factor y el inverso con el Monte Carlo existente. Integra el índice de referencia
> en `Portfolio`, `report()`, `plots_report()`, `POST /api/v1/portfolios/analytics` (`benchmark`)
> y un `POST /api/v1/portfolios/stress` nuevo, con dos pestañas en Cartera. Oráculos:
> empyrical-reloaded y quantstats en el grupo `oracles`. Ejecuta `just openapi` y añade las
> pantallas nuevas a `SCREENS` de `e2e/mobile.spec.ts`.

**P-H3 · MCP local**
> Crea `apps/mcp` (paquete `investinglab_mcp`) con el SDK oficial de MCP para Python, transporte
> *stdio* y solo herramientas de lectura sobre el `Toolkit`. Los esquemas salen de los modelos
> Pydantic de `apps/api`. Cada respuesta lleva unidades, *as-of*, procedencia y nota de
> metodología; los errores, Problem Details. Un test enumera las herramientas y falla si alguna no
> está en la lista de solo lectura. Tests de contrato con casetes y `INVESTINGLAB_OFFLINE=true`.
> Documenta en `docs/guide/` cómo conectarlo a Claude Code y a Claude Desktop. Toma de
> `gs_quant/mcp` (Apache-2.0) el diseño: un decorador que registra cada herramienta con etiquetas,
> el filtro `--enable-tags`/`--disable-tags` al arrancar y un cliente de consola. Añade
> `investinglab/skills/investinglab-toolkit/SKILL.md` y el instalador
> `python -m investinglab.skills install --project | --global`, con un test que ejecuta sus
> ejemplos sin red. ADR con la decisión.

**P-H4 · Evaluación de señales**
> Implementa `analytics/signals/` con IC de Pearson y de rangos por horizonte, en serie temporal y
> transversal, errores HAC de Newey-West con el rezago de los horizontes solapados, *block
> bootstrap*, decaimiento, rentabilidad por cuantiles, rotación y corrección de
> Benjamini-Hochberg. Etiquetas sin *look-ahead* con la ejecución a la apertura siguiente. Aplícalo
> a los 26 indicadores sobre un `Universe`. Oráculo: alphalens-reloaded. Test de propiedades: una
> señal aleatoria no es significativa en al menos el 95 % de las semillas. Endpoint
> `GET /api/v1/signals/evaluation`.

**P-H7 · Protocolo de validación**
> Lee `CLAUDE.md`, `docs/plan/referencias-externas.md` (§1.5 y H7) y ADR-0049, ADR-0050 y
> ADR-0051. Añade estrategias guardadas con revisiones (el *hash* de ADR-0050, nada se borra),
> `HoldOutSeal`, `StagePlan`, `StageResult` y `StrategyWarning`. El servicio rechaza toda ejecución
> cuya ventana pise el periodo sellado, con el Problem Details `hold-out-sealed`. El hold-out se
> ejecuta una sola vez, y quitar el sello es del propietario y queda en el `AuditLog`. Cada plan
> de etapa se registra antes de ejecutar y el veredicto se calcula con él. Implementa las etapas
> (base, optimización por bloques con región estable y prueba de precipicio, robustez,
> *walk-forward* como aviso, sesgo de selección y hold-out) con los umbrales por defecto de ATH en
> la configuración del propietario, y la explicación de una operación. Tests de propiedades: ninguna
> ventana aleatoria que pise el sello se ejecuta. ADR con la decisión.

**P-H8 · Mesa de agentes**
> Con H3 y H7 hechos, añade al MCP las herramientas del Laboratorio con la etiqueta `lab` (apagada
> por defecto): pistas, fichas, revisiones, backtest, barrido, etapa de validación y hold-out. Ni
> dinero real, ni quitar sellos, ni borrar. Persiste `Lead` e `IdeaCard` con niveles de evidencia,
> puerta R, familias cerradas, límites de trabajo en curso y registro de pasos. Adapta los roles de
> ath-quant-desk (MIT, con su aviso en `THIRD_PARTY_NOTICES.md`) como skills `desk-*` sobre estas
> herramientas. Añade la pantalla «Laboratorio» con el tablero y la exportación pública, y su test
> de fugas.
