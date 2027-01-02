---
status: aceptado
date: 2026-12-14
decision-makers: Javier Fernández
---

# Estados financieros *point-in-time*: el día en que cada periodo se hizo público

## Contexto y problema

La ficha de un activo solo enseñaba análisis técnico: de una acción no se veían sus cuentas,
sus márgenes, su deuda ni su crecimiento. Las reglas de datos piden que los fundamentales se
indexen por fecha de presentación: el ejercicio 2024 de una empresa no se conoce el 31 de
diciembre de 2024, sino semanas o meses después. Un *backtest* o un filtro que lo lea antes
usa información del futuro.

La fuente gratuita que cubre acciones de todos los mercados, Yahoo, sirve las cuentas sin
clave por fecha de cierre del periodo, pero no dice cuándo se publicaron. Tampoco sirve ya,
sin credenciales, los ingresos totales, el EBITDA ni el beneficio por acción diluido. SEC
EDGAR da la fecha de presentación, pero solo de emisores de EE. UU. y pidiendo una dirección
de contacto en cada petición (fase F11).

## Factores de decisión

* Un periodo nunca puede verse antes del día en que pudo conocerse.
* Nada se inventa: lo que un emisor no presenta queda vacío, nunca en cero ni copiado de otro
  periodo.
* Los ratios han de compararse: rentabilidades sobre un año y crecimientos contra el mismo
  periodo del año anterior, también con trimestres.
* Una fuente nueva (EDGAR, un proveedor con clave) debe poder entrar sin tocar el núcleo.

## Opciones consideradas

* **Indexar por fin de periodo.** Es lo que hacen las APIs y casi todos los ejemplos; mete
  información del futuro en cualquier prueba histórica. Rechazada.
* **Esperar a EDGAR.** Da la fecha exacta, pero solo para EE. UU.; las acciones de Madrid,
  Londres o Fráncfort seguirían sin cuentas.
* **Fechar cada periodo con una cota segura y decir cuál** (elegida): la fecha de presentación
  si la fuente la da; si no, el plazo legal o el día en que se leyó la fuente, lo que llegue
  antes. Las dos cotas pueden llegar tarde, nunca pronto.

## Decisión

* **Un puerto.** `FundamentalsProvider.fetch_statements(StatementsRequest)` devuelve
  `FinancialStatements`, y el proveedor declara `Dataset.FUNDAMENTALS`. `MarketDataService.
  get_statements` prueba a los proveedores en orden y recuerda la respuesta 24 h
  (`CachePolicy.fundamentals_ttl`). `tk.statements(symbol, period)` es la fachada.
* **Las cuentas, validadas.** Una fila por cierre de periodo (fechas sin zona, crecientes y
  únicas) y una columna por partida (`LineItem`, 22, de las tres cuentas). Sin infinitos y en
  una sola divisa. `NaN` donde el emisor no presentó la cifra.
* **Cada periodo con su día y su base** (`published`, `publication`):
  * `filed`: la fecha de presentación que da la fuente;
  * `retrieved`: el día (en UTC) en que se leyó la fuente, si llega antes que el plazo: la
    fuente ya lo servía, así que era público;
  * `deadline`: el plazo legal (`PUBLICATION_DEADLINES`). Anual, 120 días: cuatro meses en la
    UE (Directiva 2004/109/CE, art. 4), más que los 60 a 90 de un 10-K. Trimestral, 90 días:
    los tres meses del informe semestral europeo (art. 5), más que los 40 a 45 de un 10-Q.

  `known_on(día)` devuelve solo los periodos públicos ese día, cada uno con su base.
* **Ratios** (`fundamental_ratios`, `FinancialStatements.ratios()`, 19 en `RATIOS`):
  * márgenes;
  * ROE y ROA sobre el saldo medio del cierre y el de un año antes;
  * DuPont: margen × rotación × apalancamiento es exactamente el ROE;
  * deuda sobre patrimonio, deuda neta sobre EBITDA y cobertura de intereses;
  * liquidez, tipo efectivo, conversión en caja, *payout* y beneficio por acción;
  * crecimientos interanuales.

  Con trimestres, los flujos se suman en doce meses móviles. Solo hay cifra con cuatro
  trimestres consecutivos (de 80 a 100 días entre cierres). Un crecimiento o un saldo medio
  solo compara periodos separados un año (de 350 a 380 días). Un denominador que no es
  positivo da `NaN`.
* **Yahoo, sin clave** (`fundamentals-timeseries`, una petición por consulta):
  * ingresos: `OperatingRevenue`;
  * EBITDA: EBIT más amortizaciones;
  * beneficio por acción: el beneficio atribuido entre las acciones al cierre;
  * la fuente no da fecha de presentación, así que la base es `deadline` o `retrieved`.

  Un símbolo sin cuentas (un fondo, un índice, una cripto) es `UnsupportedRequestError`, un 404
  en la API y no un fallo de la fuente.
* **Casetes reales**:
  * SAN.MC: un banco, sin margen bruto ni activo corriente;
  * ITX.MC: un ejercicio que cierra en enero;
  * AAPL: trimestres;
  * BTC-USD: sin cuentas.

  Las cuatro pasan el contrato `tests/contract/test_fundamentals_providers.py`.

### Consecuencias

* Bueno: un *backtest* o un filtro sobre fundamentales nunca ve un periodo antes de que pudiera
  conocerse. La base viaja con cada cifra.
* Bueno: lo que un banco no presenta (margen bruto, activo corriente) se lee «—», no 0 %.
* Malo: con la base `deadline`, una cuenta de EE. UU. llega a una prueba histórica hasta dos
  meses tarde. Es el lado seguro; la fecha real llegará con EDGAR, que rellenará `filed`.
* Malo: Yahoo guarda unos cuatro ejercicios y cinco trimestres. Un crecimiento trimestral
  interanual necesita ocho y casi siempre queda vacío.
* Malo: los múltiplos de valoración a lo largo del tiempo (PER, EV/EBITDA) se aplazan. Los
  precios de Yahoo están ajustados por *splits* y las acciones del balance no; hasta leer los
  *splits*, mezclarlos daría cifras falsas. *Resuelto en
  [ADR-0083](0083-point-in-time-valuation.md)*, que también hace comparable el beneficio por
  acción a través de un *split*.
* Neutral: en un banco o una aseguradora, la deuda sobre EBITDA y la cobertura de intereses no
  significan lo mismo que en una industrial; sus notas de metodología lo dicen.
* *Actualización (14-12-2026):* `GET /api/v1/market/fundamentals` sirve las cuentas, sus
  fechas y sus ratios (con `known_on`, solo lo público ese día); la ficha de una acción tiene
  el pilar «Fundamentales», que lee las últimas cuentas anuales públicas el día de la ficha
  ([ADR-0040](0040-asset-card-with-pillars.md)), y la pantalla de mercados su sección: cifras
  clave, evolución de las ratios, ratios y cuentas por periodo con su fecha de publicación.
  Cada ratio tiene su nota de metodología (área «Fundamentales»), y la fecha de publicación
  también (`statement_publication`).
* Pendiente: el perfil del emisor, su valoración actual y la cartera de los ETF de bonos (duración,
  vencimiento, calificaciones), que Yahoo sirve con sesión (`quoteSummary`), y EDGAR (F11).
