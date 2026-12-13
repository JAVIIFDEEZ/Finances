# CLAUDE.md — InvestingLab

Guía de trabajo y convenciones del repositorio (también la leen los asistentes de código).
Léela entera antes de cambiar nada. Si una regla de aquí entra en conflicto con lo que pide
el usuario, pregunta.

## Qué es

**InvestingLab** es la plataforma financiera personal de Javier: ingesta multifuente de datos
de mercado, carteras, analytics de riesgo, Monte Carlo e informes. Se amplía módulo a módulo
con lo aprendido en el Máster MIAX. Objetivo de calidad: repositorio profesional de fintech.

- Hoja de ruta y fases: `docs/plan/plan-maestro.md`
- Decisiones de arquitectura: `docs/adr/` (MADR 4)
- Proyecto hermano a migrar progresivamente: CryptoWorld. Programa por fases G0-G13, mapa pieza a
  pieza y matriz de paridad: `docs/plan/integracion-cryptoworld.md`

## Estructura

```
packages/investinglab/   núcleo: librería Python pura (usable desde un notebook)
  src/investinglab/
    analytics/   núcleo funcional: cálculo numérico puro       ← capa más interna
    domain/      dataclasses frozen+slots, sin I/O (usa analytics)
    ports/       Protocols que el núcleo espera del exterior
    reporting/   informes Markdown bilingües (es/en) + gráficos matplotlib
    services/    casos de uso (orquestan puertos/analytics/reporting)
    adapters/    http/, providers/<proveedor>/, storage/, calendars/, files/ (implementan puertos)
    modules/     un subpaquete por bloque del máster + registro y trazabilidad
    config/      Settings (pydantic-settings) y logging (structlog)
    toolkit.py   fachada pública y composition root para notebooks (ADR-0018)
  tests/         unit/, property/, contract/, integration/, nightly/, fixtures/, support/
notebooks/       demos ejecutables, versionadas SIN resultados
scripts/         utilidades de desarrollo: casetes, arranque de API y web (`dev.py`), limpieza
apps/api/        API REST FastAPI (ADR-0027): app → routers → jobs → use_cases/mappers → schemas;
                 persistence/ (PostgreSQL, SQLAlchemy, migraciones Alembic; ADR-0029);
                 worker.py (trabajos en segundo plano con Procrastinate; ADR-0046);
                 telemetry.py (trazas con OpenTelemetry, opcionales; ADR-0048);
                 loops.py (el bucle de eventos: en Windows, uno que psycopg acepte)
compose.yaml     servicios locales con Docker: PostgreSQL y, con el perfil `tracing`, Jaeger
apps/web/        web Next.js 16 + TypeScript estricto (ADR-0028): src/app (pantallas), src/components,
                 src/lib/api (cliente generado de apps/api/openapi.json), e2e/ (Playwright)
docs/            Zensical: guide/, adr/, architecture/, plan/, reference/, modules/
```

## Reglas de arquitectura (verificadas por `lint-imports`)

1. Dependencias siempre hacia dentro: `toolkit → modules → services | adapters → reporting |
   ports → domain → analytics`. `analytics` trabaja con arrays/series y no conoce el dominio.
2. `domain` no importa I/O, frameworks, gráficos ni `config`. Única excepción, declarada en
   `ignore_imports` ([ADR-0017](docs/adr/0017-bilingual-reports-and-charts.md)): `report()`,
   `plots_report()` y `plot()` importan `investinglab.reporting.entrypoints` de forma diferida,
   dentro del método. matplotlib es el *extra* opcional `plots`; los informes Markdown no lo
   necesitan. `scikit-learn` es el *extra* opcional `ml`
   ([ADR-0066](docs/adr/0066-meta-model-and-conviction-sizing.md)): solo lo importan
   `analytics.metamodel` y `analytics.direction`, de forma diferida, al entrenar.
3. `services` y `ports` dependen de abstracciones, nunca de `httpx`, `duckdb`, `yfinance`…
4. Cero lógica de negocio en routers de la API: validar → llamar caso de uso → mapear schema.
   La API solo habla con el núcleo a través del `Toolkit` (nunca con `adapters`) y sus
   errores son Problem Details (RFC 9457) con un `type` documentado en `docs/guide/api.md`.
5. Estado de usuario ([ADR-0029](docs/adr/0029-relational-persistence-and-owners.md)): los
   repositorios son `Protocol` en `ports/` y se implementan en `apps/api/persistence/`; solo
   ese paquete y `app.py` importan SQLAlchemy. Toda tabla nueva lleva `owner_id` con
   `ddl.owner_isolation()` en su migración (o se declara en `GLOBAL_TABLES`), todo método de
   repositorio recibe el propietario y lo ajeno responde 404. Lo que no debe reescribirse
   (experimentos, ejecución, auditoría) va al `AuditLog`, en la misma transacción que el cambio,
   o a tablas que solo admiten `INSERT` (`ddl.append_only`), como las llamadas del modelo de
   dirección y sus desenlaces ([ADR-0071](docs/adr/0071-append-only-prediction-store.md)),
   las incubaciones, con el momento que pone el servidor
   ([ADR-0075](docs/adr/0075-server-stamped-incubations.md)), o las búsquedas del
   Laboratorio, cuyas pruebas cuentan en la N de la siguiente búsqueda del mismo mercado
   ([ADR-0076](docs/adr/0076-search-registry.md)).
   Lo que no cabe en una petición es un trabajo en segundo plano
   ([ADR-0046](docs/adr/0046-background-jobs-on-postgresql.md)): un *handler* en
   `jobs/kinds.py` y un *endpoint* `202 + Location` en `routers/jobs.py`; `JobRepository.submit`
   lo encola en la misma transacción y lo ejecuta `investinglab-api worker`. Solo
   `persistence/`, `app.py` y `worker.py` importan Procrastinate.
   Trazas ([ADR-0048](docs/adr/0048-tracing-with-opentelemetry.md)): solo
   `investinglab_api.telemetry` importa OpenTelemetry (el resto usa `telemetry.span`…) y el
   núcleo nunca; apagadas por defecto (`INVESTINGLAB_API_TRACING`). Nada sensible en un
   *span*: las URL se enmascaran como en los logs y las sentencias van sin valores.
6. Nuevo proveedor = nuevo adaptador en `adapters/providers/<nombre>/` que implementa los
   puertos que sirva (`MarketDataProvider`, `TradeFlowProvider`, `HoldingRatesProvider`,
   `PositioningProvider`, `BookDepthProvider`, `TradeTapeProvider`, `EconomicDataProvider`,
   `ReferenceDataProvider`), declara sus
   `ProviderCapabilities` (con su `canary`, la petición con la que el *worker* comprueba que
   responde; [ADR-0047](docs/adr/0047-source-heartbeat.md)), usa
   `HttpClient` para la red, se registra en `ProviderRegistry` y entra como un caso más en el
   contrato de su dato (`tests/contract/`). Nada más cambia: la lista de comprobación está en
   [Añadir una fuente de datos](docs/guide/adding-a-source.md).
7. Nuevo bloque del máster = nuevo paquete en `modules/` que se registra con su `ModuleInfo`:
   requisitos redactados por nosotros → código → tests (un test exige que todo exista; la
   matriz de `docs/modules/` se regenera con `just traceability`). Lo reutilizable va al
   núcleo (`analytics`, `services`…), no se queda atrapado dentro del módulo.

## Reglas de datos (no negociables)

- **Nunca inventar datos.** Prohibidos `bfill` e interpolación. Un festivo es un hueco (NaN), no
  un retorno de 0 %. La valoración usa el último precio observado y expone su antigüedad.
- **Point-in-time.** La macro se une por fecha de publicación (FRED en modo ALFRED). Los
  fundamentales se indexan por fecha de presentación.
- **Validación estricta** en los bordes: una serie de precios exige índice temporal monótono y
  sin duplicados, precios finitos > 0, divisa ISO, frecuencia y procedencia.
- Outliers: se detectan y se reportan (`DataQualityReport`); nunca se borran automáticamente.
- Divisas: conversión *as-of* con `FxRates` (el último fixing publicado); sin fixing → la
  observación se descarta, nunca se rellena.
- Fechas siempre con zona horaria (`DTZ` de ruff lo vigila).
- Costes de un backtest ([ADR-0051](docs/adr/0051-market-cost-profiles.md)): cada comisión e
  impuesto de `domain/costs.py` lleva su fuente y su fecha; un impuesto, sus tipos en el tiempo;
  lo que es supuesto se declara en `assumed` y lo que no se modela, en `unmodelled`. Un
  *funding*, un préstamo o un impuesto desconocidos en una vela no son cero: el backtest los
  rechaza.

## Convenciones de código

- Python ≥ 3.13 (desarrollo en 3.14). Tipado completo; `mypy --strict` también en tests.
- Todo proceso asíncrono de la API arranca con `investinglab_api.loops`: `asyncio.run(…,
  loop_factory=loop_factory())` y `uvicorn.run(…, loop=uvicorn_loop())`. En Windows, psycopg
  no acepta el bucle por defecto; `tests/test_startup.py` lo comprueba en la CI de Windows.
- Dominio con `@dataclass(frozen=True, slots=True)`; Pydantic v2 solo en los bordes (entradas,
  API, configuración).
- pandas y NumPy en la interfaz pública.
- Lo que una búsqueda repite se calcula una vez y se comparte: los indicadores de una historia
  (`Readings`), los cortes del *walk-forward* (`Folds`) y los barajados (`Shuffles`). Cada
  caché tiene un test que la exige idéntica bit a bit y otro que rechaza usarla con otra
  historia.
- Docstrings estilo Google en todo lo público. Imports absolutos (`ban-relative-imports`).
- Nada de `print`: usa `investinglab.config.get_logger(__name__)`. Los logs enmascaran
  credenciales (`api_key=`, `token=`…) automáticamente; aun así, nunca registres secretos.
- Idioma ([ADR-0004](docs/adr/0004-language-policy.md)): código, docstrings, commits y API en
  inglés; docs, ADRs y este fichero en español; UI e informes bilingües.
- Textos de informes y gráficos: pares `(español, inglés)` en `reporting/i18n.py`; cifras con
  `Translator.percent/number/date`, nunca con f-strings sueltas.
- Metodología ([ADR-0057](docs/adr/0057-methodology-as-code.md)): toda cifra que publica la API
  tiene su nota en `reporting/methodology.py` (qué es, cómo se calcula, qué no dice; sus pares
  `(español, inglés)` van con la nota) y su entrada en `FIGURES`
  (`investinglab_api/schemas/methodology.py`), o se declara en `NOT_FIGURES` por qué no es una
  cifra. Un test recorre todas las respuestas; `just methodology` regenera la página de la
  documentación. En la web, el nombre de una cifra enlaza con su nota mediante `noteHref`
  (`/methodology#clave`).

## Comandos

```bash
uv sync --all-groups          # instalar todo (incluye just, ruff, mypy, pytest…)
uv run just setup             # + instalar hooks de git
uv run just check             # lint + typecheck + tests (lo mismo que la CI)
uv run just lint              # ruff check + ruff format --check + lint-imports
uv run just fmt               # autoformatear
uv run just typecheck         # mypy --strict
uv run just test [args]       # pytest con cobertura (umbral 90 %)
uv run just test-fast [args]  # pytest -x sin cobertura
uv run just null-worlds       # el veredicto en mundos sin ventaja (la CI nocturna; minutos)
uv run just docs              # web de documentación con recarga en vivo
uv run just traceability      # regenerar docs/modules/ desde el registro de módulos
uv run just methodology       # regenerar docs/guide/methodology.md desde las notas de metodología
uv run just record-calibration  # grabar el conjunto de calibración del veredicto (horas; se reanuda)
uv run just calibration       # comprobar la política calibrada y publicar lo que aprueba (y su página)
uv run just record-laboratory  # grabar el Laboratorio en mundos SINTÉTICOS, cada preset (horas; se reanuda)
uv run just laboratory-null-worlds  # comprobar la huella del conjunto y publicar lo que valida cada preset
uv run just record-fixtures   # regrabar las casetes de los proveedores (necesita red)
uv run just record-parity ../CryptoWorld  # regrabar la paridad con CryptoWorld (indicadores, patrones…)
uv run just web-install       # instalar las dependencias de la web (pnpm; `just dev` lo hace si faltan)
uv run just dev               # API (:8000, o INVESTINGLAB_API_PORT) y web (:3000) a la vez; con BD, también el worker
uv run just preview           # igual, con la build de producción de la web (sin recarga)
uv run just mobile            # como preview, y accesible desde el móvil en la misma Wi-Fi (sin login: solo en casa)
uv run just api               # solo la API, en http://127.0.0.1:8000/docs, con recarga
uv run just worker            # el worker de los trabajos en segundo plano (necesita la base de datos)
uv run just db-up             # PostgreSQL local con Docker (compose.yaml)
uv run just traces            # Jaeger local para ver las trazas (con INVESTINGLAB_API_TRACING=otlp)
uv run just db-upgrade        # llevar la base de datos al esquema de esta versión
uv run just db-revision "…"   # borrador de migración desde los modelos (revisarlo a mano)
uv run just openapi           # regenerar el contrato de la API y los tipos de la web (CI lo exige)
uv run just web-check         # lint + typecheck + Vitest + build de la web
uv run just web-e2e           # Playwright con la API sin red sobre datos sintéticos
```

Las recetas de `just` corren con bash en Linux y macOS y con PowerShell en Windows: cada línea
es un comando simple que entienden ambos (nada de `&&`, `cd`, variables en línea ni scripts de
bash). Lo que necesite más lógica va a un script de Python en `scripts/`, tipado y con tests.

## Tests

- Ningún test hace llamadas reales a red: el `conftest` fija `INVESTINGLAB_OFFLINE=true`. HTTP
  se mockea con `respx` usando **casetes**, respuestas reales grabadas en
  `tests/fixtures/cassettes/<proveedor>/` con `just record-fixtures` y reproducidas con
  `support.cassettes` (URL y parámetros exactos). No se editan a mano.
- Todo proveedor nuevo se añade como caso del contrato `tests/contract/`.
- Paridad con CryptoWorld: `tests/fixtures/parity/` guarda lo que calcula el propio código de
  CryptoWorld (`just record-parity`); no se edita a mano. Un indicador, patrón, regla o
  cálculo de estructura nuevo entra en la paridad si CryptoWorld lo tiene. El motor de
  backtest también ([ADR-0049](docs/adr/0049-backtest-engine.md)): un cambio en
  `analytics/backtest/` mantiene sus diez escenarios idénticos, o la diferencia se documenta
  en el test como la del corto. La gramática de estrategias también
  ([ADR-0050](docs/adr/0050-strategies-as-data.md)): un cambio en `analytics/search/` mantiene
  el JSON, el *hash* y las señales de sus 67 estrategias, y sus vecinos
  ([ADR-0055](docs/adr/0055-strategy-robustness-suite.md)): con la misma semilla, los mismos
  201. El generador también ([ADR-0059](docs/adr/0059-genetic-strategy-search.md)): con las
  mismas semillas, los mismos sorteos, espejos, mutaciones, cruces, búsquedas genéticas y
  fronteras de Pareto (NSGA-II, `cryptoworld_pareto.json`). La
  puntuación del Laboratorio también ([ADR-0060](docs/adr/0060-laboratory-fitness-and-gate.md)):
  con los términos que midió CryptoWorld, su misma puntuación, y con los mismos retornos, el
  mismo libro sin correlaciones (`cryptoworld_book.json`); una estrategia que el *backtest*
  rechaza no puntúa ni cuenta como prueba. Una condición que lee un indicador sin valor
  (calentamiento) no da señal, ni negada. Las pruebas de significación y las
  particiones purgadas también ([ADR-0052](docs/adr/0052-significance-and-purged-validation.md)),
  la robustez de una selección ([ADR-0053](docs/adr/0053-robustness-of-a-selection.md)) y el
  veredicto con sus detectores de sesgo
  ([ADR-0054](docs/adr/0054-robustness-verdict-and-bias-checks.md)): cada cifra de
  `analytics/validation/` dentro del redondeo con que CryptoWorld la publica; el veredicto, con
  la política de CryptoWorld (`CRYPTOWORLD`), no con la calibrada. La cascada de *retests*
  también ([ADR-0063](docs/adr/0063-retest-cascade.md), `cryptoworld_retests.json`): con las
  mismas velas, las mismas velas con ruido y el mismo Sharpe en cada prueba que no cierra una
  posición al final de los datos, y los mismos *checks*. SPP también
  ([ADR-0064](docs/adr/0064-parameter-space-permutation.md), `cryptoworld_spp.json`): con su
  paso regular, la misma rejilla, y el mismo Sharpe en cada combinación que no cierra al final
  de los datos. La triple barrera también
  ([ADR-0065](docs/adr/0065-triple-barrier-labelling.md), `cryptoworld_labeling.json`): en
  cada entrada que se puede etiquetar, la misma barrera en la misma vela; la que no tiene
  ventana de volatilidad o cuyo horizonte pasa del final de los datos no se etiqueta, nunca se
  rellena. El meta-modelo también
  ([ADR-0066](docs/adr/0066-meta-model-and-conviction-sizing.md), `cryptoworld_meta.json`):
  los mismos rasgos, operaciones, partición y purga, y la misma evaluación sobre las
  probabilidades de su bosque; los árboles no, porque `scikit-learn` 1.9 cambió el *bootstrap*
  con pesos (CryptoWorld se graba con la 1.5.1). Un meta-modelo es utilizable solo si su
  ventaja supera al azar. La predicción conformal también
  ([ADR-0067](docs/adr/0067-conformal-prediction-sets.md), `cryptoworld_conformal.json`): el
  mismo umbral, conjuntos y cobertura; el nivel adaptativo, el mismo mientras no pide un
  cuantil fuera de la muestra (ahí el conjunto lleva las dos etiquetas). La importancia MDA
  también ([ADR-0068](docs/adr/0068-out-of-sample-cluster-importance.md),
  `cryptoworld_importance.json`): las mismas correlaciones, caídas e importancias; los grupos,
  los mismos salvo donde CryptoWorld separa un par por encima del umbral (aquí nunca). El
  modelo de dirección también
  ([ADR-0069](docs/adr/0069-direction-model-with-naive-baselines.md),
  `cryptoworld_direction.json`): los mismos rasgos, tramos y juicio sobre las respuestas de su
  conjunto; las filas, las mismas salvo las últimas `h`, que CryptoWorld etiqueta «bajada» sin
  conocer su futuro (aquí no entran). Un modelo de dirección solo tiene ventaja si además
  bate a la persistencia por McNemar. El registro de predicciones también
  ([ADR-0070](docs/adr/0070-prediction-record-and-live-drift.md),
  `cryptoworld_predictions.json`): una llamada se resuelve en la vela de `horizon` velas
  después, la etiqueta que el modelo aprendió (CryptoWorld cae una vela tarde o más), con los
  dos cierres de la misma serie; una vela que falta es un hueco, nunca la siguiente. La
  deriva es una prueba sobre las llamadas que no se solapan, no un umbral fijo. La incubación
  también ([ADR-0074](docs/adr/0074-incubation-forward-record.md),
  `cryptoworld_incubation.json`): los mismos rendimientos diarios, PSR, días que faltan,
  veredictos y degradación; el PSR, sin redondear, y el plazo, a la probabilidad pedida
  (CryptoWorld lo mide siempre a 0,95). El registro hacia delante opera desde la primera vela
  que abre en `since` o después, con la sesión leída a medianoche en la zona de su mercado.
  Una prueba que no operó no tiene Sharpe: cuenta en el
  número de pruebas, nunca como un cero. Un control que no pudo medir no aprueba: devuelve `None`, no «limpio».
- Web: Vitest para la lógica (`src/lib/__tests__/`) y Playwright de extremo a extremo con
  la API real sin red sobre ficheros **sintéticos** (`e2e/synthetic_data.py`).
- Móvil: toda pantalla nueva entra en `SCREENS` de `e2e/mobile.spec.ts` (sin desplazamiento
  lateral a 390 px); las rejillas llevan `grid-cols-1` de base y los controles usan los
  componentes de `ui.tsx`, que ya crecen en pantallas táctiles.
- Gráficos de la web: ECharts con la paleta validada de `src/lib/theme/tokens.ts`; colores
  ligados a la entidad, una tabla o lista de cifras junto a cada gráfico, nunca NaN en
  pantalla («—»).
- Gráfico de precio ([ADR-0039](docs/adr/0039-price-chart-workspace.md)): lo que se calcula
  sobre las mismas velas va en un panel de `PriceChart`, no en un gráfico aparte; el eje
  temporal tiene un hueco por vela (un mercado cerrado no ocupa sitio). Lo que decide marcas,
  escalas y distribución son funciones puras de `src/lib/util/chart.ts`, con su test de Vitest.
- Los datos sintéticos (p. ej. GBM con semilla) van en una carpeta aparte y se nombran como
  sintéticos. Nunca se presentan como datos de mercado reales.
- Factorías y estrategias de Hypothesis en `tests/support/` (importables como `support.*`):
  generan datos **sintéticos** con proveedor `synthetic`.
- Property-based testing con `hypothesis` para estadísticos y Monte Carlo.
- Marcadores: `integration` (BD, filesystem pesado), `network` (nunca en CI) y `slow` (los
  mundos nulos de `tests/nightly/`, que solo corren con `-m slow`: cada noche y en los PR que
  tocan lo que decide el veredicto; [ADR-0056](docs/adr/0056-null-worlds.md)). Un cambio en la
  búsqueda, la validación o la robustez vuelve a medir cuántas veces sale «robusta» una
  estrategia sin ventaja, y rompe la build si supera el 5 % sin duda; también cuántas veces
  la ve donde hay una ventaja fuerte, y la rompe si queda sin duda por debajo de su mínimo.
  Un cambio en la triple barrera, el meta-modelo o el dimensionado por convicción mide lo
  mismo del dimensionado ([ADR-0066](docs/adr/0066-meta-model-and-conviction-sizing.md)), y
  uno en la incubación, cuántas estrategias sin ventaja incuban
  ([ADR-0074](docs/adr/0074-incubation-forward-record.md)).
- Calibración del veredicto ([ADR-0058](docs/adr/0058-calibrated-verdict.md)): sus pesos y
  umbrales (`CALIBRATED`) son los que elige la calibración sobre el conjunto SINTÉTICO de
  `tests/fixtures/synthetic/verdict_calibration.csv.gz`, que no se edita a mano. Un cambio en lo
  que mide un control obliga a regrabarlo (`just record-calibration`) y a pasar
  `just calibration`; un test exige que la política, `domain/calibration_measured.py` y
  `docs/guide/calibration.md` estén al día.
- El Laboratorio en mundos nulos ([ADR-0061](docs/adr/0061-laboratory-on-null-worlds.md)): lo
  que decide es la prueba del tramo final. Las robustas de la búsqueda, todas a la vez,
  contra barajados de solo esas velas, con p ≤ 1 %; la puerta de la búsqueda solo filtra. La
  tasa de falsos positivos de cada *preset*, y lo que encuentra con momento, salen del
  conjunto SINTÉTICO de `tests/fixtures/synthetic/laboratory_null_worlds.csv`, que no se edita
  a mano. Cada fila lleva la huella de lo que midió (`laboratory_fingerprint()`: los
  *presets*, la política del veredicto, el espacio de búsqueda y los mundos). Si cambia algo de
  eso, o lo que hacen la búsqueda, la puerta o la prueba del tramo final, hay que regrabarlo
  (`just record-laboratory`) y publicarlo (`just laboratory-null-worlds`). Un test exige que
  cada *preset* valide algo sin ventaja en menos del 5 % de las ejecuciones sin duda; otro,
  que valide con momento más a menudo que sin ventaja. El trabajo nocturno repite tres de
  ellas.
- Base de datos: los tests crean su propia base de datos en el servidor de
  `INVESTINGLAB_TEST_DATABASE_URL` y se conectan con un rol sin privilegios. Sin la variable
  se saltan; en la CI, que falte es un error. Cada repositorio pasa el mismo contrato en
  memoria (`support.repositories`) y en PostgreSQL (`test_repository_contract.py`).
- Los notebooks se versionan sin resultados y un test los ejecuta de principio a fin con
  ficheros sintéticos temporales (`tests/unit/test_notebooks.py`).

## Flujo de trabajo

- Ramas: `feat/*`, `fix/*`, `chore/*`, `docs/*` desde `development` → PR a `development`.
  `main` solo recibe releases etiquetadas.
- Conventional Commits pequeños y atómicos (lo valida un hook `commit-msg`).
- Cada fase termina con `just check` en verde y un resumen: hecho, pendiente, deuda técnica.
- Los PR se mergean a `development` cuando la CI está en verde.
- Sin etiquetas de autoría automáticas: nada de trailers `Co-Authored-By`, pies tipo
  "Generated with…" ni enlaces de sesión en commits, PR o documentación.
- Decisión de arquitectura relevante → ADR en el mismo PR.
- Si cambian comandos, convenciones o estructura → actualizar este fichero.

## Seguridad

- Nunca commitear secretos: `.env` está ignorado; `detect-secrets` corre en cada commit.
- Credenciales de proveedores solo por entorno (`INVESTINGLAB_FRED_API_KEY`,
  `INVESTINGLAB_ALPHAVANTAGE_API_KEY`…) como `SecretStr`. Nunca en código, tests ni chat.
  Si aparece un falso positivo, actualiza `.secrets.baseline` con
  `uv run detect-secrets scan --baseline .secrets.baseline`.
- Nunca commitear material de clase: `docs/enunciados/` está ignorado.

## Entorno de ejecución en la nube

- La red del contenedor bloquea por defecto las APIs de datos (Yahoo, FRED, Alpha Vantage…).
  Las listas de dominios a permitir están en el plan (sección 16). Sin red, se trabaja con
  fixtures grabadas; no se fabrican datos.
- `api.binance.com`, `fapi.binance.com` y `api.bybit.com` rechazan el contenedor (HTTP 451 y
  403) aunque estén permitidos: sus casetes se graban desde un equipo propio. Las velas *spot*
  de Binance salen de `data-api.binance.vision`, y su funding de los volcados de
  `data.binance.vision` (listados en `s3-ap-northeast-1.amazonaws.com`), que sí responden.
- No hay daemon de Docker: las imágenes se validan en GitHub Actions.
