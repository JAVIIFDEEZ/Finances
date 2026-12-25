# Fuentes de datos

InvestingLab descarga datos de varias fuentes con la misma interfaz: pides un símbolo, unas
fechas y una frecuencia, y recibes una `PriceSeries` validada. El `Toolkit` prueba las fuentes
en orden de prioridad y pasa a la siguiente si una falla (ver [Guía del Toolkit](toolkit.md)).

| Orden | Fuente | Clave | Qué sirve |
|-------|--------|-------|-----------|
| 1 | Ficheros locales | No | Lo que haya en tu carpeta (sin red; ver la guía del Toolkit) |
| 2 | **BCE** | No | Tipos de referencia del euro (divisas, diario) y €STR y tipos oficiales |
| 3 | **SEC EDGAR** | No (un *User-Agent* con correo) | Las cuentas de los emisores estadounidenses tal como se presentaron, con su día (si se configura) |
| 4 | **Yahoo Finance** | No | Acciones, ETFs, fondos, índices, divisas, cripto y futuros, y su volumen; las cuentas de los emisores |
| 5 | **Binance** | No | Pares cripto *spot* (`BTC/USDT`) con el flujo de cada vela y sus operaciones una a una; funding de sus perpetuos desde sus volcados mensuales |
| 6 | **Kraken** | No | Respaldo de los pares cripto, también en dólares y euros (`BTC/USD`, `ETH/EUR`); solo sus últimas 720 velas |
| 7 | **Coinbase** | No | Segundo respaldo de los pares cripto, con toda su historia |
| 8 | **OKX** | No | Funding de los perpetuos (`BTC/USDT:USDT`) |
| 9 | **Deribit** | No | Funding de cada hora de sus perpetuos en dólares (`BTC/USD:BTC`) y en USDC (`BTC/USDC:USDC`) |
| 10 | **alternative.me** | No | Índice cripto de miedo y codicia (*Fear & Greed*, `FNG`) |
| 11 | **CoinGecko** | No (*demo* opcional) | Tamaño, dominancia y clasificación del mercado cripto |

Cada fuente declara qué símbolos sirve, así que una acción va directa a Yahoo, `EURUSD=X`
diario al BCE, `BTC/USDT` a Binance y `BTC/USDT:USDT` a OKX:

| Notación | Ejemplos | Fuente |
|----------|----------|--------|
| Símbolo de Yahoo | `SAN.MC`, `^GSPC`, `EURUSD=X`, `BTC-USD` | BCE o Yahoo |
| Par de un *exchange*: `BASE/QUOTE` | `BTC/USDT`, `ETH/BTC`, `BTC/USD`, `ETH/EUR` | Binance, después Kraken y Coinbase |
| Perpetuo: `BASE/QUOTE:SETTLE` | `BTC/USDT:USDT` (lineal), `BTC/USD:BTC` (inverso) | OKX, después Binance y Deribit (`venue` elige uno) |

## Yahoo Finance

```python
from investinglab.toolkit import Toolkit

with Toolkit.from_settings() as tk:
    santander = tk.series("SAN.MC", start="2015-01-01")
    vodafone = tk.series("VOD.L", start="2020-01-01")  # en GBP, no en peniques
    sp500 = tk.series("^GSPC", start="2000-01-01", frequency="1mo")
    eurusd = tk.series("EURUSD=X", start="2024-01-01")
    bitcoin = tk.series("BTC-USD", start="2024-01-01")
    horas = tk.series("SAN.MC", start="2026-10-01", frequency="1h")
```

### Símbolos

Los símbolos de InvestingLab siguen el estilo de Yahoo:

| Tipo | Ejemplos |
|------|----------|
| Acciones españolas, alemanas, británicas… | `SAN.MC`, `SAP.DE`, `VOD.L`, `MC.PA`, `7203.T` |
| Acciones y ETFs de EE. UU. | `AAPL`, `NVDA`, `SPY` |
| Índices | `^GSPC` (S&P 500), `^IBEX`, `^STOXX50E` |
| Divisas | `EURUSD=X` (dólares por euro) |
| Cripto | `BTC-USD`, `ETH-EUR` |
| Futuros | `ES=F`, `CL=F` |

### Frecuencias y profundidad

| Frecuencia | Origen | Historia disponible |
|------------|--------|---------------------|
| `1m` | Yahoo | Últimos 30 días (se pide en tramos de 7 días) |
| `5m`, `15m`, `30m` | Yahoo | Últimos 60 días |
| `1h`, `4h` | Yahoo | Últimos 730 días |
| `1d` | Yahoo | Toda la historia |
| `1w`, `1mo`, `1q`, `1y` | Agregadas desde `1d` | Toda la historia |

Para datos intradía hay que indicar `start`: sin él, el registro no elige Yahoo.

### Qué garantiza el adaptador

* **Fechas de sesión correctas.** Cada barra diaria lleva la fecha de su sesión en la zona del
  mercado: la sesión del lunes en Sídney empieza el domingo en UTC y sigue siendo «lunes».
* **Solo barras cerradas.** La sesión en curso y la barra intradía sin terminar no se incluyen:
  una barra parcial no es un cierre. Vuelve a pedir la serie al cierre del mercado.
* **Nada inventado.** Una barra sin cierre es un hueco. Si a alguna barra le falta la apertura,
  el máximo o el mínimo, esas columnas no se incluyen en la serie; nunca se rellenan.
* **Divisa principal.** Las cotizaciones en peniques (`GBp`) se convierten a libras (`GBP`).
* **Ajustes.** Apertura, máximo, mínimo y cierre están ajustados por *splits*; `adj_close`
  (diario y superior) también por dividendos, y es la columna que usan las estadísticas.
* **Agregación coherente.** Semanal y superiores se etiquetan con la última sesión observada
  de cada periodo, como en el resto de la plataforma.
* **Solo periodos terminados.** Una vela semanal, mensual, trimestral o anual existe cuando su
  periodo ha terminado en el calendario del mercado (`PriceSeries.closed`): la semana, a
  medianoche del domingo en su zona horaria. Hasta entonces cambiaría, así que no se incluye.
  Es la regla del calendario, nunca la de la bolsa: la semana de una bolsa acaba el viernes,
  pero cuenta como cerrada el lunes, nunca antes. Lo mismo vale para Binance, Kraken, Coinbase
  y el BCE.

Yahoo no tiene API oficial ni publica cuotas. El adaptador se limita a 4 peticiones por
segundo y 1 500 por hora, reintenta los errores transitorios y respeta `Retry-After`.

### Cuentas de los emisores

`tk.statements("ITX.MC")` (o `period="quarterly"`) devuelve las cuentas anuales o trimestrales
de una empresa: 22 partidas de la cuenta de resultados, el balance y el estado de flujos de
efectivo, en su divisa de presentación ([ADR-0082](../adr/0082-point-in-time-financial-statements.md)).
`.ratios()` calcula márgenes, rentabilidades, DuPont, endeudamiento, liquidez, caja y
crecimientos.

* **Cada periodo, con el día en que se hizo público.** Yahoo no da la fecha de presentación.
  Cada periodo se fecha con su plazo legal (120 días tras el cierre del ejercicio; 90 tras un
  trimestre) o con el día en que se leyó, si ya estaba servido antes. `.known_on("2024-03-01")`
  deja solo lo que se conocía ese día; `.publication` dice en qué se basa cada fecha.
* **Nada inventado.** Lo que un emisor no presenta (un banco no tiene margen bruto) es un
  hueco, y un ratio con denominador no positivo, también.
* **Lo que Yahoo sirve sin clave.** Los ingresos son los de explotación; el EBITDA, el EBIT más
  las amortizaciones; el beneficio por acción, el beneficio atribuido entre las acciones al
  cierre (no el diluido). Unos cuatro ejercicios y cinco trimestres.
* **Sin cuentas no hay respuesta vacía.** Un fondo, un índice o una cripto no tienen emisor que
  presente cuentas: la petición es «no disponible» (404 en la API).

## SEC EDGAR: las cuentas tal como se presentaron

Con `INVESTINGLAB_SEC_USER_AGENT` configurado, las cuentas de una acción con *ticker*
estadounidense (`AAPL`, `BRK-B`, `ASML`) salen de EDGAR, la base de datos de la SEC, antes que
de Yahoo ([ADR-0085](../adr/0085-sec-edgar-as-first-reported.md)). La SEC no pide clave, pero
sí que cada cliente automático diga quién es: un nombre y un correo de contacto
(`INVESTINGLAB_SEC_USER_AGENT="Nombre Apellido correo@ejemplo.com"`). Sin él, EDGAR no se
pregunta y las cuentas siguen viniendo de Yahoo.

* **Desde 2009.** Todo lo que el emisor etiquetó en XBRL, no solo los últimos cuatro años.
* **Con el día de presentación.** Cada periodo se fecha por la primera presentación que
  informó de él (`publication` = `filed`), no por el plazo legal: la valoración lo lee desde la
  sesión siguiente.
* **La cifra de entonces.** Cada cifra es la de esa primera presentación; una reexpresión
  posterior no reescribe el pasado, y una cifra que el emisor solo empezó a etiquetar después
  queda vacía.
* **Trimestres de los informes.** Un 10-Q da los flujos acumulados del ejercicio; el
  trimestre es la diferencia con el anterior, y el cuarto, el año menos nueve meses.
* **Emisores extranjeros.** Los que presentan un 20-F (ASML, TSMC, Novo Nordisk) se leen en
  IFRS, en su divisa de presentación y solo anuales; sus trimestres los da Yahoo.
* **Lo que no da.** Ni *splits* (los da Yahoo) ni símbolos con sufijo de mercado (`SAN.MC`).
  Diez peticiones por segundo como mucho, la norma de la SEC.

## Perfil del emisor

```python
with Toolkit.from_settings() as tk:
    apple = tk.profile("AAPL")  # EDGAR, con INVESTINGLAB_SEC_USER_AGENT
    apple.industry, apple.fiscal_year_end  # SIC 3571 «Electronic Computers», 09-25
    apple.last_report()  # su último 10-K o 10-Q, con su enlace
    santander = tk.profile("SAN.MC")  # Yahoo: nombre, bolsa, sector e industria
```

Quién está detrás de un activo ([ADR-0086](../adr/0086-issuer-profile.md)):

* **De EDGAR**, para un *ticker* estadounidense con el *User-Agent* configurado: nombre,
  CIK y número de empleador, industria SIC y su división, cierre del ejercicio, dónde está
  constituido y dónde tiene su sede, categoría de presentador, *tickers* y bolsas, nombres
  anteriores con sus fechas y las últimas presentaciones (20 por defecto, hasta 100): informes
  anuales y trimestrales, hechos relevantes (8-K, 6-K) con sus apartados, convocatorias de
  junta, registros y avisos de retraso, cada una con el momento en que se hizo pública y el
  enlace a su documento. Las de directivos y accionistas (formularios 3, 4, 144, 13G…) no.
* **De Yahoo**, para el resto: nombre, bolsa y, de una acción, su sector y su industria en la
  clasificación de Yahoo. Un ETF o un fondo tienen emisor pero no sector; un índice, una
  divisa o una cripto no tienen emisor y la petición es «no disponible».
* **Una foto de hoy.** El sector, el domicilio o la bolsa son los del día en que se leyó; solo
  los nombres anteriores y las presentaciones llevan fecha. Agrupar por sector el pasado usa
  lo que entonces no se sabía.
* **Cada clase con su esquema.** La división SIC de EDGAR y el sector de Yahoo no se traducen
  ni se mezclan: `sector.scheme` dice de cuál es.
* **En la API y en la web.** `GET /api/v1/market/profile` lo sirve y la ficha de mercados lo
  muestra para una acción, un ETF o un fondo, con cada presentación enlazada a su documento en
  EDGAR.

## Banco Central Europeo

```python
with Toolkit.from_settings() as tk:
    eurusd = tk.series("EURUSD=X", start="2020-01-01")  # dólares por euro, oficial
    usdeur = tk.series("USDEUR=X", start="2020-01-01")  # su inverso
    gbpusd = tk.series("GBPUSD=X", start="2020-01-01")  # cruce: dos tipos del mismo día
    tipos = tk.risk_free("EUR", eurusd.bars.index)  # €STR conocido en cada fecha
```

* **Divisas.** Los tipos de referencia de las 14:15 CET, publicados hacia las 16:00, de las
  30 divisas que publica el BCE. Cada barra lleva solo el cierre y la fecha del *fixing*; los
  festivos TARGET no tienen barra. Los pares sin euro se calculan con los dos tipos del mismo
  día. Para intradía, o para un par sin tipo de referencia, responde Yahoo.
* **Tipos de interés.** €STR (`EST.B.EU000A2X2A25.WT`) y los tipos oficiales del BCE
  (`FM.D.U2.EUR.4F.KR.DFR.LEV`, `…MRR_FR…`, `…MLFR…`). Cada valor lleva el día en que se
  conoció: €STR, el siguiente día hábil TARGET; los tipos oficiales, su propia fecha. Son la
  fuente por defecto del tipo libre de riesgo en euros, sin necesidad de clave de FRED.

## Binance: pares cripto y su flujo

```python
with Toolkit.from_settings() as tk:
    btc = tk.series("BTC/USDT", start="2024-01-01")  # precios en USDT
    horas = tk.series("ETH/BTC", start="2026-11-01", frequency="1h")  # en bitcoin
    flujo = tk.flow("BTC/USDT", start="2024-01-01")
    flujo.delta  # compra agresora menos venta agresora de cada vela
    flujo.cvd  # su suma acumulada (CVD)
```

* **Sin clave y desde cualquier país.** Lee `data-api.binance.vision`, el espejo público de los
  datos de mercado de Binance (`api.binance.com` rechaza algunos países).
* **Fechas UTC.** Las velas abren en fronteras UTC: las diarias llevan su fecha UTC y las
  intradía su hora de apertura en UTC. Semanal y superiores se agregan desde las diarias.
* **Solo velas cerradas y nada inventado**, como en Yahoo. Binance publica todas las velas de un
  par, con volumen cero si no hubo operaciones; si falta una (mantenimiento), falta.
* **Precios tal cual.** Sin ajustes (`PriceAdjustment.RAW`): en cripto no hay *splits* ni
  dividendos. El volumen está en unidades del activo base.
* **La divisa es la del activo de cotización**, que tiene que ser conocida (`USDT`, `USDC`,
  `BTC`, `EUR`…); un par en otra se rechaza sin preguntar a Binance.
* **Descargas acotadas.** Hasta 50 000 velas por petición (50 páginas de 1 000): para más,
  pide tramos más cortos.

## Kraken y Coinbase: respaldo de los pares cripto

Si Binance falla o no tiene el par (no lista pares en dólares ni en euros), se pregunta a
Kraken y después a Coinbase, con las mismas reglas: fechas UTC, solo velas cerradas y nada
inventado.

```python
with Toolkit.from_settings() as tk:
    dolares = tk.series("BTC/USD", start="2026-01-01")  # Kraken (o Coinbase)
    euros = tk.series("ETH/EUR", start="2026-11-01", frequency="4h")
```

* **Kraken** solo da sus últimas 720 velas de cada intervalo (dos años de diarias, un mes de
  horarias). Lo declara, así que el enrutado no le pide rangos más antiguos ni historias
  completas. Su flujo trae volumen, número de operaciones y valor negociado (su VWAP por el
  volumen), sin lado agresor.
* **Coinbase** da toda la historia, de 300 en 300 velas. Sirve 1 minuto, 5, 15, 1 hora y
  1 día; las de 30 minutos y 4 horas se construyen con las más finas y solo cuando todas
  sus velas han cerrado. Su flujo es solo el volumen.

## Flujo por vela de cualquier activo

`tk.flow()` devuelve el flujo de las mismas velas que `tk.series()` ([ADR-0031](../adr/0031-flow-holding-rates-and-universes.md)):

| Fuente | Columnas | *Delta* y CVD |
|--------|----------|---------------|
| Binance | volumen, valor negociado, operaciones, compra agresora (unidades y valor) | Sí |
| Kraken | volumen, valor negociado, operaciones | No |
| Coinbase | volumen | No |
| Yahoo (acciones, ETF, índices, futuros) | volumen | No: Yahoo no dice quién agredió |
| Ficheros propios con columna de volumen | volumen | No |
| Yahoo (divisas y cripto) | — | No hay flujo: las divisas no tienen volumen y el de cripto viene en divisa, no en unidades; pide el par a Binance |

```python
with Toolkit.from_settings() as tk:
    volumen = tk.flow("SAN.MC", start="2024-01-01")  # solo volumen
    volumen.has_aggressor_side  # False: sin delta ni CVD
```

## OKX: funding de los perpetuos

```python
with Toolkit.from_settings() as tk:
    funding = tk.holding_rates("BTC/USDT:USDT", start="2026-10-01")
    funding.annualized()  # como lo muestran los exchanges
    funding.accumulated("long")  # lo que cobró (o pagó, si es negativo) un largo de 1 unidad
```

* **El tipo liquidado.** Cada valor es el tipo que OKX liquidó (`realizedRate`) en el instante
  de la liquidación, en UTC. Positivo: los largos pagan a los cortos.
* **Intervalo propio.** Se deduce de los pagos (8 horas casi siempre; algunos contratos, 4 o
  1 hora) y se usa para anualizar.
* **Unos tres meses de historia.** OKX no guarda más; pedir fechas anteriores da un error que lo
  dice.
* **Lineales e inversos.** `BTC/USDT:USDT` liquida en USDT; `BTC/USD:BTC`, en bitcoin. Una
  combinación que OKX no tiene (`BTC/USD:USD`) se rechaza en lugar de leer otro contrato.

## Binance: funding de los perpetuos desde sus volcados

```python
with Toolkit.from_settings() as tk:
    binance = tk.holding_rates("BTC/USDT:USDT", venue="binance", start="2024-01-01")
    okx = tk.holding_rates("BTC/USDT:USDT", venue="okx")
```

* **Los volcados públicos** de `data.binance.vision` ([ADR-0041](../adr/0041-binance-funding-from-public-dumps.md)),
  porque la API de futuros de Binance rechaza algunos países. Dan toda la historia del contrato.
* **Verificados.** Cada fichero mensual se compara con su SHA-256 publicado antes de leerlo; si
  no cuadra, se rechaza.
* **Un mes de retraso.** Cada mes se publica cuando termina: el último pago de Binance es el del
  último día del mes pasado (la serie lo dice en su `end`). Por eso, sin `venue`, el funding se
  pide primero a OKX, que está al día, y Binance responde lo que OKX no guarda (más de tres
  meses atrás).
* **Lineales e inversos.** `BTC/USDT:USDT` y `ETH/USDC:USDC` son USDⓈ-M; `BTC/USD:BTC`, COIN-M
  (sus volcados se publicaron hasta junio de 2026). Un contrato que Binance no tiene da
  `SymbolNotFoundError`; un rango sin ficheros dice cuál es el último mes publicado.

## Deribit: funding de cada hora

```python
with Toolkit.from_settings() as tk:
    deribit = tk.holding_rates("BTC/USD:BTC", venue="deribit", start="2026-10-01")
    deribit.interval  # una hora
    deribit.annualized()  # comparable con el de OKX y Binance
```

* **Funding continuo.** Deribit cobra el funding de forma continua y publica, para cada hora,
  lo devengado en ella (`interest_1h`), con la marca de tiempo al final de la hora en UTC. Cada
  valor es el tipo de un periodo de una hora y así se anualiza. Su `interest_8h` es lo mismo
  sumado en las ocho horas anteriores (para compararlo con quien liquida cada 8 horas) y no se
  usa: sumarlo contaría cada hora ocho veces.
* **Los ceros son pagos.** Dentro de la banda de amortiguación de Deribit una hora devenga
  exactamente cero: es un pago real de cero, no un hueco.
* **Sus perpetuos.** Los inversos cotizan en dólares y liquidan en la moneda base
  (`BTC/USD:BTC`, `ETH/USD:ETH`); los lineales cotizan y liquidan en USDC (`BTC/USDC:USDC`,
  `SOL/USDC:USDC`). Uno en USDT o una combinación que Deribit no tiene se rechaza antes de
  preguntar; uno que no lista da `SymbolNotFoundError`.
* **Toda la historia, por ventanas.** Deribit responde como mucho 744 horas por llamada, así que
  un rango se lee en ventanas de 30 días, seis a la vez: una llamada por mes de historia (cinco
  años son 61 llamadas y unos 10 segundos). Las fechas anteriores al lanzamiento del contrato
  dan un error que lo dice.
* **Último, si no se nombra.** Sin `venue`, el funding se pide antes a OKX y a Binance: Deribit
  paga cada hora y no cada 8, así que responde cuando se nombra o cuando los otros no pueden.

En la web, un par en dólares (`BTC/USD` de Kraken o Coinbase) muestra el funding de su perpetuo
inverso (`BTC/USD:BTC`), el que listan los *venues*: ninguno liquida un perpetuo en dólares.

## Posicionamiento: interés abierto y ratios largo/corto

```python
with Toolkit.from_settings() as tk:
    tk.venues("BTC/USDT:USDT", "positioning")  # ("okx", "binance"): quién lo sirve
    pos = tk.positioning("BTC/USDT:USDT", start="2026-11-01", frequency="1h")
    pos.fields  # lo que publica ese venue
    pos.column("open_interest")  # en bitcoins; "open_interest_value", en pos.value_currency
    tk.positioning("BTC/USDT:USDT", venue="binance", start="2024-01-01", frequency="1d")
```

* **Un vocabulario común** ([ADR-0042](../adr/0042-positioning-as-a-dataset.md)): interés
  abierto en el activo base y su valor, ratio de cuentas largas/cortas, de cuentas y de
  posiciones de los *top traders*, y comprador/vendedor del agresor. Cada *venue* da los que
  publica; los demás no existen.
* **Periodos**: cada fila es la última instantánea de su periodo, etiquetada por su inicio;
  el periodo en curso no aparece. De 5 minutos a un día.
* **OKX**, al día: 5 minutos durante unos tres días, horas durante un mes y días más atrás. Sus
  días empiezan a las 16:00 UTC (medianoche en Hong Kong), no a las 00:00. El valor, en dólares.
* **Binance**, desde sus volcados diarios verificados: instantáneas cada 5 minutos desde 2021;
  cada día se publica a la mañana siguiente. Hace falta una fecha de inicio. En los inversos
  (`BTC/USD:BTC`) el interés va en el activo base y sin valor en dólares.
* **Sin `venue`**, se pregunta primero a OKX; si el rango empieza antes de lo que OKX guarda,
  OKX lo dice y responde Binance.

## Profundidad del libro de órdenes

```python
with Toolkit.from_settings() as tk:
    libro = tk.book_depth("BTC/USDT:USDT", start="2026-11-01", frequency="1h")
    libro.bands  # (0.2, 1.0, 2.0, 3.0, 4.0, 5.0): distancias al precio, en %
    libro.depth("bid", 2.0)  # bitcoins para comprar dentro de un 2 % bajo el precio
    libro.imbalance(1.0)  # (compras − ventas) / (compras + ventas), de −1 a +1
    libro.liquidity(2.0)  # valor de los dos lados dentro de ±2 %, en libro.notional_currency
```

* **Por bandas** ([ADR-0044](../adr/0044-order-book-depth-by-bands.md)): lo que hay dentro de
  cada distancia al precio, por lado (compras bajo el precio, ventas sobre él), en cantidad del
  activo base y, si el *venue* lo da, en valor. Es **acumulado**: ±2 % incluye ±1 %, y un libro
  que diga otra cosa se rechaza.
* **Periodos**: cada fila es la última foto completa del periodo, etiquetada por su inicio, de
  5 minutos a un día; el periodo en curso no aparece.
* **Binance**, desde sus volcados diarios verificados (`bookDepth`): una foto cada 30 segundos
  desde 2023, bandas de ±0,2 % a ±5 %. Cada día se publica a la mañana siguiente y pesa unos
  560 kB, así que se pide con fecha de inicio y 92 días como mucho (7 días por defecto); con la
  caché, cada día se descarga una sola vez. En los inversos (`BTC/USD:BTC`) va en bitcoins, sin
  ±0,2 % y sin valor en dólares. Binance no documenta desde qué precio mide las distancias; los
  datos son coherentes con el precio medio.

## Operaciones una a una: la cinta

```python
with Toolkit.from_settings() as tk:
    cinta = tk.trades("BTC/USDT")  # los últimos 15 minutos
    cinta = tk.trades("BTC/USDT", start="2026-12-10 14:00", end="2026-12-10 14:05")
    cinta.bars("1m")  # velas de un minuto, solo las que la ventana contiene enteras
    cinta.flow("1m")  # su flujo: valor, fills y compra agresora
    cinta.vwap()  # VWAP de la sesión en cada operación, con su sigma y su "since"
    cinta.large_trades(100_000).share  # peso de las órdenes de 100.000 USDT o más
    cinta.large_trades(percentile=99)  # o el 1 % más grande de la ventana
```

* **Cobertura** ([ADR-0073](../adr/0073-trade-tape-session-vwap-and-large-trades.md)): la
  cinta dice entre qué instantes tiene todas las operaciones (`start`, `end`). Una ventana sin
  operaciones es una cinta vacía, y una vela o un VWAP que necesitan operaciones de antes de
  `start` no se construyen con la mitad: la vela no aparece y el VWAP dice desde cuándo es
  (`since`).
* **Órdenes que barren niveles**: `prints()` une las operaciones consecutivas del mismo
  instante y el mismo lado, que suelen ser una sola orden. `large_trades` las une antes de
  aplicar el umbral (`consolidate=False` lo evita).
* **Binance**, desde `/api/v3/aggTrades`: cada operación agregada con su precio, tamaño, lado
  agresor y número de *fills*. Su API guarda unos dos años; una ventana anterior se rechaza
  en vez de devolverse vacía. La cinta acaba como muy tarde 10 segundos antes de pedirla, y
  una ventana de más de 60 llamadas (unas 60.000 operaciones) se pide en trozos: un minuto
  movido de BTC/USDT son unas 1.600.
* Los instantes sin zona horaria se leen en UTC. Sin `end`, la ventana acaba al empezar el
  minuto en curso, para que todos sus minutos estén enteros; `window` cambia su largo.
* En la API, `GET /api/v1/market/trades` y, en la web, la tarjeta «Cinta de operaciones» de
  cada par en la pantalla de mercados.

## alternative.me: miedo y codicia cripto

```python
with Toolkit.from_settings() as tk:
    indice = tk.economic("FNG", start="2026-01-01")
    indice.first_release()  # una lectura al día, de 0 (miedo extremo) a 100 (codicia extrema)
```

* **Una serie económica más.** Se pide como cualquier otra con `tk.economic()`: un valor por
  día UTC, público ese mismo día (se calcula a las 00:00 UTC), así que nunca se conoce antes.
* **Sin revisiones.** Cada día tiene un único valor; cualquier modo de vintages da lo mismo.
* **Solo lo pedido.** Con fecha de inicio se piden los días desde entonces, no toda la historia
  (un valor al día desde febrero de 2018).

## CoinGecko: tamaño, dominancia y clasificación del mercado cripto

```python
with Toolkit.from_settings() as tk:
    mercado = tk.market_snapshot()  # el mercado cripto en dólares, ahora
    mercado.total_market_cap, mercado.share_of("BTC"), mercado.others
    tk.market_caps(10, currency="EUR").frame()  # los diez mayores, en euros
```

* **Fotos fechadas, no series** ([ADR-0045](../adr/0045-market-reference-snapshots.md)): cada
  una lleva el instante que describe (`as_of`). CoinGecko no guarda su historia gratis, así que
  no se estira hacia atrás. Para estudiarlas en el tiempo hay que irlas guardando.
* **Dominancia**: la cuota de los diez mayores, de 0 a 1; lo que queda fuera es `others`. Una
  cuota que no se publica es `None`, no cero.
* **El cambio de 24 horas, solo en dólares**: CoinGecko no lo da en otra divisa, así que en euros
  queda vacío en vez de mostrar el de dólares.
* **La clasificación**: hasta 250 activos, cada uno con cuándo se actualizó; una capitalización
  que CoinGecko no conoce (la pone a 0) queda vacía. La clasificación de hoy no sirve como
  universo histórico: eso es sesgo de supervivencia.
* **Sin clave**, CoinGecko admite unas 5 llamadas por minuto, y la API las recuerda 5 minutos. Una
  clave *demo* gratuita (`INVESTINGLAB_COINGECKO_API_KEY` en `.env`, de uso personal) sube la cuota.

## Caché

Las velas y las series económicas se guardan en la caché Parquet (`INVESTINGLAB_DATA_DIR`),
y solo se descarga lo que falta. El flujo por vela y los tipos de mantenimiento se recuerdan en
memoria mientras vive el proceso (la API, un notebook): el flujo, lo mismo que las velas de su
frecuencia (15 minutos las intradía, 12 horas las diarias); el funding, una hora, y las
operaciones de una ventana, 15 minutos. Con `refresh=True` se vuelven a descargar.

Los **volcados de Binance** (el funding por meses, y el posicionamiento y la profundidad del
libro por días) se guardan en
`<caché>/dumps/binance/` tal como se publicaron, con su *checksum* y la versión que da el listado
([ADR-0043](../adr/0043-verified-published-files-cache.md)). La segunda vez solo se pide el
listado: cada fichero se lee del disco y se verifica otra vez contra su SHA-256. Si Binance lo
publica de nuevo o la copia está dañada, se descarga otra vez. Con `cache=False` no se guarda
nada, y borrar la carpeta siempre es seguro.

Lo que sirven tus **ficheros locales** no pasa por la caché: leer el fichero cuesta lo mismo que
leer la caché, y así un fichero editado (otra columna, un precio corregido) se ve en la
siguiente consulta, no cuando caduque una copia guardada. Solo se cachea lo que se descarga.

## Si una fuente responde

Cada fuente remota declara un **canario**: una petición pequeña, siempre la misma, que el
*worker* le hace al arrancar y cada cuarto de hora, sin caché y sin preguntar a otra
([ADR-0047](../adr/0047-source-heartbeat.md)). De cada una guarda si respondió, en cuánto, el
instante de su último dato y, si falla, desde cuándo.

| Fuente | Canario |
|---|---|
| Yahoo Finance | velas diarias de `^GSPC` |
| BCE | velas diarias de `EURUSD=X` |
| Binance, Kraken, Coinbase | velas diarias de `BTC/USDT` (Binance) o `BTC/USD` |
| OKX, Deribit | funding de `BTC/USDT:USDT` y de `BTC/USD:BTC` |
| alternative.me | el índice `FNG` |
| CoinGecko | la foto del mercado cripto |

* **En la web.** La **Visión general** lo muestra junto a cada fuente: responde, falla o está
  sin comprobar. Esto último quiere decir que no hay comprobación en los últimos 45 minutos,
  así que el *worker* no está en marcha.
* **Desde Python.** `tk.check_sources()` hace la misma comprobación en el momento.
* **La antigüedad del último dato informa, no juzga:** la bolsa cierra el fin de semana y una
  serie mensual tiene un mes.
* **Sin base de datos** no hay *worker* ni comprobación.

## Trabajar sin red

Con `INVESTINGLAB_OFFLINE=true` no se registra ninguna fuente remota: solo se usan tus
ficheros locales y la caché. Es útil para demos reproducibles y es el modo en el que se
ejecutan siempre los tests.

## Para desarrolladores: casetes

Los tests de los adaptadores no usan la red. Reproducen respuestas **reales** grabadas en
`packages/investinglab/tests/fixtures/cassettes/` con:

```bash
uv run just record-fixtures            # todas las casetes
uv run just record-fixtures yahoo/btc  # solo las que contienen el texto
```

Cada casete guarda la petición exacta, la respuesta, la hora de grabación y su propósito.
Los tests comparan la URL y los parámetros exactos, así que un cambio en lo que envía el
adaptador rompe el test. Revisa el diff antes de hacer commit. Los detalles están en
[ADR-0025](../adr/0025-yahoo-chart-adapter-and-cassettes.md).

Algunas casetes se graban con páginas más pequeñas que las del proveedor (`page_size` en la
casete) para probar la paginación con un extracto corto. `api.binance.com`,
`fapi.binance.com` y `api.bybit.com` no responden desde el entorno de desarrollo en la nube:
sus casetes se graban desde un equipo propio ([ADR-0032](../adr/0032-crypto-venues-on-the-shared-http-client.md)).
