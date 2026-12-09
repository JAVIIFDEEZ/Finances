# Metodología

Cómo se calcula cada cifra de InvestingLab: qué es, cómo se obtiene y qué no dice. La API sirve este mismo catálogo en `/api/v1/methodology` y un test exige que cada cifra que publica tenga su nota. Este fichero se genera con `uv run just methodology`: no se edita a mano.

## Rentabilidad

### Retornos por periodo {#returns}

**Qué es.** El cambio relativo del precio entre dos observaciones consecutivas: la base de casi todas las demás cifras. Se resumen en su media, el mejor y el peor periodo, la proporción de periodos positivos y su histograma.

**Cómo se calcula.** Retorno simple p_t / p_(t-1) - 1 en el calendario de cada activo, sobre el cierre ajustado cuando la fuente lo da (dividendos y splits). Un festivo es un hueco: el movimiento que lo atraviesa va a la siguiente sesión observada; nunca se inventa un retorno del 0 % ni se interpola.

**Qué no dice.** La media aritmética no es lo que da componer: con volatilidad, la rentabilidad compuesta es menor. Un dato erróneo de la fuente se señala en la calidad de los datos, no se corrige.

**Decisiones.** [ADR-0006](../adr/0006-strict-input-validation.md), [ADR-0008](../adr/0008-alignment-without-artificial-fill.md)

### Rentabilidad total {#total_return}

**Qué es.** Cuánto creció (o perdió) una inversión entre la primera y la última observación, sin anualizar.

**Cómo se calcula.** El último precio entre el primero, menos uno (p_T / p_0 - 1), sobre el cierre ajustado cuando existe, así que incluye los dividendos reinvertidos. En una cartera, sobre su valor con su política de rebalanceo; en un backtest, sobre su capital.

**Qué no dice.** No dice cuánto tiempo hizo falta ni cuánto se sufrió por el camino: léela con la rentabilidad anualizada y la máxima caída.

### Anualización {#annualisation}

**Qué es.** Cuántos periodos tiene un año en el mercado y la frecuencia de la serie: el factor con que la rentabilidad, la volatilidad y los ratios pasan a base anual.

**Cómo se calcula.** Se cuenta en el calendario del mercado: unas 252 sesiones al año en una bolsa, 365 días en cripto, que no cierra, y sus múltiplos dentro del día. Una cartera de varios mercados usa la densidad observada en el calendario unión de sus sesiones; un funding que se paga cada 8 horas, 1095 periodos.

**Qué no dice.** La regla de la raíz del tiempo para la volatilidad supone retornos independientes: con autocorrelación, la volatilidad anual real es otra.

**Decisiones.** [ADR-0007](../adr/0007-time-representation.md), [ADR-0021](../adr/0021-union-calendar-annualisation-and-portfolio-memo.md)

### Rentabilidad anualizada {#annualized_return}

**Qué es.** La tasa anual constante que, compuesta, da la rentabilidad total en el mismo tiempo (la CAGR).

**Cómo se calcula.** (1 + R)^(1/años) - 1, con años = periodos / periodos por año. Es geométrica: no es la media de los retornos por el número de periodos.

**Qué no dice.** Sobre una ventana corta extrapola: unas semanas buenas dan cifras anuales enormes. No está definida tras perderlo todo.

### Volatilidad {#volatility}

**Qué es.** Cuánto se dispersan los retornos alrededor de su media: la medida de riesgo más usada. Se da por periodo y anualizada.

**Cómo se calcula.** Desviación típica muestral de los retornos simples (con n - 1), por la raíz de los periodos por año para anualizarla.

**Qué no dice.** Trata igual las subidas que las caídas y no ve las colas: dos series con la misma volatilidad pueden caer de forma muy distinta (mira la asimetría, la curtosis y el VaR).

### Asimetría y curtosis {#moments}

**Qué es.** La forma de la distribución de los retornos. Una asimetría negativa dice que las caídas grandes son más frecuentes que las subidas grandes; una curtosis en exceso positiva, que hay más extremos que en una normal (colas gruesas).

**Cómo se calcula.** Momentos muestrales corregidos por sesgo (Fisher-Pearson ajustado, los de Excel y pandas). La curtosis se da en exceso sobre la normal: 0 en una normal.

**Qué no dice.** Muy sensibles a unos pocos extremos; necesitan muchas observaciones para estabilizarse.

## Riesgo

### Caída desde máximos {#drawdown}

**Qué es.** Cuánto está el valor por debajo del máximo alcanzado hasta ese momento. La máxima caída es la peor de la serie; un episodio va de un máximo hasta que se recupera.

**Cómo se calcula.** p_t / max(p_0, ..., p_t) - 1, entre -100 % y 0; los precios no observados se saltan. La duración de un episodio se cuenta en periodos.

**Qué no dice.** Depende de la ventana: una serie más larga solo puede tener una máxima caída igual o peor. Con datos diarios no se ven las caídas dentro del día.

### Ratio de Sharpe {#sharpe}

**Qué es.** Rentabilidad por unidad de riesgo: cuánto exceso sobre el tipo libre de riesgo se obtuvo por cada unidad de volatilidad, en base anual.

**Cómo se calcula.** La media de los retornos en exceso del tipo libre de riesgo de cada periodo, entre su desviación típica (con n - 1), por la raíz de los periodos por año. Sin definir con menos de dos retornos o con retornos constantes.

**Qué no dice.** Es una estimación con error (mira su intervalo y el PSR) y castiga igual la volatilidad al alza que a la baja. Elegido entre muchas pruebas sale inflado: mira el Sharpe deflactado.

**Referencias.**

- Sharpe, W. F. (1994). The Sharpe ratio. Journal of Portfolio Management, 21(1).

**Decisiones.** [ADR-0013](../adr/0013-risk-metrics-and-portfolio-engine.md)

### Error estándar del Sharpe {#sharpe_standard_error}

**Qué es.** La incertidumbre del Sharpe estimado: cuánto podría variar con otra muestra de la misma estrategia.

**Cómo se calcula.** Mertens (2002), que extiende Lo (2002) a retornos asimétricos y de colas gruesas: Var(SR) = (1 + SR^2/2 - asimetría·SR + curtosis en exceso/4·SR^2) / n para el Sharpe por periodo SR; se anualiza al final.

**Qué no dice.** Supone retornos independientes: con autocorrelación se queda corto.

**Referencias.**

- Lo, A. W. (2002). The statistics of Sharpe ratios. Financial Analysts Journal, 58(4).
- Mertens, E. (2002). Comments on variance of the IID estimator in Lo (2002). University of Basel, working paper.

**Decisiones.** [ADR-0013](../adr/0013-risk-metrics-and-portfolio-engine.md)

### Ratio de Sortino {#sortino}

**Qué es.** Como el Sharpe, pero solo castiga la volatilidad de las caídas: el exceso de rentabilidad por unidad de riesgo a la baja.

**Cómo se calcula.** La media de los retornos en exceso entre su desviación a la baja (la raíz de la media de los déficits bajo cero al cuadrado, con todos los periodos en el denominador), por la raíz de los periodos por año.

**Qué no dice.** Con pocas caídas en la muestra, el denominador es pequeño y el ratio, inestable.

**Referencias.**

- Sortino, F. & Price, L. (1994). Performance measurement in a downside risk framework. Journal of Investing, 3(3).

**Decisiones.** [ADR-0013](../adr/0013-risk-metrics-and-portfolio-engine.md)

### Ratio de Calmar {#calmar}

**Qué es.** Rentabilidad anual por unidad de la peor caída: cuánto se ganó al año por cada punto de máxima caída.

**Cómo se calcula.** La rentabilidad anualizada entre el valor absoluto de la máxima caída, sobre todo el periodo analizado (no los 36 meses de la definición original). Sin definir si nunca cayó.

**Qué no dice.** Descansa en un único episodio, la peor caída, y mejora en ventanas cortas que no la contienen.

**Referencias.**

- Young, T. W. (1991). Calmar ratio: a smoother tool. Futures, 20(1).

**Decisiones.** [ADR-0013](../adr/0013-risk-metrics-and-portfolio-engine.md)

### Tipo libre de riesgo {#risk_free}

**Qué es.** La rentabilidad sin riesgo que se resta para medir el exceso del Sharpe y el Sortino: su media anual efectiva y su cobertura, la proporción de periodos con un tipo conocido.

**Cómo se calcula.** El tipo de la divisa de la serie conocido en cada fecha (el último publicado, sin mirar al futuro), convertido de su convención de cotización (ACT/360 en el mercado monetario) a TAE y de ahí al tipo de cada periodo.

**Qué no dice.** Un periodo sin tipo publicado no se rellena: la cobertura lo dice. Es el tipo de la divisa, no el coste de financiación de cada inversor.

**Decisiones.** [ADR-0009](../adr/0009-point-in-time-economic-series.md), [ADR-0014](../adr/0014-currency-conversion-and-risk-free-rate.md), [ADR-0020](../adr/0020-risk-free-rate-conventions.md)

### VaR y CVaR {#value_at_risk}

**Qué es.** El VaR al 95 % es la pérdida de un periodo que solo se supera el 5 % de las veces; el CVaR (expected shortfall), la pérdida media en ese 5 % peor. Se dan como pérdidas positivas.

**Cómo se calcula.** Tres métodos: histórico (el cuantil empírico de los retornos, sin suponer distribución), normal (con la media y la volatilidad muestrales) y Cornish-Fisher (el cuantil normal corregido por asimetría y curtosis, reordenado donde la expansión deja de ser monótona).

**Qué no dice.** Mira al pasado: no anticipa una crisis que no esté en la muestra. Es por periodo, no sobre un horizonte, y el VaR no dice cuánto se pierde más allá del umbral (el CVaR sí).

**Referencias.**

- Cornish, E. A. & Fisher, R. A. (1938). Moments and cumulants in the specification of distributions. Revue de l'Institut International de Statistique, 5(4).
- Acerbi, C. & Tasche, D. (2002). On the coherence of expected shortfall. Journal of Banking & Finance, 26(7).
- Chernozhukov, V., Fernández-Val, I. & Galichon, A. (2010). Quantile and probability curves without crossing. Econometrica, 78(3).

**Decisiones.** [ADR-0013](../adr/0013-risk-metrics-and-portfolio-engine.md)

## Significación

### Intervalo del Sharpe {#sharpe_interval}

**Qué es.** Dónde está el Sharpe verdadero con la confianza dada (95 %): si el intervalo contiene el cero, la muestra no distingue la estrategia de no tener ventaja.

**Cómo se calcula.** El Sharpe por periodo más y menos z veces su error estándar de Lo y Mertens con n - 1 (la forma de Bailey y López de Prado), construido por periodo y anualizado al final, sobre los retornos del backtest vela a vela.

**Qué no dice.** Supone retornos independientes y una sola prueba: no sabe cuántas estrategias se probaron antes de elegir esta (eso lo corrige el Sharpe deflactado).

**Referencias.**

- Lo, A. W. (2002). The statistics of Sharpe ratios. Financial Analysts Journal, 58(4).
- Mertens, E. (2002). Comments on variance of the IID estimator in Lo (2002). University of Basel, working paper.
- Bailey, D. H. & López de Prado, M. (2012). The Sharpe ratio efficient frontier. Journal of Risk, 15(2).

**Decisiones.** [ADR-0052](../adr/0052-significance-and-purged-validation.md)

### Sharpe probabilístico (PSR) {#probabilistic_sharpe}

**Qué es.** La probabilidad de que el Sharpe verdadero supere una referencia (cero: ¿hay ventaja?), dados la longitud de la muestra y la forma de sus retornos.

**Cómo se calcula.** La normal acumulada de (SR - SR*)·raíz(n - 1) / raíz(1 - asimetría·SR + (curtosis - 1)/4·SR^2), con el Sharpe por periodo SR, la referencia SR* en la misma escala y la curtosis completa, no en exceso.

**Qué no dice.** No corrige la búsqueda: un PSR alto de la mejor de mil estrategias no prueba nada (el Sharpe deflactado sí la corrige).

**Referencias.**

- Bailey, D. H. & López de Prado, M. (2012). The Sharpe ratio efficient frontier. Journal of Risk, 15(2).

**Decisiones.** [ADR-0052](../adr/0052-significance-and-purged-validation.md)

### Historial mínimo {#min_track_record}

**Qué es.** Cuántas observaciones harían falta para afirmar, con la confianza dada, que el Sharpe supera la referencia. Si son menos de las que hay, la afirmación ya se sostiene; ninguna basta si no la supera.

**Cómo se calcula.** 1 + (1 - asimetría·SR + (curtosis - 1)/4·SR^2)·(z / (SR - SR*))^2, redondeado hacia arriba, con z el cuantil normal de la confianza.

**Qué no dice.** Hereda los supuestos del PSR: retornos independientes y una sola prueba.

**Referencias.**

- Bailey, D. H. & López de Prado, M. (2012). The Sharpe ratio efficient frontier. Journal of Risk, 15(2).

**Decisiones.** [ADR-0052](../adr/0052-significance-and-purged-validation.md)

## Backtest

### Ejecución de las órdenes {#execution}

**Qué es.** A qué precio y con cuánto entra y sale cada operación del backtest, y cuántas velas dura.

**Cómo se calcula.** Una señal se calcula con el cierre de una vela y se ejecuta en la apertura de la siguiente sesión. Los stops y objetivos se ejecutan a su precio dentro de la vela que los toca (si toca ambos, el stop) y la salida por tiempo, en la apertura en que vence. Cada ejecución paga el deslizamiento: se compra más caro y se vende más barato. El tamaño sale del capital y de la regla de dimensionado.

**Qué no dice.** No modela el libro de órdenes: supone que cualquier tamaño se llena con el deslizamiento fijado, y que un stop se ejecuta a su precio aunque el mercado abra más allá.

**Decisiones.** [ADR-0049](../adr/0049-backtest-engine.md)

### Capital y resultado {#equity}

**Qué es.** El valor de la cuenta del backtest al cierre de cada vela, el capital final, su rentabilidad total y el resultado de cada operación.

**Cómo se calcula.** Efectivo más la posición valorada al cierre, neto de comisiones, impuestos, deslizamiento y carry. El resultado de una operación es su ganancia neta; su rentabilidad, esa ganancia sobre lo que comprometió. Un backtest con precios ajustados opera la rentabilidad total (dividendos reinvertidos).

**Qué no dice.** Es un solo camino por la historia: no dice qué habría pasado con otro orden de los mismos movimientos (para eso, el bootstrap y la permutación).

**Decisiones.** [ADR-0049](../adr/0049-backtest-engine.md)

### Comprar y mantener {#buy_and_hold}

**Qué es.** La referencia de un backtest: lo que habría dado mantener el instrumento durante las mismas velas.

**Cómo se calcula.** El último cierre entre el primero, menos uno, sobre los mismos precios que el backtest (ajustados si la serie los tiene) y sin costes.

**Qué no dice.** No tiene en cuenta el riesgo: una estrategia que gana menos con mucha menos caída puede ser mejor.

**Decisiones.** [ADR-0049](../adr/0049-backtest-engine.md)

### Exposición {#exposure}

**Qué es.** La proporción del tiempo con una posición abierta.

**Cómo se calcula.** Las velas que cerraron con posición entre el total de velas del backtest.

**Qué no dice.** No dice el tamaño de la posición ni su sentido (largo o corto).

**Decisiones.** [ADR-0049](../adr/0049-backtest-engine.md)

### Rotación {#turnover}

**Qué es.** Cuánto se negoció respecto al capital: más rotación, más costes.

**Cómo se calcula.** En un backtest, el nominal de todas sus ejecuciones entre el capital inicial. En una cartera, la suma del peso negociado en un sentido en cada rebalanceo.

**Qué no dice.** No es un coste: lo que cuesta depende de la comisión, el impuesto y el deslizamiento de cada mercado.

**Decisiones.** [ADR-0013](../adr/0013-risk-metrics-and-portfolio-engine.md), [ADR-0049](../adr/0049-backtest-engine.md)

### Estadísticas de las operaciones {#trade_statistics}

**Qué es.** Cómo fueron las operaciones: cuántas, qué proporción ganó, cuánto ganaron y perdieron de media, el factor de beneficio, cuántas velas duraron y la mejor y la peor.

**Cómo se calcula.** Sobre la rentabilidad de cada operación, neta de costes. El factor de beneficio es el dinero ganado entre el perdido: infinito sin pérdidas, sin definir sin operaciones.

**Qué no dice.** Con pocas operaciones dicen poco: un 60 % de aciertos en diez operaciones es compatible con el azar.

**Decisiones.** [ADR-0049](../adr/0049-backtest-engine.md)

### Costes de negociación {#costs}

**Qué es.** Lo que costó operar: comisión, impuestos sobre compras, deslizamiento, funding de los perpetuos y préstamo de los cortos, por operación y en total; y los perfiles de cada mercado de los que salen.

**Cómo se calcula.** Cada comisión e impuesto lleva su fuente y su fecha; un impuesto, sus tipos en el tiempo (se paga el vigente cada día). La comisión es la tarifa taker del exchange o, en bolsa, un supuesto de broker declarado como tal, con su mínimo por orden. El funding sale de los tipos publicados y el préstamo de un corto, de una tarifa anual supuesta. Un funding, préstamo o impuesto desconocido no es cero: el backtest se rechaza.

**Qué no dice.** Lo que un perfil no modela se lista con él (el impuesto belga, que depende de la residencia). No incluye los impuestos sobre las ganancias del inversor.

**Decisiones.** [ADR-0049](../adr/0049-backtest-engine.md), [ADR-0051](../adr/0051-market-cost-profiles.md)

## Robustez

### Puntuación y veredicto de robustez {#robustness_score}

**Qué es.** Una cifra de 0 a 100 que resume los controles de sobreajuste y de ventaja: robusta desde 76, frágil desde 2 y sobreajustada por debajo. Cada componente es la parte de un control, de 0 a 1, antes de los pesos.

**Cómo se calcula.** Media ponderada de los controles medidos, con los pesos calibrados: permutación 100 % (1 - p/0,10), PBO 0 % (1 - PBO), Sharpe deflactado 0 %, walk-forward 0 % (su eficiencia, 0 si pierde fuera de muestra), bootstrap 0 % (la probabilidad de beneficio); lo no medido no pesa, y un control con peso 0 se mide y se publica, pero no puntúa. Un PBO por encima de 0,5 la deja en 75 como mucho y por encima de 0,7 en 1; la inestabilidad recursiva le quita un 10 %; una fuga de información futura la deja en 15.

**Qué no dice.** Los pesos y umbrales se eligieron en mundos sintéticos de verdad conocida (véase la calibración del veredicto): allí mantienen los falsos positivos en el 5 % o por debajo; en datos reales, con otra dinámica, nada lo garantiza. Un veredicto guardado antes de la calibración conserva los pesos y umbrales con que se dio, los de CryptoWorld. No es una recomendación de inversión.

**Decisiones.** [ADR-0054](../adr/0054-robustness-verdict-and-bias-checks.md), [ADR-0055](../adr/0055-strategy-robustness-suite.md), [ADR-0058](../adr/0058-calibrated-verdict.md)

### Probabilidad de sobreajuste (PBO) {#pbo}

**Qué es.** Con qué frecuencia la configuración que mejor sale dentro de muestra queda por debajo de la mediana fuera de ella. Cerca de 0, la búsqueda elige bien; por encima de 0,5, peor que el azar.

**Cómo se calcula.** Validación cruzada combinatoriamente simétrica (CSCV): los retornos de todas las configuraciones, vela a vela, se parten en S bloques; en cada combinación de la mitad de los bloques se elige la mejor por Sharpe y se mira su rango en los demás. El PBO es la proporción de combinaciones en que queda en la mitad inferior.

**Qué no dice.** Necesita varias configuraciones con velas en común y depende del número de bloques; mide la búsqueda, no la estrategia elegida.

**Referencias.**

- Bailey, D. H., Borwein, J., López de Prado, M. & Zhu, Q. J. (2017). The probability of backtest overfitting. Journal of Computational Finance, 20(4).

**Decisiones.** [ADR-0053](../adr/0053-robustness-of-a-selection.md)

### Sharpe deflactado (DSR) {#deflated_sharpe}

**Qué es.** La probabilidad de que el Sharpe elegido sea real una vez descontada la suerte de la búsqueda: el PSR contra el mejor Sharpe que darían N pruebas sin ventaja.

**Cómo se calcula.** El umbral es el máximo esperado de N Sharpes sin ventaja, con la varianza de los Sharpes de las pruebas muestreadas. N es el número de pruebas declaradas, también las que nunca operaron, y nunca menos que las muestreadas. La curva es ese máximo esperado para cada número de pruebas hasta N, anualizado como el Sharpe del backtest: una estrategia por encima de ella en sus N pruebas gana más de lo que explica la suerte de la búsqueda.

**Qué no dice.** Depende de declarar con honestidad cuántas pruebas se hicieron: lo probado y olvidado también cuenta.

**Referencias.**

- Bailey, D. H. & López de Prado, M. (2014). The deflated Sharpe ratio: correcting for selection bias, backtest overfitting and non-normality. Journal of Portfolio Management, 40(5).

**Decisiones.** [ADR-0053](../adr/0053-robustness-of-a-selection.md)

### Walk-forward {#walk_forward}

**Qué es.** La estrategia antes y después de cada corte de su historia: si lo que ganaba dentro de muestra se mantiene fuera. La eficiencia es el Sharpe medio fuera de muestra entre el de dentro.

**Cómo se calcula.** La historia se corta en tramos; cada tramo de prueba se mide con la estrategia fija o, si salió de una búsqueda, con la mejor reelegida antes de cada corte, calentando sus indicadores con las velas anteriores. Los tramos sin Sharpe no cuentan. Sin ventaja dentro de muestra, la eficiencia es 1 si gana fuera y 0 si no (la regla de CryptoWorld).

**Qué no dice.** Es un solo camino por la historia: depende de dónde caen los cortes.

**Referencias.**

- Pardo, R. (2008). The Evaluation and Optimization of Trading Strategies (2nd ed.). Wiley.

**Decisiones.** [ADR-0053](../adr/0053-robustness-of-a-selection.md), [ADR-0055](../adr/0055-strategy-robustness-suite.md)

### Bootstrap de operaciones {#trade_bootstrap}

**Qué es.** Qué habría pasado con otra mezcla y otro orden de las mismas operaciones: la probabilidad de beneficio y los percentiles de la rentabilidad final y de la máxima caída.

**Cómo se calcula.** En cada simulación se remuestrean con reemplazo tantas rentabilidades de operaciones como hubo y se componen; la probabilidad de beneficio es la proporción de simulaciones que acaban en positivo.

**Qué no dice.** Supone operaciones independientes: una racha de suerte la infla, y no ve en qué régimen de mercado se dio cada operación.

**Decisiones.** [ADR-0053](../adr/0053-robustness-of-a-selection.md)

### Prueba de permutación {#permutation}

**Qué es.** Si la estrategia gana por el orden de los movimientos del mercado o por azar: el p-valor es la proporción de barajados de la historia en que gana tanto o más, y su percentil, la proporción de barajados a los que gana: dónde queda frente a su distribución nula.

**Cómo se calcula.** Se barajan velas enteras con su forma (cada vela abre en el cierre anterior), con el mismo calendario y los mismos retornos, y en cada barajado se mide el Sharpe. Si la estrategia salió de una búsqueda, cada barajado puntúa la mejor de la búsqueda (Masters; el reality check de White). p = (barajados que la igualan o superan + 1) / (barajados + 1); un barajado sin operaciones cuenta como no ganar nada. El percentil es 100 por (1 menos los barajados que la igualan o superan entre los barajados), redondeado hacia abajo, y la distribución nula son los Sharpe de los barajados en que se operó.

**Qué no dice.** Destruye la autocorrelación y los regímenes, no solo la ventaja; con n barajados el p-valor no baja de 1/(n + 1). El percentil de una estrategia escrita antes de ver los datos se lee tal cual; el de la mejor de una búsqueda, solo frente a los barajados de la búsqueda entera.

**Referencias.**

- White, H. (2000). A reality check for data snooping. Econometrica, 68(5).
- Masters, T. (2018). Testing and Tuning Market Trading Systems. Apress.

**Decisiones.** [ADR-0053](../adr/0053-robustness-of-a-selection.md), [ADR-0055](../adr/0055-strategy-robustness-suite.md)

### Fuga de información futura {#lookahead}

**Qué es.** Si las señales del backtest leían velas que aún no existían. Cualquier fuga invalida el resultado.

**Cómo se calcula.** Se recalculan las señales con las velas hasta una muestra de posiciones y se comparan con las de la historia completa: una señal que cambia cuando existen velas posteriores las estaba leyendo. Se dice cuántas posiciones se comprobaron y en cuántas hubo fuga.

**Qué no dice.** Es una muestra, no todas las velas. Si no pudo comprobar ninguna, no aprueba: queda sin medir.

**Decisiones.** [ADR-0054](../adr/0054-robustness-verdict-and-bias-checks.md)

### Deriva recursiva {#recursive_drift}

**Qué es.** Cuánto cambia un indicador según dónde empiece su historia. Uno recursivo (una EMA, el RSI de Wilder) arrastra su semilla; uno de ventana (una SMA), no.

**Cómo se calcula.** El indicador se calcula empezando varias velas más tarde y se compara en las mismas fechas con el de la historia completa, desde la primera vela operada: la mayor diferencia, relativa a su nivel. Por encima del 5 %, es inestable.

**Qué no dice.** Mide la sensibilidad al inicio, no si el indicador sirve.

**Decisiones.** [ADR-0054](../adr/0054-robustness-verdict-and-bias-checks.md)

### Mundos nulos {#null_worlds}

**Qué es.** Cuántas veces el veredicto llama robusta a una estrategia en mundos construidos sin ventaja: la tasa de falsos positivos del propio procedimiento, que debe quedar en el 5 % o por debajo.

**Cómo se calcula.** Desde una serie real se construyen mundos sin ventaja: paseos aleatorios con su volatilidad (martingalas), bootstrap estacionario y permutación por bloques de sus retornos sin media. Se prueba cada estrategia clásica sola y la mejor de ellas como la elegiría una búsqueda; la tasa lleva su intervalo de Wilson y la CI nocturna falla si el intervalo entero supera el 5 %. La misma noche mide el otro error en mundos con inercia fuerte, donde las estrategias de tendencia tienen ventaja: falla si las aprueba sin duda menos de la mitad de las veces.

**Qué no dice.** Mide el procedimiento en esos mundos, no en todos los posibles, y no dice que una estrategia aprobada tenga ventaja.

**Referencias.**

- Politis, D. N. & Romano, J. P. (1994). The stationary bootstrap. Journal of the American Statistical Association, 89(428).
- Wilson, E. B. (1927). Probable inference, the law of succession, and statistical inference. Journal of the American Statistical Association, 22(158).
- Bailey, D. H., Borwein, J., López de Prado, M. & Zhu, Q. J. (2014). Pseudo-mathematics and financial charlatanism. Notices of the AMS, 61(5).

**Decisiones.** [ADR-0056](../adr/0056-null-worlds.md)

### Calibración del veredicto {#verdict_calibration}

**Qué es.** Cómo se eligieron los pesos y umbrales del veredicto y cuántas veces aprueba: la tasa de falsos positivos (dice robusta en un mundo nulo, sin ventaja) y la potencia (dice robusta donde la estrategia tiene un Sharpe verdadero conocido), por presupuesto, procedimiento y longitud de la historia, cada tasa con su intervalo de Wilson al 95 %.

**Cómo se calcula.** Se graban una vez los diagnósticos de cada prueba de robustez en mundos SINTÉTICOS hechos desde el bitcoin diario: nulos (paseo aleatorio, bootstrap estacionario y permutación por bloques) y con memoria, donde cada retorno arrastra φ veces la media de las 20 velas anteriores (inercia si φ > 0, reversión si φ < 0) y el Sharpe verdadero de cada estrategia se mide en 16 trayectorias de 4.000 velas. Con la mitad par de los mundos se recorren los pesos en pasos del 5 %; para cada ponderación, el umbral de robusta es el más bajo cuyo extremo superior de Wilson de falsos positivos no pasa del 5 % en ningún grupo (presupuesto, procedimiento y longitud). Cada grupo tiene al menos 150 pruebas nulas por mitad: con menos de 73, ni cero falsos positivos lo demostrarían. Gana la ponderación que más aprueba con Sharpe verdadero de 1 o más, con el umbral tan alto como conserve esa potencia; en empate, la de menos falsas alarmas y la más cercana a pesos iguales. Frágil es el umbral que maximiza el índice de Youden por debajo de robusta. Las cifras publicadas son de la otra mitad.

**Qué no dice.** Una serie de origen y una forma de ventaja (la memoria de 20 velas): otra dinámica (saltos, cambios de régimen, colas más gruesas) puede aprobar más o menos. La potencia depende de la historia: con un año de velas, una ventaja real y modesta suele quedarse en frágil. El límite se exige al extremo superior del intervalo de cada tasa, no a la tasa.

**Referencias.**

- Politis, D. N. & Romano, J. P. (1994). The stationary bootstrap. Journal of the American Statistical Association, 89(428).
- Wilson, E. B. (1927). Probable inference, the law of succession, and statistical inference. Journal of the American Statistical Association, 22(158).
- Youden, W. J. (1950). Index for rating diagnostic tests. Cancer, 3(1).
- Bailey, D. H., Borwein, J., López de Prado, M. & Zhu, Q. J. (2014). Pseudo-mathematics and financial charlatanism. Notices of the AMS, 61(5).

**Decisiones.** [ADR-0054](../adr/0054-robustness-verdict-and-bias-checks.md), [ADR-0056](../adr/0056-null-worlds.md), [ADR-0058](../adr/0058-calibrated-verdict.md)

## Laboratorio

### Laboratorio de estrategias {#laboratory}

**Qué es.** Qué buscó el Laboratorio y cuántas estrategias probó: las probadas (la N del Sharpe deflactado), las que el backtest rechazó (no cuentan como pruebas), la muestra de pruebas que leen el PBO y el Sharpe deflactado y las rondas de la búsqueda. Cada estrategia que pasó por la puerta sale validada (robusta y confirmada en el tramo final), candidata (robusta, sin confirmar) o rechazada (no robusta).

**Cómo se calcula.** Una búsqueda genética recorre todas las velas menos el último 20 % (el tramo final), con los costes del mercado, y puntúa cada estrategia por su aptitud. Las mejores pasan, de más a menos apta, por todos los controles de robustez con lo que probó la búsqueda como rivales: el PBO y el Sharpe deflactado leen una muestra uniforme de hasta 300 pruebas y la N de todas, y la permutación puntúa en cada barajado la mejor de la elegida, el salón de la fama y esa muestra. Para al reunir las robustas que pide el preset o agotar sus intentos; si faltan, otra ronda con otra semilla. Al final, las robustas se ponen a prueba juntas en el tramo final, que ni la búsqueda ni la puerta vieron.

**Qué no dice.** Ninguna muestra de rivales mide del todo la suerte de una búsqueda que se adapta a lo que ve: en mundos sin ventaja, la puerta sola aprobaba algo en muchas ejecuciones; por eso decide el tramo final. Una historia y un mercado: validada no quiere decir que vaya a ganar mañana.

**Referencias.**

- White, H. (2000). A reality check for data snooping. Econometrica, 68(5).
- Bailey, D. H. & López de Prado, M. (2014). The deflated Sharpe ratio: correcting for selection bias, backtest overfitting and non-normality. Journal of Portfolio Management, 40(5).
- Bailey, D. H., Borwein, J., López de Prado, M. & Zhu, Q. J. (2017). The probability of backtest overfitting. Journal of Computational Finance, 20(4).
- Masters, T. (2018). Testing and Tuning Market Trading Systems. Apress.

**Decisiones.** [ADR-0059](../adr/0059-genetic-strategy-search.md), [ADR-0060](../adr/0060-laboratory-fitness-and-gate.md), [ADR-0061](../adr/0061-laboratory-on-null-worlds.md)

### Aptitud de la búsqueda {#laboratory_fitness}

**Qué es.** La puntuación con que la búsqueda ordena las estrategias: el Sharpe fuera de muestra, neto de costes, menos lo que hace difícil creer el resultado. Sin Sharpe fuera de muestra no hay puntuación.

**Cómo se calcula.** Con la estrategia fija, un walk-forward de tantos cortes como el preset (3 o 4): el Sharpe fuera de muestra es la media de sus pruebas, y el de dentro, la de antes de cada corte. A ese Sharpe fuera de muestra se le resta la mitad de lo que pierde respecto al de dentro (si pierde); hasta 1 punto, en proporción, si opera menos de 10 veces por prueba; 0,02 por cada vez el capital inicial negociado más allá de 30; 0,03 por condición más allá de tres, y 3 puntos si opera menos de 4 veces por prueba (degenerada). Es la de CryptoWorld.

**Qué no dice.** Se calcula sobre las velas de la búsqueda: lo que la búsqueda maximiza acaba sobrestimado, por eso hay puerta y tramo final. Los pesos de cada término son convenciones, no se calibraron.

**Referencias.**

- Pardo, R. (2008). The Evaluation and Optimization of Trading Strategies (2nd ed.). Wiley.

**Decisiones.** [ADR-0060](../adr/0060-laboratory-fitness-and-gate.md)

### Búsqueda genética {#genetic_search}

**Qué es.** Cómo avanzó la búsqueda, generación a generación: la mejor aptitud y la media de las que tienen una, cuántas estrategias distintas había, cuántas llevaba puntuadas la ronda y la tasa de mutación, alta si la búsqueda se estancó.

**Cómo se calcula.** Una población de estrategias de la gramática (en la primera generación, una parte son las clásicas y sus vecinas; el resto, al azar) se reproduce por torneo, cruce y mutación; las mejores pasan intactas (elitismo) y entran algunas al azar en cada generación. Con varias islas, cada una evoluciona aparte y cada pocas generaciones sus mejores pasan a la siguiente, en anillo. Si la mejor no mejora en varias generaciones, la tasa de mutación se multiplica (hasta el 90 %) hasta que vuelve a mejorar. Cada estrategia distinta se puntúa una sola vez.

**Qué no dice.** Una mejor aptitud que sube dice que la búsqueda encontró algo en estas velas, no que lo haya en el mercado: también sube en mundos sin ventaja.

**Referencias.**

- Holland, J. H. (1975). Adaptation in Natural and Artificial Systems. University of Michigan Press.
- Whitley, D., Rana, S. & Heckendorn, R. B. (1999). The island model genetic algorithm. Journal of Computing and Information Technology, 7(1).

**Decisiones.** [ADR-0059](../adr/0059-genetic-strategy-search.md)

### Confirmación en el tramo final {#holdout_confirmation}

**Qué es.** Si lo que una estrategia robusta ganó en el tramo final, que nadie vio, se explica por suerte. Con p ≤ 1 % queda validada; si no, sigue siendo candidata.

**Cómo se calcula.** Las robustas de la ejecución forman la familia, fijada antes de operar el tramo final. Se barajan 199 veces solo las velas del tramo final (las de antes conservan su orden, así que cada estrategia es la misma en cada barajado) y en cada barajado se puntúa la mejor de la familia. p = (barajados en que esa mejor iguala o supera el Sharpe de la estrategia + 1) / 200, y su percentil, la proporción de barajados a los que gana. Si los retornos no tienen ventaja, una ejecución valida algo por suerte como mucho el 1 % de las veces, sea cual sea la búsqueda (Romano y Wolf).

**Qué no dice.** El tramo final es corto: una ventaja real y modesta rara vez alcanza el 1 %, así que muchas buenas quedan como candidatas. Barajar destruye la autocorrelación, no solo la ventaja. Sin operaciones en el tramo final no hay p-valor.

**Referencias.**

- White, H. (2000). A reality check for data snooping. Econometrica, 68(5).
- Romano, J. P. & Wolf, M. (2005). Stepwise multiple testing as formalized data snooping. Econometrica, 73(4).
- Masters, T. (2018). Testing and Tuning Market Trading Systems. Apress.

**Decisiones.** [ADR-0061](../adr/0061-laboratory-on-null-worlds.md)

## Simulación

### Simulación de Monte Carlo {#monte_carlo}

**Qué es.** Miles de trayectorias posibles del valor para ver el abanico de resultados en el horizonte: sus percentiles, el valor final esperado y mediano, la probabilidad de acabar perdiendo y los parámetros que usó.

**Cómo se calcula.** Se calibra con los log-retornos por periodo: deriva histórica, nula, el tipo libre de riesgo o supuesta; volatilidad histórica o supuesta. Choques normales (GBM multivariante por Cholesky), t de Student multivariante (colas gruesas) o bootstrap estacionario de periodos históricos. La política de rebalanceo se aplica dentro de cada trayectoria; con semilla, es reproducible.

**Qué no dice.** Proyecta los supuestos, no el futuro: con parámetros históricos repite el pasado. El modelo normal subestima los extremos.

**Referencias.**

- Glasserman, P. (2003). Monte Carlo Methods in Financial Engineering. Springer.
- Politis, D. N. & Romano, J. P. (1994). The stationary bootstrap. Journal of the American Statistical Association, 89(428).

**Decisiones.** [ADR-0016](../adr/0016-monte-carlo-engine.md), [ADR-0019](../adr/0019-bounded-memory-and-incremental-cache.md)

### Riesgo simulado {#simulated_risk}

**Qué es.** El VaR, el CVaR y la máxima caída sobre todo el horizonte simulado, como fracción del valor inicial; el VaR y el CVaR, con su intervalo de confianza.

**Cómo se calcula.** Cuantiles de la pérdida final y de la máxima caída de las trayectorias. El intervalo y el error estándar miden el error de simular un número finito de trayectorias.

**Qué no dice.** El intervalo mide el error de simular, no el del modelo: más trayectorias lo estrechan sin hacer el modelo más cierto.

**Referencias.**

- Glasserman, P. (2003). Monte Carlo Methods in Financial Engineering. Springer.

**Decisiones.** [ADR-0016](../adr/0016-monte-carlo-engine.md)

### Plan de ahorro {#planning}

**Qué es.** Las probabilidades de un plan con aportaciones mensuales, en dinero de hoy: alcanzar el objetivo, quedarse sin dinero, la riqueza final mediana, lo que falta de media cuando no se alcanza y la aportación que lo alcanza con la probabilidad pedida.

**Cómo se calcula.** El activo o la cartera se simula mes a mes, calibrado sobre su propio valor, y cada trayectoria compone los flujos: W_t = max(W_(t-1)·(1 + R_t) + c_t, 0). Se deflacta con la inflación supuesta. Como la riqueza final es lineal en la aportación, la necesaria se calcula exactamente sobre las mismas trayectorias.

**Qué no dice.** Hereda los supuestos del Monte Carlo; la inflación es un supuesto fijo y no hay impuestos.

**Decisiones.** [ADR-0024](../adr/0024-goal-based-planning.md)

## Carteras

### Optimización de carteras {#optimization}

**Qué es.** Los pesos que minimizan el riesgo, maximizan el Sharpe, buscan una rentabilidad objetivo o reparten el riesgo, con su rentabilidad, volatilidad y Sharpe esperados y la frontera eficiente.

**Cómo se calcula.** Media-varianza de Markowitz con límites por activo, sobre la media y la covarianza de los retornos históricos; también paridad de riesgo, inversa de la volatilidad, HRP y Black-Litterman. Las cifras son ex ante: lo que esperan esas estimaciones.

**Qué no dice.** Muy sensible al error de la media estimada, que tiende a maximizar. No es una previsión: es la mejor cartera si el pasado se repitiera.

**Referencias.**

- Markowitz, H. (1952). Portfolio selection. Journal of Finance, 7(1).
- Black, F. & Litterman, R. (1992). Global portfolio optimization. Financial Analysts Journal, 48(5).
- López de Prado, M. (2016). Building diversified portfolios that outperform out of sample. Journal of Portfolio Management, 42(4).
- Maillard, S., Roncalli, T. & Teïletche, J. (2010). The properties of equally weighted risk contribution portfolios. Journal of Portfolio Management, 36(4).

**Decisiones.** [ADR-0023](../adr/0023-portfolio-optimization.md)

### Covarianza y contracción {#covariance}

**Qué es.** Cómo se mueven juntos los activos, y cuánto se contrajo su estimación hacia una matriz más estable (0: la muestral; 1: la identidad escalada).

**Cómo se calcula.** Covarianza muestral por pares completos, reparada para ser semidefinida positiva, o Ledoit-Wolf hacia la varianza media por la identidad con la intensidad óptima, que conserva la varianza total.

**Qué no dice.** Con pocas observaciones por activo cualquier estimación es ruidosa: la contracción reduce el error, no lo elimina.

**Referencias.**

- Ledoit, O. & Wolf, M. (2004). A well-conditioned estimator for large-dimensional covariance matrices. Journal of Multivariate Analysis, 88(2).

**Decisiones.** [ADR-0016](../adr/0016-monte-carlo-engine.md), [ADR-0023](../adr/0023-portfolio-optimization.md)

### Contribución al riesgo {#risk_contributions}

**Qué es.** Qué parte de la volatilidad de la cartera aporta cada activo: su volatilidad marginal, su contribución y su proporción del total (suman 1).

**Cómo se calcula.** Descomposición de Euler: el peso por la volatilidad marginal, (C·w)_i entre la volatilidad de la cartera con C la covarianza; las contribuciones suman la volatilidad de la cartera.

**Qué no dice.** Usa la covarianza estimada y hereda su error; en una crisis las correlaciones cambian.

**Referencias.**

- Maillard, S., Roncalli, T. & Teïletche, J. (2010). The properties of equally weighted risk contribution portfolios. Journal of Portfolio Management, 36(4).

**Decisiones.** [ADR-0013](../adr/0013-risk-metrics-and-portfolio-engine.md)

### Número efectivo de activos {#effective_assets}

**Qué es.** Cuántos activos con el mismo peso darían la misma concentración: 1 si todo está en uno, N si se reparte por igual entre N.

**Cómo se calcula.** La inversa del índice de Herfindahl de los pesos: 1 / suma(w_i^2).

**Qué no dice.** Mira los pesos, no las correlaciones: diez activos que se mueven igual cuentan como diez.

**Decisiones.** [ADR-0013](../adr/0013-risk-metrics-and-portfolio-engine.md)

## Mercado

### Flujo de órdenes {#order_flow}

**Qué es.** Quién empujó el precio en cada vela: el delta (compra agresiva menos venta agresiva), su suma acumulada (CVD), la proporción de compra y el precio medio ponderado por volumen (VWAP).

**Cómo se calcula.** Con el lado agresor que publica el exchange para cada vela: delta = volumen comprador - vendedor; CVD, su suma acumulada; proporción de compra = volumen comprador / total; VWAP = volumen en la divisa de cotización / volumen en el activo.

**Qué no dice.** Es el flujo de un exchange, no el de todo el mercado; sin volumen en la vela, la proporción y el VWAP no están definidos.

**Decisiones.** [ADR-0031](../adr/0031-flow-holding-rates-and-universes.md)

### Funding de los perpetuos {#funding}

**Qué es.** Lo que se pagan largos y cortos de un perpetuo en cada intervalo: el tipo publicado anualizado, su media, la proporción de pagos positivos y lo acumulado por cada lado.

**Cómo se calcula.** Anualizado simple, como lo cotizan los exchanges: el tipo por los periodos de un año de 365 días (1095 si se paga cada 8 horas), sin componer. Un tipo positivo lo pagan los largos a los cortos; lo acumulado es la suma de lo que recibe una unidad de nominal (negativo: lo que paga).

**Qué no dice.** No compone y supone un nominal constante; cada exchange tiene su funding.

**Decisiones.** [ADR-0031](../adr/0031-flow-holding-rates-and-universes.md), [ADR-0041](../adr/0041-binance-funding-from-public-dumps.md)

### Profundidad del libro {#book_depth}

**Qué es.** Cuánto hay para comprar y para vender cerca del precio, por bandas de distancia: la liquidez de la banda y su desequilibrio.

**Cómo se calcula.** Liquidez = demanda + oferta dentro de la banda; desequilibrio = (demanda - oferta) / (demanda + oferta), entre -1 y 1 (positivo: más demanda). Sobre la última instantánea de cada periodo.

**Qué no dice.** El libro cambia en segundos y sus órdenes se pueden retirar: es una foto, no una promesa de ejecución.

**Decisiones.** [ADR-0044](../adr/0044-order-book-depth-by-bands.md)

## Análisis técnico

### Indicadores técnicos {#indicators}

**Qué es.** El último valor de cada indicador (RSI, medias, MACD, bandas...) y, en los relativos, su percentil: dónde cae ese valor en su propia historia.

**Cómo se calcula.** Fórmulas convencionales sobre las velas de la serie, comprobadas contra CryptoWorld. Un indicador que necesita una columna que la serie no tiene (el volumen de un índice) se omite; nunca se calcula con sustitutos.

**Qué no dice.** Describen el precio pasado; por sí solos no tienen una ventaja demostrada (eso lo prueban los controles de robustez).

**Referencias.**

- Wilder, J. W. (1978). New Concepts in Technical Trading Systems. Trend Research.
- Murphy, J. J. (1999). Technical Analysis of the Financial Markets. NYIF.

**Decisiones.** [ADR-0034](../adr/0034-technical-indicators-in-numpy.md), [ADR-0037](../adr/0037-conventional-indicator-readings.md)

### Patrones de precio {#patterns}

**Qué es.** Cuántas veces aparece cada patrón de velas o de sesión en la serie.

**Cómo se calcula.** Reglas causales: un patrón se fecha en la vela en que se conoce, nunca antes. Uno que necesita una columna que la serie no tiene se omite.

**Qué no dice.** Es una frecuencia, no una probabilidad de lo que viene después.

**Decisiones.** [ADR-0035](../adr/0035-causal-price-patterns.md)

### Estructura de precio {#structure}

**Qué es.** Soportes y resistencias con sus toques y su distancia al cierre, el último tramo con sus niveles de Fibonacci y las divergencias entre el precio y el RSI.

**Cómo se calcula.** Un pivote es un máximo (o un mínimo) que domina k velas a cada lado y solo se conoce k velas después. Los niveles agrupan pivotes cercanos; su fuerza es cuántos los tocaron, y son soporte o resistencia según su lado del último cierre. Fibonacci retrocede el tramo entre el máximo y el mínimo recientes desde el extremo más reciente; una divergencia compara los dos últimos pivotes del cierre con el RSI.

**Qué no dice.** Es descriptiva y depende de k y de la tolerancia; un nivel no garantiza que el precio reaccione.

**Referencias.**

- Murphy, J. J. (1999). Technical Analysis of the Financial Markets. NYIF.

**Decisiones.** [ADR-0036](../adr/0036-price-structure-with-confirmation-times.md)

### Tendencia de fondo {#trend}

**Qué es.** Si el precio está por encima o por debajo de su media larga y hacia dónde va su media media: alcista, bajista o lateral.

**Cómo se calcula.** El cierre frente a su media simple de 200 velas y la pendiente de su media exponencial de 50 velas en las últimas 10 (más de un 0,3 % en un sentido cuenta). En series cortas, medias más cortas, que el resultado nombra.

**Qué no dice.** Llega tarde por construcción: confirma las tendencias, no las anticipa.

**Referencias.**

- Murphy, J. J. (1999). Technical Analysis of the Financial Markets. NYIF.

**Decisiones.** [ADR-0038](../adr/0038-signal-panel-and-timeframe-confluence.md)

### Panel de señales {#signal_panel}

**Qué es.** Lo que dicen las reglas técnicas en la última vela: cuántas apuntan arriba, abajo o a ningún sitio, y su puntuación neta en total, en las de tendencia y en las de reversión.

**Cómo se calcula.** Cada regla vale +1 si es alcista, -1 si es bajista y 0 si es neutral; la puntuación es su media, entre -1 y 1.

**Qué no dice.** Cuenta reglas sin ponderarlas por su acierto: todas valen lo mismo.

**Decisiones.** [ADR-0038](../adr/0038-signal-panel-and-timeframe-confluence.md)

### Confluencia de marcos temporales {#confluence}

**Qué es.** Si los marcos temporales coinciden: la alineación (media ponderada de sus puntuaciones, entre -1 y 1) y el acuerdo (proporción de marcos que apuntan en el sentido dominante). La alineación es la puntuación del pilar técnico de la ficha.

**Cómo se calcula.** El marco más fino pesa 1 y cada uno más grueso, uno más, porque la tendencia de fondo pesa más que el ruido. Un marco que no se puede leer (sin fuente o con pocas velas) no cuenta ni pesa.

**Qué no dice.** Los pesos son una convención, no se han aprendido; los marcos de un mismo activo no son pruebas independientes.

**Decisiones.** [ADR-0038](../adr/0038-signal-panel-and-timeframe-confluence.md), [ADR-0040](../adr/0040-asset-card-with-pillars.md)

## Datos

### Calidad de los datos {#data_quality}

**Qué es.** Cuánto se puede confiar en la serie: las observaciones frente a las sesiones esperadas en el calendario del mercado, y cuántas incidencias hay de cada tipo (huecos, saltos, precios repetidos, velas incoherentes, atípicos).

**Cómo se calcula.** Se detectan y se informan; nada se borra ni se modifica. Los atípicos, con puntuaciones z robustas (mediana y desviación absoluta mediana).

**Qué no dice.** Detectar no es corregir: un precio erróneo sigue en los cálculos, y su incidencia lo avisa.

**Decisiones.** [ADR-0015](../adr/0015-data-quality-diagnostics.md)
