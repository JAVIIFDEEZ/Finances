# Cómo ver la web

La web de InvestingLab es la interfaz de la plataforma: mercados, carteras, simulación,
optimización y planificación, en español e inglés y con tema oscuro o claro. Habla con la API
REST, que a su vez usa el núcleo de Python ([ADR-0028](../adr/0028-institutional-web-app.md)).

## Requisitos

* [uv](https://docs.astral.sh/uv/) (ya lo usas para el núcleo).
* Node.js 22 o superior y [pnpm](https://pnpm.io/) 10. Con Node 22 basta con
  `corepack enable pnpm`. En Windows, si Node.js está en `C:\Program Files`, ejecútalo en
  una terminal de administrador o instala pnpm con `npm install -g pnpm@10`. Después, abre
  una terminal nueva y comprueba que `pnpm --version` responde.

Los comandos son los mismos en Linux, macOS y Windows: `just` usa bash en los dos primeros y
PowerShell en Windows.

## Arrancarlo todo con un comando

```bash
uv sync --all-groups        # una vez: dependencias de Python (núcleo y API)
uv run just web-install     # una vez: dependencias de la web
uv run just dev             # API en :8000 y web en :3000 (y el worker, si hay base de datos); Ctrl+C para todo
```

Abre <http://localhost:3000>. La primera visita a cada instrumento descarga sus datos de Yahoo
Finance o del BCE y tarda unos segundos (el portal del BCE a veces más); después salen de la
caché local (`data/cache`).

La documentación interactiva de la API está en <http://127.0.0.1:8000/docs>.

## Qué hay en cada pantalla

| Pantalla | Qué puedes hacer |
|----------|------------------|
| **Visión general** | IBEX 35, DAX, S&P 500, EUR/USD y Bitcoin del último año; tu cartera; el €STR conocido cada día; el índice cripto de miedo y codicia (con su banda: miedo extremo… codicia extrema); el mercado cripto de CoinGecko (capitalización total, cambio en 24 h, volumen, dominancia y los diez mayores, en USD o EUR); las fuentes de datos, con lo que el *worker* vio de cada una (responde y en cuánto, la antigüedad de su último dato, o desde cuándo falla; [ADR-0047](../adr/0047-source-heartbeat.md)); y el progreso del máster |
| **Mercados** | Buscar cualquier símbolo (⌘K o Ctrl+K: `SAN.MC`, `AAPL`, `^GSPC`, `EURUSD=X`, `BTC/USDT`), ver su gráfico de precio, estadísticos, Sharpe con su error estándar, VaR, caídas, calidad de datos y el flujo por vela (CVD si la fuente dice quién agredió; si no, el volumen; o por qué no hay). Para un par cripto, también el funding de su perpetuo, en OKX (al día, unos tres meses) o en Binance (toda la historia, publicada al acabar cada mes), con la fecha de su último pago; y su posicionamiento: el interés abierto y los ratios largos/cortos de 7, 30 o 90 días, con sus cifras al lado. También la profundidad de su libro: la liquidez y el desequilibrio dentro de la banda que se elija (±0,2 % a ±5 % del precio) y una tabla con lo que hay para comprar y para vender en cada banda en el último periodo. Las *venues* que se ofrecen son las que dice la API. El **gráfico de precio** ([ADR-0039](../adr/0039-price-chart-workspace.md)) apila sobre las mismas velas el precio (velas o línea, escala lineal o logarítmica), el volumen y los osciladores que se elijan (RSI, MACD con su histograma, estocástico, ADX, CCI, MFI), con un solo cursor: la lectura sobre el gráfico dice la vela bajo el cursor (o la última) con su variación, y cada panel su valor en esa vela. Sobre el precio se pueden dibujar medias, Bollinger, Keltner, Ichimoku, el SAR parabólico, los soportes y resistencias y los niveles de Fibonacci. Se amplía con la barra de rango bajo el gráfico o con Ctrl + rueda, se desplaza arrastrando, y el zoom se conserva al añadir o quitar líneas. La **ficha del activo** ([ADR-0040](../adr/0040-asset-card-with-pillars.md)) muestra un bloque por pilar de evidencia de su clase de activo: el técnico con su dirección de −1 a +1 y el veredicto de los marcos, el riesgo, los derivados (el *funding* y el posicionamiento de su perpetuo, solo en cripto) y la calidad de datos; nombra los pilares que su clase no tiene y dice cuándo una fuente no sirve los datos de uno. No fusiona los pilares en un veredicto. El **resumen técnico** dice en la última vela la tendencia (precio frente a la media de 50 y ADX), el momento (RSI y su zona), la volatilidad (ATR y su percentil en el periodo) y el volumen (veces su media). La **confluencia entre marcos** dice si el diario, el semanal y el mensual (o los marcos intradía, si la fuente los sirve) apuntan en la misma dirección: en cada marco, la tendencia de fondo, once reglas de manual como barra con sus recuentos y su neto; y al elegir un marco, sus reglas una a una, las que siguen la tendencia aparte de las que buscan el giro ([ADR-0038](../adr/0038-signal-panel-and-timeframe-confluence.md)). El **análisis técnico** lista los 31 indicadores por familia con su nombre, su valor y su lectura ([ADR-0037](../adr/0037-conventional-indicator-readings.md)); los que la serie no admite aparecen agrupados por lo que les falta («Necesitan volumen: MFI, CMF…»), también cuando la fuente da volumen 0, como en los índices. La **estructura de precio** muestra soportes y resistencias con sus toques y el más cercano de cada lado, las divergencias RSI/precio con la fecha en que se confirmaron y el Fibonacci del último *swing*. El panel de patrones de precio lista cada patrón por familia con la dirección de su definición, cuántas velas marcó, la última y si está activo ahora, y los últimos sucesos; al pulsar uno se marca en el gráfico de precio (los alcistas bajo el mínimo, los bajistas sobre el máximo) y la lectura de cada vela dice qué patrones completa. En «Comparar», varios activos en base 100 con su correlación |
| **Cartera** | Componer la cartera (pesos con validación en vivo, divisa base, rebalanceo, fecha de inicio) y analizarla: KPIs, valor, caídas, contribución al riesgo, correlación, peores caídas e informe Markdown en español o inglés |
| **Simulación** | Monte Carlo de la cartera (browniano, t de Student o *bootstrap*): abanico de percentiles, distribución final con VaR y CVaR marcados y tabla de riesgo con intervalos de confianza. Hasta 20 000 trayectorias se calculan al momento; con «En segundo plano», hasta 200 000, como trabajo que sigues en «Trabajos» |
| **Optimización** | Máximo Sharpe, mínima varianza, paridad de riesgo, HRP o inversa de la volatilidad con un peso máximo: frontera eficiente, pesos actuales frente a óptimos y un botón para aplicarlos a la cartera |
| **Planificación** | Plan de ahorro con aportaciones mensuales, inflación y objetivo en dinero de hoy: probabilidad de éxito y aportación necesaria. Por defecto supone un 5 % anual, una hipótesis prudente |
| **Backtest** | Una estrategia clásica sobre un instrumento, con los costes reales de su mercado ([ADR-0051](../adr/0051-market-cost-profiles.md)). Un año de historia previa calienta los indicadores. Muestra la rentabilidad frente a mantener, el Sharpe, la caída máxima y la *equity* con sus cifras al lado; los costes por tipo (comisión, impuesto del día de cada compra, deslizamiento, *funding*, préstamo); el perfil del mercado, con lo que supone y lo que no modela, y las operaciones. «Frente a mantener» da la alfa anual con su t de Newey y West, la beta, el *tracking error*, el ratio de información y la captura al alza y a la baja; «Año a año», cada año de la estrategia y de mantener con su diferencia, y «Peores caídas», las cinco más profundas con su recuperación ([ADR-0094](../adr/0094-backtest-against-holding.md)). Tu comisión sustituye a la supuesta; «En segundo plano» lo ejecuta como trabajo. «Comprobar su robustez» lanza todos los controles como trabajo, con el presupuesto elegido ([ADR-0055](../adr/0055-strategy-robustness-suite.md)): el veredicto y por qué, cada hallazgo con su cifra, el Sharpe con su intervalo y con cuántas configuraciones se comparó, una tabla de controles con el peso de cada uno y los umbrales con que se dio el veredicto (los calibrados, o los de CryptoWorld si se guardó antes de la calibración; [ADR-0058](../adr/0058-calibrated-verdict.md)) y el *walk-forward* tramo a tramo. «Pasar los retests» lanza la cascada de *retests* como trabajo ([ADR-0063](../adr/0063-retest-cascade.md)): si sobrevive y por qué, cada retest con su resultado y lo que midió, sus cifras (Sharpe con ruido, desde cada vela de inicio, al perder operaciones, en los vecinos y por periodo) y el resultado por régimen de volatilidad; cada nombre enlaza con su nota de metodología. «Recorrer sus parámetros» lanza SPP como trabajo ([ADR-0064](../adr/0064-parameter-space-permutation.md)): la mediana del Sharpe de todo su espacio de parámetros frente a la mejor y a la suya, un histograma de todas las combinaciones con las tres marcadas y sus cifras al lado, y cada número que mueve con su rango, su valor y su valor en la mejor. «Dimensionar por convicción» lanza el meta-modelo como trabajo ([ADR-0066](../adr/0066-meta-model-and-conviction-sizing.md)): si se aplicó y por qué, lo que dijo la triple barrera de cada señal, cómo le fue al meta-modelo en las operaciones que no vio frente a tomarlas todas y, si es utilizable, el capital con y sin convicción desde la primera vela que no vio, su comparación y el tamaño de cada señal con sus cifras al lado. «Incubar esta estrategia» la fija tal como se prueba, con la puerta mínima, y lleva a «Incubación» |
| **Comparar estrategias** | De dos a cuatro estrategias clásicas sobre las mismas velas y con los costes de su mercado ([ADR-0080](../adr/0080-strategy-comparison.md)). El veredicto dice cuál lidera, solo si supera a todas las demás más allá del ruido tras corregir por comparar varias (Holm), cuántas parejas se distinguen, la pareja que más diversifica (la de menor correlación) y cuántas velas se compararon; avisa de las diferencias que lo parecían antes de la corrección y de las estrategias que no operaron. Debajo, el capital de cada una con sus cifras en una tabla (rentabilidad, Sharpe con su intervalo al 95 %, PSR, caída máxima, operaciones y exposición) y, por parejas, la diferencia de Sharpe con su intervalo dibujada frente a cero, su correlación y sus p-valores con y sin Holm. Cada nombre enlaza con su nota de metodología |
| **Laboratorio** | Buscar estrategias para un instrumento ([ADR-0060](../adr/0060-laboratory-fitness-and-gate.md)): el instrumento, la búsqueda (rápida, equilibrada o exhaustiva), el lado (largos, cortos, ambos o cualquiera, que evoluciona con la estrategia), sus costes, el capital y, si se quiere repetir una, la semilla (sin ella se sortea una); el formulario lo comprueba antes de enviarlo y la búsqueda corre como trabajo en «Trabajos». Antes de lanzarla dice cuántas búsquedas anteriores tiene ese mercado y cuántas estrategias probaron, porque esta se deflactará también por ellas ([ADR-0076](../adr/0076-search-registry.md)). «Mercados buscados» enseña cada mercado con sus búsquedas, lo que probaron y la última; «Búsquedas recientes», cada búsqueda con su semilla, lo que probó, lo que traía de antes, lo que rechazó el *backtest*, lo que pasó la puerta y sus finalistas; cada *N* enlaza con su nota de metodología. «Vigilar cada noche» vigila el mercado escrito con esa búsqueda ([ADR-0077](../adr/0077-nightly-reoptimisation.md)): cada noche, a la hora de `INVESTINGLAB_API_NIGHTLY_AT`, el *worker* lo vuelve a buscar con una semilla nueva. «Vigilancias» enseña cada mercado vigilado con su próxima noche, la última (enlazada a su búsqueda en «Trabajos»), las noches que buscó y las que se saltó porque la anterior no había terminado; avisa de una noche que lleva más de una hora pasada sin lanzarse, con «Rearmar» para volver a ponerla en cola, y deja de vigilar uno con su botón. «Cartera de campeonas» junta estrategias guardadas de varios mercados ([ADR-0089](../adr/0089-champion-portfolio.md)); en vez de las campeonas se pueden elegir a mano en la tabla, de dos a ocho y cada estrategia de un mercado una vez, y «Medir juntas» las mide con los mismos pesos, decididos antes del tramo con que se juzgan: los pesos nunca se escriben a mano, y la pantalla avisa de que cambiar la selección a la vista de ese tramo lo convierte en otra búsqueda ([ADR-0091](../adr/0091-hand-picked-portfolio.md)). «Incubar esta cartera» la fija con los pesos de la forma de tenerla que juzga la evidencia, los costes de cada mercado y la puerta mínima, y lleva a «Incubación» ([ADR-0090](../adr/0090-portfolio-incubation.md)). Lanzar una búsqueda, vigilar y el registro necesitan base de datos y el *worker*; sin ellos, la pantalla dice qué falta |
| **Incubación** | Fijar una estrategia para juzgarla con las velas que vienen después ([ADR-0074](../adr/0074-incubation-forward-record.md), [ADR-0075](../adr/0075-server-stamped-incubations.md)): el instrumento, una de las clásicas, sus costes, el capital y lo que se le pide (días, operaciones, PSR y, si se quiere, un resultado positivo), nunca menos que la puerta mínima: el formulario lo dice antes de enviarlo. El momento lo pone el servidor, y lo fijado no se cambia, no se borra ni se vuelve a fijar: fijar otra vez la misma estrategia dice desde cuándo lo estaba. La lista enseña cada incubación con lo que se le pidió y «Juzgar ahora», que pone en cola su veredicto en «Trabajos». El veredicto de una estrategia añade «Frente a su backtest y a mantener», fuera de la puerta ([ADR-0095](../adr/0095-incubation-against-its-backtest.md)): el Sharpe desde que se fijó frente al de su backtest de los tres años anteriores, con la banda en la que caería si lo mantuviera, si queda por debajo más allá del ruido y cuánto retiene, y su alfa, beta y *tracking error* frente a mantener el instrumento en las mismas velas. «Carteras en incubación» enseña cada cartera fijada con sus miembros y pesos, lo que se le pidió y «Juzgar ahora»; su veredicto, en «Trabajos», es la misma puerta sobre la suma de sus miembros, con el PSR que pide subido por las carteras fijadas (cuántas, y lo que pide la familia; [ADR-0092](../adr/0092-portfolio-family.md)), con su valor sesión a sesión en las sesiones que comparten todos sus mercados y lo que hizo cada miembro solo, con el primero que se deterioró marcado, y «Frente a su backtest y a mantener» con su backtest conjunto de los tres años anteriores y la cesta de sus instrumentos con sus pesos ([ADR-0096](../adr/0096-portfolio-against-its-backtest.md)). Una cartera cuyo mercado no se podría juzgar (sin velas o sin costes propios) no se fija. Necesita base de datos y el *worker*; sin ellos, la pantalla dice qué falta |
| **Copiar a un líder** | Las operaciones de otro (una cartera, un fondo, una persona) pegadas una por línea: cuándo se hicieron, con su zona horaria; compra o venta; cantidad; precio y, si se publicaron más tarde, cuándo. Una línea que no se puede leer se dice y no se envía nada. Cada operación se copia en la primera apertura después de publicarse, con los costes del mercado y de 0 a *n* velas de retraso ([ADR-0062](../adr/0062-copying-a-leader.md)). Muestra lo que ganó el líder a sus precios frente a la copia y a mantener; dónde se queda su resultado (las velas, los costes y el retraso, con lo que quita cada uno); la copia con cada retraso, con su Sharpe, caída y costes; lo que no se pudo copiar, contado; y el capital y las posiciones de la copia. Es una simulación: nada se firma ni se envía a ningún mercado |
| **Predicciones** | El modelo de dirección en vivo ([ADR-0069](../adr/0069-direction-model-with-naive-baselines.md), [ADR-0070](../adr/0070-prediction-record-and-live-drift.md), [ADR-0071](../adr/0071-append-only-prediction-store.md)). Se pide para un instrumento con sus velas, el horizonte, el alfa de sus conjuntos conformales y, si se quiere, desde cuándo aprende; se entrena como trabajo y su predicción sobre la última vela entra en el registro, que el *worker* resuelve cuando cierra la vela a la que se refiere. El registro en vivo dice cuántas predicciones se guardaron y cuántas siguen pendientes, se resolvieron, cayeron en un hueco o se perdieron; el acierto de las que no se solapan, con su intervalo, frente a lo que prometían; la cobertura de sus conjuntos conformales; y la deriva (sin datos suficientes, bien, vigilar o deriva), con lo que significa. Después, si sus probabilidades valen algo ([ADR-0093](../adr/0093-live-prediction-scoring.md)): su Brier frente a la tasa base que su mercado había mostrado, la habilidad y si va más allá del azar; lo que rindió seguir las llamadas frente a mantener comprado y el coste por llamada a partir del cual deja de rendir; y la fiabilidad de cada tramo de probabilidad. Luego, el acierto por tramos en el tiempo (gráfico y tabla), por veredicto y por símbolo, y el historial con el desenlace de cada predicción. Se filtra por símbolo. Necesita base de datos y el *worker*; sin ellos, la pantalla dice qué falta |
| **Trabajos** | Lo que se ejecuta en segundo plano ([ADR-0046](../adr/0046-background-jobs-on-postgresql.md)): cada trabajo con su estado y, mientras corre, su etapa y su progreso (se actualiza solo). Al abrirlo, sus parámetros, cuánto tardó y, cuando termina, su resultado completo (el de una simulación, un backtest, la robustez (con «Frente a su nulo»: el histograma del mejor Sharpe de cada barajado de su historia con la estrategia marcada, su percentil y su p-valor, [ADR-0053](../adr/0053-robustness-of-a-selection.md)), los *retests*, el espacio de parámetros o el dimensionado por convicción de una estrategia, igual que en su pantalla; el veredicto de una incubación: incubada, deteriorada o incubando, con lo que le falta en días y operaciones, cada requisito con lo que se pidió y la evidencia estadística; el de una búsqueda del Laboratorio, con su *N*: lo que probó y lo que habían probado antes las búsquedas del mismo mercado, [ADR-0076](../adr/0076-search-registry.md), y «La suerte de buscar»: el mejor Sharpe por periodo que se espera de *N* estrategias sin ventaja, para cada *N* hasta la de la búsqueda, con lo que le toca solo a esta búsqueda y cada candidata marcada frente a la vara de las pruebas hechas cuando se juzgó; la tabla de candidatas añade su Sharpe por periodo y esa vara, cada una enlazada a su nota; «Casi aprobadas» enseña las rechazadas a las que una sola cosa dejó fuera, de más cerca a más lejos, con lo que la dejó fuera (la puntuación, el sobreajuste o la inestabilidad), lo medido, lo que pide «robusta» y el margen, marcado «rozando» por debajo del 5 %, sin cambiar ningún veredicto, [ADR-0078](../adr/0078-near-misses.md); «Frente a su nulo», cada candidata, a elegir, frente al mejor de lo que muestreó la puerta en cada barajado; y «Frontera de lo probado», las estrategias que ninguna otra puntuada mejora a la vez en Sharpe fuera de muestra, *drawdown* máximo y Sharpe perdido fuera de muestra, dibujadas en *drawdown* frente a Sharpe con las que probó la puerta en su color y en una tabla con los tres objetivos, [ADR-0059](../adr/0059-genetic-strategy-search.md); y el «Libro de estrategias»: las robustas que ganan de formas distintas, las variantes apartadas con la que duplican y su correlación, la matriz de correlaciones y, en el tramo final, cada una sola frente a la cartera a partes iguales y a la de paridad de riesgo jerárquica, con sus pesos, su Sharpe con el intervalo al 95 % y el PSR, las velas que lo miden (y un aviso si ningún intervalo queda entero por encima de cero), y la concentración de cada cartera: sus apuestas efectivas y su ratio de diversificación, [ADR-0079](../adr/0079-strategy-book-and-portfolio.md)). Un trabajo que falla dice qué pasó y qué hacer, en el idioma de la web, con el detalle de la API plegado y «Volver a lanzarlo» cuando repetirlo puede acabar de otra forma; uno cuyo *worker* se paró aparece «En pausa» hasta que vuelve a empezar ([ADR-0081](../adr/0081-jobs-survive-a-stopped-worker.md)); el periodo sin fechas se lee «Toda la historia disponible»; se puede cancelar mientras no termina y borrar después. Necesita base de datos y el *worker* (`just dev` lo arranca); si un trabajo espera en cola sin ningún *worker* en marcha, la pantalla lo dice al momento (y, si la API no puede contarlos, cuando lleva un rato esperando) |
| **Metodología** | Cómo se calcula cada cifra: qué es, cómo se obtiene y qué no dice, por áreas y con un buscador ([ADR-0057](../adr/0057-methodology-as-code.md)). `/methodology#clave` lleva a una nota, y los controles de la robustez enlazan con la suya; cada ADR citado abre su propio documento. La nota `verdict_calibration` enseña cómo se calibró el veredicto: pesos y umbrales frente a los de CryptoWorld, falsos positivos por presupuesto, potencia por Sharpe verdadero y cuántos datos hacen falta ([ADR-0058](../adr/0058-calibrated-verdict.md)) |
| **Módulos del máster** | Trazabilidad requisito → código → test del bloque B1 |

La cartera de trabajo se guarda en tu navegador y la comparten todas las pantallas de análisis.

## Verla desde el móvil

La web se adapta a la pantalla del teléfono: menú desplegable, botones del tamaño de un dedo y
ninguna pantalla con desplazamiento lateral.

Por defecto solo responde en tu ordenador. Para abrirla desde un móvil conectado a la **misma
Wi-Fi**:

```bash
uv run just mobile          # compila la web y la sirve también a tu red local
```

El comando imprime la dirección que hay que abrir en el navegador del móvil, del tipo
`http://192.168.1.74:3000`. La API sigue respondiendo solo en tu ordenador; el móvil habla
con la web y la web con la API.

* **Windows** pregunta la primera vez si permites a Node.js aceptar conexiones: acepta para
  redes privadas. Si el móvil no carga la página, revisa esa regla del cortafuegos y que el
  móvil no esté en la red de invitados del router.
* **Como una app**: en iPhone (Safari), Compartir → «Añadir a pantalla de inicio»; en Android
  (Chrome), menú → «Añadir a pantalla de inicio». Se abre a pantalla completa con su icono.
* **Seguridad**: todavía no hay acceso con usuario, así que cualquiera conectado a esa red
  puede abrirla y ver tus carteras guardadas. Úsalo solo en tu red de casa y para el
  comando (Ctrl+C) cuando termines.
* **Fuera de casa**: hasta que llegue el acceso con usuario (fase G0c) no la expongas a
  Internet. Una red privada como Tailscale entre tu ordenador y tu móvil sí es segura: con
  ella instalada en ambos, `just mobile` y la dirección de Tailscale de tu ordenador bastan.

## Sin red

Con `INVESTINGLAB_OFFLINE=true` la API solo usa tus ficheros locales
(`INVESTINGLAB_LOCAL_DATA_DIR`) y la caché. Para probar la web con datos **sintéticos**:

```bash
cd apps/web
uv run python e2e/synthetic_data.py .e2e/data
INVESTINGLAB_OFFLINE=true INVESTINGLAB_LOCAL_DATA_DIR=.e2e/data uv run investinglab-api &
pnpm dev
```

## Comandos de desarrollo

| Comando | Qué hace |
|---------|----------|
| `uv run just web` | Solo la web con recarga (necesita la API en marcha) |
| `uv run just preview` | API y *build* de producción de la web: páginas más rápidas, sin recarga |
| `uv run just mobile` | Como `preview`, y además accesible desde el móvil en la misma Wi-Fi |
| `uv run just web-check` | `lint`, `typecheck`, tests unitarios (Vitest) y *build* |
| `uv run just web-e2e` | Tests de extremo a extremo (Playwright) con datos sintéticos |
| `uv run just openapi` | Regenera el contrato de la API y los tipos del cliente web |

## Problemas frecuentes

* **«API sin conexión»** (un aviso arriba en todas las pantallas): la API no está en marcha
  u **otro programa ocupa su puerto** (8000). `uv run just dev` comprueba los puertos antes de
  arrancar y dice **quién** los ocupa y cómo liberarlos:
    * otra API (o la web) de InvestingLab que sigue en marcha. Si es lo que dejó un
      arranque anterior cuyo lanzador ya terminó (nadie puede pararla con Ctrl+C), `just dev`
      la para solo y lo dice («Stopped the InvestingLab API an earlier run left on port…»).
      Si la lanzó un `just dev`, `just preview` o `just api` que sigue abierto en otra
      terminal, la deja como está: Ctrl+C en esa terminal, o el `taskkill /PID … /T /F` que
      indica (en Windows; `/T` cierra también lo que arrancó). En Windows, `just dev` ata
      además sus servidores a sí mismo: al terminar, por Ctrl+C, al cerrar la ventana o por un
      fallo, terminan con él y no dejan puertos ocupados;
    * un contenedor de Docker, por su nombre: `docker stop <nombre>`. El caso típico es el
      *backend* de **CryptoWorld**, que publica el 8000 con `restart: unless-stopped` y vuelve
      a arrancar solo cada vez que se abre Docker Desktop si estaba en marcha al cerrarlo; tras
      un `docker stop`, ya no arranca solo;
    * cualquier otro programa, por su nombre y su PID.

  Para tener los dos proyectos a la vez, pon `INVESTINGLAB_API_PORT=8001` en `.env` (`just dev`
  propone un puerto libre): la API lo lee de ahí y la web lo sigue sola. En cuanto la API
  responde, la web se recupera sin recargar la página.
* **`just dev` se queda un rato sin decir nada al arrancar** o, si se interrumpe, muestra una
  traza que acaba en `KeyboardInterrupt`. Con `INVESTINGLAB_API_DATABASE_URL` en `.env`,
  `just dev` primero lleva la base de datos al esquema de esta versión, y lo avisa
  («Bringing the database to this version's schema…»). Ese paso solo carga Alembic,
  SQLAlchemy y los modelos. Aun así, la primera vez tras actualizar Python compila lo que
  cambió, y eso tarda más. Si PostgreSQL no responde, se rinde a los 10 segundos con un mensaje
  que dice dónde lo buscó y qué hacer (`uv run just db-up`, o quitar la variable para trabajar
  sin base de datos). Si se interrumpe con Ctrl+C, la base de datos queda como estaba: cada
  migración va en una transacción.

  **Si el repositorio está dentro de OneDrive** (o de otra carpeta sincronizada), todo va mucho
  más lento. OneDrive sube cada fichero que se crea, entre ellos los miles de `.venv`,
  `node_modules` y `__pycache__`. Con «Archivos a petición» puede que ni siquiera estén en el
  disco y se descarguen al leerlos, y el antivirus revisa cada uno. Lo recomendable es mover
  el repositorio fuera, a una carpeta local (por ejemplo `C:\dev\Finances`); Git ya guarda
  el código en GitHub. Desde allí, `uv sync --all-groups --compile-bytecode` compila todo una
  vez al instalar, y el primer arranque deja de pagar esa compilación.
* **`uv` no se reconoce** en una terminal: no está en el PATH de esa terminal. Abre una nueva
  después de instalarlo, o mira dónde está en una terminal donde sí funcione
  (`(Get-Command uv).Source` en PowerShell) y añade esa carpeta al PATH. Con el entorno del
  proyecto activado, `investinglab-api --reload` arranca la API sin pasar por uv.
* **La página se queda en «Cargando…»** con `just dev`: ábrela en <http://localhost:3000>
  o <http://127.0.0.1:3000>. En desarrollo, Next.js no sirve sus recursos internos a otros
  *hosts*; usa `uv run just preview` o añade el *host* a `allowedDevOrigins` en
  `apps/web/next.config.ts`.
* **«Hydration failed because the server rendered HTML didn't match the client»** (en
  desarrollo, en el recuadro de Next.js) señalando un enlace del menú: algo cambió la página
  antes de que React la tomara. Suele ser el traductor del navegador, que envuelve cada texto
  en `<font>`, o una extensión que reescribe enlaces o campos. La web declara
  `translate="no"` (y `notranslate` para Chrome) porque ya habla español e inglés: el idioma
  se elige con el selector ES/EN de la cabecera. Si el aviso sigue, abre la página en una
  ventana InPrivate o de incógnito, sin extensiones. Si ahí desaparece, la culpable es una
  extensión: desactívala para `localhost` y `127.0.0.1`. Las líneas `+`/`-` de «client/server
  diff» dicen qué cambió.
* **Un símbolo no aparece**: Yahoo usa sufijos por mercado (`.MC` Madrid, `.DE` Xetra,
  `.L` Londres, `.PA` París). Algunos índices no publican su divisa (`^STOXX50E`) y la
  plataforma no la adivina.
* **Va lento la primera vez**: es la descarga inicial; el resto sale de la caché.
* **En Windows, `pnpm` no se encuentra** (o salen rutas `/mnt/c/...`, señal de que se usó
  el bash de WSL): actualiza el repositorio, instala pnpm como se indica en los requisitos
  y abre una terminal nueva.
