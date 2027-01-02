# CryptoWorld → Finances (InvestingLab): funcionalidades, mejoras y plan para elevar Finances

**Fecha:** 11 de noviembre de 2026
**Repositorios analizados (clon limpio, lectura de código):**

| Proyecto | Rama | Commit | Versión |
|---|---|---|---|
| CryptoWorld (`JAVIIFDEEZ/CryptoWorld`) | `develop` | `28b17ff` (2-oct-2026) | 1.346.1 |
| Finances / InvestingLab (`JAVIIFDEEZ/Finances`) | `development` | `8712760` (PR #22, nov-2026) | pre-`v0.1.0` |

**Material cruzado:** `info/Motor_Cuantitativo.md` e `info/Auditoria_Institucional.md` de CryptoWorld, las auditorías internas de agosto y octubre de 2026 (test de hipótesis nula, edge/carry/fragilidad y orderflow) y `docs/plan/plan-maestro.md` + los 28 ADR de Finances.

**Qué no se hizo:** no se ejecutaron las suites de tests de ninguno de los dos repos (CryptoWorld necesita PostgreSQL; Finances necesita `uv` y Python 3.14) ni se consultó el estado de GitHub Actions. Las cifras de tests son recuentos de funciones `test_` en el código.

**Relación con el plan maestro:** este documento detalla la sección 9 del [plan maestro](plan-maestro.md) y sustituye a su fase F12. Los defectos que CryptoWorld tenga abiertos no se listan aquí (este repositorio es público): cuando uno condiciona el diseño, aparece como requisito de la pieza correspondiente en «Al llevarlo a Finances».

**Índice:** 0 Decisiones · 1 Resumen ejecutivo · 2 Los dos proyectos lado a lado · 3 Cómo leer el inventario · 4 Inventario funcional de CryptoWorld (19 módulos) · 5 Inventario de Finances · 6 Arquitectura destino · 7 Mapa de correspondencia módulo a módulo · 8 Plan por fases G0-G13 · 9 Matriz de paridad · 10 Decisiones abiertas · 11 Riesgos, regulación y licencias · 12 Prompts para Claude Code · 13 Cambios en la documentación de Finances

---

## 0. Decisiones fijadas

| # | Pregunta | Tu respuesta | Cómo se aplica en el documento |
|---|---|---|---|
| D1 | Ejecución con dinero real | **Paper + real, solo en tu cuenta** | Se porta el OMS a Finances como proceso aparte (`apps/trader`), **apagado por defecto**, de un único propietario, y con el camino de la orden rediseñado con las garantías de §4.11. Nunca se ejecuta por cuenta de terceros. |
| D2 | Generador genético + ML | **"Impórtalo como creas que es mejor y mejóralo"** | Se porta como **Laboratorio de investigación** con el banco de mundos nulos como puerta obligatoria, el registro de experimentos como fuente del N de la deflación y un reenfoque de objetivos hacia volatilidad y carry, además de dirección (§4.8, §4.9 y fase G4). |
| D3 | Piezas comerciales (landing SEO, academia, registro público, push, monetización) | **Personal, preparado para SaaS** | El núcleo y la API se diseñan multiusuario desde el primer modelo de datos (`owner_id` en todo), pero lo comercial va a una fase final opcional (G12) con sus restricciones de licencia de datos y regulatorias. |
| D4 | Formato | **Markdown en tu carpeta + Proyecto** | Este fichero. |
| D5 | Publicación del documento (11-nov-2026) | **En el repositorio, sin los fallos abiertos de CryptoWorld** | Este fichero: los defectos abiertos de CryptoWorld quedan como requisitos de diseño para Finances, sin cifras, ficheros ni líneas. |
| D6 | Orden de trabajo (11-nov-2026) | **Intercalado** | Persistencia (G0a) → G1 → G2 → trabajos en segundo plano (G0b) → G3 → G4 → G5 → acceso con usuario y contenedores (G0c) → G6 en adelante. Detalle en §8. |
| D8 | Alcance (12-nov-2026) | **Todo, para cualquier clase de activo** | Cada pieza que se porta se diseña para acciones, índices, ETF, divisas, materias primas, renta fija y cripto a la vez; no se entrega una versión «solo cripto» para generalizarla después. Lo que solo existe en un mercado (funding, on-chain, opciones de Deribit) queda tras un puerto que declara a qué clases de activo aplica, y cada pantalla dice por qué no hay dato cuando no aplica. |
| D7 | Decisiones abiertas de §10 (11-nov-2026) | **Aplicar la recomendación, con ADR** | Cada decisión técnica se cierra con la recomendación de §10 y su ADR al empezar la fase que la necesita. Se consultan antes las que tocan dinero real, claves, despliegue o el archivo de CryptoWorld (§10.4, §10.7, §10.8 y §10.10). |

---

## 1. Resumen ejecutivo

1. **Los dos proyectos son complementarios, no redundantes.** CryptoWorld tiene la **amplitud funcional y el rigor estadístico** (60 módulos de servicios de dominio, 97 casos de uso, 127 rutas de API, backtest con costes y funding, CPCV, DSR con el N real, PBO, PSR/MinTRL, mundos nulos, HAR, carry, factores, opciones, on-chain forense, paper trading y ejecución real). Finances tiene la **calidad de ingeniería y el modelo de datos multiactivo** (dominio inmutable y validado, *point-in-time*, divisas *as-of*, calendarios oficiales, `mypy --strict`, `import-linter`, tests de propiedades, contrato OpenAPI, 28 ADR). Elevar Finances significa traer la amplitud de CryptoWorld **sin perder** esa calidad.

2. **Finances no puede absorber hoy casi nada con estado.** Su API es deliberadamente sin estado (ADR-0027): no hay base de datos, ni autenticación, ni cola de trabajos, ni tiempo real. Paper trading, alertas, carteras guardadas, registro de experimentos, generador nocturno y ejecución real dependen de las fases F6 (persistencia), F7 (auth) y F13 (jobs) del plan maestro. **Esas tres fases son el camino crítico de toda la integración** (fase G0 de este documento).

3. **Lo que sí se puede portar ya, sin estado,** es lo más valioso: análisis técnico generalizado a cualquier `PriceSeries`, motor de backtest, suite de validación anti-sobreajuste, volatilidad (HAR), estudio de eventos, estacionalidad, rupturas estructurales, factores y significancia. Son funciones puras en CryptoWorld y encajan en `analytics/` y `domain/` de Finances casi uno a uno.

4. **Hay solapamiento, y en él gana Finances.** HRP, VaR/CVaR, contribución al riesgo (Euler), correlaciones, calidad de datos, divisas y Monte Carlo existen en los dos. Las versiones de Finances están mejor validadas (Cornish-Fisher, intervalos de confianza, reparación PSD, Ledoit-Wolf, calendario unión). **No se porta el código de CryptoWorld de esas piezas**: se porta lo que le falta a Finances (estrés histórico, atribución por factores, PSR/MinTRL) y se borra el duplicado.

5. **El plan maestro de Finances infravalora CryptoWorld.** Su sección 9 describe «unas 25k líneas» y «un motor de análisis técnico de unas 900 líneas». El `develop` real tiene unas 77k líneas de backend (49k de código y 28k de tests) y 36k de frontend, y la parte más valiosa (todo lo de la v1.298 a la v1.346) ni siquiera aparece. La fase F12 «Integración CryptoWorld» es en realidad **un programa de 10-12 fases**, no una.

6. **Una parte del mejor trabajo de CryptoWorld no tiene ni API ni pantalla.** Carry, factores, estacionalidad, calendario y estudio de eventos, vigilancia de correlaciones, superficie de opciones y `edge_test` (v1.328-1.346) existen solo como comandos de `manage.py`. Al portarlos a Finances deben convertirse en servicios con endpoint y pantalla: es la mejora más barata de todo el documento.

7. **Generalizar a multiactivo no es copiar.** Muchas piezas de CryptoWorld asumen cripto: 365 días, mercado 24/7, sin dividendos, sin *splits*, sin divisa distinta de USD/USDT, funding en vez de coste de préstamo, universo sin quiebras declaradas. Cada pieza portada tiene que pasar por el `Instrument`, el `TradingCalendar`, el `PriceAdjustment` y la divisa base de Finances. El documento señala, pieza a pieza, qué cambia.

8. **El dinero real se porta, pero detrás de cuatro llaves.** (1) Patrón *outbox* con `clientOrderId`, posición movida solo por lo ejecutado y estado `unknown` reconciliable; (2) `Decimal` en todo lo que es dinero; (3) puerta PSR ≥ 0,95 + MinTRL + incubación ya implementada en la 1.346; (4) proceso `apps/trader` separado con *feature flag* apagado por defecto y un único propietario fijado en la configuración. En modo SaaS, la ejecución queda **desactivada en código**, no por configuración (perímetro CASP de MiCA).

9. **Orden recomendado (detalle en §8):** G0 plataforma con estado → G1 datos cripto y derivados → G2 análisis técnico multiactivo → G3 backtest y validación → G4 Laboratorio (generador + ML mejorados) → G5 volatilidad, fragilidad y carry → G6 carteras de usuario y riesgo → G7 paper + ejecución propia → G8 alertas y tiempo real → G9 on-chain → G10 noticias → G11 orderflow → G12 preparado para SaaS → G13 retirada de CryptoWorld. Calculo unos 6-8 meses a 25-30 h/semana hasta la paridad en lo esencial (G0-G8) y 10-13 meses con todo; es una estimación, no una medición.

---

## 2. Los dos proyectos, lado a lado

### 2.1 Cifras

| | CryptoWorld `develop` 1.346.1 | Finances `development` |
|---|---|---|
| Propósito | Análisis cuantitativo de cripto, TFG escalado a producto | Plataforma financiera personal multiactivo, módulo a módulo con el Máster MIAX |
| Backend | Django 5 + DRF + SimpleJWT + Celery/Redis + Channels (ASGI) | Núcleo Python puro (`packages/investinglab`) + FastAPI sin estado (`apps/api`) |
| Persistencia | PostgreSQL 16, 32 modelos ORM | Ninguna (caché Parquet + DuckDB para series) |
| Frontend | React 18 + Vite + TS 5.5 + Tailwind 3 + KLineChart v9 + recharts + three.js + TanStack Query + i18next | Next.js 16 + React 19 + TS estricto + Tailwind 4 + ECharts 6 + TanStack Query + zustand + zod + `openapi-fetch` |
| Código backend | ~48.900 líneas (sin migraciones ni tests) | Núcleo ~15.600 + API ~2.400 |
| Tests backend | ~27.700 líneas, **2.121** funciones `test_` | Núcleo ~11.200 + API ~870 líneas, **787** funciones `test_` |
| Frontend | ~35.600 líneas, 25 páginas, 99 componentes, 48 ficheros de test | ~6.900 líneas, 7 pantallas, Vitest + Playwright |
| Umbral de cobertura | 75 % | 90 % |
| Tipado | Sin `mypy` | `mypy --strict` también en tests |
| Reglas de capas | Clean Architecture por convención | Hexagonal **verificada en CI** con `import-linter` |
| Decisiones registradas | Mensajes de commit largos y `info/Motor_Cuantitativo.md` | 28 ADR (MADR 4) |
| Proveedores de datos | Binance, KuCoin, CoinGecko, CryptoCompare, alternative.me, Blockchain.com, Blockchair, Blockscout, Deribit, ccxt | Yahoo Finance (`chart`), BCE (SDMX), ficheros locales; previstos FRED/ALFRED y Alpha Vantage |
| Tiempo real | WebSockets (Channels): precios y notificaciones | Ninguno (previsto SSE en F13) |
| Trabajos asíncronos | 34 tareas Celery, 24 en el *beat* | Ninguno (previsto en F13) |
| Auth | Registro, verificación de email, reset, cambio de email, 2FA TOTP + códigos de recuperación, JWT en `localStorage` | Ninguna (previsto Better Auth + passkeys + TOTP + JWKS en F7) |
| Despliegue | Railway (ASGI) + Vercel | Local (`just dev`); previsto Docker Compose y nube en F10/F14 |
| Seguridad de la cadena de suministro | `pip-audit` y `npm audit` en CI | Dependabot, `detect-secrets`, *pre-commit*; versiones al día |

### 2.2 Qué hace bien cada uno

**Finances es mejor en:**

- **Modelo de dominio.** `PriceSeries`, `Portfolio`, `AlignedPanel`, `EconomicSeries` bitemporal, `Instrument` con `AssetClass` y `Exchange`, `Currency` ISO 4217 con unidades menores (GBp), `Frequency` de 1 minuto a 1 año. Todo inmutable (`frozen=True, slots=True`), validado en `__post_init__` y con arrays de solo lectura.
- **Reglas de datos.** Nunca se inventan datos: sin `bfill`, sin interpolación, festivos como hueco, valoración con el último precio observado y su antigüedad, divisas *as-of*, macro unida por fecha de publicación.
- **Multiactivo de verdad.** Calendarios oficiales por mercado (`exchange_calendars`), anualización según calendario y frecuencia (sin 252 cableado), FX con el BCE y triangulación, tipo libre de riesgo *point-in-time* (€STR y tipo de depósito del BCE).
- **Analítica de cartera.** Optimización (mínima varianza, máximo Sharpe, rentabilidad objetivo, paridad de riesgo, HRP, inversa de la volatilidad, Black-Litterman, frontera eficiente), Monte Carlo multivariante (GBM, t de Student, *bootstrap* estacionario, antitéticas, Ledoit-Wolf, rebalanceo dentro de la trayectoria, VaR con IC) y planes de ahorro.
- **Ingeniería.** Proveedores tras puertos con `ProviderCapabilities` y enrutado por capacidades, cliente HTTP resiliente con redirecciones solo dentro del origen y sin credenciales en las trazas, casetes grabadas y contrato común de proveedores, informes bilingües, contrato OpenAPI que regenera los tipos de la web, errores RFC 9457.

**CryptoWorld es mejor en:**

- **Amplitud.** Análisis técnico completo, Confluence Card, terminal cuant, régimen, lead-lag, derivados, carry, opciones, on-chain forense, noticias, alertas cuantitativas, paper trading y ejecución real.
- **Honestidad estadística.** Es lo que de verdad lo distingue: control de multiplicidad con el N real de pruebas (G1), registro de experimentos (G8), CPCV purgada (G2), relleno a la apertura siguiente (G4.1), cascada de retests y SPP (G5), triple barrera y meta-etiquetado (G3), significancia junto a cada métrica (G9), potencia estadística en el *fitness*, «un control que no puede medir no puede aprobar», MDA fuera de muestra, banda neutral conformal, puerta de dinero real por PSR/MinTRL.
- **Producto con estado.** Usuarios, carteras con largos y cortos, *watchlists*, alertas con disparo por flanco, notificaciones en la app, por WebSocket, por email y por Web Push, digests diarios, PWA, academia, paleta de comandos y *onboarding*.
- **Metodología como código.** `methodology.py` guarda junto al código qué significa cada cifra propia y dónde deja de valer, y lo publica en `/metodologia`.

### 2.3 Lo que el plan maestro de Finances dice de CryptoWorld, y lo que hay de verdad

| El plan maestro (§9) dice | `develop` 1.346.1 tiene |
|---|---|
| «Unas 25k líneas» | ~77k de backend (49k de código + 28k de tests) y ~36k de frontend |
| «Clientes para Binance, KuCoin y CoinGecko con cadena de *fallback*» | 9 clientes, incluido `ccxt_broker` para órdenes reales, Deribit para opciones y Blockscout para cuatro cadenas |
| «Motor de análisis técnico de unas 900 líneas» | `technical_analysis_service.py` (1.359) + `price_patterns.py` (618, con FVG, *order blocks*, barridas de liquidez, CRT, AMD, ORB) + `price_structure.py` + `confluence_service.py` + `confluence_fusion.py` |
| «Predicción con Random Forest y *backtesting*» | Conjunto RF + HistGradientBoosting + regresión logística con CV purgada, Platt, conformal, `PredictionRecord` con etiqueta diferida y deriva; backtest con costes, deslizamiento, funding, cortos, relleno a la apertura siguiente y una suite de robustez completa |
| (no aparece) | Generador genético + NSGA-II sobre una gramática de estrategias, registro de pruebas, deflación, CPCV, meta-modelo, incubación, reoptimización nocturna |
| (no aparece) | Paper trading, OMS con límites de pérdida diaria, concentración y *kill-switch*, ejecución real ccxt, TCA, auditoría de ejecución, puerta PSR/MinTRL |
| (no aparece) | HAR, carry, factores cripto, opciones, rupturas estructurales, calendario económico + estudio de eventos, estacionalidad 168 casillas, ventana de ejecución |
| «Predicción ML y *backtesting* se reescriben con un protocolo anti-*look-ahead* (*walk-forward*)» | Ya está hecho en CryptoWorld, y mejor que un *walk-forward* simple: CPCV con purga y embargo |

**Consecuencia:** la sección 9 y la fase F12 del plan maestro deben reescribirse con este documento. Si no, F12 se planificará como «añadir ccxt y portar 900 líneas de indicadores» y se perderá lo que más vale.

---

## 3. Cómo leer el inventario

Cada módulo de CryptoWorld (§4) y de Finances (§5) se describe con la misma plantilla:

- **Qué hace**: la funcionalidad, con los ficheros que la implementan.
- **Estado**: qué está bien y qué está roto o a medias, con evidencia.
- **Mejoras**: lo que habría que hacer aunque no existiera Finances.
- **Al llevarlo a Finances**: destino en la arquitectura hexagonal, qué cambia para que valga con cualquier activo y qué pieza de Finances lo sustituye si ya existe.

El apartado **Estado** describe qué se puede reutilizar y qué tiene que cambiar. No es una auditoría de CryptoWorld: sus defectos abiertos se llevan en su propio repositorio y aquí solo aparecen convertidos en requisitos.

Acción propuesta para cada pieza: **Portar** (se traduce casi tal cual), **Generalizar** (se porta cambiando supuestos de cripto), **Reescribir** (la idea vale, el código no), **Sustituir** (Finances ya lo tiene mejor), **Dejar** (no se porta).

---

## 4. Inventario funcional de CryptoWorld

### 4.1 Ingesta, almacén de velas y calidad de datos

**Qué hace.**
- Clientes HTTP propios: `binance_client.py` (velas spot y USDⓈ-M, `premiumIndex`, `openInterest`, profundidad `/fapi/v1/depth`), `kucoin_client.py` (velas de respaldo), `coingecko_client.py` (catálogo, capitalización, dominancia, OHLC de respaldo), `cryptocompare_client.py` (noticias) y alternative.me (Fear & Greed).
- Almacén propio de velas: `OhlcvCandle` + `ohlcv_fetcher.py` (paginación y cadena Binance → KuCoin → CoinGecko), `ohlcv_store.py`, tareas `sync_ohlcv_history` y `backfill_ohlcv`.
- Salud del almacén: `ohlcv_health.py` + `data_quality.py` (cobertura frente a velas esperadas y frescura), expuesta en `/api/data/health/` y en `DataHealthPanel`.
- Universo *point-in-time*: `universe.py` + `sync_asset_lifecycle` (quién existía en cada fecha, para no medir solo sobre supervivientes).
- Sincronización de precios rápida y del catálogo (`sync_prices_quick`, `sync_market_prices`), *sparklines* y conversión a otras divisas (`get_fx_rates`).

**Estado.**
- La cadena de respaldo y la paginación funcionan y tienen tests.
- El almacén descarta cuatro columnas que Binance entrega con cada vela: `quote_volume`, `num_trades`, `taker_buy_base` y `taker_buy_quote`. Son el delta y el CVD por vela con historia desde 2017, gratis.
- La calidad se mide solo como cobertura y frescura. No detecta *outliers*, precios congelados, OHLC incoherente ni huecos frente a un calendario.
- Precios y volúmenes en `FloatField` (correcto para analítica).
- El universo PIT existe, pero solo para cripto.

**Mejoras.** Guardar las cuatro columnas de flujo (F0 de orderflow). Añadir a la salud la reconciliación entre fuentes. Sustituir los clientes propios de exchange por ccxt para lectura.

**Al llevarlo a Finances.**
- **Sustituir** los clientes de Binance y KuCoin por un adaptador `adapters/providers/ccxt/` que implemente `MarketDataProvider` y declare `ProviderCapabilities` (cripto, 1m-1mo, histórico por *exchange*). Es lo que ya decide el plan maestro.
- **Sustituir** la calidad de CryptoWorld por `services/quality.py` + `analytics/quality.py` de Finances, que ya detectan *outliers* con MAD, *splits* sospechosos, precios congelados, OHLC incoherente y huecos frente al calendario oficial. Para cripto, el calendario es 24/7 (`MarketSchedule` ya lo distingue por `AssetClass`).
- **Generalizar** `universe.py` a `domain/universe.py`: un `Universe` *point-in-time* con fecha de alta y de baja por instrumento. Vale igual para acciones deslistadas (sesgo de supervivencia del IBEX o del S&P) que para monedas muertas.
- **Nuevo tipo** para el flujo por vela: `PriceSeries` solo admite `open/high/low/close/adj_close/volume` (`domain/series.py:307`). El delta y el CVD no son precios: deben ir en un tipo hermano (`FlowSeries` o `BarFlow`) alineado por índice, para no abrir la validación estricta de `PriceSeries`.
- CoinGecko y alternative.me pasan a adaptadores de nuevos puertos (`ReferenceDataProvider` para metadatos y capitalización, `SentimentProvider` para Fear & Greed).

### 4.2 Análisis técnico, patrones y estructura de precio

**Qué hace.**
- `technical_analysis_service.py`: indicadores individuales (RSI, MACD, SMA, EMA, Bollinger…), panel de señales con 11 indicadores y veredicto (`calculate_signals_dashboard`), 12 patrones de velas japonesas (`detect_candle_patterns`), las 5 estrategias clásicas y el motor de backtest heredado.
- `price_patterns.py`: acción del precio como sucesos con estructura: envolventes, *Fair Value Gaps*, *order blocks*, barridas de liquidez, CRT, AMD/Power of Three, ORB, zonas de Fibonacci.
- `price_structure.py`: soportes y resistencias por agrupación de pivotes y divergencias.
- `get_mtf_confluence.py`: confluencia multi-marco temporal. `/analysis/levels/` y `/analysis/mtf/`.
- Frontend: `TechnicalAnalysisPage`, `OhlcvChart` sobre KLineChart (velas, 20+ indicadores, herramientas de dibujo), `IndicatorsRadar`, `AnalysisPanel`.

**Estado.**
- Indicadores calculados con la librería `ta` 0.11, sin mantenimiento.
- `price_patterns` está bien diseñado (definiciones parametrizadas y versionables) y es vocabulario del generador.
- El veredicto del panel de 11 indicadores es un voto sin validar: no lleva insignia de evidencia, a diferencia de lo que se exige al resto del motor.

**Mejoras.** Retirar `ta`. Que cada patrón y cada veredicto lleven la misma insignia de evidencia que propone la auditoría para el orderflow («magnitud ✓/✗ · dirección ✓/✗ · n»), calculada con el estudio de eventos.

**Al llevarlo a Finances.**
- **Generalizar** a `analytics/technical/` (indicadores vectorizados con NumPy sobre arrays, sin dominio) y `analytics/patterns/` (sucesos). La fachada en `domain/` sería un método o servicio que recibe una `PriceSeries` y devuelve un tipo `IndicatorSet` / `PatternEvents` inmutable. Así el RSI de `SAN.MC` y el de `BTC-USD` salen del mismo código.
- La decisión entre NumPy propio y TA-Lib ya está prevista como ADR en el plan maestro. Recomiendo NumPy propio para los ~25 indicadores del catálogo de `strategy_spec`: menos dependencias nativas, tipado completo y tests de propiedades.
- **Tests de paridad** obligatorios: para cada indicador, una casete con la salida de CryptoWorld sobre las mismas velas y tolerancia numérica fijada. Es la única forma de saber que el porte no ha cambiado ningún resultado.
- **Cambios multiactivo:** los patrones de sesión (ORB, AMD) necesitan la sesión del mercado, no medianoche UTC; deben leerla del `TradingCalendar`. En acciones, los huecos de apertura son reales y no deben confundirse con *Fair Value Gaps* intradía.

### 4.3 Confluence Card y fusión 360°

**Qué hace.**
- `confluence_service.py`: ficha técnica por activo (tendencia de fondo, soportes y resistencias, Fibonacci, resumen multi-indicador y veredicto con nivel de confianza).
- `confluence_fusion.py`: fusiona técnica, ML, on-chain y noticias en un *score* ∈ [-1, +1] con **pesos aprendidos** por el historial de aciertos (`ConfluenceSnapshot`, `ConfluenceSignalEvent`, tareas `evaluate_confluence` y `resolve_confluence_snapshots`).
- Landing SEO renderizada en servidor: `/cripto/<slug>`, `sitemap.xml`, `robots.txt` y JSON-LD (`interfaces/web/views.py`, plantilla `landing/crypto_card.html`).

**Estado.** Es la pieza 1 del plan comercial y está hecha. Los pesos aprendidos son una buena idea, pero el historial de aciertos necesita semanas de muestra antes de significar algo, y la UI no enseña cuánta muestra hay detrás de cada peso.

**Mejoras.** Mostrar el n y el intervalo de Wilson de cada peso. Añadir el pilar de orderflow solo cuando pase el estudio de evidencias.

**Al llevarlo a Finances.**
- **Generalizar** a una «Ficha de activo» para cualquier instrumento. Los pilares dependen de la clase de activo: técnica y ML para todos; on-chain y derivados solo para cripto; fundamentales (F11) y macro para acciones e índices. El diseño debe ser un registro de pilares con `applies_to: frozenset[AssetClass]`.
- El registro de lecturas y su resolución necesitan persistencia y jobs (G0).
- La landing SEO va a G12 (SaaS) y sería una ruta SSR de Next.js, no una plantilla de Django.

### 4.4 Terminal cuant, régimen y relaciones entre activos

**Qué hace.**
- `quant_metrics.py` (`/analysis/quant/`, `QuantTerminal`): volatilidad realizada, ATR, retornos multi-horizonte con *z-score*, Sharpe/Sortino del activo, *drawdown*, posición en el rango.
- `regime.py` y `market_regime.py` (`/market/regime/`): régimen de volatilidad y tendencia, correlación media de la cesta.
- `lead_lag.py` (`/market/lead-lag/`): correlación cruzada con desfases y ranking de liderazgo.
- `correlation_heatmap.py` (`/market/correlation-map/`): mapa de correlaciones ordenado por agrupamiento, con incertidumbre y marcas de cambio acompañadas de su tasa de falsos.
- `structural_break.py` + `correlation_watch.py` (solo comando `correlation_watch`): rupturas de correlación con umbral calibrado y tratamiento de contrastes múltiples.
- `seasonality.py` (solo comando `seasonality`): rejilla de 168 casillas hora × día con nulo por permutación y corrección por multiplicidad.
- `economic_calendar.py` + `event_study.py` (solo comando `calendar_study`): eventos programados (FOMC, IPC, nóminas…) y estudio de eventos con controles emparejados por casilla del calendario.

**Estado.** Calidad metodológica alta: cada módulo documenta los defectos que encontró la calibración. **El problema es la exposición:** estacionalidad, rupturas, calendario y estudio de eventos no tienen endpoint ni pantalla.

**Mejoras.** Exponer los cuatro módulos que solo existen como comando, con su resultado versionado y su nota de metodología.

**Al llevarlo a Finances.**
- **Portar** a `analytics/` (funciones puras): `regime`, `lead_lag`, `structural_break`, `seasonality`, `event_study`. Son de lo más reutilizable del proyecto y funcionan igual con acciones.
- **Sustituir** la matriz de correlación por la de Finances (`domain/panel.py`, *pairwise-complete* con reparación PSD), y **portar** encima lo que CryptoWorld añade: ordenación por agrupamiento, incertidumbre por celda y marcas de cambio con su FDR.
- **Generalizar** la estacionalidad: en cripto son 168 casillas (24 × 7); en acciones son las sesiones del calendario (apertura, mediodía, cierre, día de la semana, vencimientos), que salen del `TradingCalendar`.
- **Mejorar** el calendario económico: CryptoWorld deriva fechas sin red; Finances ya tiene el BCE y tendrá FRED/ALFRED con **fecha de publicación**, que es exactamente lo que necesita un estudio de eventos. Es un caso en que el porte sale mejor que el original.
- El aviso de *trading* no sincrónico que Finances ya da para carteras Europa + EE. UU. debe aplicarse también a lead-lag entre mercados con cierres distintos.

### 4.5 Volatilidad y opciones

**Qué hace.**
- `volatility_forecast.py`: HAR-RV con R² fuera de muestra, Diebold-Mariano contra persistencia y cálculo de potencia («cuántas observaciones hacen falta»). Corregido en la 1.340.
- `option_moments.py` + `option_surface.py` + `deribit_client.py` (tarea `sync_option_surface` y comando `option_surface`): momentos implícitos de la superficie de opciones de Deribit (volatilidad implícita, *skew*, curtosis) como predictor de magnitud.
- `conformal.py`: sustituye la banda neutral fija (0,45-0,55) del clasificador por predicción conformal con tasa de error controlada (1.338).
- `edge_test.py` (comando `edge_test`): decide a qué pregunta (dirección o magnitud) alcanza la muestra.

**Estado.** Es el reencuadre de agosto (dirección → volatilidad) llevado a código. Sin pantalla salvo lo que se cuela en el terminal.

**Mejoras.** El **Índice de Fragilidad** es el paso natural: un HAR-X con funding, OI, basis, profundidad y RV multiescala. Sus datos llevan archivándose desde el 19-sep y el índice no existe.

**Al llevarlo a Finances.**
- **Portar** HAR, Diebold-Mariano, potencia y conformal a `analytics/volatility/` y `analytics/conformal.py`. Sirven para cualquier serie; en acciones, con RV diaria y sin intradía de pago, el HAR diario ya bate a la persistencia en la literatura.
- Opciones: el adaptador de Deribit es solo cripto. Para índices, el VIX y los índices de Cboe ya están en la fase F11 del plan; la «superficie» de acciones exige datos de pago. El diseño debe separar el puerto (`OptionsDataProvider` → `VolSurface`) del proveedor.
- El Índice de Fragilidad se construye directamente en Finances (fase G5): no tiene sentido construirlo primero en CryptoWorld.

### 4.6 Derivados, funding y carry

**Qué hace.**
- `derivatives_metrics.py` (`/analysis/derivatives/`, `DerivativesPanel`): funding anualizado, basis y OI con veredicto.
- `funding_store.py` + `FundingRateRecord` (tarea `sync_funding_history`), `derivatives_store.py` + `DerivativeMetricPoint` (tarea `sync_derivative_metrics`, programada desde la 1.337): archivo de funding, OI, ratio L/S, taker ratio y foto del libro ±2 % cada 15 minutos.
- `funding.py`: coste del funding dentro del backtest de perpetuos.
- `carry.py` + `carry_test.py` (solo comando `carry_test`): cosecha de funding delta-neutral (spot largo + perpetuo corto), precio de liquidación de la pata corta, probabilidad de tocar margen ante un *shock*, distribución nula y veredicto.

**Estado.** Es el «edge A» de agosto, el más plausible de los analizados. Solo hay un *venue* (Binance) y la foto del libro es de 15 minutos, lo que deja fuera la dislocación de funding entre *exchanges*.

**Mejoras.** Funding de Bybit y OKX, *term structure* de funding, carry neto de costes a tu tamaño expuesto en una pantalla («Mesa de carry»).

**Al llevarlo a Finances.**
- Nuevos `Dataset` en `ports/market_data.py`: `FUNDING`, `OPEN_INTEREST`, `ORDER_BOOK_SNAPSHOT`, `LONG_SHORT_RATIO`. El adaptador ccxt los sirve para varios *venues* con la misma interfaz, lo que resuelve de paso la limitación a un solo *venue*.
- El funding es una serie de **tipos**, no de precios: encaja mejor en un tipo hermano de `EconomicSeries` (`RateSeries` por instrumento y *venue*) que en `PriceSeries`. Recomiendo un ADR.
- **Portar** `carry.py` a `analytics/carry.py`. Generalizarlo a «coste de mantener la posición»: funding en perpetuos, coste de préstamo de títulos en cortos de acciones, *roll yield* en futuros. El backtest de Finances debe tener un único concepto `CarryCost` con implementaciones por clase de activo.

### 4.7 Backtest y suite de robustez

**Qué hace.**
- `backtest_execution.py` (544): simulación con comisión y deslizamiento en pb, relleno a la apertura de la vela siguiente (G4.1), cortos (1.316-1.318), funding, dimensionado por convicción.
- `backtest_metrics.py`, `backtest_bias.py` (*look-ahead* y recursividad), `backtest_robustness.py` (Optuna, *walk-forward*, Monte Carlo, DSR, PBO/CSCV), `backtest_report.py` (puntuación 0-100 y veredicto ROBUSTA / FRÁGIL / SOBREAJUSTADA en español, sin LLM).
- `purged_cv.py` (purga y embargo), CPCV (G2), `significance.py` (IC del Sharpe, PSR, MinTRL, Wilson, `edge_significance`, Benjamini-Hochberg, McNemar).
- `market_impact.py` (impacto y capacidad de una estrategia), `crypto_factors.py` (modelo de tres factores de cripto con Newey-West, «medir alfa, no Sharpe»).
- Casos de uso asíncronos: `run_robust_backtest`, `compare_strategies`, `run_spec_robustness`. Frontend: `RobustnessPanel`, `WalkForwardMatrixCard`, `CpcvDistributionCard`, `MultipleTestingCard`, `CapacityCard`.

**Estado.**
- Es el corazón del proyecto y está a nivel de investigación seria tras G1-G9.
- Quedan dos herencias de la v1.138: la suite de las 5 estrategias clásicas en `technical_analysis_service.py` (`backtest_signals`) convive con el motor nuevo.
- El banco de mundos nulos no está en la CI: los tests solo incluyen un paseo aleatorio con una semilla. Tras G1 y la 1.325, la tasa de falsos positivos debería estar por debajo del 5 % por ejecución, pero no hay evidencia en el repositorio de que se volviera a medir.

**Mejoras.** Mundos nulos como test nocturno que rompe la build si la tasa supera el 5 %. Retirar el motor heredado.

**Al llevarlo a Finances.**
- **Portar** a `analytics/backtest/` (motor vectorizado, sin dominio) + `analytics/validation/` (purga, CPCV, DSR, PBO, PSR, MinTRL, Wilson, BH, McNemar) + `domain/backtest.py` (`BacktestConfig`, `BacktestResult`, `Trade`, `CostModel` inmutables y validados).
- **Unificar** con Finances: `sharpe_ratio_standard_error` ya existe en `analytics/risk.py`; `significance.py` se funde ahí y no se duplica. El Monte Carlo de robustez reutiliza `analytics/montecarlo.py` (el *bootstrap* estacionario de Finances es justo lo que necesita el MC de una curva de *equity*).
- **Generalizar** el modelo de costes: comisión por *broker* y mercado (no solo pb), *spread* según liquidez, impuesto de transacciones financieras en España y Francia, coste de préstamo en cortos, dividendos (retorno total) y *splits* (precio ajustado de Finances). El relleno a la apertura siguiente debe respetar el calendario: la apertura siguiente de un viernes es el lunes, o el martes si el lunes es festivo.
- **Generalizar** los factores: cripto con su modelo de tres factores; acciones con Fama-French y q-factors (Kenneth French y global-q ya están en F11). Es otra pieza que sale mejor en Finances que en el original.
- La capacidad y el impacto (`market_impact.py`) usan volumen en USD; en Finances deben usar el volumen en la divisa del instrumento y convertir *as-of*.

### 4.8 Generador de estrategias

**Qué hace.**
- `strategy_spec.py` (1.557): gramática componible: bloques de entrada y salida con 1-3 condiciones de cinco tipos (umbral, cruce, estado, pendiente y patrón), negación y confirmación parcial «k de n», sobre ~25 indicadores y el vocabulario de `price_patterns`. Un compilador causal la traduce a señales.
- `strategy_generator.py` (GA con torneo, cruce, mutación, elitismo, inyección aleatoria) y `strategy_nsga.py` (NSGA-II con frontera de Pareto).
- `strategy_evaluation.py` (1.365): puente entre el spec y la suite de robustez, con gating.
- `block_sampling.py`: búsqueda en dos fases sobre años de datos sin años de cómputo. **Su comprobación de validez dio negativo** y el propio módulo lo documenta.
- `generation_power.py`: distingue «no hay edge» de «no había muestra para juzgar».
- Registro de pruebas y deflación por el N real (G1), N efectivo por agrupamiento, curva E[máx SR₀] frente a N, registro de experimentos (`StrategyExperimentRun`, G8).
- `labeling.py` (triple barrera y meta-etiquetado), `meta_model.py` y `meta_sizing.py` (de la señal a la convicción y al tamaño), triple barrera como política de salida.
- Cascada de retests (G5) y SPP, `incubation.py` (puerta antes del capital real), `hrp.py` y `strategy_portfolio.py` (cartera de estrategias), `reoptimize_strategies` y `fill_strategy_stable` (nocturnas), `monitor_strategies`, dossier por estrategia, comparador.
- Presets `fast`, `balanced` y `thorough` (el antiguo `deep` ya no existe).
- Frontend: `StrategyGeneratorPage` (1.084 líneas) con tablero de evolución en vivo, frontera de Pareto 2D y 3D, ADN de la estrategia en 3D, variantes, «casi aprobadas», desglose por lado, `StrategyDossierPage`.

**Estado.**
- El experimento del 6-ago demostró que el motor de entonces aprobaba estrategias sobre paseos aleatorios (25 % de las ejecuciones con al menos un falso positivo; 23-90 % según el preset). Desde entonces se corrigió casi todo lo que señalaba aquel informe: N real, purga, potencia en el *fitness*, retirada de `deep`, «un control que no puede medir no puede aprobar».
- **Lo que falta es volver a medirlo**. Hasta que el banco de mundos nulos diga que la tasa es < 5 %, ninguna estrategia del generador debería mostrarse como «validada».
- La 1.323 hizo que nada de lo visto durante la evolución desaparezca sin explicación: buena práctica para la auditoría de experimentos.

**Mejoras (por qué y cómo, en §4.8 bis y en la fase G4).**

**Al llevarlo a Finances.** Ver §4.8 bis: es la pieza en la que me pediste que decidiera yo.

### 4.8 bis Cómo propongo importar y mejorar el generador y el ML

Me pediste que lo importara como creyera mejor y lo mejorara. Esta es la propuesta, con las razones:

**1. Se importa como «Laboratorio de estrategias», no como «Generador de señales».** El producto es el instrumento de medida, no la estrategia que sale. Las estrategias que produce son hipótesis con su probabilidad de ser ruido, no recomendaciones. Esto también importa para el modo SaaS: una herramienta de investigación está fuera del perímetro de MiCA; una señal publicada como recomendación puede no estarlo.

**2. El banco de mundos nulos pasa a ser parte del sistema, no un experimento.**
- `analytics/validation/null_worlds.py`: generadores de mundos sin alfa por construcción (paseo aleatorio con la volatilidad del activo, *bootstrap* estacionario de los retornos reales con la media restada, permutación de bloques).
- Cada preset tiene su **tasa de falsos positivos medida y publicada** («este preset aprueba algo en el 3,1 % de los mundos sin señal, n = 500»).
- Un test `slow` nocturno en CI rompe la build si algún preset supera el 5 %.
- Cualquier cambio del vocabulario o del *gating* vuelve a medir la tasa antes de mergearse.

**3. El N de la deflación sale del registro, siempre.** Cada evaluación del GA, de NSGA-II, de los reinicios y de la reoptimización nocturna se escribe en un registro de experimentos *append-only* (tabla con `hash` encadenado, ver G0). El DSR y el PBO leen el N de ahí, no de un parámetro. La reoptimización nocturna **acumula** pruebas: la séptima noche deflacta por las siete.

**4. Objetivos de investigación más allá de la dirección.** El cálculo de potencia de agosto mostró que con cientos de observaciones fuera de muestra solo se detectaría un edge direccional ≥ 6 %, que no existe en mercados líquidos, mientras que efectos sobre volatilidad de ρ = 0,30-0,45 se detectan con 36-85. Por eso el Laboratorio admite tres tipos de objetivo, y cada uno con su propia métrica y su propio nulo:
- **Dirección** (lo actual): Sharpe deflactado, PSR, retorno neto de costes.
- **Magnitud / riesgo**: estrategias que ajustan exposición según la volatilidad prevista (HAR, fragilidad); se miden por reducción de *drawdown* y de CVaR a igual retorno.
- **Carry**: estrategias delta-neutrales o de *roll*; se miden por rendimiento neto frente a la probabilidad de margen.

**5. Multiactivo, con cuidado con la multiplicidad.** El Laboratorio corre sobre cualquier `PriceSeries` o sobre un `Universe` PIT. Validar sobre varios activos (`cross_check_assets` ya existe) es más evidencia; buscar sobre muchos activos y quedarse con el mejor es más multiplicidad, y cuenta en el N.

**6. Variables exógenas *point-in-time* de Finances.** CryptoWorld solo dispone de exógenas de cripto (funding, OI, L/S, *netflow*, profundidad). Finances aporta macro con fecha de publicación (BCE ya; FRED/ALFRED en F2b), tipos sin riesgo y FX. Entran por el mismo módulo `exogenous_features` con su disciplina PIT, y se juzgan con la MDA fuera de muestra de la 1.330.

**7. Lo que no se porta del generador.**
- `block_sampling` como búsqueda en dos fases: su comprobación dio negativo. Se porta el código con la bandera apagada y su resultado documentado, o no se porta; recomiendo lo segundo.
- La visualización 3D del ADN y del paisaje evolutivo (`StrategyDNAHelix3D`, `EvolutionLandscape3D`, `RobustnessUniverse3D`): vistosa, pero no ayuda a decidir y añade three.js al *bundle*. Se sustituye por la frontera de Pareto 2D, la curva E[máx SR] frente a N y la distribución nula con la estrategia marcada.

**8. ML predictivo dentro del Laboratorio.** El conjunto RF + HistGradientBoosting + regresión logística con CV purgada, Platt, conformal, `PredictionRecord` y deriva se porta como un «modelo» más del Laboratorio con un **baseline ingenuo obligatorio** (persistencia y clase mayoritaria) y *champion-challenger*: un modelo solo sustituye al anterior si le gana fuera de muestra con McNemar (que ya existe en `significance.py`).

**9. Criterio de abandono escrito antes de empezar.** Si, con el banco de nulos en verde, ninguna estrategia direccional supera el percentil 95 de su nulo tras costes en el universo de prueba, se publica como resultado negativo en `/metodologia` y el Laboratorio queda como herramienta de validación de estrategias propias (las del trader pentacampeón, las tuyas en Pine Script). Ese es, de hecho, su uso más valioso.

### 4.9 Predicción ML y seguimiento de predicciones

**Qué hace.** `predict_price.py` (`/analysis/predict/`), `track_predictions.py` + `PredictionRecord` (etiqueta diferida, tareas `warm_ml_predictions` y `resolve_predictions`), `/analysis/predictions/monitoring/` y `PredictionMonitoringPanel` (deriva y acierto real), `feature_importance.py` (MDA fuera de muestra desde la 1.330, antes MDI dentro de muestra), `exogenous_features.py`, `feature_study.py`, `feature_store.py`.

**Estado.** Honesto tras la 1.326 (purga y embargo) y la 1.330. La predicción de dirección sigue siendo la pregunta a la que la muestra no alcanza (`edge_test`).

**Al llevarlo a Finances.** Dentro del Laboratorio (§4.8 bis, punto 8). `scikit-learn` como dependencia de un *extra* opcional del núcleo (`investinglab[ml]`), igual que `plots` para matplotlib, para no cargar el núcleo de quien solo quiere carteras.

### 4.10 Carteras del usuario y riesgo del libro

**Qué hace.**
- `PortfolioAsset`, `Position` (largos y cortos), `TradeHistory`; casos de uso `add_trade`, `open_position`, `scale_position`, `close_position`, `delete_trade`, `get_portfolio`, `get_positions`, `get_trade_history`, `export_reports` (CSV).
- `portfolio_risk.py` (`/portfolio/risk/`): exposición firmada, VaR/CVaR por simulación histórica y **estrés con escenarios observados** (el peor movimiento de k días de cada activo, «todo lo malo a la vez»).
- `risk_attribution.py` (`/portfolio/risk/attribution/`): por componentes (Euler sobre el CVaR 95 %) y por factor.
- `send_risk_digest` (resumen diario por email), `PortfolioPage` (948 líneas) con `RiskPanel`, `RiskAttributionPanel`, `PortfolioInsights` y visualizaciones 2D/3D de riesgo-retorno y correlación.

**Estado.** Funcional y útil. Todo en USD, en `float`, sin lotes fiscales ni divisa base.

**Al llevarlo a Finances.**
- **Sustituir** el cálculo de riesgo por el de Finances (`domain/portfolio.py` + `analytics/risk.py`: VaR histórico, normal y Cornish-Fisher con IC; Euler; Ledoit-Wolf).
- **Portar** lo que a Finances le falta: estrés con escenarios observados y atribución por factor.
- **Reescribir** el modelo de posiciones: hoy Finances solo tiene `Portfolio` con **pesos** objetivo. Para el libro real hace falta `Ledger` → `Transaction` (compra, venta, dividendo, comisión, *split*, transferencia) → `Lot` → `Holding` con cantidades, en la divisa del instrumento y valorado en la divisa base con FX *as-of*. De ahí salen los pesos reales, el P&L realizado y no realizado y, más tarde, la fiscalidad (FIFO para el IRPF, Modelo 720 para valores en el extranjero y 721 para cripto en custodios extranjeros).
- La fiscalidad (pieza 4 del plan comercial) encaja mucho mejor en Finances que en CryptoWorld, porque una declaración no se hace solo con cripto.

### 4.11 Paper trading, OMS y ejecución real

**Qué hace.**
- `paper_trading.py` (676): cuentas de paper por estrategia (`PaperTradingAccount`, `PaperTrade`, `PaperEquitySnapshot`), evaluación periódica (`evaluate_paper_trading`), detección de decaimiento, promoción de paper a real con tope.
- `ccxt_broker.py` + `ExchangeConnection` (claves cifradas con `MultiFernet` y rotación en `CREDENTIALS_ENCRYPTION_KEYS`) + `broker_trading.py`: saldo, órdenes y cancelación (`/trading/connections/...`).
- OMS: `LiveRiskPolicy` (límite de pérdida diaria y de concentración), *kill-switch*, controles *fail-closed* desde la 1.331.
- Puerta del dinero real (1.346): PSR ≥ 0,95 sobre la curva de patrimonio diaria y MinTRL como plazo, *fail-closed* y con el «no» explicado.
- `tca.py` (deslizamiento contra el precio de la señal), `execution_audit.py` (rastro de cada intento: enviada, fallida, bloqueada), `execution_cost.py` (coste a tu tamaño desde la profundidad), `execution_window.py` (1.345: ¿ahora o espero?), `reconcile_live_positions`.
- Frontend: `TradingPage`, `PaperTradingPanel`, `TcaPanel`, `ExecutionAuditPanel`, `ExecutionCostPanel`, `ExecutionWindowPanel`.

**Estado.** El *paper trading*, la puerta del dinero real, el TCA y la auditoría de ejecución se conservan como idea. El camino de la orden real no se porta: en Finances se rediseña desde cero, y estas garantías son requisitos, no mejoras opcionales:
- Una orden nunca se envía al *exchange* dentro de una transacción de base de datos: si la transacción revierte, la orden no puede haber salido ya.
- Toda orden lleva un identificador de cliente propio, para que un reintento tras un *timeout* no pueda duplicarla.
- La posición se mueve solo con lo ejecutado (*fills*), nunca con lo pedido.
- Un *timeout* no es un fallo: es un estado desconocido que el reconciliador resuelve consultando por el identificador de cliente.
- La cuenta se bloquea mientras se validan los límites, para que dos procesos no puedan gastar el mismo saldo.
- Todo lo que es dinero va en `Decimal`.
- El *paper* rellena con el mismo simulador que el backtest (apertura siguiente con deslizamiento), no al cierre de la misma vela.

**Al llevarlo a Finances (D1: paper + real solo en tu cuenta).**
- **Reescribir**, no portar: el dominio de la orden debe nacer correcto.
  - `domain/trading/`: `Order` (máquina de estados `NEW → PENDING_SUBMIT → SUBMITTED → PARTIALLY_FILLED → FILLED | CANCELLED | REJECTED | UNKNOWN`), `Fill`, `Position`, `RiskPolicy`, `KillSwitch`, todos con `Decimal` y con cantidades redondeadas a los `stepSize`/`tickSize` del mercado.
  - `ports/execution.py`: `ExecutionVenue` (enviar con `client_order_id`, consultar por `client_order_id`, cancelar, saldo, mercados) y `OrderRepository` con bloqueo.
  - Patrón *outbox*: (1) transacción corta con bloqueo de la cuenta (`SELECT … FOR UPDATE`) → validar límites → crear la orden `PENDING_SUBMIT` con `client_order_id = uuid4` → *commit*; (2) envío **fuera** de la transacción; (3) transacción corta que guarda `filled`, `average` y estado; (4) *timeout* → `UNKNOWN`, y el reconciliador consulta por `client_order_id`. La posición se mueve **solo** con *fills*.
  - Tests obligatorios: *rollback* tras orden enviada, *timeout* con orden ejecutada, *fill* parcial, dos *workers* concurrentes y reinicio del proceso con órdenes en vuelo.
- **Proceso aparte** `apps/trader` (ver §6.3): la API nunca envía órdenes; publica intenciones que el *trader* consume. Así un fallo de la web no puede mandar una orden y la superficie con claves es mínima.
- **Cuatro llaves**: `INVESTINGLAB_LIVE_TRADING=false` por defecto; un único `INVESTINGLAB_LIVE_OWNER` fijado; puerta PSR/MinTRL + incubación para cada estrategia; *kill-switch* que corta en el *trader* y no en la web.
- **Claves**: solo permisos de *trade* (nunca de retirada), lista de IP permitidas en el *exchange*, cifradas en reposo (se mantiene `MultiFernet` con rotación o se pasa a un gestor de secretos en F14), nunca en logs (Finances ya enmascara `api_key=` y `token=`).
- **Paper honesto**: rellenos contra el libro grabado cuando exista; mientras, a la apertura siguiente con el deslizamiento del modelo de costes, igual que el backtest. El paper y el backtest deben compartir **el mismo** simulador de ejecución.
- **Rastro WORM**: el registro de ejecución como tabla *append-only* con *hash* encadenado.
- **Multiactivo**: ccxt cubre cripto. Para acciones y ETF hace falta otro `ExecutionVenue` (Interactive Brokers o Alpaca, por ejemplo); queda como decisión abierta (§10).

### 4.12 On-chain y forense

**Qué hace.**
- Clientes: `blockchain_dot_com_client.py`, `blockchair_client.py`, `blockscout_client.py` (cuatro redes).
- Mercado on-chain: `get_onchain_metrics`, `get_multichain_stats`, `chain_metrics_store` (+ `sync_chain_metrics`, `prune_chain_metrics`), `get_chain_health`, `onchain_market_pulse`, `onchain_pressure`.
- Ballenas y dinero inteligente: `get_whale_movements` + `scan_whale_movements`, `get_smart_money` + `smart_money.py`, `onchain_flow.py` (flujos hacia y desde *exchanges*).
- Carteras y direcciones: `get_wallet_overview`, `wallet_dossier`, `get_address_dossier` (`AddressDossierPage`), *watchlist* de direcciones con alertas (`WatchedAddress`, `AddressAlert`, `monitor_watched_addresses`).
- Forense: `onchain_forensics.py` (árbol de flujo, concentración, huella de conducta), `onchain_risk.py` (puntuación de riesgo de dirección, aprobaciones, grafo de entidad), `token_safety.py` (*rug-pull* y *honeypot*), `wash_trading.py` (transferencias circulares).
- Frontend: `BlockchainPage` con `ForensicsPanel`, `WhaleMovementsPanel`, `SmartMoneyPanel`, `OnChainPressurePanel`, `NetworkHealthPanel`, `WalletExplorerPanel`, `MultiChainCompare` 2D/3D.

**Estado.** Muy completo para un proyecto individual. Las etiquetas de riesgo (sanciones, *mixers*) dependen de listas que hay que mantener; la puntuación de riesgo de una dirección es una heurística, y la UI debe decirlo.

**Al llevarlo a Finances.**
- **Portar** como sección «Cripto · On-chain» (fase G9) con un puerto `OnChainDataProvider` y adaptadores por fuente. Es la parte menos reutilizable fuera de cripto y la de menor prioridad para una plataforma personal multiactivo.
- Lenguaje: nada de «spoofing», «lavado» ni imputaciones en la UI. «Patrón compatible con…», con la heurística y su tasa de error.
- En modo SaaS, los dosieres de direcciones de terceros tocan datos personales (RGPD: una dirección vinculada a una persona es un dato personal). Queda fuera del alcance personal, pero hay que anotarlo para G12.

### 4.13 Noticias y sentimiento

**Qué hace.** `get_news_feed` (CryptoCompare), `news_geography.py` + `get_news_globe` (marcadores por región y categoría de evento, ES/EN), `NewsPage` con `NewsGlobe3D` y `GeoNews2D`, Fear & Greed en `get_market_overview`.

**Estado.** Clasificación por palabras clave; útil como vista, sin evidencia de que aporte a ninguna predicción.

**Al llevarlo a Finances.** Fase G10, con un puerto `NewsProvider` (CryptoCompare para cripto; GDELT y Finnhub ya están en el *backlog* del plan maestro) y el léxico de Loughran-McDonald que ya aparece en los notebooks del máster. El globo 3D se puede dejar.

### 4.14 Alertas, notificaciones y digests

**Qué hace.**
- Alertas de precio (`PriceAlert`, `manage_alerts`, `check_price_alerts` cada 2 minutos).
- Alertas cuantitativas (`QuantAlert`, `QuantAlertFiring`, `quant_alert_rules.py` con **disparo por flanco**, `quant_alert_providers.py`, `evaluate_quant_alerts`) sobre un registro de métricas: RSI, ADX, StochRSI, histograma MACD, volatilidad realizada, ATR %, posición en el rango, precio, cambio 24 h, *score* de confluencia, flujo neto on-chain, presión on-chain, VaR y CVaR de la cartera, concentración y exposición.
- Notificaciones: *feed* en la app (`notifications.py`, `NotificationBell`), WebSocket (`NotificationConsumer`), Web Push (VAPID, `PushSubscription`, `web_push.py`), email (SendGrid) y digests diarios de mercado y de riesgo.

**Estado.** Bien diseñado: el disparo por flanco evita la avalancha de avisos repetidos. Faltan Telegram y *webhooks*.

**Al llevarlo a Finances.** Fase G8. `domain/alerts.py` (regla, condición, flanco, cooldown) + registro de métricas abierto a cualquier activo (añadir *drawdown* de cartera, desviación de pesos objetivo para avisar de rebalanceo, frescura de datos). Canales tras un puerto `Notifier`: en la app, email, Web Push, Telegram y *webhook* firmado con HMAC. El plan maestro prevé SSE para el tiempo real; vale para notificaciones, pero no para orderflow (§10).

### 4.15 Usuarios, autenticación y administración

**Qué hace.** Registro, verificación de email con token HMAC, recuperación y cambio de contraseña, cambio de email con confirmación, borrado de cuenta, 2FA TOTP con QR y códigos de recuperación, JWT con *refresh* y *blacklist*, panel de administración (usuarios, reenvío de verificación, sincronización de mercado), `AdminDashboardPage`.

**Estado.** Completo. Guarda los JWT en `localStorage`, una decisión documentada en su `SECURITY.md` que Finances no hereda.

**Al llevarlo a Finances.** **Dejar.** Finances ya decidió algo mejor (F7): Better Auth con *passkeys* y TOTP obligatorio, sesiones en cookies `HttpOnly`, verificación JWKS en la API y *Personal Access Tokens* con *scopes* para notebooks. El registro público queda desactivado (personal) y se activa con una bandera en G12.

### 4.16 Tiempo real

**Qué hace.** `PriceConsumer` (`/ws/prices/`, `usePriceStream`) y `NotificationConsumer` (`/ws/notifications/`) sobre Channels con Redis; `broadcast.py`.

**Al llevarlo a Finances.** SSE para notificaciones y precios agregados (más sencillo, pasa por cualquier proxy). WebSocket solo si llega el orderflow en vivo (G11). Decisión abierta (§10).

### 4.17 Frontend y experiencia de uso

**Qué hace.** 25 páginas: *landing*, *login*, registro, verificación, recuperación, 2FA, *dashboard* con disposición configurable (`useDashboardLayout`), mercado (*treemap* 2D y universo 3D, régimen, correlaciones, lead-lag, ventana de ejecución, *ticker*), detalle de activo, análisis técnico, generador, dosier de estrategia, *blockchain*, dosier de dirección, cartera, *trading*, noticias, alertas, ajustes (con salud de datos), administración, **academia** (`LearnPage`: lecciones, fichas de cadenas y grafo de *blockchains* 2D/3D), **metodología**. Paleta de comandos, *tour* de bienvenida, temas, i18n ES/EN, PWA (`manifest.webmanifest`, `sw.js`), modo de movimiento reducido, conmutador 2D/3D en cada visualización con *fallback* si no hay WebGL.

**Estado.** Rica y cuidada. Peso: three.js y `@react-three/*` para visualizaciones que casi siempre tienen una versión 2D equivalente.

**Al llevarlo a Finances.**
- **Reescribir** sobre Next.js + ECharts + el sistema de diseño de Finances (`theme/tokens.ts`, paleta validada, «—» en vez de NaN, tabla junto a cada gráfico). La paleta de comandos ya existe en Finances (`cmdk`).
- **Gráfico de velas:** el plan maestro prevé Lightweight Charts, pero la web actual solo usa ECharts. CryptoWorld usa KLineChart por sus herramientas de dibujo e indicadores personalizados. Decisión abierta (§10).
- Las visualizaciones 3D no se portan salvo que alguna demuestre que ayuda a decidir; la versión 2D de cada una sí.
- Academia y *tour* van a G12 (SaaS). La página de metodología se porta pronto (ver 4.18).

### 4.18 Metodología como código

**Qué hace.** `methodology.py` (513) mantiene, junto al código, qué significa cada cifra propia, cómo se calcula y dónde deja de valer; `/api/methodology/` y `MethodologyPage` lo publican.

**Al llevarlo a Finances.** **Portar la idea pronto** (G3): cada servicio que produce una cifra propia declara su nota de metodología (en `reporting/i18n.py`, bilingüe) y un test exige que exista, como ya se hace con la matriz de trazabilidad de los módulos. Encaja con los diagnósticos de fiabilidad que ya genera `report()`.

**Hecho en G3** ([ADR-0057](../adr/0057-methodology-as-code.md)): las notas viven en `reporting/methodology.py` con sus textos bilingües (no en `i18n.py`), y el test recorre las respuestas de la API en vez de los servicios. Las cifras de la propia instalación (pruebas reales, campeona, curva del azar) esperan al registro de G4. El veredicto de robustez publica también cómo se calibraron sus pesos y umbrales ([ADR-0058](../adr/0058-calibrated-verdict.md)): su nota, su página y `GET /api/v1/methodology/calibration`.

### 4.19 Plataforma: CI, despliegue y observabilidad

**Qué hace.** GitHub Actions (`ci.yml`) con `pip-audit --strict`, `npm audit`, ruff, eslint, Vitest, cobertura 75 %, `makemigrations --check`, `check --deploy`. Docker Compose de desarrollo y producción, Nginx, Railway (roles `web`, `worker`, `beat` por `SERVICE_ROLE`) y Vercel.

**Estado.** La CI reúne auditoría de dependencias, *linters*, tests y comprobaciones de despliegue. Las vistas, las tareas y los modelos viven en ficheros muy grandes, y no hay monitorización de errores ni de rendimiento.

**Al llevarlo a Finances.** Nada de esto se porta: Finances ya tiene una CI mejor (matriz 3.13/3.14, `mypy --strict`, `import-linter`, *pre-commit* completo, build de documentación, contrato OpenAPI, Playwright). Sí hay que añadirle lo que la integración exige: Postgres en CI (F6), observabilidad (OpenTelemetry + Sentry, F14) **antes** de cualquier proceso 24/7 (`apps/trader`, `apps/collector`), y el test nocturno de mundos nulos.

**Mientras CryptoWorld siga desplegado** (lo estará durante la migración), su mantenimiento de seguridad se lleva en su propio repositorio y no forma parte de este plan.

---

## 5. Inventario de Finances (InvestingLab)

Finances está organizado por **capas**, no por funcionalidades. Las dependencias apuntan siempre hacia dentro y `import-linter` lo verifica: `toolkit → modules → services | adapters → reporting | ports → domain → analytics`.

### 5.1 `analytics/` — núcleo numérico puro (~1.700 líneas)

**Qué hay.** `returns` (simples, logarítmicos, acumulados), `descriptive` (momentos, anualización, CAGR, Jarque-Bera), `drawdown` (serie, máximo, episodios), `risk` (Sharpe con error estándar, Sortino, Calmar, VaR y CVaR histórico/normal/Cornish-Fisher, beta, Herfindahl, número efectivo de activos), `covariance` (muestral, Ledoit-Wolf, reparación PSD), `portfolio` (trayectoria rebalanceada, contribuciones de Euler), `montecarlo` (Cholesky, normal y t multivariantes, *bootstrap* estacionario, valores rebalanceados, *drawdown* por trayectoria), `optimization` (mínima varianza, rentabilidad objetivo, máximo Sharpe, frontera, inversa de la volatilidad, presupuesto de riesgo, HRP, rentabilidades implícitas, Black-Litterman), `quality` (*z-score* robusto, saltos tipo *split*, rachas congeladas, violaciones OHLC, sesiones que faltan o sobran).

**Qué le falta para estar al nivel de CryptoWorld.** Todo lo de §4.2 a §4.9: indicadores técnicos, patrones, backtest, validación anti-sobreajuste (purga, CPCV, DSR, PBO, PSR, MinTRL, BH), volatilidad (HAR), conformal, estudio de eventos, estacionalidad, rupturas estructurales, lead-lag, régimen, factores, carry, impacto de mercado.

### 5.2 `domain/` — objetos inmutables y validados (~4.900 líneas)

**Qué hay.** `instruments` (`Instrument`, `AssetClass` con nueve clases incluida `CRYPTO`, `Exchange`, identificadores), `money` (`Currency` ISO, unidades menores), `time` (`Frequency` 1m-1y, `MarketSchedule`, base de anualización), `series` (`PriceSeries`, `ReturnSeries`, `SeriesStats`, `resample`), `panel` (`AlignedPanel` con máscara de observado y antigüedad, correlación), `portfolio` (`Portfolio`, `Holding`, pesos, `RebalancePolicy`, métricas, `weight_problems()`), `economic` (bitemporal), `fx`, `rates`, `metrics`, `quality`, `simulation`, `optimization`, `planning`, `errors`.

**Qué le falta.** Tipos para todo lo que tiene estado o no es un precio: `FlowSeries` (delta, CVD), `RateSeries` (funding), `Universe` PIT, `IndicatorSet`, `PatternEvents`, `Strategy`/`StrategySpec`, `BacktestConfig`/`BacktestResult`/`Trade`/`CostModel`, `ExperimentRun`/`Trial`, `Ledger`/`Transaction`/`Lot`, `Order`/`Fill`/`Position`/`RiskPolicy`, `AlertRule`, entidades on-chain.

### 5.3 `ports/` — contratos (~460 líneas)

**Qué hay.** `MarketDataProvider`, `EconomicDataProvider`, `ProviderCapabilities` (conjuntos de datos, clases de activo, frecuencias, histórico máximo, clave, cuotas, identificadores que sirve), `BarsRequest`, `EconomicRequest` con `VintageMode`, `SeriesStore`, `TradingCalendar`, jerarquía de errores de proveedor.

**Qué le falta.** `Dataset` nuevos (funding, OI, libro, L/S, opciones), y puertos nuevos: `ReferenceDataProvider`, `SentimentProvider`, `NewsProvider`, `OnChainDataProvider`, `OptionsDataProvider`, `ExecutionVenue`, repositorios (`PortfolioRepository` ya previsto, más `LedgerRepository`, `StrategyRepository`, `ExperimentRepository`, `PaperAccountRepository`, `OrderRepository`, `AlertRepository`), `Notifier`, `JobQueue`, `Clock` (previsto).

### 5.4 `services/` — casos de uso (~900 líneas)

**Qué hay.** `market_data` (caché primero, enrutado por capacidades, *fallback*, descarga concurrente con `BatchResult`, detección de revisiones), `registry` de proveedores, `fx` (conversión *as-of*), `risk_free` (tipo libre de riesgo PIT por divisa), `quality`.

**Qué le falta.** Servicios de backtest, investigación (Laboratorio), seguimiento de predicciones, carteras persistidas, *paper*, OMS, alertas, notificaciones, on-chain, noticias.

### 5.5 `adapters/` — infraestructura (~2.200 líneas)

**Qué hay.** Cliente HTTP (httpx + reintentos + límites de llamadas + redirecciones en el mismo origen + higiene de errores), proveedores Yahoo (`chart`, sedes, peniques → libras, sesión en curso excluida), BCE (tipos de referencia, €STR, calendario TARGET) y ficheros locales (CSV/Parquet + `instruments.toml`), almacén Parquet + DuckDB con caché incremental y memoria acotada, calendarios de `exchange_calendars`, importador de ficheros con Pydantic.

**Qué le falta.** ccxt (lectura de mercado y, aparte, ejecución), CoinGecko, Deribit, alternative.me, CryptoCompare, Blockscout, Blockchair, Blockchain.com, data.binance.vision (volcados históricos), y la persistencia relacional (SQLAlchemy) que hoy no existe.

### 5.6 `reporting/` (~3.900 líneas)

**Qué hay.** `report()` en Markdown bilingüe con diagnósticos que explican la fiabilidad de las cifras, `plots_report()` con matplotlib, informes de serie, cartera, simulación, optimización y planificación, `i18n.py` con pares (es, en) y formateo de cifras.

**Qué le falta.** Informes de backtest (el veredicto ROBUSTA/FRÁGIL/SOBREAJUSTADA de `backtest_report.py` encaja aquí, en bilingüe), dosier de estrategia, informe de *paper*, de riesgo del libro y de carry, y las notas de metodología.

### 5.7 `modules/` + `toolkit.py`

**Qué hay.** Registro de módulos del máster con `ModuleInfo`, requisitos redactados por vosotros y matriz de trazabilidad generada (`just traceability`); `b1_toolkit`. `Toolkit` es la fachada pública síncrona y asíncrona y el *composition root* para notebooks.

**Qué le falta.** Los módulos de CryptoWorld no son bloques del máster. Propuesta en §6.2.

### 5.8 `apps/api` — FastAPI sin estado (~2.400 líneas, 15 rutas)

**Qué hay.** `/health/live|ready`, `/api/v1/providers`, `/modules`, `/modules/{slug}`, `/market/bars`, `/market/compare`, `/market/quality`, `/rates/risk-free`, `/portfolios/validate`, `/portfolios/analytics`, `/portfolios/report`, `/simulations`, `/optimizations`, `/plans`. RFC 9457 con `type` documentado, `X-Request-ID`, CORS, límites, contrato OpenAPI versionado que regenera los tipos de la web y que la CI exige.

**Qué le falta.** Persistencia, auth, trabajos asíncronos (los backtests y el Laboratorio no caben en una petición síncrona), y todos los routers de las fases G1-G11.

### 5.9 `apps/web` — Next.js 16 (~6.900 líneas, 7 pantallas)

**Qué hay.** Visión general, mercados (explorador con velas, calidad, comparación), cartera (constructor con validación en vivo y análisis), Monte Carlo, optimización con frontera, planificación, módulos del máster. ES/EN, tema oscuro y claro, cliente tipado desde OpenAPI, Vitest y Playwright con datos sintéticos.

**Qué le falta.** Comparado con las 25 páginas de CryptoWorld: ficha de activo, análisis técnico, Laboratorio, dosier de estrategia, *paper*/*trading*, cripto (derivados, carry, on-chain), alertas y notificaciones, noticias, metodología, ajustes con seguridad y salud de datos.

### 5.10 Calidad y documentación

**Qué hay.** 28 ADR, guías (Toolkit, fuentes, API, web, optimización, planificación), arquitectura (capas, dominio, ingesta, informes, simulación, flujo), referencia generada, notebooks que un test ejecuta de principio a fin, casetes de proveedores, contrato común de proveedores, `detect-secrets`, *Conventional Commits* validados por *hook*.

**Esto es lo que no se negocia al portar.** Todo lo que venga de CryptoWorld entra con tipos completos, docstrings, tests de propiedades donde haya invariantes, casetes para cada proveedor nuevo, ADR para cada decisión y su entrada en `CLAUDE.md` si cambia una convención.

---

## 6. Arquitectura destino en Finances

### 6.1 Dónde va cada cosa, por capa

```
packages/investinglab/src/investinglab/
  analytics/
    technical/        indicadores vectorizados (sustituye a `ta`)                 ← §4.2
    patterns/         sucesos de acción del precio (FVG, OB, barridas, CRT, ORB…) ← §4.2
    structure.py      pivotes, S/R, divergencias                                 ← §4.2
    backtest/         motor: señales → operaciones → equity, costes, carry, cortos ← §4.7
    validation/       purged_cv, cpcv, deflated_sharpe, pbo, psr_mintrl, wilson,
                      benjamini_hochberg, mcnemar, null_worlds, power           ← §4.7, §4.8 bis
    volatility/       realized, har, diebold_mariano, fragility (HAR-X)          ← §4.5
    conformal.py                                                                 ← §4.5
    events.py         estudio de eventos con controles emparejados                ← §4.4
    seasonality.py    rejilla de calendario con nulo por permutación              ← §4.4
    structural_break.py, lead_lag.py, regime.py                                  ← §4.4
    factors.py        regresión con Newey-West; factores cripto y Fama-French     ← §4.7
    carry.py          funding / préstamo / roll como coste o rendimiento          ← §4.6
    impact.py         impacto de mercado y capacidad                              ← §4.7
    labeling.py       triple barrera, meta-etiquetado                             ← §4.8
    search/           gramática de estrategias, compilador, GA, NSGA-II           ← §4.8
    (ya existen: returns, descriptive, drawdown, risk, covariance, portfolio,
     montecarlo, optimization, quality)
  domain/
    flow.py, rates_series.py (funding), universe.py, indicators.py
    strategy.py       StrategySpec validado, hash de definición
    backtest.py       BacktestConfig, CostModel, BacktestResult, Trade, veredicto
    research.py       ExperimentRun, Trial, Preset con su tasa de falsos positivos medida
    ledger.py         Ledger, Transaction, Lot, Holding (cantidades)
    trading/          Order (máquina de estados), Fill, Position, RiskPolicy, KillSwitch (Decimal)
    alerts.py         AlertRule, Condition, flanco, cooldown
    onchain.py        Address, Transfer, FlowTree, RiskScore (G9)
  ports/
    market_data.py    + Dataset.FUNDING/OPEN_INTEREST/ORDER_BOOK/LONG_SHORT/OPTIONS
    reference.py, sentiment.py, news.py, onchain.py, options.py
    execution.py      ExecutionVenue
    repositories.py   Ledger/Strategy/Experiment/Paper/Order/Alert repositories
    notifier.py, jobs.py, clock.py
  services/
    research.py, backtest.py, predictions.py, ledger.py, paper.py, oms.py,
    alerts.py, notifications.py, carry.py, fragility.py, onchain.py, news.py
  adapters/providers/
    ccxt/, coingecko/, deribit/, alternative_me/, cryptocompare/,
    blockscout/, blockchair/, blockchain_com/, binance_vision/
  reporting/
    backtest_report.py, strategy_dossier.py, ledger_report.py, carry_report.py,
    methodology.py (notas bilingües, con test que exige que existan)
apps/
  api/        + persistence/ (SQLAlchemy 2 async + Alembic), security/ (JWKS, PAT),
              routers v1: assets, technical, research, backtests, ledger, paper,
              trading (solo lectura e intenciones), alerts, crypto, onchain, news, methodology
  worker/     jobs: refrescos, backtests largos, Laboratorio, resolución de predicciones,
              evaluación de alertas, digests, reconciliación nocturna, mundos nulos   (F13)
  trader/     NUEVO · proceso de ejecución propia: consume intenciones, OMS, outbox,
              reconciliador, kill-switch. Solo existe si INVESTINGLAB_LIVE_TRADING=true
  collector/  NUEVO · WebSockets de exchanges para orderflow (G11)
  web/        + pantallas de §5.9
```

Dos reglas para que esto no rompa la arquitectura actual:

1. **`analytics/` sigue sin conocer el dominio.** El motor de backtest recibe arrays de señales, precios y costes; `domain/backtest.py` es quien lo envuelve con `PriceSeries`, `Instrument` y calendario. Es la misma división que ya existe entre `analytics/montecarlo.py` y `domain/simulation.py`.
2. **Nada de Django ni de SQLAlchemy en el núcleo.** Los repositorios son `Protocol` en `ports/` y se implementan en `apps/api/persistence/`. El paper y el OMS se pueden probar con repositorios en memoria (`tests/support/fakes.py` ya sigue ese patrón).

### 6.2 Módulos del máster y módulos de producto

El registro de `modules/` hoy significa «bloque del máster». Lo que viene de CryptoWorld son funcionalidades de producto, no bloques. Propongo (a confirmar en un ADR):

- Mantener `modules/` para el máster, con su trazabilidad.
- Registrar las funcionalidades de producto en un **registro de capacidades** (`capabilities/` o una sección del mismo registro con `kind = "product"`), con el mismo mecanismo: requisito redactado → código → tests → matriz. La matriz de paridad con CryptoWorld (§9) se genera de ahí.
- Cuando un bloque del máster cubra lo mismo que una pieza portada (por ejemplo, el bloque de *backtesting* o el de ML), el bloque **usa** el núcleo y su matriz enlaza a los mismos tests, sin duplicar código.

### 6.3 Por qué `apps/trader` es un proceso aparte

- **Aislamiento de fallos:** si la API o la web caen, no se envía ninguna orden por accidente, y si el *trader* cae, la web sigue sirviendo análisis.
- **Superficie de claves mínima:** solo el *trader* descifra las claves del *exchange*.
- **Desactivado en código para SaaS:** en el modo multiusuario, `apps/trader` simplemente no se despliega y la API no tiene ruta que envíe órdenes (solo registra intenciones de *paper*). La frontera regulatoria se ve en el árbol de carpetas.
- **Un solo escritor:** igual que el *collector* de orderflow, el *trader* corre con un bloqueo de instancia única para que nunca haya dos procesos enviando órdenes de la misma cuenta.

### 6.4 Persistencia y almacén

- **PostgreSQL** (F6) para todo lo transaccional: usuarios, carteras y libro, estrategias, experimentos, *paper*, órdenes, alertas, notificaciones.
- **Parquet + DuckDB** (ya existe, ADR-0011) para series: velas, flujo por vela, funding, OI, métricas on-chain, *footprint* agregado. La auditoría de orderflow proponía guardar el *footprint* en `ArrayField` de Postgres; en Finances encaja mejor como Parquet particionado por `dataset/provider/symbol/year`, que es justo lo que DuckDB lee rápido.
- **Registros *append-only*** (experimentos, ejecución, auditoría de seguridad): tabla sin `UPDATE` ni `DELETE` para el rol de la aplicación, con `hash` encadenado. Es la base de la reproducibilidad del Laboratorio y del rastro WORM del OMS.
- **Multiusuario desde el primer modelo (D3):** toda tabla de usuario lleva `owner_id`, todas las consultas pasan por un filtro de propietario y los tests lo comprueban. Es barato al principio y carísimo de añadir después.

---

## 7. Mapa de correspondencia módulo a módulo

**Acción:** Portar · Generalizar · Reescribir · Sustituir (Finances ya lo tiene mejor) · Dejar.
**Prioridad:** P1 imprescindible para tener el mismo nivel, P2 importante, P3 opcional.

| # | Módulo de CryptoWorld | Ficheros principales | Destino en Finances | Acción | Fase | Prio |
|---|---|---|---|---|---|---|
| 1 | Clientes de exchange (lectura) | `binance_client`, `kucoin_client`, `ohlcv_fetcher` | `adapters/providers/ccxt/` | Reescribir (ccxt) | G1 | P1 |
| 2 | Catálogo y capitalización | `coingecko_client`, `get_assets`, `get_market_overview` | `ports/reference.py` + `adapters/providers/coingecko/` | Portar | G1 | P2 |
| 3 | Almacén de velas | `OhlcvCandle`, `ohlcv_store`, `backfill_ohlcv` | `adapters/storage/parquet.py` (ya existe) | Sustituir | — | — |
| 4 | Flujo por vela (delta, CVD) | columnas de flujo que `ohlcv_fetcher` descarta | `domain/flow.py` + ccxt/Binance | Nuevo | G1 | P1 |
| 5 | Calidad de datos | `data_quality`, `ohlcv_health` | `services/quality.py` | Sustituir (+ reconciliación entre fuentes) | G1 | P2 |
| 6 | Universo *point-in-time* | `universe`, `sync_asset_lifecycle` | `domain/universe.py` | Generalizar | G1 | P1 |
| 7 | Divisas | `get_fx_rates` | `services/fx.py` (BCE, *as-of*) | Sustituir | — | — |
| 8 | Indicadores y panel de señales | `technical_analysis_service` | `analytics/technical/` | Generalizar (sin `ta`) | G2 | P1 |
| 9 | Patrones de velas y acción del precio | `price_patterns`, `detect_candle_patterns` | `analytics/patterns/` | Generalizar (sesión del calendario) | G2 | P1 |
| 10 | Estructura de precio, MTF, Fibonacci | `price_structure`, `get_mtf_confluence` | `analytics/structure.py` | Portar | G2 | P2 |
| 11 | Confluence Card y fusión | `confluence_service`, `confluence_fusion` | Ficha de activo con pilares por clase | Generalizar | G2 (+G0) | P2 |
| 12 | Terminal cuant | `quant_metrics` | `domain` + `analytics/risk` | Generalizar | G2 | P2 |
| 13 | Régimen, lead-lag | `regime`, `market_regime`, `lead_lag` | `analytics/regime.py`, `lead_lag.py` | Portar | G5 | P2 |
| 14 | Mapa de correlaciones | `correlation_heatmap` | `domain/panel.py` + capa de incertidumbre | Sustituir + portar mejoras | G5 | P2 |
| 15 | Rupturas estructurales | `structural_break`, `correlation_watch` | `analytics/structural_break.py` | Portar + exponer | G5 | P2 |
| 16 | Estacionalidad | `seasonality` | `analytics/seasonality.py` | Generalizar + exponer | G5 | P3 |
| 17 | Calendario y estudio de eventos | `economic_calendar`, `event_study` | `analytics/events.py` + macro PIT | Generalizar + exponer | G5 | P2 |
| 18 | HAR y potencia | `volatility_forecast` | `analytics/volatility/` | Portar | G5 | P1 |
| 19 | Índice de Fragilidad | (no existe; datos sí) | `services/fragility.py` | Nuevo | G5 | P1 |
| 20 | Opciones | `option_moments`, `deribit_client` | `ports/options.py` + Deribit | Portar | G5 | P3 |
| 21 | Conformal | `conformal` | `analytics/conformal.py` | Portar | G4 | P2 |
| 22 | Derivados (funding, basis, OI) | `derivatives_metrics`, `funding_store`, `derivatives_store` | nuevos `Dataset` + `RateSeries` | Generalizar (multi-*venue*) | G1 | P1 |
| 23 | Carry | `carry`, `carry_test`, `funding` | `analytics/carry.py` + Mesa de carry | Generalizar + exponer | G5 | P1 |
| 24 | Motor de backtest | `backtest_execution`, `backtest_metrics` | `analytics/backtest/` + `domain/backtest.py` | Generalizar (costes, calendario, dividendos) | G3 | P1 |
| 25 | Sesgos y robustez | `backtest_bias`, `backtest_robustness`, `backtest_report` | `analytics/validation/` + `reporting/backtest_report.py` | Portar | G3 | P1 |
| 26 | Validación cruzada purgada, CPCV | `purged_cv`, `backtest_robustness` | `analytics/validation/` | Portar | G3 | P1 |
| 27 | Significancia | `significance` | fundir en `analytics/risk.py` + `validation/` | Portar sin duplicar | G3 | P1 |
| 28 | Impacto y capacidad | `market_impact` | `analytics/impact.py` | Generalizar (divisa) | G3 | P2 |
| 29 | Factores | `crypto_factors`, `factor_study` | `analytics/factors.py` | Generalizar (+ Fama-French) | G3 | P2 |
| 30 | Gramática de estrategias | `strategy_spec` | `analytics/search/` + `domain/strategy.py` | Portar | G4 | P1 |
| 31 | GA y NSGA-II | `strategy_generator`, `strategy_nsga` | `analytics/search/` | Portar | G4 | P1 |
| 32 | Evaluación y *gating* | `strategy_evaluation`, `generation_power` | `services/research.py` | Reescribir (más pequeño, N del registro) | G4 | P1 |
| 33 | Búsqueda en dos fases | `block_sampling` | — | Dejar (comprobación negativa) | — | — |
| 34 | Triple barrera, meta-modelo | `labeling`, `meta_model`, `meta_sizing` | `analytics/labeling.py` | Portar | G4 | P2 |
| 35 | Retests, SPP, incubación | `strategy_evaluation`, `incubation` | `services/research.py` | Portar | G4 | P1 |
| 36 | Registro de experimentos | `StrategyExperimentRun` | `domain/research.py` + tabla *append-only* | Reescribir | G0/G4 | P1 |
| 37 | Mundos nulos | `nullexp.py` (fuera del repo) | `analytics/validation/null_worlds.py` + CI | Nuevo | G3 | P1 |
| 38 | Cartera de estrategias | `strategy_portfolio`, `hrp`, `portfolio_analysis` | `analytics/optimization.py` (HRP ya existe) | Sustituir HRP + portar el resto | G4 | P2 |
| 39 | Reoptimización nocturna, monitorización | `reoptimize_strategies`, `monitor_strategies` | `apps/worker` | Portar (acumula N) | G4 | P2 |
| 40 | Predicción ML | `predict_price_direction`, `track_predictions` | Laboratorio (`investinglab[ml]`) | Portar + baseline + *champion-challenger* | G4 | P2 |
| 41 | Exógenas y MDA | `exogenous_features`, `feature_importance`, `feature_study` | Laboratorio + macro PIT | Generalizar | G4 | P2 |
| 42 | `edge_test` | `edge_test` | `analytics/validation/power.py` | Portar + exponer | G3 | P1 |
| 43 | Posiciones y operaciones | `Position`, `TradeHistory`, `*_position`, `add_trade` | `domain/ledger.py` | Reescribir (libro con lotes y divisas) | G6 | P1 |
| 44 | Riesgo del libro | `portfolio_risk`, `risk_attribution` | `domain/portfolio.py` (riesgo ya existe) | Sustituir + portar estrés y factor | G6 | P1 |
| 45 | Exportación | `export_reports` | `reporting/` (MD, CSV; PDF previsto) | Portar | G6 | P3 |
| 46 | Paper trading | `paper_trading` | `services/paper.py` | Reescribir (simulador común con backtest) | G7 | P1 |
| 47 | OMS y ejecución real | `ccxt_broker`, `broker_trading`, `LiveRiskPolicy` | `domain/trading/` + `apps/trader` | Reescribir (outbox, `Decimal`) | G7 | P1 |
| 48 | Puerta del dinero real | `paper_trading` (1.346) | `services/oms.py` | Portar | G7 | P1 |
| 49 | TCA, auditoría, coste y ventana de ejecución | `tca`, `execution_audit`, `execution_cost`, `execution_window` | `analytics/impact.py` + `services/oms.py` | Portar | G7 | P2 |
| 50 | Cifrado de claves | `security/crypto.py` (`MultiFernet`) | `apps/trader` + gestor de secretos | Portar | G7 | P1 |
| 51 | Alertas de precio y cuant | `manage_alerts`, `quant_alert_rules`, `evaluate_quant_alerts` | `domain/alerts.py` + `apps/worker` | Generalizar | G8 | P1 |
| 52 | Notificaciones y digests | `notifications`, `web_push`, `send_*_digest` | `ports/notifier.py` + canales | Portar (+ Telegram, *webhooks*) | G8 | P2 |
| 53 | Tiempo real | `ws/consumers` | SSE (F13) | Reescribir | G8 | P2 |
| 54 | On-chain y forense | 12 casos de uso, 6 servicios, 3 clientes | `ports/onchain.py` + sección Cripto | Portar | G9 | P3 |
| 55 | Noticias | `get_news_feed`, `news_geography` | `ports/news.py` | Portar | G10 | P3 |
| 56 | Auth y usuarios | rutas `auth/*`, 2FA y códigos de recuperación | Better Auth + JWKS (F7) | Sustituir | G0 | P1 |
| 57 | Administración | `admin_views`, `AdminDashboardPage` | Panel mínimo (proveedores, jobs, cuotas) | Reescribir | G0 | P3 |
| 58 | Metodología | `methodology`, `MethodologyPage` | `reporting/methodology.py` + `/methodology` | Portar | G3 | P1 |
| 59 | Landing SEO | `interfaces/web/views.py` | Next.js SSR | Reescribir | G12 | P3 |
| 60 | Academia, *tour*, PWA, push | `LearnPage`, `OnboardingTour`, `sw.js` | web | Portar | G12 | P3 |
| 61 | Visualizaciones 3D | `viz3d/`, `*3D.tsx` | — | Dejar (salvo prueba de utilidad) | — | — |
| 62 | Orderflow | (apenas existe) | `apps/collector` + `analytics/orderflow/` | Nuevo | G11 | P2 |

---

## 8. Plan por fases para elevar Finances

Las fases G0-G13 sustituyen a la fase F12 del plan maestro y se apoyan en F6, F7, F10, F13 y F14, que ya estaban previstas. Cada fase va en su rama `feat/*` desde `development`, con *Conventional Commits* en inglés, ADR en el mismo PR, `just check` en verde y el resumen de cierre (hecho, pendiente, deuda) que exige `CLAUDE.md`.

**Esfuerzo:** semanas a 25-30 h/semana. Son estimaciones mías a partir del tamaño del código de origen, no mediciones.

| Fase | Contenido | Semanas | Acumulado |
|---|---|---|---|
| G0 | Plataforma con estado (F6 + F7 + F13 + F10) | 4-6 | 4-6 |
| G1 | Datos cripto y derivados | 2-3 | 6-9 |
| G2 | Análisis técnico multiactivo y ficha de activo | 2-3 | 8-12 |
| G3 | Backtest, validación, mundos nulos y metodología | 3-4 | 11-16 |
| G4 | Laboratorio de estrategias (generador + ML mejorados) | 4-6 | 15-22 |
| G5 | Volatilidad, fragilidad, carry y relaciones entre activos | 3-4 | 18-26 |
| G6 | Libro de operaciones y riesgo del usuario | 3-4 | 21-30 |
| G7 | Paper trading y ejecución propia | 3-4 | 24-34 |
| G8 | Alertas, notificaciones y tiempo real | 2 | **26-36: mismo nivel funcional que CryptoWorld en lo esencial** |
| G9 | On-chain y forense | 3 | 29-39 |
| G10 | Noticias y sentimiento | 1 | 30-40 |
| G11 | Orderflow | 7-10 | 37-50 |
| G12 | Preparado para SaaS | 3-5 | 40-55 |
| G13 | Retirada de CryptoWorld | 1 | 41-56 |

Es decir: **unos 6-8 meses hasta la paridad en lo esencial (G0-G8)** y unos 10-13 meses con todo. G9-G12 son P2-P3 y se pueden reordenar o recortar sin afectar al resto. Si el máster introduce un bloque que cubra algo de esto (*backtesting*, ML), conviene hacer coincidir la fase con el bloque para que el módulo del máster use el núcleo en lugar de duplicarlo.

**Orden acordado (D6, 11-nov-2026).** G0 se reparte en tres partes y se intercala con las fases que no dependen de toda ella, sin saltarse ningún requisito:

| Paso | Contenido | Por qué ahí |
|---|---|---|
| G0a | Persistencia (F6): PostgreSQL, propietario en todas las tablas, registro *append-only*, carteras guardadas | Base de todo lo que tiene estado |
| G1, G2 | Datos cripto y derivados; análisis técnico y ficha de activo | No necesitan cola de trabajos ni usuario |
| G0b | Trabajos en segundo plano (F13) y observabilidad mínima | Los backtests y el Laboratorio no caben en una petición |
| G3, G4, G5 | Backtest y validación; Laboratorio; volatilidad, fragilidad, carry y relaciones entre activos | Usan la cola y el registro de experimentos |
| G0c | Acceso con usuario (F7) y contenedores (F10) | Antes de guardar el libro de operaciones de nadie |
| G6-G13 | Libro y riesgo, cuentas bancarias y patrimonio neto (G6b), *paper* y ejecución propia, alertas, on-chain, noticias, orderflow, SaaS y retirada | Igual que en la tabla anterior |

### G0 — Plataforma con estado

**Por qué primero:** sin base de datos, sin usuario y sin cola de trabajos no se puede portar nada de lo que tiene estado (más de la mitad de §7).

**Contenido.**
- F6: PostgreSQL + SQLAlchemy 2 asíncrono + Alembic en `apps/api/persistence/`; repositorios como `Protocol` en `ports/`; `owner_id` en todas las tablas de usuario con un filtro obligatorio y tests que lo prueban; Postgres como servicio en la CI; carteras persistidas (`PortfolioRepository`) como primer caso.
- Tabla *append-only* genérica con *hash* encadenado (experimentos, ejecución, auditoría de seguridad), y un test que verifica que la aplicación no puede hacer `UPDATE` ni `DELETE` sobre ella.
- F7: Better Auth (contraseña, *passkeys*, TOTP obligatorio, códigos de recuperación), sesiones en cookie `HttpOnly`, verificación JWKS en la API detrás de `TokenVerifier`, PATs con *scopes*, *rate limiting*, cabeceras de seguridad. Registro público desactivado; primer usuario por CLI.
- F13: `apps/worker` con la cola elegida en el ADR (§10.2), trabajos con id, estado, progreso y resultado, y endpoints `202 + Location` para trabajos largos (el patrón que ya usa CryptoWorld para el generador y los backtests robustos).
- F10: Dockerfiles multi-etapa sin root y Compose (api, web, worker, postgres).
- Observabilidad mínima (adelantar parte de F14): Sentry u OpenTelemetry en API y *worker*, y un *heartbeat* de frescura por fuente de datos. Es requisito de cualquier proceso 24/7 posterior.

**Terminado cuando:** una cartera se guarda, se lista y se borra con usuario autenticado; un trabajo largo se lanza, se consulta y termina; Playwright cubre *login* con TOTP; la CI levanta Postgres y pasa.

**Avance (23-11-2026, G0b, trabajos en segundo plano):** Procrastinate sobre el mismo PostgreSQL
([ADR-0046](../adr/0046-background-jobs-on-postgresql.md)).

- **Qué hay.**
  - La tabla `jobs`, con propietario y RLS, y la cola, escritas en la misma transacción.
  - El proceso `investinglab-api worker` (`just worker`).
  - El patrón `202 + Location`, con progreso por etapa y cancelación.
  - Recuperación de los trabajos de un *worker* perdido y auditoría de cada resultado (su
    SHA-256).
  - El primer tipo, el Monte Carlo en segundo plano, hasta 200 000 trayectorias.
- **Criterio cumplido:** «un trabajo largo se lanza, se consulta y termina», con un *worker*
  real en la CI sobre Postgres.
- **Pendiente de G0b:** los trabajos en la web y el *worker* dentro de `just dev`, y la
  observabilidad mínima.

**Avance (23-11-2026, G0b, trabajos en la web):**

- **«Trabajos».** Una pantalla con cada trabajo, su etapa y su progreso, que se actualizan solos.
  Muestra el resultado al terminar, con la misma vista que la simulación síncrona; permite
  cancelar y borrar, y avisa si un trabajo lleva rato en cola sin *worker*.
- **Simulación en segundo plano.** «En segundo plano» envía hasta 200 000 trayectorias.
- **`just dev`.** Con base de datos, arranca también el *worker*.
- **Pruebas e2e.** El de la CI levanta un *worker* real y sigue una simulación de principio a
  fin.
- **Pendiente de G0b:** la observabilidad mínima.

**Avance (23-11-2026, G0b, latido de las fuentes):** ([ADR-0047](../adr/0047-source-heartbeat.md))

- **El canario.** Cada fuente remota declara un canario: una petición pequeña con la que se
  comprueba que responde y lo fresco que es su dato. Lo pide a la propia fuente, sin caché ni
  recurso a otra.
- **El *worker*** pregunta a todas a la vez al arrancar y cada cuarto de hora. Guarda en
  `source_heartbeats`, una tabla global:
  - si respondió y en cuánto;
  - el instante de su último dato;
  - el error;
  - desde cuándo falla.
- **La API.** `GET /api/v1/sources` da ese estado, y `/health/ready` cuenta los *workers* vivos.
- **La web.** La «Visión general» muestra el estado junto a cada fuente. «Trabajos» avisa al
  momento si no hay ningún *worker*.
- **Comprobación real:** las nueve fuentes respondieron, en entre 0,4 y 1,1 s.
- **Pendiente de G0b:** las trazas con OpenTelemetry en la API y el *worker*.

**Avance (23-11-2026, G0b, trazas):** OpenTelemetry, opcional y apagado por defecto
([ADR-0048](../adr/0048-tracing-with-opentelemetry.md)).

- **Qué se traza:**
  - cada petición, con su ruta y su `X-Request-ID`;
  - sus llamadas a los proveedores y a la base de datos;
  - cada trabajo, de la petición que lo envía (`send jobs`) a cada intento del *worker*
    (`process jobs`), en la misma traza;
  - cada comprobación de las fuentes.
- **Los logs** llevan el `trace_id` y el `span_id` de su *span*.
- **Nada sensible:** las credenciales de las URL y los valores de las consultas nunca llegan a
  una traza.
- **Dónde se ven:** en cualquier *backend* OTLP; en local, Jaeger con `just traces`.
- **G0b, terminado.** Sus dos criterios se cumplen:
  - un trabajo largo se lanza, se consulta y termina;
  - hay observabilidad mínima (el latido de cada fuente y trazas en la API y el *worker*).

### G1 — Datos cripto y derivados

**Contenido.**
- `adapters/providers/ccxt/`: velas (con paginación e histórico por *exchange*) para Binance, Bybit, OKX, Kraken y Coinbase; funding, OI, foto del libro y ratio L/S para los que tienen perpetuos (Binance, Bybit, OKX). Declara `ProviderCapabilities` (cripto, 1m-1mo) y entra en el contrato común de proveedores con casetes grabadas.
- Política de enrutado para cripto: ccxt (Binance) → ccxt (Kraken) → Yahoo (`BTC-USD`) como último recurso, configurable.
- `domain/flow.py` (`FlowSeries`: `quote_volume`, `num_trades`, `taker_buy_base`, `taker_buy_quote`, delta, CVD) alineado por índice con su `PriceSeries`. Es la F0 de orderflow: delta y CVD con historia desde 2017.
- `RateSeries` para funding por instrumento y *venue* (ADR).
- `domain/universe.py` (PIT) con fechas de alta y baja, aplicable a cualquier clase de activo.
- CoinGecko (metadatos, capitalización, dominancia) y alternative.me (Fear & Greed) tras sus puertos.
- `adapters/providers/binance_vision/` para volcados históricos (velas y, en G11, `aggTrades`).

**Terminado cuando:** `tk.series("BTC/USDT", venue="binance", frequency="1h")` devuelve una `PriceSeries` validada con su `FlowSeries`; el funding de BTC en tres *venues* sale alineado; los tests de contrato pasan para ccxt sin red.

**Avance (17-11-2026, funding de Binance):** el funding de los perpetuos de Binance sale de sus
volcados públicos verificados con su SHA-256 ([ADR-0041](../adr/0041-binance-funding-from-public-dumps.md)),
con toda su historia; sin `venue`, se pide primero a OKX (al día) y después a Binance. Dos
*venues* alineados en las mismas horas. Pendiente: *open interest* y ratios largo/corto, el tercer
*venue* y la caché en disco de los ficheros mensuales.

**Avance (17-11-2026, posicionamiento):** interés abierto y ratios largo/corto como conjunto de
datos propio, con un vocabulario común que cada *venue* rellena con lo que publica
([ADR-0042](../adr/0042-positioning-as-a-dataset.md)): Binance (volcados diarios cada 5 minutos
desde 2021) y OKX (al día). `tk.positioning`, `tk.venues` para descubrir quién sirve cada dato, un
contrato por conjunto de datos y la guía [Añadir una fuente de datos](../guide/adding-a-source.md).
Pendiente: API y pantalla, foto del libro, el tercer *venue* y el pilar de derivados con el OI.

**Avance (17-11-2026, posicionamiento en la API y la web):** `GET /api/v1/market/positioning` y
`GET /api/v1/market/venues`; en mercados, la tarjeta de posicionamiento del perpetuo (interés
abierto y ratios con sus cifras al lado, ventanas de 7, 30 y 90 días). Esa tarjeta y la del
funding ofrecen las *venues* que dice la API, así que una nueva aparece sin tocar la web.
Pendiente: foto del libro, el tercer *venue* y el pilar de derivados de la ficha con el OI.

**Avance (18-11-2026, pilar de derivados):** la ficha de una cripto lee también 30 días de
posicionamiento diario de su perpetuo: el cambio de los contratos abiertos, los ratios de
cuentas y de posiciones del *top*, la *venue* y la fecha de la última foto. El *funding* y el
posicionamiento se leen cada uno si una fuente los sirve. Pendiente de G1: foto del libro, el
tercer *venue*, CoinGecko y la caché en disco de los volcados mensuales.

**Avance (21-11-2026, caché de volcados):** los ficheros de Binance verificados se guardan en
disco tal como se publicaron, con la versión que da su listado
([ADR-0043](../adr/0043-verified-published-files-cache.md)). Leer otra vez lo ya leído cuesta
una llamada, el listado; cada copia se verifica de nuevo contra su SHA-256, y una republicada o
dañada se descarga otra vez. Pendiente de G1: foto del libro, el tercer *venue* y CoinGecko.

**Avance (21-11-2026, profundidad del libro):** la «foto del libro» llega con historia: la
profundidad acumulada dentro de ±0,2 %… ±5 % del precio, por lado, desde los volcados diarios
`bookDepth` de Binance (una foto cada 30 segundos desde 2023), como conjunto de datos propio y
ampliable por *venue* ([ADR-0044](../adr/0044-order-book-depth-by-bands.md)). `tk.book_depth`, el
desequilibrio y la liquidez por banda, y un contrato. Pendiente: la API y la pantalla, el tercer
*venue* y CoinGecko.

**Avance (21-11-2026, profundidad en la API y la web):** `GET /api/v1/market/book-depth` y
`book_depth` en `/market/venues`; en Mercados, la tarjeta de profundidad del libro (liquidez y
desequilibrio en la banda elegida, tabla por bandas del último periodo). Pendiente de G1: el tercer
*venue* y CoinGecko.

**Avance (22-11-2026, CoinGecko):** el tamaño, la dominancia y la clasificación del mercado cripto,
tras su puerto (`ReferenceDataProvider`), como fotos fechadas y nunca como series
([ADR-0045](../adr/0045-market-reference-snapshots.md)). `tk.market_snapshot` y `tk.market_caps`,
sin clave (una *demo* opcional sube la cuota). Pendiente de G1: su API y pantalla y el tercer
*venue*.

**Avance (23-11-2026, el mercado cripto en la API y la web):** `GET /api/v1/market/snapshot` y
`GET /api/v1/market/caps` (hasta 250 activos, en cualquier divisa ISO que CoinGecko valore); en la
visión general, la tarjeta «Mercado cripto»: capitalización total, cambio en 24 h (solo en dólares,
como lo publica la fuente; en otra divisa se dice, no se calcula), volumen, dominancia con el resto
del mercado y los diez mayores con su cuota del total. Pendiente de G1: el tercer *venue*.

**Avance (23-11-2026, Deribit; G1 cerrada):** el tercer *venue* de funding es Deribit, que sí
responde desde el contenedor (Bybit no). Publica lo devengado cada hora en sus perpetuos
inversos en dólares y lineales en USDC, con toda su historia, leída en ventanas de 30 días. Va
el último en el orden de funding (paga cada hora, no cada 8) y entra en el contrato como un
caso más. En la web y en la ficha, un par en dólares toma su perpetuo inverso (`BTC/USD` →
`BTC/USD:BTC`), el que listan los tres *venues*. Con esto G1 queda cerrada; Bybit queda como
*venue* opcional cuyas casetes se graban desde un equipo propio.

**Decisión al implementarla (13-11-2026):** en lugar de ccxt, un adaptador por *venue* sobre `HttpClient`, con casetes ([ADR-0032](../adr/0032-crypto-venues-on-the-shared-http-client.md)): ccxt salta la capa de red común y sus peticiones no se pueden reproducir con `respx`. La notación de símbolos es la de ccxt (`BTC/USDT`, `BTC/USDT:USDT`) y el enrutado la reconoce sola, así que `tk.series("BTC/USDT", frequency="1h")` va a Binance sin indicar el *venue*. Hechos: Binance *spot* (velas y flujo), funding de OKX, volumen de Yahoo como flujo. Pendientes: el resto de la lista.

### G2 — Análisis técnico multiactivo y ficha de activo

**Contenido.**
- `analytics/technical/` con los ~25 indicadores del catálogo de `strategy_spec` vectorizados en NumPy; `analytics/patterns/` con el vocabulario de `price_patterns` y las 12 velas japonesas; `analytics/structure.py` (pivotes, S/R, divergencias, Fibonacci); confluencia multimarco.
- Tests de paridad con CryptoWorld: casetes con su salida sobre las mismas velas, tolerancia fijada; tests de propiedades (escalar precios no cambia el RSI; los indicadores no miran al futuro: truncar la serie no cambia los valores pasados).
- Ficha de activo multiactivo con registro de pilares por `AssetClass` (técnica para todos; derivados y on-chain para cripto; macro y, más tarde, fundamentales para acciones). El pilar ML y los pesos aprendidos llegan en G4.
- API `/api/v1/assets/{id}/technical`, `/patterns`, `/levels`, `/card`; pantallas de ficha de activo y de análisis técnico.

**Terminado cuando:** la misma ficha funciona con `SAN.MC`, `^GSPC`, `EURUSD=X` y `BTC/USDT`, y los tests de paridad pasan.

**Avance (13-11-2026):** los 26 indicadores del catálogo de `strategy_spec` ya están en `analytics/technical/` con las definiciones de `ta` ([ADR-0034](../adr/0034-technical-indicators-in-numpy.md)). La paridad se graba ejecutando el código de CryptoWorld (`just record-parity`): 61 casos sobre 396 velas reales, que coinciden salvo en el calentamiento que `ta` inventa.

**Avance (14-11-2026):** fachada de dominio `technical_indicators` para cualquier
`PriceSeries`, `tk.technical` (con historia previa para que los indicadores lleguen calentados
a `start`), `GET /api/v1/market/technical` y el panel técnico de la pantalla de mercados. Las
rutas cuelgan de `/market/…` con `symbol` como parámetro, como el resto: un símbolo como
`BTC/USDT:USDT` no cabe en un segmento de ruta `/assets/{id}`. Lo que la serie no puede tener
(el volumen de un par de divisas) se lista con las columnas que faltan, nunca se calcula con
sustitutos. Pendiente en G2: patrones, estructura, confluencia multimarco y ficha de activo.

**Avance (14-11-2026, patrones):** los 20 patrones de `price_patterns` y las cinco velas que
solo tenía la pantalla de CryptoWorld están en `analytics/patterns/` con un solo vocabulario
([ADR-0035](../adr/0035-causal-price-patterns.md)). La paridad se graba ejecutando su código
sobre 396 velas diarias y 336 horarias (casete nueva `binance/btc_usdt_1h_2026_10`, para el
ORB): 76 casos con las mismas velas marcadas. El ORB lee la sesión del mercado y no la
medianoche UTC; los *order blocks* corrigen una guarda de longitud que no era causal.
Después llegaron la fachada `price_patterns`, `tk.patterns`, `GET /api/v1/market/patterns` y
el panel de patrones, que los marca sobre el gráfico de precio.

**Avance (14-11-2026, estructura):** soportes y resistencias, divergencias RSI/precio y niveles
de Fibonacci en `analytics/structure.py` ([ADR-0036](../adr/0036-price-structure-with-confirmation-times.md)),
con paridad sobre 330 cortes de las dos casetes reales; fachada `price_structure` con fechas y
momento de confirmación, `tk.structure` y `GET /api/v1/market/structure`.

**Avance (14-11-2026, espacio de análisis técnico):** cada indicador tiene familia y lectura
convencional ([ADR-0037](../adr/0037-conventional-indicator-readings.md)); la pantalla de
mercados tiene resumen técnico, osciladores con sus zonas, indicadores por familia, estructura de
precio y superposiciones sobre el gráfico (medias, bandas, Ichimoku, SAR, niveles y Fibonacci).

**Avance (15-11-2026, confluencia entre marcos):** panel de once reglas etiquetadas por estilo
(tendencia o giro), tendencia de fondo y confluencia entre marcos
([ADR-0038](../adr/0038-signal-panel-and-timeframe-confluence.md)), con paridad del panel y de la
tendencia sobre 222 cortes de las casetes reales; `tk.confluence` (diario, semanal y mensual de
una sola descarga), `GET /api/v1/market/confluence` y su panel en la pantalla de mercados.
**Avance (16-11-2026, espacio de gráficos):** el precio, el volumen y los osciladores se leen
en un solo gráfico de paneles apilados con un cursor, eje de precios a la derecha con el último
precio, lectura de la vela bajo el cursor, escala logarítmica, barra de rango y zoom que se
conserva ([ADR-0039](../adr/0039-price-chart-workspace.md)). Volumen por vela en barras, mayor
caída nombrada en su punto y diagonal de la correlación fuera de la escala de color.
**Avance (16-11-2026, ficha de activo):** registro de pilares por clase de activo
(`applies_to`) con técnico, riesgo, derivados (cripto) y calidad de datos; solo el técnico es
direccional y no hay veredicto fusionado ([ADR-0040](../adr/0040-asset-card-with-pillars.md));
`tk.card`, `GET /api/v1/market/card` y su panel en la pantalla de mercados, la misma ficha para
una acción, un índice, una divisa y una cripto. Pendiente: pilar macro (acciones e índices),
fundamentales (F11), ML y pesos aprendidos con su muestra (G4).
**Avance (14-12-2026, fundamentales):** cuentas del emisor *point-in-time*, cada periodo
fechado por cuándo se hizo público, y 19 ratios con su nota de metodología
([ADR-0082](../adr/0082-point-in-time-financial-statements.md)); `tk.statements`,
`GET /api/v1/market/fundamentals`, el pilar «Fundamentales» de la ficha de una acción y su
sección en la pantalla de mercados. Pendiente: perfil del emisor, valoración *point-in-time*,
cartera de los ETF de bonos y EDGAR (F11).
**Avance (15-12-2026, valoración):** los *splits* de una acción en el puerto de fundamentales
(Yahoo, por día ex en su mercado) y once múltiplos por sesión con lo publicado antes de ella:
capitalización, valor de empresa, PER, precio/valor contable, EV/EBITDA, rentabilidades por
flujo de caja, dividendo y del accionista, y su percentil frente a su propia historia
([ADR-0083](../adr/0083-point-in-time-valuation.md)); el beneficio por acción ya compara a
través de un *split*. `tk.valuation` y `tk.splits`; en la API, `GET /market/valuation`, y en
la pantalla de mercados, la tarjeta «Valoración» de cada acción.

**Avance (16-12-2026, valoración entre divisas):** una acción que presenta sus cuentas en otra
divisa que la de su precio (ASML, SAP y NVO en Nueva York; Shell y Rio Tinto en Londres) se
valora convirtiendo cada cifra con el fixing de su sesión, y la sesión sin fixing se descarta
([ADR-0084](../adr/0084-valuation-across-currencies.md)). La proporción de un recibo de depósito
(TSM: 5) es un dato de entrada en `tk.valuation`, en la API y en la tarjeta, porque la fuente no
la publica. Pendiente: el perfil del emisor, la cartera de los ETF de bonos y EDGAR (F11).

**Avance (18-12-2026, EDGAR):** las cuentas de las acciones con *ticker* estadounidense salen de
la SEC antes que de Yahoo, desde 2009 y no solo cuatro años: cada cifra, la de la primera
presentación que la contenía (una reexpresión posterior no reescribe el pasado), y cada periodo,
el día real en que se presentó, no su plazo legal
([ADR-0085](../adr/0085-sec-edgar-as-first-reported.md)). Los trimestres salen de los
acumulados de los 10-Q y del 10-K; los emisores extranjeros con 20-F se leen en US GAAP o IFRS.
Contrastado con Yahoo en AAPL, MSFT, KO, XOM, JPM y NVO: las mismas cifras donde coinciden los
periodos. Se activa con `INVESTINGLAB_SEC_USER_AGENT` (nombre y correo, como pide la SEC).
Pendiente: el perfil del emisor (EDGAR `submissions`: sector SIC, domicilio, ejercicio fiscal),
la cartera de los ETF de bonos y los factores de Fama-French y q (F11).

**Avance (18-12-2026, perfil del emisor):** `tk.profile` dice quién está detrás de un activo
([ADR-0086](../adr/0086-issuer-profile.md)). De EDGAR, para un *ticker* estadounidense: CIK,
industria SIC y su división, cierre del ejercicio, constitución y sede, categoría de
presentador, *tickers*, nombres anteriores con sus fechas y las últimas presentaciones (10-K,
10-Q, 8-K con sus apartados, 20-F, 6-K, convocatorias…), cada una con el momento en que se hizo
pública y su enlace. De la búsqueda de Yahoo, para el resto: nombre, bolsa, sector e industria.
Es una foto de hoy: el sector no se lee en el pasado. Pendiente: el perfil en la API y en la
ficha, la cartera de los ETF de bonos y los factores de Fama-French y q (F11).

**Avance (18-12-2026, el perfil en la ficha):** `GET /api/v1/market/profile` sirve el perfil
(`filings` de 0 a 100, 20 por defecto; 404 si ninguna fuente conoce al emisor) y la ficha de
mercados de una acción, un ETF o un fondo lo muestra: nombre y bolsas, sector e industria con
su esquema, cierre del ejercicio, sede y constitución, último informe periódico, categoría,
identificadores (el CIK enlaza con EDGAR) y nombres anteriores, y la tabla de presentaciones
filtrable (informes, hechos relevantes con el nombre de cada apartado del 8-K, otros), cada una
con su enlace al documento. La nota «Perfil del emisor» de la metodología dice qué es una foto
de hoy. Pendiente: la cartera de los ETF de bonos y los factores de Fama-French y q (F11).

### G3 — Backtest, validación, mundos nulos y metodología

**Contenido.**
- `analytics/backtest/`: señales → operaciones → *equity*, con relleno a la apertura siguiente según el calendario, largos y cortos, comisión por mercado, *spread*, deslizamiento, `CarryCost` (funding, préstamo de títulos, *roll*), dividendos vía precio ajustado o retorno total, impuesto de transacciones financieras donde aplique, dimensionado por convicción.
- `analytics/validation/`: purga y embargo, CPCV, DSR con el N del registro, PBO con las pruebas reales, PSR y MinTRL, Wilson, BH, McNemar, potencia (`edge_test`), detectores de *look-ahead* y recursividad. `significance.py` se funde con lo que ya hay en `analytics/risk.py`.
- **Banco de mundos nulos** (`null_worlds.py`) como test nocturno de CI con umbral del 5 % por *preset*.
- Factores: cripto (tres factores) y, cuando entre F11, Fama-French y q-factors.
- `reporting/backtest_report.py`: veredicto ROBUSTA/FRÁGIL/SOBREAJUSTADA bilingüe, con la incertidumbre de cada cifra y el N de configuraciones probadas al lado de cada Sharpe.
- `reporting/methodology.py` + `/api/v1/methodology` + pantalla de metodología, con un test que exige una nota por cada cifra propia.
- API asíncrona `/api/v1/backtests` (202 + trabajo).

**Terminado cuando:** un backtest de una estrategia sobre una acción española y sobre BTC sale con costes reales y veredicto; el test nocturno de mundos nulos está en verde y publica su tasa.

**Avance (24-11-2026, G3, motor):** el motor de CryptoWorld, portado a `analytics/backtest/`
([ADR-0049](../adr/0049-backtest-engine.md)).

- **Paridad.** Diez escenarios grabados con el propio código de CryptoWorld; la *equity* y las
  142 operaciones coinciden:
  - relleno a la apertura siguiente;
  - barreras dentro de la vela y triple barrera en ATR;
  - salida por tiempo;
  - cortos con *funding*;
  - los tres dimensionados.
- **Lo que se añade para acciones:**
  - comisión mínima por orden;
  - impuesto sobre las compras (ITF, TTF);
  - coste de préstamo de un corto;
  - precios ajustados (retorno total);
  - desglose de costes;
  - métricas con el calendario de cada mercado.
- **Uso:** `PriceSeries.backtest(signals)`.
- **Pendiente de G3:**
  - la API asíncrona con perfiles de costes por mercado;
  - la validación;
  - los mundos nulos;
  - el informe con veredicto;
  - la metodología.

**Avance (24-11-2026, G3, estrategias como datos):** la mitad determinista de la gramática de
`strategy_spec`, adelantada de G4 porque la API de backtests necesita estrategias como datos
([ADR-0050](../adr/0050-strategies-as-data.md)).

- **Qué hay.** En `analytics/search/`:
  - las cinco condiciones, los bloques con «k de n», la dirección, el riesgo, el
    dimensionado y el filtro de régimen, validados con errores que dicen dónde;
  - la forma JSON de CryptoWorld, canónica, con su *hash* de definición;
  - el compilador causal y las siete estrategias clásicas.
- **Paridad.** Las clásicas y sesenta estrategias del generador de CryptoWorld, sobre una casete
  diaria y otra horaria: el mismo JSON, el mismo *hash* y las mismas señales (23 685) desde que
  todas sus condiciones se conocen.
- **Diferencia, a propósito.** Una condición que lee un indicador sin valor no da señal, ni
  negada; CryptoWorld disparaba sobre lo que `ta` inventa en el calentamiento.
- **Uso:** `series.backtest_strategy(spec, costs=...)`.
- **Se queda en G4:** el generador aleatorio, la mutación, el cruce y el espejo.

**Avance (24-11-2026, G3, costes por mercado):** perfiles de costes con sus fuentes y sus
fechas ([ADR-0051](../adr/0051-market-cost-profiles.md)).

- **Impuestos sobre las compras, con sus tipos en el tiempo:**
  - ITF (España), desde 2021;
  - TTF (Francia), del 0,2 % de 2012 al 0,4 % de abril de 2025;
  - IFTT (Italia);
  - *stamp duty* (Reino Unido).

  Siguen al emisor por su ISIN, o se presumen.
- **Un perfil por bolsa y por producto cripto:** Binance al contado y USDⓈ-M, Kraken Pro y
  Coinbase Advanced, con su comisión *taker* publicada y lo supuesto marcado como tal.
- ***Funding* por vela** desde las tasas publicadas. Uno desconocido no es cero: el backtest lo
  rechaza.
- **Uso:** `tk.backtest(símbolo, estrategia, start=…)`, con un año de calentamiento previo. En
  vivo, una SMA 20/50 sobre BTC/USDT con la historia real de Binance:
  - al contado, con el 0,10 % de comisión: un 6,1 % desde junio de 2025, frente a un −26,6 % de
    mantener;
  - en el perpetuo, con el *funding* real pagado: un 3,2 %.
- **Pendiente de G3:**
  - la validación;
  - los mundos nulos;
  - el informe con veredicto;
  - la metodología.

**Avance (24-11-2026, G3, API y pantalla):**

- **Endpoints:**
  - `POST /api/v1/backtests`, en la petición;
  - `POST /api/v1/jobs/backtests`, en segundo plano, con la estrategia y el perfil comprobados
    antes de encolarlo;
  - `GET /api/v1/strategies/classics` y `GET /api/v1/cost-profiles`.
- **La estrategia, tipada condición a condición** en el contrato, para que la web tenga sus
  tipos. El núcleo la valida otra vez y dice dónde está el error.
- **Pantalla «Backtest»:** una clásica sobre cualquier instrumento, con:
  - sus cifras frente a mantener;
  - su *equity*;
  - los costes por tipo;
  - el perfil del mercado, con lo que supone y lo que no modela;
  - sus operaciones.

  «Trabajos» muestra cada trabajo según su tipo.

**Avance (29-11-2026, G3, significación):**
`significance` y `purged_cv` de CryptoWorld, portados a `analytics/validation/`
([ADR-0052](../adr/0052-significance-and-purged-validation.md)).

- **Qué hay:**
  - el error estándar del Sharpe corregido por asimetría y curtosis;
  - su intervalo, el PSR y el histórico mínimo;
  - Wilson, la prueba de ventaja, Benjamini-Hochberg y McNemar;
  - particiones hacia delante con purga y embargo, y su informe de fuga.
- **Paridad:** 53 casos sobre retornos reales y SINTÉTICOS, dentro del redondeo de CryptoWorld.
- **En el resultado.** Cada backtest lleva su Sharpe con el intervalo, el PSR y el histórico
  mínimo: en `BacktestResult.significance()`, en la API y en la pantalla, que avisa si el
  intervalo incluye el cero.
- **Pendiente de G3:**
  - la robustez de una selección: DSR, PBO, CPCV y SPP;
  - los mundos nulos;
  - el informe con veredicto;
  - la metodología.

**Avance (29-11-2026, G3, robustez):**
`backtest_robustness` de CryptoWorld, portado a `analytics/validation/robustness.py`
([ADR-0053](../adr/0053-robustness-of-a-selection.md)).

- **Qué hay:**
  - el Sharpe máximo esperado sin ventaja y su curva;
  - el número efectivo de pruebas;
  - el DSR y el PBO por CSCV;
  - los caminos combinatorios;
  - el *bootstrap* de operaciones.
- **En el dominio:**
  - `BacktestResult.paths()` y `.bootstrap()`;
  - `deflated_sharpe` y `overfitting` sobre varios backtests;
  - `permutation_test`, que baraja velas enteras con su forma y deja cada coste en su fecha;
  - `tk.permutation_test`, con el calentamiento, los costes y el *funding* de `tk.backtest`.
- **Paridad:** 34 casos dentro del redondeo de CryptoWorld. Una diferencia a propósito: el
  número de pruebas del DSR cuenta las que no operaron, como pide su propio comentario.
- **SPP**, que necesita el espacio de parámetros del laboratorio, pasa a G4.
- **Pendiente de G3:**
  - los mundos nulos;
  - el informe con veredicto, con la robustez en la API y en la web (la permutación como
    trabajo en segundo plano);
  - la metodología.

**Avance (30-11-2026, G3, veredicto):**
`backtest_bias` y `backtest_report` de CryptoWorld, portados a `analytics/validation/`
([ADR-0054](../adr/0054-robustness-verdict-and-bias-checks.md)).

- **Qué hay:**
  - el detector de *look-ahead* y el de inestabilidad recursiva;
  - la puntuación de 0 a 100 y el veredicto (robusta, frágil, sobreajustada), con lo
    encontrado como códigos;
  - `strategy_bias`, que los aplica a una estrategia desde la primera vela que opera.
- **Paridad:** 260 casos. Ninguna de las 62 estrategias de la paridad que operan en velas
  diarias lee el futuro.
- **Diferencias a propósito:**
  - un detector que no pudo comprobar nada no dice «limpio»;
  - la deriva de un oscilador centrado en cero se mide contra su nivel.
- **Pendiente de G3:**
  - el *walk-forward* con la estrategia fija y el vecindario de configuraciones;
  - `tk.robustness`, el informe bilingüe, la API (como trabajo) y la web;
  - los mundos nulos;
  - la metodología.

**Avance (30-11-2026, G3, la robustez de una estrategia):** la suite de CryptoWorld
(`run_spec_robustness_suite`) sobre las piezas de InvestingLab
([ADR-0055](../adr/0055-strategy-robustness-suite.md)).

- **Qué hay:**
  - `neighbour`, los vecinos de una estrategia, con paridad (201 vecinos de 67 estrategias);
  - `walk_forward`, con la estrategia fija y el tramo de prueba calentado;
  - `strategy_robustness` y `tk.robustness`: todos los controles y el veredicto en una
    llamada, con los presupuestos `fast`, `balanced` y `thorough`.
- **Dicho en el resultado:** si el PBO y el DSR salen de una búsqueda o de los vecinos, que
  solo miden sensibilidad.
- **El informe bilingüe** (`r.report()`): el veredicto y por qué, el Sharpe con su
  incertidumbre y el N de configuraciones al lado, y cada control con su cifra.
- **En la API y en la web:** `POST /api/v1/jobs/robustness` como trabajo en segundo plano.
  La pantalla «Backtest» lo lanza y «Trabajos» muestra el veredicto, cada hallazgo con su cifra
  y el *walk-forward* tramo a tramo.
- **Pendiente de G3:**
  - los mundos nulos;
  - la metodología.

**Avance (30-11-2026, G3, mundos nulos):** el banco de mundos nulos, como test de CI
([ADR-0056](../adr/0056-null-worlds.md)).

- **Tres mundos sin ventaja por construcción**, construidos desde una serie real:
  - un paseo aleatorio con su volatilidad;
  - un *bootstrap* estacionario de sus retornos sin la media;
  - una permutación de bloques.
- **`false_positives`** mide en ellos cuántas veces el veredicto dice «robusta». Lo hace para
  cada estrategia sola y para la mejor de una búsqueda, con su intervalo de Wilson.
- **Un test `slow` sobre la casete diaria de Binance** rompe la build si una tasa supera el 5 %
  sin duda. Corre cada noche y en cada PR que toca la búsqueda, la validación o la robustez, y
  publica sus tasas en el resumen del trabajo.
- **Su primera medida encontró un fallo.** La mejor de las siete clásicas salía «robusta»
  hasta un 13,3 % de las veces sin ventaja, porque la permutación y el *walk-forward* no
  sabían que había sido elegida. Ahora prueban la selección: en cada barajado puntúa la mejor
  de la búsqueda, y antes de cada corte se vuelve a elegir. Tras la corrección, todas las
  tasas quedan por debajo del 5 % (de 0 % a 3,3 %).
- **Pendiente de G3:** la metodología.

**Avance (01-12-2026, G3, metodología):** la idea de CryptoWorld (§4.18), con un test que la
exige ([ADR-0057](../adr/0057-methodology-as-code.md)).

- **49 notas** en `reporting/methodology.py`, en diez áreas: qué es cada cifra, cómo se
  calcula y qué no dice, en español y en inglés, con sus referencias y sus ADR. Los textos van
  con su nota y no en `reporting/i18n.py`: son largos y se leen juntos.
- **`GET /api/v1/methodology`** las sirve con los campos de las respuestas que explica cada
  una.
- **Un test recorre todas las respuestas de la API.** Cada campo numérico es una cifra con su
  nota o dice por qué no lo es: un dato de la fuente, una entrada devuelta, un identificador,
  el estado del servicio o un punto de una serie. La primera vez encontró diecisiete campos
  sin declarar.
- **`docs/guide/methodology.md`** se genera con `just methodology`, y un test exige que esté
  al día.
- **Pantalla «Metodología»** en la web (`/methodology`): las notas por área, con un buscador
  que no distingue acentos. Una dirección como `/methodology#pbo` lleva a su nota, y cada
  control de la tabla de robustez enlaza con la suya.
- **G3 queda terminada.** Su criterio de cierre se cumple: un backtest sobre una acción española
  y sobre BTC sale con costes reales y veredicto, y el test nocturno de mundos nulos está en
  verde y publica su tasa. Quedan fuera los factores de riesgo de su contenido.

**Avance (07-12-2026, G3, el veredicto calibrado):** la deuda que dejó el veredicto, sus pesos
y umbrales heurísticos, queda saldada ([ADR-0058](../adr/0058-calibrated-verdict.md)).

- **El conjunto de calibración** (`just record-calibration`, `verdict_calibration.csv.gz`):
  16.160 pruebas de robustez en 940 mundos SINTÉTICOS de verdad conocida, nulos y con memoria,
  de uno y de tres años. Guarda lo que midió cada control y el Sharpe verdadero de cada
  estrategia.
- **La política elegida** (`CALIBRATED`, la de por defecto). De las 10.604 ponderaciones que
  cumplen el 5 % de falsos positivos sin duda en cada grupo, la que más ventajas aprueba da
  todo el peso a la permutación de la selección: robusta desde 76 (p ≤ 1/41), frágil desde 2
  (p < 0,1). La de CryptoWorld queda para la paridad.
- **En la mitad de comprobación** aprueba el 24,3 % de las ventajas que merecen encontrarse,
  frente al 22,8 % de la de CryptoWorld, y el 0,96 % de las pruebas nulas, frente al 2,94 %.
  La de CryptoWorld pasaba del 5 % en los grupos de «la mejor de una búsqueda» (hasta un 6 %).
- **Lo publicado:**
  - `GET /api/v1/methodology/calibration`;
  - la nota `verdict_calibration` en la pantalla de metodología;
  - [la página de la calibración](../guide/calibration.md);
  - los pesos y umbrales con que se dio cada veredicto, en la pantalla de robustez.

  `just calibration` comprueba que la política es la que elige el conjunto y regenera lo
  publicado.
- **Lo que encontró por el camino:**
  - Un grupo con menos de 73 pruebas nulas no puede enseñar un 5 % sin duda. La primera
    grabación tenía 26 en «la mejor» con tres años. Ahora cada grupo tiene al menos 150 por
    mitad, y `calibrate` rechaza un grupo pequeño antes de buscar.
  - El suelo de potencia del test nocturno, un 50 % fijo, no lo alcanzaba ninguna política.
    Ahora es la mitad de lo que mide la calibración en esos mismos mundos.
  - Con `fast`, una estrategia inestable (MACD, RSI) no puede salir robusta: pide p ≤ 1/62.
- **Límite declarado:** los mundos de calibración son estacionarios. El *walk-forward*, que
  protege de un cambio de régimen, no puede ganar peso en ellos. Se sigue midiendo y el
  informe lo enseña, y en el Laboratorio el tramo final lo comprueba fuera de la búsqueda.

### G4 — Laboratorio de estrategias

Es la propuesta de §4.8 bis llevada a fase.

**Contenido.**
- Gramática (`StrategySpec` validado y con *hash* de definición) y compilador causal, ya en G3 ([ADR-0050](../adr/0050-strategies-as-data.md)); GA, NSGA-II, *gating* con N del registro, cascada de retests, SPP, incubación, triple barrera, meta-modelo y *sizing* por convicción.
- Tres tipos de objetivo (dirección, magnitud/riesgo, carry) con su métrica y su nulo.
- *Presets* con su tasa de falsos positivos medida y mostrada.
- ML como modelo del Laboratorio (`investinglab[ml]`), con baseline ingenuo, *champion-challenger* por McNemar, conformal, `PredictionRecord` con resolución diferida en el *worker* y deriva.
- Exógenas PIT de cripto y de macro (BCE ya, FRED/ALFRED cuando estén).
- Reoptimización nocturna que acumula N.
- Pantallas: Laboratorio (frontera de Pareto 2D, curva E[máx SR] frente a N, distribución nula con la estrategia marcada, «casi aprobadas» con su motivo), dosier de estrategia, comparador, cartera de estrategias.

**Terminado cuando:** repetir el experimento del 6-ago sobre Finances da < 5 % de ejecuciones con falsos positivos en todos los *presets*, y una estrategia propia (por ejemplo, tu TCP en versión Python) sale con su percentil frente al nulo.

**Avance (04-12-2026, G4, generador genético):** la mitad aleatoria de `strategy_spec` y el
algoritmo genético de `strategy_generator`
([ADR-0059](../adr/0059-genetic-strategy-search.md)).

- **Qué hay.** En `analytics/search/`:
  - `random_spec`, `mirror`, `seeds` (las clásicas orientadas al lado de la búsqueda) y
    `catalogue_version`;
  - `in_search_space`, que separa el dominio de la gramática de los rangos que explora el
    generador;
  - `crossover`, `mutate` (catorce operadores) y `evolve`, con islas, hipermutación, salón de
    la fama y telemetría por generación. El *fitness* llega de fuera y se llama una vez por
    estrategia distinta: `evaluations` es la *N* de la deflación.
- **Paridad sorteo a sorteo** (`cryptoworld_generator.json`). Coinciden con CryptoWorld:
  - 36 estrategias sorteadas, 67 espejos y las semillas de los cuatro modos;
  - 536 mutaciones en cadena y 134 cruces;
  - cuatro búsquedas genéticas completas, con un *fitness* SINTÉTICO leído del *hash*.
- **Diferencias, a propósito.**
  - Las islas rellenan con la dirección de la búsqueda tras migrar; CryptoWorld lo hace
    siempre con largos.
  - Un NaN de *fitness* queda el último y no entra en la media.
- **Pendiente de G4:**
  - el *fitness* del Laboratorio: fuera de muestra, con la *N* del registro y la puerta de
    los mundos nulos (`services/research.py`);
  - NSGA-II;
  - la API, el trabajo en segundo plano y la pantalla del Laboratorio;
  - el resto del contenido de arriba.

**Avance (07-12-2026, G4, la puntuación y la puerta del Laboratorio):** el `evaluate_fitness`
y el `generate_strategies` de CryptoWorld
([ADR-0060](../adr/0060-laboratory-fitness-and-gate.md)).

- **La puntuación** (`analytics/search/fitness.py`) es el Sharpe fuera de muestra del
  *walk-forward*, neto de costes, con estas penalizaciones:
  - la pérdida fuera de muestra;
  - operar poco, con objetivos que salen del número de cortes;
  - la rotación;
  - la complejidad.

  Sin Sharpe fuera de muestra, la puntuación es `NaN`, no cero.
- **El Laboratorio** (`domain/laboratory.py`, `tk.laboratory`):
  - reserva el último 20 % de la serie;
  - busca con el generador genético;
  - cuenta cada estrategia *backtesteada* como prueba (la *N*) y guarda una muestra
    uniforme para el PBO y la deflación;
  - pasa las mejores por el veredicto, con el salón de la fama como rivales de la selección;
  - las opera en el tramo final: validada, candidata o rechazada.

  Una estrategia que el *backtest* rechaza no puntúa ni es una prueba. Los *presets* son los
  de CryptoWorld.
- **Paridad** (`cryptoworld_fitness.json`): con los términos que midió CryptoWorld para las
  67 estrategias (tres y cuatro cortes), la misma puntuación en los 134 casos. También la
  misma complejidad y los mismos objetivos de operaciones.
- **Lo que enseñó la primera ejecución.** Sobre una serie SINTÉTICA sin ventaja, tres de seis
  candidatas salieron robustas en la búsqueda y ninguna se validó en el tramo final. La
  permutación de la selección puntúa el salón de la fama, no repite la búsqueda: el tramo
  final es la primera defensa y la medida en mundos nulos, la segunda.
- **Pendiente de G4:**
  - medir el Laboratorio en mundos nulos por *preset* (el criterio de cierre: < 5 %);
  - la API, el trabajo en segundo plano y la pantalla del Laboratorio;
  - NSGA-II;
  - el refinado de finalistas, el libro sin correlaciones, la validación en otros activos,
    la cascada de *retests* y el *sizing* por convicción;
  - el resto del contenido de arriba.

**Avance (09-12-2026, G4, NSGA-II):** el `strategy_nsga` de CryptoWorld, la búsqueda de
varios objetivos a la vez ([ADR-0059](../adr/0059-genetic-strategy-search.md), ampliación).

- **Qué hay** (`analytics/search/pareto.py`): la dominancia, la ordenación rápida por
  frentes, la distancia de aglomeración y `evolve_pareto`, que devuelve la frontera de
  Pareto de la última generación y la de cada una por el camino. Usa el cruce y la mutación
  del generador genético y cuenta las estrategias evaluadas (la *N*).
- **Paridad** (`cryptoworld_pareto.json`): los frentes y las distancias de cuatro conjuntos
  SINTÉTICOS de objetivos, con empates, y cuatro búsquedas completas con objetivos
  SINTÉTICOS. Coinciden la frontera final, la de cada generación y el número de
  evaluaciones.
- **Diferencias, a propósito.** Explora el lado que se le pide (la de CryptoWorld, solo
  largos), y una estrategia sin valor en algún objetivo pierde frente a cualquiera que lo
  tenga: un NaN no llega a la frontera.
- **Pendiente:** darle al Laboratorio los objetivos de CryptoWorld (Sharpe fuera de
  muestra, *drawdown* y sobreajuste) como alternativa al *fitness* escalar, con la misma
  puerta para cada estrategia de la frontera, y dibujar la frontera en su pantalla. Va
  después de cerrar la medida del Laboratorio en mundos nulos, que toca los mismos ficheros.

**Avance (09-12-2026, G4, el libro sin correlaciones):** el `decorrelate_finalists` de
CryptoWorld ([ADR-0060](../adr/0060-laboratory-fitness-and-gate.md), ampliación).

- **Qué hay** (`analytics/search/book.py`): `decorrelated_book` conserva, de mayor a menor
  puntuación, las estrategias cuya correlación absoluta con las ya conservadas queda por
  debajo del umbral (0,7). Las demás quedan como variantes de la que duplican, no se tiran.
  Un par que no se puede medir no choca y se cuenta.
- **Paridad** (`cryptoworld_book.json`): nueve libros de familias SINTÉTICAS de retornos,
  con clones invertidos, series planas, cortas y empates. Coinciden las conservadas, su
  orden, las variantes y sus correlaciones.
- **Pendiente:** el libro de las validadas en el Laboratorio y sus variantes en la pantalla,
  después de cerrar la medida en mundos nulos.

**Avance (09-12-2026, G4, la cascada de *retests*):** el `retest_cascade` de CryptoWorld y su
`regime` ([ADR-0063](../adr/0063-retest-cascade.md)).

- **Qué hay:**
  - `analytics/validation/retests.py`: operaciones omitidas, estabilidad temporal, regímenes
    de volatilidad con histéresis, el resultado por régimen y las velas con ruido.
  - `domain/retests.py`: el ruido, el arranque desplazado, la sensibilidad a los vecinos y
    `retest_cascade`, con sus *checks* y si sobrevive.
  - `tk.retests(...)`: la cascada sobre las velas y el mercado de un activo.
- **Cómo responde.** Cada *check* es `True`, `False` o `None` (no pudo medir). Sobrevive si
  ninguno falla y todos miden. Una estrategia que no operó en la historia real no tiene nada
  que reprobar. Informa; no ordena ni filtra.
- **Paridad** (`cryptoworld_retests.json`): siete cascadas sobre las velas diarias de BTC/USDT,
  prueba a prueba, y sus piezas sobre datos SINTÉTICOS.
  - Coinciden las velas con ruido, el Sharpe de 154 de las 182 pruebas y los *checks*.
  - Las otras 28 cierran una posición al final de los datos: aquí pagan sus costes
    ([ADR-0049](../adr/0049-backtest-engine.md)).
- **Diferencias, a propósito:**
  - una prueba que no pudo medir no aprueba;
  - la primera volatilidad espera a tener retornos reales, y las velas sin volatilidad no
    tienen régimen;
  - un Sharpe sin dispersión es `None`, no 0.
- **Pendiente:**
  - darle al Laboratorio la cascada de sus finalistas, con la API, la pantalla y las notas de
    metodología de sus cifras;
  - medirla en mundos nulos antes de usarla como filtro: sus umbrales son los de CryptoWorld,
    sin calibrar.

**Avance (10-12-2026, G4, SPP):** el `system_parameter_permutation` de CryptoWorld, la
mediana de todo el espacio de parámetros ([ADR-0064](../adr/0064-parameter-space-permutation.md)).

- **Qué hay:**
  - `analytics/validation/parameter_space.py`: la rejilla (cuatro valores por parámetro,
    hasta 120 combinaciones) y lo que dicen sus Sharpe: mediana, cuartil, percentil 5,
    fracción positiva, el mejor y la brecha con él.
  - `domain/parameter_space.py`: el espacio de una estrategia de la gramática, que es el que
    busca el Laboratorio. Lo forman todo número que sortea el generador, en su rango, y dos
    lecturas con los mismos parámetros se mueven juntas. `parameter_permutation` lo prueba
    con el mercado de la estrategia y la sitúa en él.
  - `tk.parameter_permutation(...)`: SPP sobre las velas y el mercado de un activo.
- **Paridad** (`cryptoworld_spp.json`): las cinco clásicas de CryptoWorld con espacio de
  parámetros, con tres rejillas cada una, sobre las velas diarias de BTC/USDT.
  - Coinciden la rejilla y el resumen a partir de sus Sharpe.
  - Coincide el Sharpe de 191 de las 324 combinaciones. Las otras cierran una posición al
    final de los datos o no operaron.
  - En MACD y EMA, el resumen entero.
- **Diferencias, a propósito:**
  - una rejilla mayor que el tope se muestrea al azar, porque el paso regular de CryptoWorld
    mueve en bloque los parámetros profundos (medido: con diez parámetros, cuatro de ellos
    valen siempre lo mismo);
  - una combinación que no operó no es un Sharpe de 0;
  - una combinación que la gramática rechaza se cuenta aparte.
- **Pendiente:** llevarla a la API, a la pantalla de robustez y a la del Laboratorio, con sus
  notas de metodología, cuando la medida del Laboratorio en mundos nulos esté fusionada.
  También medirla en mundos nulos antes de usarla como filtro.

**Avance (10-12-2026, G4, triple barrera):** el `labeling` de CryptoWorld, la primera de las
tres piezas del meta-modelo (fila 34; [ADR-0065](../adr/0065-triple-barrier-labelling.md)).

- **Qué hay** (`analytics/labeling.py`):
  - la volatilidad realizada antes de cada vela;
  - la triple barrera de cada entrada, larga o corta, con lo que no se pudo etiquetar y por
    qué;
  - la unicidad media de cada etiqueta;
  - el meta-etiquetado, con un umbral opcional (los costes);
  - el tamaño de la apuesta.
- **Paridad** (`cryptoworld_labeling.json`): velas diarias y horarias de BTC/USDT, tres
  geometrías, todas las velas y un sorteo como entradas: 2.733 etiquetas de CryptoWorld.
  - En cada entrada etiquetada aquí coinciden la barrera, la vela y los precios.
  - Coinciden la volatilidad, la unicidad, los aciertos y el tamaño de la apuesta.
- **Diferencias, a propósito:**
  - sin volatilidad antes de una ventana completa: CryptoWorld rellena con una posterior;
  - un horizonte cortado por el final de los datos queda sin resolver, no agotado;
  - el corto tiene su geometría: objetivo debajo, *stop* encima.
- **Pendiente:**
  - el meta-modelo (`meta_model`), con `scikit-learn` como *extra* `investinglab[ml]` y CV
    purgada;
  - el dimensionado por convicción (`meta_sizing`), medido fuera de muestra frente a operar
    todas las señales;
  - todo ello dentro del Laboratorio, con su ADR.

**Avance (10-12-2026, G4, meta-modelo):** `meta_model` y `meta_sizing` de CryptoWorld, las
otras dos piezas de la fila 34 ([ADR-0066](../adr/0066-meta-model-and-conviction-sizing.md)).

- **Qué hay:**
  - el *extra* `investinglab[ml]` (`scikit-learn`), que solo importa
    `analytics/metamodel.py`, al entrenar; un contrato de `import-linter` lo vigila;
  - `analytics/metamodel.py`: los rasgos del mercado en cada cierre, el bosque de CryptoWorld
    con partición temporal, purga y embargo, su evaluación frente a operar todas las señales y
    el tamaño de cada señal;
  - `domain/conviction.py`: el meta-modelo de una estrategia de la gramática y su
    dimensionado, medido fuera de muestra (el mismo *backtest* sin y con convicción), o el
    motivo por el que no se aplica;
  - `backtest_strategy(..., conviction=)` y `tk.conviction(...)`.
- **Paridad** (`cryptoworld_meta.json`): ocho meta-modelos de CryptoWorld sobre las velas
  diarias y horarias de BTC/USDT.
  - Coinciden los rasgos, las operaciones, la partición, la purga y la evaluación sobre las
    probabilidades de su bosque.
  - Los árboles no: `scikit-learn` 1.9 cambió cómo entran los pesos en el *bootstrap*, y
    CryptoWorld se graba con la 1.5.1 que fija su entorno.
- **Hallazgo:** CryptoWorld llama utilizables a tres de los ocho. Con sus propias
  probabilidades, ninguno supera a operar todas las señales más allá del azar (p = 0,72, 0,48
  y 0,09).
- **Diferencias, a propósito:**
  - utilizable exige además una prueba binomial al 5 %, con las operaciones contadas por su
    unicidad;
  - el acierto descuenta los costes de ida y vuelta;
  - los dos lados;
  - el tramo de prueba conserva el calentamiento de los indicadores.
- **Mundos nulos** (`tests/nightly/test_conviction_null_worlds.py`, cada noche): mundos
  SINTÉTICOS de 3.000 velas.
  - Sin ventaja, el dimensionado se aplica al 0,5 % de los meta-modelos en caminos aleatorios
    y al 0,9 % en *bootstraps*.
  - Con momento fuerte, al 5,1 %, y mejora 10 de las 12 estrategias a las que se aplica.
  - La puerta deja pasar muy poco ruido, a costa de potencia.
- **Pendiente:**
  - llevarlo a la API y a la web, con sus notas de metodología;
  - meterlo en el Laboratorio como un paso más, cuando su medida en mundos nulos esté
    fusionada.

**Avance (10-12-2026, G4, conformal):** el `conformal` de CryptoWorld (fila 21;
[ADR-0067](../adr/0067-conformal-prediction-sets.md)), la primera pieza del modelo de dirección
(§4.9).

- **Qué hay** (`analytics/conformal.py`, NumPy puro):
  - las puntuaciones de no conformidad y el umbral, con el cuantil de muestra finita;
  - el conjunto de cada probabilidad: una etiqueta, las dos o ninguna;
  - su cobertura después de la calibración;
  - el recorrido adaptativo de Gibbs y Candès.
- **Paridad** (`cryptoworld_conformal.json`): ocho casos SINTÉTICOS.
  - Coinciden las puntuaciones, el umbral, los conjuntos y la cobertura.
  - Coincide el recorrido adaptativo en los seis casos que no salen de la muestra.
- **Hallazgo:** el nivel adaptativo de CryptoWorld no cumple su garantía.
  - Fuera de la muestra toma la mayor puntuación en lugar de las dos etiquetas, y tiene un
    suelo que se traga parte de cada fallo.
  - Con un modelo que se da la vuelta, su error se queda en el 26 % tras 3.000 observaciones
    (la cota es el 13 %). Aquí converge al 10 % pedido.
- **Pendiente:** el modelo de dirección que la usa, con su *baseline* ingenuo, y después la
  API y la web.

**Avance (10-12-2026, G4, importancia MDA):** el `feature_importance` de CryptoWorld (fila 41;
[ADR-0068](../adr/0068-out-of-sample-cluster-importance.md)), la segunda pieza del modelo de
dirección (§4.9).

- **Qué hay** (`analytics/importance.py`, NumPy y SciPy):
  - las correlaciones con las filas que conoce cada par, y los grupos de rasgos que dicen
    casi lo mismo;
  - el acierto que se pierde en cada tramo de prueba al barajar cada grupo, con la misma
    permutación para todas sus columnas;
  - la importancia de cada grupo con su error entre tramos, una t de una cola y
    Benjamini-Hochberg.
- **Paridad** (`cryptoworld_importance.json`): rasgos SINTÉTICOS con una regla lineal fija.
  - Coinciden las correlaciones, los grupos y las caídas de cada tramo.
  - Coinciden la importancia, el error, el p-valor y la significación de cada grupo.
- **Hallazgo:** el agrupamiento de CryptoWorld no cumple su promesa.
  - Una columna que enlaza dos grupos formados antes que ella entra en el primero y queda
    separada del segundo, y los grupos dependen del orden de las columnas.
  - Aquí son las componentes conexas: ningún par por encima del umbral queda separado.
- **Pendiente:** el modelo de dirección que la usa, y después la API y la web.

**Avance (11-12-2026, G4, modelo de dirección):** el `predict_price_direction` de CryptoWorld
(§4.8 bis, punto 8, y §4.9; [ADR-0069](../adr/0069-direction-model-with-naive-baselines.md)).

- **Qué hay** (`analytics/direction.py`, con el *extra* `ml`):
  - sus dieciséis rasgos, con los indicadores ya portados;
  - el conjunto de bosque, *boosting* y logística en *walk-forward* purgado;
  - Platt, el Brier anidado, el umbral conformal y la importancia MDA de cada tramo;
  - la llamada sobre la última vela y sus impulsores;
  - el *baseline* de persistencia y `challenge`, el *champion-challenger* por McNemar.
- **Paridad** (`cryptoworld_direction.json`): las casetes diaria y horaria, a cinco velas y a
  una.
  - Coinciden los rasgos, las filas, los tramos y la fuga.
  - Sobre las respuestas de su conjunto, coincide todo el juicio: acierto, ventaja con su
    intervalo, AUC, Platt, Brier, conformal y veredicto. También la importancia y los
    impulsores.
- **Hallazgos:**
  - CryptoWorld etiqueta «bajada» las últimas `h` velas, cuyo futuro no conoce, y entrena
    con ellas. Su llamada sobre la última vela baja entre cuatro y dieciocho puntos.
  - Aplica el umbral conformal a la probabilidad de Platt, que no es la que calibró.
  - Ninguna de las cuatro series tiene ventaja fuera de muestra.
- **Pendiente:**
  - el registro de predicciones (`PredictionRecord`), con su resolución diferida en el
    *worker*, y la deriva;
  - la API, la web y sus notas de metodología;
  - meterlo en el Laboratorio como un modelo más.

**Avance (11-12-2026, G4, registro de predicciones):** el `track_predictions` de CryptoWorld
(§4.8 bis, punto 9; [ADR-0070](../adr/0070-prediction-record-and-live-drift.md)).

- **Qué hay** (núcleo puro):
  - `domain/predictions.py`: la llamada (`PredictionRecord`, `record_call`), abstenciones
    incluidas, una por vela, modelo y horizonte;
  - su resolución en la vela de `horizon` velas después, con los dos cierres de la misma
    serie (`resolve`); una vela que falta es un hueco;
  - el registro (`track_record`), en las llamadas que no se solapan: aciertos frente a lo
    prometido, por veredicto, por símbolo y en el tiempo, cobertura conformal y deriva;
  - `analytics/monitoring.py`: el Poisson-binomial exacto, `shortfall` e `independent`.
- **Paridad** (`cryptoworld_predictions.json`): dónde resuelve su `_price_at` llamadas sobre
  treinta velas de cada casete, hechas en cuatro momentos, y los umbrales de su monitor.
- **Hallazgos:**
  - CryptoWorld resuelve `horizon` velas después más cada vela empezada desde que abrió la
    llamada: una llamada sobre una vela terminada cae al menos una vela tarde. Entonces el
    desenlace no es la etiqueta que el modelo aprendió en el 12 % de las velas a cinco velas y
    en el 24 % a una.
  - Sus umbrales fijos de deriva dan por deriva el azar con diez llamadas (p = 0,17) y por
    estable una caída real con mil (p = 7·10⁻⁵).
  - Compara cierres de dos descargas distintas y no guarda las abstenciones.
- **Dónde se guarda** ([ADR-0071](../adr/0071-append-only-prediction-store.md)):
  `prediction_calls` y `prediction_outcomes`, dos tablas con propietario que solo admiten
  `INSERT` (migración 0004), detrás del puerto `PredictionStore`, con el mismo contrato en
  memoria y en PostgreSQL.
- **Pendiente:**
  - el trabajo del *worker* que resuelve las pendientes, encolado por propietario para el
    cierre de la vela de llegada;
  - la API, la web y sus notas de metodología.

**Avance (11-12-2026, G4, el modelo de dirección en la API):** el modelo de dirección ya se
pide sobre un símbolo, en el *toolkit* y en la API.

- **Qué hay:**
  - `PriceSeries.adjusted_bars()`: las velas con cada precio escalado como el cierre ajustado,
    las mismas que ya operaba el *backtest*;
  - `domain/predictions.forecast` y `Toolkit.direction`: el modelo sobre las velas ajustadas
    de un símbolo, recién descargadas si el periodo llega a hoy. El volumen entra solo si
    todas sus velas lo tienen. Una llamada sobre la vela de hoy se anota como
    `PredictionRecord`; una sobre el pasado no se anota;
  - `MarketSchedule.never_closes`: solo la cripto. El FX cotiza 24 horas, pero cierra el fin
    de semana: su llamada no se resuelve a hora fija;
  - `POST /api/v1/jobs/directions`, un trabajo en segundo plano (la API instala el *extra*
    `ml`), y el resultado en la pantalla de trabajos;
  - seis notas de metodología en un área nueva, «Predicción»: el modelo, el acierto, la
    persistencia, la calibración, los conjuntos conformales y la importancia.
- **Pendiente:**
  - guardar la llamada en el `PredictionStore` y el trabajo del *worker* que la resuelve, por
    propietario, al cierre de su vela de llegada;
  - el historial y el registro de aciertos en la API;
  - una pantalla propia para pedirlo y seguir sus llamadas.

**Avance (12-12-2026, G4, el registro de predicciones en vivo):** las llamadas del modelo de
dirección ya se guardan, se resuelven solas y se leen desde la API
([ADR-0070](../adr/0070-prediction-record-and-live-drift.md),
[ADR-0071](../adr/0071-append-only-prediction-store.md)).

- **Qué hay:**
  - el trabajo de dirección guarda su llamada sobre la última vela en el `PredictionStore` del
    propietario. En la misma transacción encola su resolución (`investinglab.resolve_predictions`,
    cola `predictions`) para cuando la vela de llegada pueda haber cerrado (`PredictionRecord.due`):
    exacto en cripto; en un mercado que cierra, lo antes posible;
  - `services/predictions.settle_due` y `Toolkit.settle_predictions`: resuelven las llamadas
    vencidas de un propietario. Descargan de nuevo las velas de cada símbolo, sin pasar por la
    caché, desde la vela llamada más antigua, y resuelven todas sus llamadas sobre esa única
    serie, con los cierres ajustados con que aprendió el modelo (`outcome_closes`). Una fuente
    que falla deja sus llamadas pendientes, nunca perdidas;
  - una llamada vencida que sigue pendiente se vuelve a mirar cada vez más espaciado
    (`retry_at`): una vela, o un octavo del retraso, entre 15 minutos y un día. Solo espera un
    reintento por propietario. Pasados 90 días se deja para la siguiente llamada del
    propietario;
  - `GET /api/v1/predictions`: el historial, con el desenlace de cada llamada, si acertó y si
    su conjunto conformal lo cubría;
  - `GET /api/v1/predictions/track-record`: los aciertos de las llamadas que no se solapan
    frente a lo prometido, por veredicto, por símbolo y en el tiempo, la cobertura conformal y
    la deriva;
  - dos notas de metodología, «Acierto en vivo frente a lo prometido» y «Cobertura conformal
    en vivo»;
  - el resultado del trabajo dice si la llamada quedó guardada y desde cuándo puede
    resolverse;
  - la pantalla **Predicciones** de la web: pide el modelo como trabajo y sigue el registro
    en vivo (acierto frente a lo prometido, cobertura, deriva, acierto por tramos, por
    veredicto y por símbolo) y el historial de llamadas, filtrado por símbolo. En el móvil, las
    columnas secundarias de sus tablas pasan bajo la principal.
- **Pendiente:**
  - nada en esta pieza. En G4 quedan la cascada de *retests*, SPP, el dimensionado por
    convicción y la predicción conformal en la API y la web, la incubación, la reoptimización
    nocturna y medir los falsos positivos del Laboratorio por *preset*.

**Avance (12-12-2026, G4, la cascada de *retests* en la API y la web):** la cascada de
[ADR-0063](../adr/0063-retest-cascade.md) ya se pide y se lee.

- **Qué hay:**
  - `POST /api/v1/jobs/retests`: la cascada de una estrategia como trabajo en segundo plano,
    con la petición de un backtest más `noise_runs` (1 a 50) y `seed`. La estrategia y el
    perfil se comprueban antes de encolarla. El progreso avanza retest a retest
    (`tk.retests(..., on_retest=…)` avisa al empezar cada uno);
  - el resultado trae cada *check* (`true`, `false` o `null`), si sobrevive, las cifras de cada
    retest con su umbral (`PASS_SHARE`, `NEIGHBOUR_PASS_SHARE`, ya con nombre en el núcleo) y el
    resultado por régimen de volatilidad;
  - siete notas de metodología: la cascada, cada retest y los regímenes;
  - en la web, «Pasar los retests» en la pantalla Backtest, y el resultado en Trabajos:
    si sobrevive y por qué, una tabla de retests con lo que midió cada uno, sus cifras y la
    tabla por régimen, seguidos del backtest. En el móvil, lo secundario pasa bajo lo
    principal. Trabajos nombra ya todas sus etapas (antes, tres salían como su código).
- **Pendiente:**
  - pasar la cascada a los finalistas del Laboratorio y medirla en mundos nulos antes de
    usarla como filtro (sus umbrales siguen siendo los de CryptoWorld);
  - en G4 quedan SPP, el dimensionado por convicción y la predicción conformal en la API y la
    web, la incubación, la reoptimización nocturna y los falsos positivos del Laboratorio por
    *preset*.

**Avance (12-12-2026, G4, SPP en la API y la web):** la mediana del espacio de parámetros de
[ADR-0064](../adr/0064-parameter-space-permutation.md) ya se pide y se lee.

- **Qué hay:**
  - `POST /api/v1/jobs/parameter-space`: SPP de una estrategia como trabajo en segundo plano,
    con la petición de un backtest más `points` (2 a 8), `max_combos` (2 a 400) y `seed`. La
    estrategia y el perfil se comprueban antes de encolarla; el progreso es la fracción de
    combinaciones probadas (`tk.parameter_permutation(..., progress=…)`);
  - el resultado trae cada número que se mueve, con su rango, su valor y su valor en la mejor;
    el Sharpe de cada combinación; las rechazadas y las que no operaron; la mediana, el
    cuartil, el percentil 5, la fracción positiva, la mejor, la brecha y el optimismo, y el
    Sharpe de la estrategia con su brecha y su posición. Una estrategia sin números que mover
    devuelve un espacio vacío;
  - dos notas de metodología: el espacio de parámetros y la brecha y el optimismo de la mejor,
    con la referencia de Walton;
  - en la web, «Recorrer sus parámetros» en Backtest, y el resultado en Trabajos: si la
    mediana gana y por qué, un histograma de todas las combinaciones con la mediana, la suya y
    la mejor marcadas y sus cifras al lado, y la tabla de números con su bloque, su condición y
    su término. En el móvil, el rango pasa bajo el nombre.
- **Pendiente:**
  - pasar SPP a los finalistas del Laboratorio y medirlo en mundos nulos antes de usarlo como
    filtro: no tiene umbral ni calibración;
  - en G4 quedan el dimensionado por convicción y la predicción conformal en la API y la web,
    la incubación, la reoptimización nocturna y los falsos positivos del Laboratorio por
    *preset*.

**Avance (12-12-2026, G4, el dimensionado por convicción en la API y la web):** la triple
barrera de [ADR-0065](../adr/0065-triple-barrier-labelling.md) y el meta-modelo de
[ADR-0066](../adr/0066-meta-model-and-conviction-sizing.md) ya se piden y se leen.

- **Qué hay:**
  - `POST /api/v1/jobs/conviction`: el dimensionado por convicción de una estrategia como
    trabajo en segundo plano, con la petición de un backtest más sus barreras
    (`profit_mult`, `stop_mult`, `horizon`) y la semilla del bosque. La estrategia, el perfil
    y las barreras se comprueban antes de encolarlo;
  - el resultado trae las etiquetas (objetivo, stop o tiempo; las que no se etiquetaron, por
    qué; las que batieron su coste y cuánto duraron), el meta-modelo con sus rasgos, su
    entrenamiento y su evaluación frente a tomarlas todas (exactitud, precisión, ventaja y
    p-valor, con sus umbrales) y, solo si es utilizable, el tamaño de cada señal y el backtest
    con y sin convicción desde la primera vela que no vio. Si no se aplica, el motivo;
  - tres notas de metodología: la triple barrera, el meta-modelo y el dimensionado, con la
    referencia de López de Prado;
  - en la web, «Dimensionar por convicción» en Backtest, y el resultado en Trabajos: si se
    aplicó y por qué, las etiquetas, el meta-modelo frente a tomarlas todas y, si se aplicó,
    el capital con y sin convicción, su comparación y el histograma de tamaños con sus cifras.
- **Pendiente:**
  - las barreras no se eligen en la pantalla de Backtest (van las de CryptoWorld; la API sí
    las acepta);
  - el dimensionado dentro del Laboratorio, como un paso más de sus finalistas;
  - en G4 quedan la predicción conformal en la API y la web, la incubación, la reoptimización
    nocturna y los falsos positivos del Laboratorio por *preset*.

**Avance (12-12-2026, G4, la incubación):** `incubation` de CryptoWorld, la tercera pieza de
la fila 35 ([ADR-0074](../adr/0074-incubation-forward-record.md)).

- **Qué hay:**
  - `domain/incubation.py`, la puerta antes del dinero real: catorce días, cinco operaciones,
    no haberse degradado y un PSR de al menos 0,95 sobre el patrimonio diario, con lo que
    falta de cada cosa (días, operaciones y días de evidencia, por el MinTRL). Falla cerrada;
  - el registro hacia delante: el mismo *backtest* desde la primera vela que abre en el
    momento en que se fijó la estrategia, o después. Una sesión diaria se lee como abierta a
    medianoche en la zona de su mercado, para no tomar nunca una vela abierta antes;
  - `tk.incubation(symbol, strategy, since=…, as_of=…, policy=…)`.
- **Paridad** (`cryptoworld_incubation.json`): rendimientos diarios de cuatro curvas, la
  evidencia de diez series con cuatro políticas (40), 648 veredictos y 96 casos de la regla
  de degradación. Las mismas cifras dentro del redondeo de CryptoWorld.
- **Diferencias, a propósito:**
  - el PSR se compara sin redondear (CryptoWorld lo redondea a cuatro decimales antes);
  - el plazo se mide a la probabilidad pedida (CryptoWorld, siempre a 0,95).
- **Mundos nulos** (`tests/nightly/test_incubation_null_worlds.py`, cada noche): cada
  estrategia clásica, fijada a un año del final de un mundo SINTÉTICO de dos.
  - Sin ventaja incuba el 2,1 % (caminos aleatorios) y el 2,3 % (*bootstraps*) de las que
    operan.
  - Con momento fuerte, el 24,6 %.
- **Pendiente:**
  - la incubación en la API: guardar cuándo se fijó cada estrategia (con `owner_id`, en una
    tabla que solo admite `INSERT`), juzgarla como trabajo y su pantalla;
  - la predicción conformal ya está en la API y la web: los conjuntos del modelo de dirección
    y su cobertura en vivo en Predicciones (ADR-0067 y ADR-0070). En G4 quedan, además de lo
    anterior, la reoptimización nocturna y los falsos positivos del Laboratorio por *preset*.

**Avance (13-12-2026, G4, la incubación en la API):** las incubaciones se guardan con el momento
que pone el servidor y se juzgan como trabajo
([ADR-0075](../adr/0075-server-stamped-incubations.md)).

- **Qué hay:**
  - `IncubationPlan`: lo que se fija (símbolo, frecuencia, la definición de la estrategia,
    costes, capital y política). `IncubationPolicy.looser_than()` dice en qué pide menos que
    la puerta de CryptoWorld, y un plan así se rechaza;
  - el puerto `IncubationStore`, con `SqlIncubationStore` sobre la tabla `incubations`
    (migración 0005: seguridad por fila forzada, solo `INSERT`, la puerta repetida en sus
    restricciones) e `InMemoryIncubationStore`, con el mismo contrato;
  - `POST/GET /api/v1/incubations`: fijar (`201`, o `200` con la primera si ya estaba fijada:
    el reloj no se reinicia), listar y leer;
  - `POST /api/v1/jobs/incubation`: el veredicto, sobre la incubación tal como se fijó. Dice
    también la última vela juzgada (`IncubationFacts.last_bar`), para que un proveedor que dejó
    de servir velas no pase inadvertido;
  - dos notas de metodología: la puerta (`incubation_gate`) y su evidencia
    (`incubation_evidence`).
- **Diferencia, a propósito:** en CryptoWorld la cuenta de papel se actualiza en cada
  evaluación y se puede borrar; aquí nada se cambia ni se borra, y fijar de nuevo la misma
  estrategia devuelve la primera.
- **Pendiente:** la pantalla de incubación en la web (hecha en el avance siguiente).

**Avance (13-12-2026, G4, la incubación en la web):** la pantalla «Incubación» fija una
estrategia y pone en cola su veredicto, que se lee en «Trabajos».

- **Qué hay:**
  - la pantalla `/incubation`: fijar una de las clásicas con sus costes, su capital y lo que se
    le pide (nunca menos que la puerta: el formulario lo dice antes de enviarlo), y la lista de
    lo fijado, con «Juzgar ahora» en cada una. Fijar de nuevo la misma estrategia dice desde
    cuándo estaba fijada;
  - el botón «Incubar esta estrategia» en Backtest: fija lo que se está probando, con la
    puerta mínima, y lleva a su incubación;
  - el veredicto en «Trabajos»: incubada, deteriorada o incubando, con lo que le falta dicho en
    días y operaciones, cada requisito (cumple, falta o no se exige) con lo que se pidió, y la
    evidencia estadística. Si aún no se ha abierto ninguna vela desde que se fijó, lo dice;
  - el veredicto publica la divisa de su resultado (`IncubationVerdictOut.currency`), para
    mostrarlo como dinero.
- **Pendiente en G4:** la reoptimización nocturna y los falsos positivos del Laboratorio por
  *preset*.

**Avance (13-12-2026, G4, el registro de búsquedas):** la *N* del Laboratorio suma las
búsquedas anteriores del mismo mercado
([ADR-0076](../adr/0076-search-registry.md)).

- **El problema.** La deflación contaba solo la búsqueda en curso. Buscar el mismo mercado
  siete noches eran siete búsquedas, y la séptima no se hacía cargo de las seis anteriores:
  la puerta se abarataba con cada intento. La reoptimización nocturna lo habría hecho diario.
- **Qué hay:**
  - `laboratory(…, prior_trials=N)` y `tk.laboratory(…, prior_trials=N)`: la puerta deflacta
    por las pruebas de la búsqueda más `N`. `Laboratory.deflated_by` es esa *N*;
  - `SearchRecord`: lo que se guarda de cada búsqueda (su familia, sus velas, su *preset*, su
    semilla, su lado, sus pruebas, las anteriores y sus finalistas);
  - el puerto `SearchRegistry` con su contrato, en memoria y en PostgreSQL: la tabla
    `laboratory_searches` (migración 0006), que solo admite `INSERT`;
  - el trabajo `laboratory` lee la *N* de su familia antes de buscar y guarda la búsqueda al
    terminar. La familia es el propietario, el símbolo (sin espacios y en mayúsculas) y la
    frecuencia, sea cual sea el *preset*, la semilla, el lado o el periodo;
  - `LaboratoryOut.prior_tried` y `deflated_by`, con la nota `laboratory_trials` al día, y
    `GET /api/v1/laboratory/searches`: los mercados buscados y sus búsquedas;
  - en «Trabajos», el resultado del Laboratorio dice su *N* y cuánto pusieron las búsquedas
    anteriores.
- **Lo que no cuenta, dicho en la nota:** lo probado a mano, otro nombre del mismo mercado
  (`BTC-USD` y `BTC/USDT`) y dos búsquedas a la vez entre sí.
- **Pendiente en G4:** la pantalla del Laboratorio (lanzar una búsqueda y ver los mercados
  buscados), la reoptimización nocturna y los falsos positivos del Laboratorio por *preset*.

**Avance (13-12-2026, G4, la pantalla del Laboratorio):** la web lanza búsquedas y enseña lo
que ya se buscó.

- **Qué hay:**
  - la pantalla «Laboratorio»: el instrumento, la búsqueda, el lado, los costes, el capital y
    la semilla (sin ella se sortea una, que queda guardada para repetirla). El formulario lo
    comprueba antes de enviarlo y la búsqueda corre como trabajo en «Trabajos»;
  - antes de lanzarla, la pantalla dice cuántas búsquedas anteriores tiene ese mercado y
    cuántas estrategias probaron: la nueva se deflactará también por ellas;
  - «Mercados buscados» y «Búsquedas recientes», desde `GET /api/v1/laboratory/searches`,
    con cada *N* enlazada a su nota `laboratory_trials`;
  - en «Trabajos», los parámetros de una búsqueda dicen también su lado y su semilla;
  - Playwright lanza una búsqueda con la base de datos y el *worker* y comprueba que la
    siguiente del mismo mercado ya la cuenta; sin base de datos, que la pantalla dice qué
    falta.
- **Pendiente en G4:** la reoptimización nocturna y los falsos positivos del Laboratorio por
  *preset*.

**Avance (13-12-2026, G4, la reoptimización nocturna en la API):** un mercado vigilado se
vuelve a buscar cada noche con una semilla nueva
([ADR-0077](../adr/0077-nightly-reoptimisation.md)).

- **Qué hay:**
  - el puerto `WatchStore` (`ports/watches.py`) con su contrato, en memoria y en PostgreSQL:
    la tabla `laboratory_watches` (migración 0007), una vigilancia por propietario, símbolo y
    frecuencia, con los parámetros del Laboratorio salvo la semilla y las fechas;
  - `next_night(now, at)`: la primera vez que el reloj marca `at` (UTC) después de `now`;
  - la tarea `investinglab.reoptimize` en la cola `watches`: una cadena por vigilancia, con el
    propietario en sus argumentos, para que ninguna tarea vea filas ajenas. Cada noche, en una
    transacción, lanza un trabajo `laboratory` sobre toda la historia (o se salta la noche si
    el anterior no ha terminado), lo anota y encola la noche siguiente con un *queueing lock*;
  - `INVESTINGLAB_API_NIGHTLY_AT`, la hora de cada noche (01:00 UTC por defecto);
  - `GET/POST /api/v1/laboratory/watches` y `GET/DELETE /api/v1/laboratory/watches/{id}`:
    vigilar (`201`, o `200` si ya se vigilaba: cambia sus parámetros y conserva su noche),
    listar, leer y dejar de vigilar;
  - la nota `laboratory_trials` dice que un mercado vigilado suma pruebas cada noche.
- **Reintentos:** la tarea se reintenta con espera exponencial, y si un *worker* se pierde,
  vuelve a la cola como los trabajos. Un reintento encuentra en cola el trabajo que ya se
  lanzó y se salta la noche: la misma búsqueda nunca sale dos veces.
- **No se porta, a propósito:** `fill_strategy_stable` (aquí se vigila lo que se pide), la
  campeona por activo con su deduplicación (una estrategia se compromete incubándola) y
  `_direction_for_pair` (el lado lo elige quien vigila).
- **Pendiente en G4:** las vigilancias en la pantalla del Laboratorio y los falsos positivos
  del Laboratorio por *preset*.

**Avance (13-12-2026, G4, las vigilancias en la web):** la pantalla del Laboratorio vigila
mercados y enseña sus noches.

- **Qué hay:**
  - «Vigilar cada noche» en el formulario: vigila el mercado escrito con esa búsqueda (la
    semilla no cuenta: cada noche sortea una). Dice cuál es su primera noche o, si ya se
    vigilaba, que sus parámetros cambian y su noche sigue;
  - la tarjeta «Vigilancias»: cada mercado con su búsqueda y su lado, su próxima noche, la
    última (enlazada a su búsqueda en «Trabajos»), las noches que buscó y las que se saltó, y
    el botón para dejar de vigilarlo. La hora de las noches sale de la API;
  - una noche que lleva más de una hora pasada sin lanzarse se marca «Atrasada», con
    «Rearmar», que vuelve a vigilar el mercado con sus mismos parámetros y pone su noche otra
    vez en cola;
  - Playwright vigila un mercado con la base de datos, lo vigila otra vez, comprueba que a
    390 px su tabla se desplaza dentro de la tarjeta y deja de vigilarlo; sin base de datos,
    comprueba que la pantalla dice qué falta.
- **Pendiente en G4:** los falsos positivos del Laboratorio por *preset*.

**Avance (13-12-2026, G4, la suerte de buscar):** el resultado del Laboratorio enseña la curva
E[máx SR] frente a N, una de las pantallas de G4.

- **Qué hay:**
  - en el núcleo, `trial_dispersion` saca de la muestra de pruebas la varianza de su Sharpe
    por periodo (las que no operaron no cuentan: un cero sería inventado); el Sharpe
    deflactado la usa con las mismas cifras y la paridad con CryptoWorld no cambia;
  - `Laboratory.luck` (`SearchLuck`): el mejor Sharpe que se espera de N estrategias sin
    ventaja con su N (lo probado más lo de las búsquedas anteriores), solo con lo que probó
    esta y la curva hasta su N (24 puntos en escala logarítmica: la curva de
    `expected_max_sharpe_curve`, que ya tenía paridad con CryptoWorld);
  - la API lo publica como `luck` en el resultado de la búsqueda y, por candidata, su Sharpe
    deflactado con las pruebas hechas cuando se juzgó; la nota de metodología
    `laboratory_luck` dice qué es, cómo se calcula y qué no dice (supone pruebas
    independientes, y las de un genético se parecen: la vara real es algo más baja);
  - en «Trabajos», la tarjeta «La suerte de buscar»: la vara con su N y la de esta búsqueda
    sola, la varianza y la curva en escala logarítmica, con cada candidata marcada frente a la
    vara de su N; la tabla de candidatas añade su Sharpe por periodo y esa vara.
- **Pendiente en G4.** Esta lista corrige las anteriores, que se quedaban cortas frente al
  contenido de la fase:
  - los falsos positivos del Laboratorio por *preset* (la grabación, en un equipo propio);
  - los tres tipos de objetivo (dirección, magnitud/riesgo y carry), cada uno con su métrica y
    su nulo;
  - las exógenas PIT de cripto y de macro;
  - en la pantalla del Laboratorio, la frontera de Pareto 2D, la distribución nula con la
    estrategia marcada y las «casi aprobadas» con su motivo;
  - el dosier de estrategia, el comparador y la cartera de estrategias.

**Avance (13-12-2026, G4, las casi aprobadas):** el resultado del Laboratorio dice qué dejó
fuera a una candidata rechazada y por cuánto
([ADR-0078](../adr/0078-near-misses.md)).

- **Qué hay:**
  - `near_miss` (`analytics/validation/verdict.py`) traduce el `near_miss` de CryptoWorld a una
    puerta por puntuación. Cuenta tres obstáculos, cada uno suficiente por sí solo para negar
    «robusta»: la puntuación por debajo del umbral, un PBO por encima del 50 % que la recorta y
    la inestabilidad recursiva que la baja de él. Con uno solo hay casi aprobada, con lo
    medido, lo exigido, la distancia y el margen sobre el umbral; con dos o más no hay causa
    que señalar. La fuga de futuro descalifica y no tiene margen;
  - la puntuación sale de la misma función que da el veredicto, y la paridad con CryptoWorld
    no cambia. Una propiedad lo comprueba: quitando el obstáculo, la candidata sale robusta;
  - `Laboratory.near_misses`, de más cerca a más lejos; la API las publica por candidata
    (`gated[].near_miss`) con su nota de metodología (`laboratory_near_miss`);
  - en «Trabajos», la tarjeta «Casi aprobadas» con el obstáculo, lo medido, lo que pide
    «robusta» y el margen, marcado «rozando» por debajo del 5 %. Siguen rechazadas: ningún
    veredicto ni umbral se mueve.
- **Pendiente en G4:**
  - los falsos positivos del Laboratorio por *preset*;
  - los tres tipos de objetivo;
  - las exógenas PIT;
  - en la pantalla del Laboratorio, la frontera de Pareto 2D y la distribución nula con la
    estrategia marcada;
  - el dosier de estrategia, el comparador y la cartera de estrategias.

**Avance (13-12-2026, G4, la frontera de lo probado):** cada búsqueda del Laboratorio
publica la frontera de Pareto de todo lo que puntuó, con los tres objetivos del NSGA-II de
CryptoWorld ([ADR-0059](../adr/0059-genetic-strategy-search.md), ampliación del 13-12-2026).

- **Qué hay:**
  - `pareto_front` (`analytics/search/pareto.py`): lo que nada domina, igual al primer frente
    de `non_dominated_fronts` (lo comprueba Hypothesis);
  - `Laboratory.frontier`: las estrategias que ninguna otra puntuada mejora a la vez en Sharpe
    fuera de muestra, *drawdown* máximo y Sharpe perdido fuera de muestra. Quedan fuera las
    que operaron menos que el mínimo y las que no tienen un valor finito en cada objetivo. No
    es un veredicto: cada punto dice si la puerta lo probó;
  - la API la publica (`frontier`, `ParetoPointOut`) con su nota de metodología
    (`laboratory_frontier`);
  - en «Trabajos», la tarjeta «Frontera de lo probado»: el *drawdown* frente al Sharpe, con las
    probadas en la puerta en su color, y la tabla con los tres objetivos y la puntuación.
- **Pendiente en G4:**
  - los falsos positivos del Laboratorio por *preset*;
  - los tres tipos de objetivo;
  - las exógenas PIT;
  - un modo NSGA-II del propio Laboratorio (`evolve_pareto` con estos objetivos);
  - en la pantalla del Laboratorio, la distribución nula con la estrategia marcada;
  - el dosier de estrategia, el comparador y la cartera de estrategias.

**Avance (13-12-2026, G4, la estrategia frente a su nulo):** una estrategia sale con su
percentil frente al nulo de su permutación y con ese nulo dibujado
([ADR-0053](../adr/0053-robustness-of-a-selection.md), ampliación del 13-12-2026).

- **Qué hay:**
  - `PermutationTest.percentile`: la proporción de barajados a los que supera, con el mismo
    recuento que el p-valor (que no cambia, ni su paridad con CryptoWorld);
  - la API publica el percentil, los rivales y el nulo (el mejor Sharpe de cada barajado que
    operó) en la robustez de una estrategia y en cada candidata del Laboratorio, con su nota
    de metodología (`permutation_null`); el informe Markdown escribe el percentil;
  - en la web, «Frente a su nulo»: el histograma del nulo con la estrategia marcada, su
    percentil, el p-valor y los barajados. Está en la robustez de una estrategia propia,
    que es lo que pide el «terminado cuando» de G4, y en el Laboratorio, con un selector de
    candidata.
- **Pendiente en G4:**
  - los falsos positivos del Laboratorio por *preset* (la grabación, en un equipo propio);
  - los tres tipos de objetivo;
  - las exógenas PIT;
  - un modo NSGA-II del propio Laboratorio;
  - el dosier de estrategia, el comparador y la cartera de estrategias.

**Avance (13-12-2026, G4, el libro y la cartera de estrategias):** el Laboratorio publica su
libro de estrategias y las tiene juntas en el tramo final
([ADR-0079](../adr/0079-strategy-book-and-portfolio.md)).

- **Qué hay:**
  - `Laboratory.book` (`domain/strategy_book.py`): el libro descorrelacionado de CryptoWorld,
    ya portado con su paridad, aplicado a las finalistas. Cada variante dice qué miembro
    duplica y con qué correlación;
  - con dos miembros o más, la cartera a partes iguales y la de paridad de riesgo jerárquica:
    pesos decididos sobre la historia buscada y medidos en el tramo final, con el capital
    repartido una vez y sin reequilibrar (CryptoWorld decide y mide sobre las mismas velas);
  - grado institucional: cada Sharpe del tramo final con su intervalo al 95 %, su PSR, su
    historial mínimo y sus velas, como un backtest; cada cartera con su número efectivo de
    apuestas y su ratio de diversificación (Choueifaty y Coignard, 2008);
  - la API lo publica en `book`, con sus notas de metodología (`laboratory_book`,
    `laboratory_book_holdings` y `diversification_ratio`); la web, en la tarjeta «Libro de
    estrategias».
- **Pendiente en G4:**
  - los falsos positivos del Laboratorio por *preset* (la grabación, en un equipo propio);
  - los tres tipos de objetivo;
  - las exógenas PIT;
  - un modo NSGA-II del propio Laboratorio;
  - el dosier de estrategia y el comparador;
  - la cartera de campeonas de varios mercados (necesita que el registro de búsquedas guarde
    las estrategias, no solo su *hash*).

**Avance (13-12-2026, G4, el comparador de estrategias, núcleo):** de dos a cuatro estrategias
sobre las mismas velas, comparadas por parejas
([ADR-0080](../adr/0080-strategy-comparison.md)).

- **Qué hay:**
  - `sharpe_difference` (`analytics/validation/comparison.py`): la prueba de Ledoit y Wolf
    (2008) de la diferencia de dos Sharpe, emparejada vela a vela, con covarianza HAC
    (Bartlett, retardo de Newey y West). Su tamaño, su cobertura, su potencia y su acuerdo con
    Jobson-Korkie y Memmel sin memoria se miden en los tests sobre retornos SINTÉTICOS;
  - `holm`: los p-valores ajustados por Holm, que acotan la probabilidad de cualquier «A
    supera a B» falsa en la comparación;
  - `compare_strategies` (`domain/comparison.py`) y `tk.compare`: la correlación, la
    diferencia y el p-valor ajustado de cada pareja; una líder solo si supera a todas las
    demás más allá del ruido, y la pareja que más diversifica. CryptoWorld clasifica sin
    incertidumbre: siempre nombra una primera.
- **Pendiente:**
  - comparar estrategias guardadas y de varios mercados (con el registro de estrategias);
  - el dosier de estrategia.

**Avance (14-12-2026, G4, el comparador en la API y en la web):**
`POST /api/v1/backtests/compare` compara de dos a cuatro estrategias, clásicas o como datos,
sobre las mismas velas y con los costes de su mercado, y la pantalla «Comparar estrategias»
lo enseña.

- **Qué hay:**
  - el veredicto: la líder (o que no la hay), cuántas parejas se distinguen tras Holm, la que
    más diversifica y las velas comparadas; avisa de las diferencias que solo parecían reales
    antes de corregir por comparar varias;
  - el capital de cada estrategia, con sus cifras en una tabla al lado (rentabilidad, Sharpe
    con su intervalo, PSR, caída, operaciones y exposición);
  - cada pareja con su diferencia de Sharpe y su intervalo dibujados frente a cero, su
    correlación y sus p-valores con y sin Holm;
  - las notas de metodología `sharpe_difference`, `holm_correction` y
    `strategy_comparison`, enlazadas desde cada cifra.
- **Pendiente:**
  - comparar estrategias guardadas y de varios mercados (con el registro de estrategias);
  - el dosier de estrategia.

**Avance (23-12-2026, G4, el registro de estrategias):** cada búsqueda del Laboratorio
guarda sus finalistas tal como se juzgaron ([ADR-0087](../adr/0087-strategy-registry.md)).

- **Qué hay:**
  - `KeptStrategy`: la definición de la estrategia, su posición (validada o candidata), su
    *fitness*, la puntuación de su veredicto y su tramo final (Sharpe, rentabilidad neta y
    operaciones). `SearchRecord.of` la guarda con su búsqueda;
  - el registro las devuelve de todos los mercados o de uno (`strategies`), y una por su
    búsqueda y su *hash* (`strategy`);
  - la tabla `laboratory_strategies` (migración `0008`), de solo inserción y aislada por
    propietario, escrita en la misma transacción que su búsqueda; la base de datos repite las
    reglas del dominio y no deja colgar una estrategia de la búsqueda de otro propietario.
- **En la API y en la web:**
  - `GET /api/v1/laboratory/strategies` (de todos los mercados o de uno) y
    `GET /api/v1/laboratory/strategies/{search_id}/{definition_hash}`;
  - «Estrategias guardadas» en el Laboratorio: filtro por situación y por mercado, sus cifras
    con su nota de metodología y «Incubar», que la fija con los costes de donde opera (solo
    velas de un día o menos: la incubación lee una curva diaria).
- **Pendiente:**
  - el dosier de estrategia;
  - comparar estrategias guardadas de varios mercados y la cartera de campeonas.

**Avance (23-12-2026, G4, el dosier de estrategia):** cada estrategia guardada tiene su dosier:
lo que se juzgó, medido otra vez, y lo que ha hecho desde entonces
([ADR-0088](../adr/0088-strategy-dossier.md)).

- **Qué hay:**
  - `strategy_dossier` (`domain/dossier.py`): tres *backtests*, cada uno sin posición en su
    primera vela: las velas de la búsqueda (las que la eligieron), su reserva medida como la
    midió el Laboratorio y las velas desde que terminó la búsqueda. De cada tramo, velas,
    operaciones, rentabilidad neta, comprar y mantener, Sharpe, caída máxima, PSR y las velas
    que le harían falta para afirmar su ventaja;
  - `reproduced`: si la reserva medida otra vez da las cifras guardadas (si no, los datos se
    revisaron o los costes no son los de la búsqueda);
  - `evidence`: lo que dicen las velas posteriores, por su PSR con un nivel fijado antes de
    mirar (0,95 confirma, 0,05 o menos contradice, entre medias no decide);
  - `tk.dossier(search, strategy)` descarga las velas de nuevo con los costes del mercado; el
    registro añade `search(owner, search_id)`;
  - frente a CryptoWorld, cuyo análisis «fresco» mezcla las velas con que se eligió con las de
    después, aquí cada tramo se mide aparte y lo de después tiene su juicio.
- **En la API y en la web:**
  - `GET /api/v1/laboratory/strategies/{search_id}/{definition_hash}/dossier`, con la búsqueda,
    la curva y las incubaciones del propietario que la siguen en ese mercado;
  - la página «Dosier de estrategia» (`/laboratory/dossier`), enlazada desde «Estrategias
    guardadas»: el juicio de hoy, las reglas, la búsqueda, la curva por tramos con su tabla, la
    reserva guardada frente a la medida y sus incubaciones; notas de metodología
    `strategy_dossier`, `dossier_reproduced` y `forward_evidence`.
- **Pendiente:**
  - comparar estrategias guardadas de varios mercados y la cartera de campeonas.

**Avance (24-12-2026, G4, la cartera de campeonas, núcleo):** estrategias guardadas de
varios mercados juntas, con los pesos decididos antes y la cartera juzgada después
([ADR-0089](../adr/0089-champion-portfolio.md)).

- **Qué hay:**
  - `champion_portfolio` (`domain/champions.py`), de 2 a 8 estrategias:
    - el valor de cada una, leído una vez por sesión;
    - comparadas solo en las sesiones en que operaron todos sus mercados: un festivo es un
      hueco, y lo que se movió el otro mercado cae en la sesión siguiente, nunca se pierde;
  - la cartera se forma cuando terminó la última búsqueda (`formed`):
    - los pesos (a partes iguales y HRP), las correlaciones y la diversificación salen de
      las sesiones hasta entonces;
    - lo que hizo ahí se publica como en muestra;
    - lo que hizo después, que ninguna búsqueda ni ningún peso vio, se juzga por su PSR como
      el dosier (`forward_evidence`);
  - el capital se reparte una vez y cada estrategia opera su parte sola: sin rebalanceo, no
    hay costes que suponer;
  - cada rendimiento, en la divisa de su mercado, con las divisas listadas; las parejas que
    son la misma fuente se señalan, no se descartan;
  - `champions(searches)`: la mejor validada de la búsqueda más reciente de cada mercado que
    validó alguna;
  - `tk.champion_portfolio(choices)`, sobre el dosier de cada una con velas descargadas de
    nuevo.
- **Frente a CryptoWorld** (`strategy_portfolio.py`):
  - CryptoWorld decide los pesos y mide la cartera sobre las mismas velas recientes; aquí se
    decide antes y se mide después;
  - CryptoWorld cruza los rendimientos de día natural, con lo que pierde lo que se mueve una
    criptomoneda cuando la bolsa cierra; aquí se cruzan sesiones.
- **Pendiente:**
  - la cartera en la API y en la web;
  - su seguimiento hacia delante como una incubación.

**Avance (24-12-2026, G4, la cartera de campeonas en la API y en la web):**

- **Qué hay:**
  - `GET /api/v1/laboratory/portfolio`:
    - las estrategias guardadas que se piden (`strategy=search_id:definition_hash`, de dos a
      ocho);
    - sin ninguna, las campeonas: la mejor validada de la búsqueda más reciente de cada
      mercado que validó alguna, de los mercados buscados más recientemente;
  - la curva de cada forma de tenerlas (`ChampionPortfolio.curve`), repartida al empezar y
    otra vez al formarse, como sus dos registros;
  - la nota de metodología `champion_portfolio`, con lo que no dice (la ventana de antes es
    halagada; divisas sin convertir; sin costes de rebalanceo);
  - la pantalla `/laboratory/portfolio`, enlazada desde «Estrategias guardadas»:
    - el juicio de hoy;
    - la curva de la cartera y de cada estrategia, con la sesión en que se formó marcada;
    - cada forma de tenerlas antes y después, con su concentración;
    - lo que hizo cada estrategia sola, su peso y su dosier;
    - la correlación y las parejas que son la misma fuente.
- **Pendiente:**
  - su seguimiento hacia delante como una incubación;
  - elegir las estrategias desde la pantalla (hoy se eligen por la dirección).

**Avance (25-12-2026, G4, incubar una cartera, núcleo; ADR-0090):**

- **Qué hay:**
  - `PortfolioIncubationPlan`: de dos a ocho estrategias, cada una con su mercado, sus costes
    y un peso. Los pesos suman uno, la política nunca es más laxa que la de CryptoWorld, y
    `definition_hash` identifica la cartera por sus miembros y sus pesos, no por sus costes;
  - cada miembro opera su parte sola desde la primera vela que abre en el momento fijado o
    después, como `tk.incubation`, sin rebalanceo;
  - la cartera es la suma de sus miembros en las sesiones en que operaron todos los
    mercados. Se juzga con la misma puerta que una estrategia: rendimientos diarios desde el
    capital, operaciones de todos los miembros y degradación en cada sesión compartida.
    Junto al veredicto va lo que hizo cada miembro solo;
  - `tk.portfolio_incubation(plan, since=, as_of=)`;
  - los mundos nulos de las carteras en la CI nocturna: con 200 mundos, una cartera sin
    ventaja incuba un 4,2 % (paseo aleatorio) y un 4,7 % (*bootstrap*), y una con
    *momentum*, un 49,3 %.
- **Diferencias con CryptoWorld:** CryptoWorld no sigue su cartera hacia delante.
- **Pendiente:**
  - la tabla que solo admite `INSERT`, sellada por el servidor, con su contrato;
  - la API (fijar, listar y juzgar en segundo plano) y la web.

**Avance (25-12-2026, G4, incubar una cartera, almacén y API; ADR-0090):**

- **Qué hay:**
  - `portfolio_incubations`: una tabla que solo admite `INSERT`, con propietario, sellada por
    el servidor y con la puerta repetida en sus restricciones (de dos a ocho miembros, una
    política nunca más laxa). Su contrato pasa en memoria y en PostgreSQL;
  - `POST`, `GET` y `GET {id}` en `/api/v1/portfolio-incubations`, y el veredicto en segundo
    plano con `POST /api/v1/jobs/portfolio-incubation`: la puerta, el valor de la cartera
    sesión a sesión y lo que hizo cada miembro solo;
  - la nota de metodología `portfolio_incubation`;
  - nada se fija si no se podrá juzgar, tampoco una estrategia sola: las velas de cada
    mercado deben llegar y sus costes resolverse (`tk.incubation_costs`). Lo fijado no se
    borra y fijarlo otra vez con otros costes devuelve lo primero.
- **Pendiente:** la web (fijar la cartera campeona y ver su veredicto).

**Avance (25-12-2026, G4, incubar una cartera, web; ADR-0090):**

- **Qué hay:**
  - «Incubar esta cartera» en la cartera de campeonas: la fija con los pesos que juzga la
    evidencia (HRP, o partes iguales) y lleva a «Incubación»;
  - «Carteras en incubación», con sus miembros, pesos y lo que se le pide, y «Juzgar ahora»;
  - su veredicto en «Trabajos», con la misma vista que el de una estrategia (requisitos, lo
    que lleva y evidencia) más su valor sesión a sesión, con sus cifras al lado, y cada
    miembro solo, con el primero que se deterioró marcado;
  - un e2e con PostgreSQL y el *worker*: fija una cartera de dos calendarios (Madrid y Nueva
    York), comprueba que una sin costes propios se rechaza y la juzga en segundo plano.
- **Pendiente:** elegir a mano qué estrategias y pesos fijar (hoy, la cartera campeona tal
  como se mide).

**Avance (27-12-2026, G4, elegir a mano la cartera; ADR-0091):**

- **Qué hay:**
  - en «Estrategias guardadas», cada fila se puede elegir (de dos a ocho, cada estrategia de
    un mercado una vez, con las reglas del núcleo); «Medir juntas» abre la cartera elegida y
    desde ahí se incuba;
  - los pesos nunca se escriben a mano: son los de la cartera de campeonas, decididos antes
    del tramo con que se la juzga; la pantalla y la nota de metodología avisan de que
    cambiar la selección a la vista de ese tramo lo convierte en otra búsqueda;
  - el e2e siembra búsquedas SINTÉTICAS medidas sobre sus velas: por fin cubre con datos las
    estrategias guardadas, la cartera de campeonas y la elegida a mano, hasta incubarla.
- **Pendiente:** contar en una *N* las carteras medidas y fijadas; una regla de pesos más
  (volatilidad inversa) si hace falta expresar convicción.

**Avance (27-12-2026, G4, cada cartera fijada cuenta; ADR-0092):**

- **Qué hay:**
  - el juicio de una cartera incubada la pone entre todas las que su propietario ha fijado:
    con *N*, cada una debe alcanzar un PSR de 0,95^(1/*N*) (Šidák), y el historial mínimo se
    mide a ese PSR; con una sola, la puerta de siempre (y la paridad con CryptoWorld);
  - el servidor cuenta la familia al encolar el juicio y la guarda en el trabajo; la
    evidencia devuelve `family` y `required_psr`, con su nota de metodología
    (`incubation_family`), y la web enseña el PSR que se pide y cuántas carteras se fijaron;
  - los mundos nulos lo miden: sin ventaja, alguna cartera de la familia incubaba en el
    14–17,5 % de los mundos y ahora en el 3–3,5 %; con ventaja, sigue incubando alguna en
    el 76 %.
- **Pendiente:** un número efectivo de pruebas a partir de las correlaciones entre carteras
  que comparten miembros; las estrategias incubadas solas siguen siendo una prueba cada una.

**Avance (27-12-2026, G4, puntuar las predicciones en vivo; ADR-0093):**

- **Qué hay:**
  - el registro de predicciones mide si sus probabilidades **aportan** algo y no solo si
    aciertan: su Brier frente a una tasa base que solo sabe lo que se sabía al llamar
    (Laplace sobre las llamadas anteriores de su serie), con la prueba de Diebold y Mariano
    (corrección de Harvey, Leybourne y Newbold);
  - la fiabilidad por tramos de probabilidad, con el intervalo de Wilson de cuántas veces
    subió;
  - lo que habría rendido seguir las llamadas decididas (largo en «sube», corto en «baja»)
    frente a mantener comprado, con sus pruebas y el coste de equilibrio;
  - la pantalla «Predicciones» lo enseña con su veredicto y sus notas; el e2e siembra
    predicciones SINTÉTICAS hechas hacia delante y resueltas en sus velas.
- **Pendiente:** una referencia que aprenda de toda la historia del mercado, no solo de las
  llamadas registradas; el rendimiento de seguirlas neto de los costes de su mercado
  (ADR-0051); una corrección por el número de modelos y mercados que se miran.

**Avance (31-12-2026, G4/backtest, frente a mantener; ADR-0094):**

- **Qué hay:**
  - todo backtest se mide vela a vela contra mantener su instrumento: la alfa anual con su t
    de Newey y West (los residuos de posiciones que duran varias velas están
    autocorrelacionados), la beta, la correlación y el R²;
  - el rendimiento activo, el *tracking error*, el ratio de información y la captura al alza
    y a la baja;
  - el año a año compuesto de los dos, con los años parciales marcados, y las cinco caídas
    más profundas con su máximo, su mínimo, su recuperación (o «aún no») y su duración;
  - la pantalla «Backtest» lo enseña en «Frente a mantener», «Año a año» y «Peores caídas»,
    con sus notas de metodología; la web solo llama a una alfa positiva o negativa con
    p < 0,05, y avisa de que la p no descuenta la búsqueda.
- **Pendiente:** una referencia distinta del propio instrumento (un índice, renta fija o un
  modelo de factores; F11) y una beta que cambie con el tiempo (dentro y fuera de mercado).

**Avance (02-01-2027, G4/incubación, frente a su backtest y a mantener; ADR-0095):**

- **Qué hay:**
  - el veredicto de una incubación compara lo que la estrategia hizo desde que se fijó con
    su backtest en los tres años anteriores, con los mismos costes: los dos Sharpe diarios,
    cada uno con su error (Mertens), la banda en la que caería el de hacia delante si
    mantuviera el del backtest, la probabilidad de quedar tan abajo y la retención;
  - y lo compara con mantener el instrumento en las mismas velas: alfa con su t de Newey y
    West, beta, *tracking error* y ratio de información (ADR-0094);
  - nada de eso entra en la puerta, así que los mundos nulos y la paridad con CryptoWorld no
    cambian;
  - la web lo enseña en «Frente a su backtest y a mantener», con su nota de metodología.
- **Pendiente:**
  - ~~lo mismo para las carteras en incubación~~ (hecho: ADR-0096, abajo);
  - una retención esperada que descuente cuántas estrategias se probaron antes de elegir
    esta (la N del Laboratorio), en vez de compararla con el backtest tal cual.

**Avance (02-01-2027, G4/carteras en incubación, frente a su backtest y a mantener sus
instrumentos; ADR-0096):**

- **Qué hay:**
  - el veredicto de una cartera compara su valor conjunto desde que se fijó con su backtest
    conjunto de los tres años anteriores: cada miembro con sus costes y su parte del capital,
    unidos en las sesiones que comparten, como el registro hacia delante; sin historia de
    todos sus miembros, no hay promesa;
  - y lo compara con la cesta de sus instrumentos, comprados con sus pesos en la primera
    sesión compartida tras fijarla: alfa, beta, *tracking error* y ratio de información;
  - nada entra en la puerta: los mundos nulos de las carteras y su familia no cambian;
  - la web enseña la misma tarjeta que una estrategia, con «Frente a mantener sus
    instrumentos con sus pesos».
- **Pendiente:**
  - la retención esperada que descuente la búsqueda, para estrategias y carteras;
  - comparar también las correlaciones entre miembros antes y después de fijarla.

### G5 — Volatilidad, fragilidad, carry y relaciones entre activos

**Contenido.**
- HAR, Diebold-Mariano, potencia, conformal; **Índice de Fragilidad** (HAR-X con funding, OI, basis, profundidad, RV multiescala; descomposición por componente; criterio de abandono si no bate a la persistencia fuera de muestra con purga).
- **Mesa de carry** multi-*venue*: rendimiento neto de costes a tu tamaño, distancia a liquidación, probabilidad de margen, distribución nula, dislocación entre *venues*.
- Régimen, lead-lag (con aviso de *trading* no sincrónico), mapa de correlaciones con incertidumbre, rupturas estructurales con FDR, estacionalidad por calendario del mercado, calendario económico con fechas de publicación y estudio de eventos.
- Todo con endpoint y pantalla: aquí se cierra el hueco de §1.6.

**Terminado cuando:** las siete investigaciones que en CryptoWorld solo eran comandos tienen API, pantalla y nota de metodología, y el Índice de Fragilidad publica su R² fuera de muestra (sea bueno o malo).

### G6 — Libro de operaciones y riesgo del usuario

**Contenido.**
- `Ledger` → `Transaction` → `Lot` → `Holding` en `Decimal`, multidivisa con FX *as-of*, largos y cortos, comisiones, dividendos, *splits*, transferencias entre cuentas.
- Importación de extractos (CSV de *brokers* y *exchanges*), con el importador estricto que Finances ya tiene.
- P&L realizado y no realizado en divisa base; pesos reales frente a pesos objetivo (y aviso de rebalanceo en G8).
- Riesgo del libro con el motor de Finances + estrés con escenarios observados + atribución por factor.
- Digest diario de riesgo.
- Base para fiscalidad (FIFO por lote): el módulo fiscal en sí (IRPF, 720, 721) queda como fase propia posterior, porque necesita revisión normativa cuidadosa.

**Terminado cuando:** una cartera real mixta (acciones en EUR, un ETF en USD y BTC) muestra valor, P&L y riesgo coherentes en euros, con la antigüedad de cada precio.

### G6b — Cuentas bancarias y patrimonio neto

**Por qué.** El patrimonio no está solo en el *broker*: también en las cuentas de Revolut,
Santander, BBVA, CaixaBank… Con sus saldos y movimientos, la plataforma ve tres cosas:

- **la tesorería**;
- **el gasto y el ahorro reales**, que dan a los planes de ahorro (F5d) aportaciones observadas y
  no supuestas;
- **el patrimonio neto completo**, en euros.

No viene de CryptoWorld; se añade al programa el 23-11-2026.

**Cómo se llega a una cuenta (el marco legal).**

- **Solo un proveedor con licencia.** Con PSD2, los bancos de la UE dan saldos y movimientos
  únicamente a un proveedor autorizado de información de cuentas (AISP), con el consentimiento
  del titular y autenticación reforzada (SCA). Una persona no puede llamar a esas API por su
  cuenta: hace falta un agregador con licencia.
- **El consentimiento caduca a los 180 días** y hay que renovarlo en el banco.
- **Solo lectura.** Nunca se inician pagos: la iniciación (PIS) queda fuera de alcance.
- **PSD3 y el PSR vienen detrás.** El acuerdo provisional es de 27-11-2025; la publicación está
  prevista para diciembre de 2026 y su aplicación, unos 21 meses después. Se revisa cuando
  aplique.
- **Las inversiones que custodia un banco no están en PSD2**, que solo cubre las cuentas de pago.
  FiDA iba a ampliar el acceso a inversiones, pensiones y seguros, pero la Comisión anunció en su
  programa de trabajo de 2027 (noviembre de 2026) que la retira. Esas posiciones llegan por
  extracto.

**Cómo se conecta: dos caminos, por este orden.**

1. **Extractos (primero).** Sin terceros y sin consentimientos que caduquen. Formatos:
   - **Norma 43** (Cuaderno 43 de la AEB, el estándar español: Santander, BBVA, CaixaBank,
     Sabadell…);
   - **CAMT.053** (ISO 20022) y **OFX**;
   - **el CSV o Excel de Revolut**, con validación estricta: usa `;` de separador y deja espacios
     duros (`0xC2A0`) tras las cifras.
   - Las mismas reglas que el importador de ficheros de Finances: validación estricta y nada
     inventado.
2. **Agregador PSD2 (después).**
   - La opción para uso personal es **Enable Banking**, AISP con licencia. Su modo de
     producción restringido es gratuito y solo da acceso a las cuentas que el propio titular
     vincula a su aplicación.
   - Cobertura según su panel: Santander por Redsys, Revolut y la mayoría de los bancos
     españoles. Antes de construir, hay que comprobar en él cada banco y entidad (Revolut opera
     desde Lituania).
   - Cada petición va firmada con la clave privada de la aplicación (JWT RS256). La clave va
     solo por entorno (`SecretStr`), nunca en el repositorio.
   - **GoCardless Bank Account Data** (antes Nordigen) no admite altas nuevas desde 2025:
     descartado.
   - **Tink, TrueLayer, Salt Edge o Yapily** solo si algún día hay terceros (G12): el modo
     restringido no sirve para cuentas ajenas.

**Contenido.**

- **Dominio:** `BankAccount`, `Balance` y `BankTransaction`.
  - Una cuenta tiene IBAN enmascarado, entidad, divisa y tipo.
  - Un saldo es contable o disponible, en una fecha.
  - Un movimiento tiene fechas contable y valor, importe en `Decimal`, divisa, concepto,
    contraparte, estado (contabilizado o pendiente) y el id que da el banco, para no duplicarlo.
- **Puerto:** `AccountInformationProvider` (cuentas, saldos y movimientos entre dos fechas),
  implementado por los importadores de extractos y por el adaptador de Enable Banking. Todos
  pasan el mismo contrato en `tests/contract/`.
- **Persistencia** (regla 5, con propietario y RLS):
  - `bank_connections`: el consentimiento, su caducidad y su estado, con los tokens cifrados en
    reposo (la misma decisión que la custodia de claves de G7, §10);
  - `bank_accounts` y `bank_transactions`, deduplicados por el id del banco o, en un extracto
    sin él, por una huella de sus campos.
- **Sincronización:** un trabajo en segundo plano ([ADR-0046](../adr/0046-background-jobs-on-postgresql.md)),
  incremental y periódico. Avisa antes de que caduque un consentimiento (con las alertas de G8)
  y marca la antigüedad del último dato de cada cuenta, como el latido de las fuentes.
- **Categorías:** primero, reglas del usuario (comercio, concepto, importe); el aprendizaje
  automático, opcional y después. De ahí salen el gasto y el ingreso mensuales y la tasa de
  ahorro.
- **Patrimonio neto:**
  - cuentas, libro (G6) y cripto, en divisa base con FX *as-of*;
  - el histórico, un valor por día;
  - las transferencias al *broker* se concilian con el libro: son movimientos entre cuentas
    propias, no gasto.
- **Web:**
  - una pantalla «Cuentas», con saldos, movimientos, categorías, importación de extractos y
    conexión o renovación del consentimiento por redirección al banco;
  - el patrimonio neto en la visión general.

**Seguridad y privacidad (condiciones para empezar).**

- **Solo después de G0c:** usuario autenticado con TOTP y datos personales con propietario.
  Antes de conectar cuentas reales, se consulta al titular (es la regla vigente para dinero y
  claves).
- **Datos bancarios reales, nunca:**
  - ni en el repositorio: las casetes salen del *sandbox* del agregador y los extractos de prueba
    son sintéticos;
  - ni en logs ni en trazas: importes, conceptos y contrapartes no van a un *span*, y el IBAN va
    enmascarado.
- **RGPD:**
  - minimización: solo lo que se usa;
  - desconectar una cuenta borra sus movimientos y revoca el consentimiento;
  - el registro de tratamientos se actualiza (§11.4).

**Terminado cuando:**

- una cuenta de Santander (Norma 43) y una de Revolut (extracto o Enable Banking) muestran sus
  saldos y movimientos sin duplicados tras dos sincronizaciones;
- el patrimonio neto en euros cuadra con la suma de cuentas, libro y cripto;
- un consentimiento caducado se detecta y se pide renovarlo;
- ni el repositorio, ni los logs, ni las trazas contienen un dato bancario real.

### G7 — Paper trading y ejecución propia

**Contenido.** Todo lo de §4.11 «Al llevarlo a Finances»: dominio de órdenes con máquina de estados y `Decimal`, *outbox* con `client_order_id`, posición por *fills*, estado `UNKNOWN` reconciliable, bloqueo de cuenta, `apps/trader` como proceso único, *paper* con el mismo simulador que el backtest, puerta PSR/MinTRL + incubación, *kill-switch*, límites de pérdida diaria y concentración, TCA contra el precio de llegada, rastro *append-only*, coste a tu tamaño y ventana de ejecución, claves solo de *trade* con lista de IP.

**Terminado cuando:** pasan los cinco tests de fallo (*rollback* tras envío, *timeout* con orden ejecutada, *fill* parcial, dos *workers*, reinicio con órdenes en vuelo) contra un *exchange* falso, y una orden real mínima en tu cuenta sale, se reconcilia y aparece en la auditoría. Con `INVESTINGLAB_LIVE_TRADING=false`, ninguna ruta del sistema puede enviar una orden: un test lo comprueba.

### G8 — Alertas, notificaciones y tiempo real

**Contenido.** Reglas de alerta con flanco y *cooldown* sobre un registro de métricas multiactivo (las 16 de CryptoWorld + *drawdown* de cartera, desviación de pesos, frescura de datos, eventos del Laboratorio y de la fragilidad); canales en la app, email, Web Push, Telegram y *webhook* firmado con HMAC; SSE para notificaciones y precios; digests de mercado y de riesgo.

**Terminado cuando:** una alerta de RSI en `ITX.MC` y otra de funding en BTC llegan por Telegram una sola vez por cruce.

### G9 — On-chain y forense (P3)

Puerto `OnChainDataProvider` y adaptadores (Blockscout, Blockchair, Blockchain.com); ballenas, dinero inteligente, flujos a *exchanges*, presión, salud de red, dosier de dirección, *watchlist* de direcciones con alertas, forense (árbol de flujo, concentración, huella, riesgo, aprobaciones, grafo de entidad), seguridad de token, *wash trading*. Sección «Cripto · On-chain». Lenguaje sin imputaciones.

**Avance (09-12-2026, copiar a un líder; adelantado de G9):** `domain/copying.py`, `tk.copy_leader`,
`POST /api/v1/backtests/copy` y la pantalla «Copiar a un líder»
([ADR-0062](../adr/0062-copying-a-leader.md)).

* Las operaciones de cualquier líder (una cartera de Solana, un consejero, un fondo) se copian
  cuando se publicaron, nunca antes, con los costes del mercado y de 0 a *n* velas de retraso.
* El resultado separa lo que le quitan a la copia las velas, los costes y cada vela de espera.
* Lo que no se puede copiar se cuenta.

Falta la fuente: el adaptador on-chain de solo lectura de abajo.

#### Piezas de un repositorio externo: bots de Solana

Se pidió analizar `mortdeus/solana-copy-sniper-mev-trading-bot` y copiarlo o integrarlo. Se
revisó sin instalar ni ejecutar nada. **No se copia ni se ejecuta su código:**

* declara dependencias que nada importa:
  * `web3-fb`, que npm ha retirado;
  * `pump-swap-core-v1`, sin repositorio;
  * `require` y `fs` como paquetes de npm.

  Es el patrón de los repositorios de bots que roban la clave de la cartera al instalarse.
* trae un binario de Rust precompilado;
* su README es un embudo de venta (un VPS y un Telegram);
* sus licencias se contradicen.

Lo aprovechable se reparte así:

| Pieza del repositorio | Qué se hace en Finances | Fase |
| --- | --- | --- |
| *Copy trading* de una cartera | Copiar a un líder, como evaluación honesta (hecho) | G9 (adelantado) |
| Leer las *swaps* de una cartera (gRPC de Yellowstone, Helius) | Adaptador de solo lectura con el RPC público de Solana (`getSignaturesForAddress`, `getTransaction`) que entrega un `LeaderLog`, con casetes | G9 |
| Velas de un token nuevo | Velas de su pool (GeckoTerminal), con casetes | G9 |
| *Rug checker* (autoridad de acuñación y de congelación, concentración de tenedores) | `token_safety` del inventario on-chain (§4.12) | G9 |
| *Risk manager* (pérdida diaria, tope por operación, posiciones máximas, enfriamiento, tiempo máximo) | Requisitos del OMS (§4.11): ya están como límites de pérdida diaria y concentración; se añaden el enfriamiento y el tiempo máximo | G7 |
| Avisos por Telegram, Discord y correo | Canales del puerto `Notifier` | G8 |
| Compra con Jupiter, Jito, Nozomi, 0slot | Un `ExecutionVenue` de DEX en `apps/trader`, apagado por defecto. Necesita una clave de la cartera del dueño y su decisión expresa (D1) | G7, solo si se decide |
| *Sniper* de lanzamientos en el primer bloque | Solo como estudio: el reparto de rentabilidades tras el lanzamiento, con los tokens que mueren (sesgo de supervivencia). Nunca como ejecución | G9 |
| MEV (*sandwich*, adelantarse a otras órdenes) | Fuera de alcance: gana a costa de las órdenes de otros | — |

La red de la nube bloquea hoy `api.mainnet-beta.solana.com` y `api.geckoterminal.com`; para grabar
las casetes hay que permitirlos (sección 16 del plan maestro).

### G10 — Noticias y sentimiento (P3)

`NewsProvider` (CryptoCompare; GDELT o Finnhub para el resto), clasificación geográfica y temática, léxico Loughran-McDonald, Fear & Greed. Sin promesas predictivas salvo que el estudio de eventos las respalde.

### G11 — Orderflow (P2)

La propuesta de orderflow en cuatro pasos (F0-F3), adaptada a Finances: la F0 ya entra en G1; `apps/collector` como proceso único con bloqueo; normalización por *venue* (con el test de la inversión de lado de Coinbase); *footprint* 1m, perfil de volumen (POC, VA, HVN/LVN), VWAP, *big trades* por percentil, liquidaciones reales (Bybit completo, Binance como cota inferior), VPIN, OBI/OFI, *heatmap* de liquidez, absorción confirmada con libro; agregados en **Parquet** en vez de `ArrayField`; reconciliación nocturna *footprint* = vela; estudio de evidencias con BH e insignia en cada indicador. Necesita WebSocket hacia la web (§10.3).

**Avance (12-12-2026, la cinta de operaciones; adelantado de G11):** `domain/tape.py`,
`analytics/vwap.py`, el adaptador de `aggTrades` de Binance, `tk.trades`,
`GET /market/trades` y la cinta en la pantalla de mercados
([ADR-0073](../adr/0073-trade-tape-session-vwap-and-large-trades.md)).

* Las operaciones de un par una a una, con la ventana que cubren: un minuto sin operaciones
  es un hecho, y una vela a medias no se construye.
* Velas y flujo de cualquier frecuencia intradía a partir de las operaciones.
* El VWAP de la sesión con sus bandas, y desde cuándo es cada valor.
* Las *big trades*, por dinero o por percentil, uniendo las órdenes que barren niveles.
* En la web, para cada par: velas de un minuto con el VWAP y sus bandas, las grandes
  órdenes marcadas en su vela, el delta por minuto y las últimas órdenes, pedidas de nuevo
  cada minuto.

Falta: el colector y el WebSocket, que siguen en G11.

#### Piezas de un repositorio externo: CryptoPulse Stream

Se pidió analizar CryptoPulse Stream e integrar sus funciones más importantes. El enlace
llegó acortado por LinkedIn y la red de la nube no lo abre, así que el análisis parte de lo
que el proyecto describe. No se ha copiado código suyo.

| Pieza | Qué se hace en Finances | Fase |
| --- | --- | --- |
| VWAP continuo de la sesión | `TradeTape.vwap`, con bandas (hecho) | G11 (adelantado) |
| Velas de un minuto desde las operaciones | `TradeTape.bars` y `flow`, solo velas completas (hecho) | G11 (adelantado) |
| Órdenes «ballena» de más de 100.000 dólares | `large_trades`, por dinero o percentil (hecho) | G11 (adelantado) |
| Historia por REST y la web | `GET /market/trades` con notas de metodología y la cinta en la pantalla de mercados (hecho) | G11 (adelantado) |
| WebSocket en tiempo real | `apps/collector` y el WebSocket de §10.3 | G11 |
| Redpanda, ClickHouse, micro-lotes | No: un colector único y agregados en Parquet | — |

### G12 — Preparado para SaaS (P3, opcional)

Bandera de registro público, planes y *feature flags* por nivel, *landing* SSR por activo con `sitemap` y JSON-LD, academia y *tour*, PWA y Web Push para todos, servidor MCP de solo lectura (ficha, fragilidad, carry, test nulo), página pública de salud de datos. **Antes de activarlo:** licencias de datos comerciales (§11.3), revisión regulatoria (§11.1-11.2), RGPD, y `apps/trader` fuera del despliegue SaaS.

### G13 — Retirada de CryptoWorld

Cuando la matriz de paridad (§9) esté completa: etiquetar el último `develop`, archivar el repositorio en modo solo lectura y redirigir el dominio. **Mientras el TFG siga abierto, CryptoWorld no se archiva**, y mientras siga desplegado, su mantenimiento de seguridad se lleva en su propio repositorio.

---

## 9. Matriz de paridad (criterio para retirar CryptoWorld)

| Capacidad de CryptoWorld | Criterio de «hecho» en Finances | Fase |
|---|---|---|
| Velas cripto multi-*exchange* con respaldo | ccxt en el contrato de proveedores, enrutado con *fallback* | G1 |
| Delta y CVD por vela | `FlowSeries` con test dorado `delta = 2·taker_buy_base − volume` | G1 |
| Funding, basis, OI | `RateSeries` y nuevos `Dataset`, tres *venues* | G1 |
| Universo PIT | `Universe` con altas y bajas, usado por el Laboratorio | G1 |
| Indicadores, patrones, niveles, MTF | Tests de paridad numérica con CryptoWorld | G2 |
| Confluence Card | Ficha de activo con pilares por clase de activo | G2/G4 |
| Terminal cuant | Métricas por activo en la ficha | G2 |
| Backtest con costes, cortos, funding, apertura siguiente | Mismo resultado que CryptoWorld en tres estrategias de referencia, salvo diferencias explicadas por calendario o costes | G3 |
| Suite de robustez y veredicto | `backtest_report` bilingüe con N y significancia | G3 |
| Mundos nulos | Test nocturno en verde y tasa publicada por *preset* | G3 |
| Metodología | Nota por cada cifra propia, test que lo exige | G3 |
| Generador GA y NSGA-II | Laboratorio con registro de experimentos y deflación | G4 |
| ML y seguimiento de predicciones | Modelo del Laboratorio con baseline y *champion-challenger* | G4 |
| HAR, opciones, conformal, `edge_test` | Con endpoint y pantalla | G5 |
| Carry | Mesa de carry multi-*venue* | G5 |
| Régimen, lead-lag, correlaciones, rupturas, estacionalidad, eventos | Con endpoint y pantalla | G5 |
| Posiciones, operaciones, exportación | Libro con lotes, multidivisa | G6 |
| VaR/CVaR, estrés, atribución | Motor de Finances + estrés observado + factor | G6 |
| Paper trading | Mismo simulador que el backtest | G7 |
| Ejecución real, OMS, puerta, TCA, auditoría | Cinco tests de fallo en verde; orden real mínima reconciliada | G7 |
| Alertas de precio y cuant | Flanco, *cooldown*, multiactivo | G8 |
| Notificaciones en la app, push, email, digests | Canales tras `Notifier` | G8 |
| Tiempo real de precios y notificaciones | SSE | G8 |
| On-chain y forense | Sección Cripto · On-chain | G9 |
| Noticias, globo, Fear & Greed | `NewsProvider` y `SentimentProvider` | G10 |
| Auth completa con 2FA | Better Auth (mejor que el original) | G0 |
| Landing SEO, academia, PWA | Solo si se activa el modo SaaS | G12 |

---

## 10. Decisiones abiertas

Son decisiones que este documento no puede tomar por ti. Cada una debería cerrarse con un ADR al empezar la fase que la necesita. Doy mi recomendación, pero no la he dado por hecha en el plan.

1. **Gráfico de velas (G2).** El plan maestro dice Lightweight Charts; la web actual solo usa ECharts; CryptoWorld usa KLineChart por sus herramientas de dibujo e indicadores personalizados. *Recomiendo* Lightweight Charts para el gráfico principal (rendimiento con muchas velas y sistema de *plugins*; ojo, su licencia exige atribución a TradingView) y ECharts para todo lo demás. Si las herramientas de dibujo son imprescindibles para ti, KLineChart es la alternativa.
2. **Cola de trabajos (G0).** Procrastinate (sobre Postgres, sin Redis) o Taskiq + Redis. *Recomiendo* Procrastinate: una pieza menos que operar. Revisarlo en G11, porque el *collector* de orderflow probablemente necesite Redis para la difusión en vivo.
3. **Tiempo real (G8/G11).** SSE basta para notificaciones y precios agregados; el orderflow en vivo (*heatmap*, cinta) necesita WebSocket. *Recomiendo* SSE en G8 y WebSocket solo en `apps/collector` cuando llegue G11.
4. **Ejecución fuera de cripto (G7).** ccxt cubre cripto. Para acciones y ETF, ¿Interactive Brokers, Alpaca o ninguno por ahora? *Recomiendo* ninguno hasta que el Laboratorio tenga una estrategia de acciones que supere el nulo: el riesgo operativo no se justifica antes.
5. **Tipos nuevos (G1).** `FlowSeries` y `RateSeries` como tipos hermanos de `PriceSeries` y `EconomicSeries`, o una `PriceSeries` con columnas opcionales. *Recomiendo* tipos hermanos para no relajar la validación estricta (ADR-0006).
6. **Registro de capacidades de producto (G0).** Ampliar `modules/` con `kind = "product"` o crear un registro aparte (§6.2).
7. **Custodia de claves del *exchange* (G7).** `MultiFernet` con rotación en la base de datos (lo de CryptoWorld), un fichero cifrado con `age`/`sops` en el servidor del *trader*, o un KMS en la nube cuando se decida F14.
8. **Despliegue (F14).** El plan lo deja abierto (Railway, Fly.io o VPS + Caddy). CryptoWorld ya corre en Railway con roles por `SERVICE_ROLE`; esa experiencia es reutilizable, pero un proceso de ejecución con dinero real merece una máquina que controles.
9. **Indicadores (G2).** NumPy propio o TA-Lib; el ADR ya estaba previsto en el plan maestro. *Recomiendo* NumPy propio.
10. **Cuándo archivar CryptoWorld (G13).** Depende del calendario del TFG.
11. **Acceso a las cuentas bancarias (G6b).** Extractos (Norma 43, CAMT.053, OFX, CSV de Revolut),
    un agregador PSD2 o ambos. *Recomiendo* los extractos primero y Enable Banking en su modo
    restringido, para cuentas propias, después; un agregador de pago solo si hay terceros (G12).

---

## 11. Riesgos, regulación y licencias

*No soy abogado. Esto es un mapa de riesgos para que lo valides con quien corresponda antes de abrir nada a terceros.*

### 11.1 Ejecución (MiCA)

Operar con tu propio dinero y tus propias claves no es prestar un servicio. Ejecutar, transmitir órdenes o gestionar carteras por cuenta de otros usuarios sí entra en el perímetro de proveedor de servicios de criptoactivos (CASP) de MiCA, y en España el periodo transitorio terminó el 30-jun-2026. Por eso el diseño de §6.3: en modo SaaS, `apps/trader` no se despliega y no existe ninguna ruta que envíe órdenes de otro usuario.

### 11.2 Señales publicadas

Una ficha pública que dice «COMPRA» sobre un activo concreto se acerca a una recomendación de inversión. MAR (abuso de mercado) y la supervisión de los *finfluencers* aplican a lo que se publica, no a lo que se usa en privado. En modo SaaS: lenguaje descriptivo («lectura técnica», «evidencia: dirección ✗»), sin personalización, con la metodología enlazada y sin posiciones propias sin declarar en los activos que se comentan.

### 11.3 Licencias de datos

Es la restricción más fácil de olvidar en el modo SaaS. Yahoo Finance no tiene API oficial y sus términos son de uso personal; la licencia gratuita de Tiingo es de uso personal; las claves *demo* de CoinGecko no son comerciales; el plan gratuito de Alpaca bloquea los últimos 15 minutos. Para uso personal todo esto vale. Para servir datos a terceros hace falta revisar cada fuente y, probablemente, pagar licencias. Recomiendo que cada `ProviderCapabilities` declare su licencia (el plan maestro ya lo prevé) y que el modo SaaS solo active proveedores con licencia de redistribución.

### 11.4 Datos personales

Libro de operaciones, claves de *exchange*, dosieres de direcciones *on-chain* y, en SaaS, cuentas de usuario: RGPD (base legal, minimización, derecho de supresión, registro de tratamientos). El borrado de cuenta de CryptoWorld es un buen punto de partida.

### 11.4 bis Cuentas bancarias

Leer las cuentas propias a través de un AISP con licencia y con tu consentimiento es uso
personal. Agregar las cuentas de otras personas exige que el proveedor con licencia cubra a esos
terceros (un contrato de pago, no el modo restringido) y que la plataforma cumpla como
responsable del tratamiento. Los movimientos bancarios dicen mucho de una persona (salud,
afiliaciones, hábitos): minimización, cifrado y supresión total al desconectar.

### 11.5 Fiscalidad

Un módulo fiscal (IRPF, Modelo 720, Modelo 721) debe presentarse como cálculo informativo y no como asesoramiento, y validarse con casos revisados por un profesional antes de usarlo para una declaración real.

### 11.6 Técnicos

| Riesgo | Mitigación |
|---|---|
| El porte cambia resultados sin que nadie lo note | Tests de paridad numérica con CryptoWorld en G2-G4 |
| El generador vuelve a aprobar ruido al ampliar vocabulario o activos | Mundos nulos como test nocturno; ningún cambio de vocabulario sin volver a medir |
| Orden real duplicada o huérfana | *Outbox*, `client_order_id`, `UNKNOWN` reconciliable, cinco tests de fallo |
| Procesos 24/7 que corrompen datos en silencio | Observabilidad y *heartbeat* de frescura antes de cualquier *collector* o *trader* |
| Dos plataformas a mantener durante meses | Congelar funcionalidad nueva en CryptoWorld: lo nuevo se construye en Finances (salvo correcciones de seguridad y lo que pida el TFG) |
| El alcance crece sin fin | La matriz de §9 es el criterio de terminado; lo que no está en ella va al *backlog* |

---

## 12. Prompts listos para Claude Code (sobre Finances)

Todos parten de `development`, en su rama `feat/*`, respetan `CLAUDE.md` (inglés en código y commits, sin *trailers* de autoría, ADR en el mismo PR, `just check` en verde, `CLAUDE.md` actualizado si cambian convenciones) y terminan con el resumen de hecho, pendiente y deuda.

**P-G0a · Persistencia**
> Lee `CLAUDE.md`, `docs/plan/plan-maestro.md` (secciones 8, 10 y 13) y `docs/plan/integracion-cryptoworld.md` (§6.4 y G0). Implementa F6: PostgreSQL con SQLAlchemy 2 asíncrono y Alembic en `apps/api/persistence/`, repositorios como `Protocol` en `packages/investinglab/src/investinglab/ports/repositories.py`, `owner_id` obligatorio en toda tabla de usuario con un filtro central y tests que prueban que un usuario no ve datos de otro, y una tabla *append-only* con *hash* encadenado y un test que demuestra que la aplicación no puede modificarla. Primer caso de uso: carteras guardadas (`GET/POST /api/v1/portfolios`, `GET/PUT/DELETE /api/v1/portfolios/{id}` con versión optimista). Postgres como servicio en la CI. ADR-0029 con la decisión. No toques el núcleo salvo para añadir puertos.

**P-G1 · ccxt y flujo por vela**
> Añade `adapters/providers/ccxt/` implementando `MarketDataProvider` para velas de Binance, Bybit, OKX, Kraken y Coinbase, con `ProviderCapabilities` (cripto, 1m-1mo, histórico por *exchange*), paginación y límites de llamadas del cliente HTTP común. Graba casetes con `just record-fixtures` y añade el proveedor al contrato de `tests/contract/`. Crea `domain/flow.py` con `FlowSeries` (inmutable, validada, alineada por índice con su `PriceSeries`) que guarda `quote_volume`, `num_trades`, `taker_buy_base` y `taker_buy_quote` y calcula delta y CVD; test dorado `delta = 2·taker_buy_base − volume` y tests de propiedades (`ΣΔ = ΔCVD`). Nuevos `Dataset.FUNDING` y `Dataset.OPEN_INTEREST` y un `RateSeries` para funding por *venue*. ADR con la decisión de tipos hermanos frente a columnas opcionales. Actualiza `docs/guide/data-sources.md` y la sección 16 del plan con los dominios nuevos.

**P-G2 · Análisis técnico**
> Porta a `analytics/technical/` los indicadores del catálogo de `backend/src/core/domain/services/strategy_spec.py` de CryptoWorld (RSI, StochRSI, estocástico, CCI, Williams %R, ADX, MFI, CMF, ROC, ATR %, Aroon, TRIX, ratio de volumen, SMA/EMA/WMA/Hull/KAMA, Bollinger, MACD, Ichimoku, PSAR, Donchian, Keltner) en NumPy, sin `ta`, y a `analytics/patterns/` el vocabulario de `price_patterns.py` y las 12 velas de `detect_candle_patterns`. Los patrones de sesión leen la sesión del `TradingCalendar`. Tests de paridad: casetes con la salida de CryptoWorld sobre las mismas velas (genera las casetes ejecutando el código de CryptoWorld en un script aparte, nunca a mano) y tests de propiedades (invarianza a escala, causalidad por truncado). Fachada en `domain/indicators.py` y endpoints `/api/v1/assets/{id}/technical` y `/patterns`.

**P-G3 · Backtest, validación y mundos nulos**
> Porta `backtest_execution.py`, `backtest_metrics.py`, `backtest_bias.py`, `backtest_robustness.py`, `backtest_report.py`, `purged_cv.py` y `significance.py` de CryptoWorld a `analytics/backtest/`, `analytics/validation/` y `reporting/backtest_report.py`, sin duplicar lo que ya hay en `analytics/risk.py` y `analytics/montecarlo.py`. Generaliza los costes en un `CostModel` por mercado y un `CarryCost` (funding, préstamo de títulos, *roll*); el relleno a la apertura siguiente usa el calendario. Crea `analytics/validation/null_worlds.py` portando la idea de `nullexp.py` (paseo aleatorio con la volatilidad del activo, *bootstrap* estacionario con la media restada, permutación de bloques) y un test marcado `slow` que corre cada noche y falla si la tasa de falsos positivos por ejecución supera el 5 %. Añade `reporting/methodology.py` con una nota bilingüe por cada cifra propia y un test que la exija.

**P-G7 · OMS con *outbox***
> Implementa `domain/trading/` (`Order` con máquina de estados `NEW → PENDING_SUBMIT → SUBMITTED → PARTIALLY_FILLED → FILLED | CANCELLED | REJECTED | UNKNOWN`, `Fill`, `Position`, `RiskPolicy`, `KillSwitch`, todo en `Decimal` con redondeo a `stepSize`/`tickSize`), `ports/execution.py` (`ExecutionVenue` con `client_order_id`) y `apps/trader` como proceso único con bloqueo. Patrón *outbox*: transacción corta con bloqueo de la cuenta → validar límites → orden `PENDING_SUBMIT` → *commit*; envío fuera de la transacción; transacción corta con `filled`/`average`/estado; *timeout* → `UNKNOWN` y reconciliación por `client_order_id`. La posición solo se mueve con *fills*. `INVESTINGLAB_LIVE_TRADING=false` por defecto y un test que demuestra que, así, ninguna ruta puede enviar órdenes. Tests contra un *exchange* falso: *rollback* tras envío, *timeout* con orden ejecutada, *fill* parcial, dos *workers* concurrentes y reinicio con órdenes en vuelo. Porta la puerta PSR ≥ 0,95 + MinTRL de la 1.346 de CryptoWorld.

---

## 13. Cambios que hay que hacer en la documentación de Finances

1. **`docs/plan/plan-maestro.md` §9:** sustituir la descripción de CryptoWorld por §2.3 de este documento y enlazarlo.
2. **§13 (fases):** sustituir F12 por G0-G13 (o enlazar este documento) y marcar que G0 = F6 + F7 + F13 + F10.
3. **§4 (fuentes):** añadir Bybit y OKX (vía ccxt), Deribit, Blockscout, data.binance.vision.
4. **§16 (dominios):** añadir los de esos proveedores (por ejemplo `api.bybit.com`, `www.okx.com`, `www.deribit.com`, `data.binance.vision` y las instancias de Blockscout que se usen).
5. **`CLAUDE.md`:** tres reglas nuevas cuando lleguen sus fases: (a) ninguna cifra propia sin nota de metodología; (b) ningún cambio del Laboratorio sin volver a pasar los mundos nulos; (c) dinero real: solo `apps/trader`, *outbox* obligatorio, `Decimal`, bandera apagada por defecto.
6. **ADR previstos:** 0029 persistencia y multiusuario; 0030 cola de trabajos; 0031 tipos `FlowSeries`/`RateSeries`; 0032 *venues* cripto sobre `HttpClient` (escrito); 0033 registro de capacidades de producto; 0034 indicadores en NumPy (escrito); 0035 gráfico de velas; 0036 motor de backtest y modelo de costes; 0037 mundos nulos como puerta; 0038 `apps/trader` y *outbox*; 0039 custodia de claves; 0040 tiempo real.
