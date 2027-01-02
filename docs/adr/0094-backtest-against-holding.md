---
status: aceptado
date: 2026-12-31
decision-makers: Javier Fernández
---

# Un backtest frente a mantener su instrumento: alfa con error HAC, beta, rendimiento activo, años y caídas

## Contexto y problema

Un backtest (ADR-0049) publica su rentabilidad, su Sharpe con su intervalo (ADR-0052), sus
costes (ADR-0051) y una sola cifra de referencia: lo que habría dado **mantener** el
instrumento de la primera vela a la última (`buy_and_hold`). Esa cifra no basta para decidir
si la estrategia aporta algo.

1. **Una rentabilidad no separa la habilidad de la exposición.** Una estrategia que está dentro
   la mitad del tiempo en un mercado alcista gana menos que mantener. Puede no haber añadido
   ni quitado nada: solo llevó la mitad del riesgo.
2. **El Sharpe no dice cuánto del mercado lleva.** Dos estrategias con el mismo Sharpe pueden
   ser una el mercado apalancado y otra algo que no se le parece.
3. **Una cifra para todo el periodo esconde dónde se ganó.** Un solo año excepcional puede
   hacer toda la diferencia, y una caída que no se ha recuperado no se ve en la caída máxima.

Un comité de inversión pide la hoja de resultados frente a la referencia: alfa, beta,
*tracking error*, ratio de información, captura, año a año y las peores caídas. CryptoWorld no
tiene nada de esto.

## Factores de decisión

* La referencia, la misma que la del backtest: el propio instrumento, sobre los mismos precios
  (ajustados si los hay) y las mismas velas. Ni un índice ni otra serie que pueda tener huecos
  distintos.
* El error de la alfa, honesto con posiciones que duran varias velas: sus residuos están
  autocorrelacionados, y el error ordinario la daría por significativa demasiado a menudo.
* Nada se rellena. Una vela que falta en una de las dos series sale de las dos.
* Las figuras, con su nota de metodología (ADR-0057). Los resultados ya guardados se tienen
  que seguir leyendo.

## Opciones consideradas

* Dejar `buy_and_hold` como única referencia.
* Un modelo de factores (Fama-French) como referencia. Necesita sus series y es otra fase
  (F11).
* **La regresión frente a mantener, con el error de Newey y West, el rendimiento activo, la
  captura, los años y las caídas** (elegida).

## Decisión

### Dónde vive

* `analytics/relative.py` trabaja con series de rendimientos y no conoce el dominio:
  * `relative_performance`;
  * `calendar_returns`.
* `BacktestResult` guarda `held`: el valor de una unidad del instrumento comprada al primer
  cierre, vela a vela. Sobre esa serie ofrece:
  * `relative()`;
  * `years()`;
  * `drawdown_episodes()`, que ya existía en el núcleo para las carteras.
* La API lo publica en `BacktestOut`:
  * `relative`;
  * `years`;
  * `drawdowns`.

  Los tres tienen valor por defecto, así que un trabajo guardado antes sigue leyéndose.
* Las notas de metodología son cinco:
  * `backtest_relative`;
  * `backtest_alpha`;
  * `backtest_active`;
  * `backtest_capture`;
  * `backtest_years`.

  Las caídas usan la nota `drawdown` que ya existía.
* En la web, «Backtest» tiene tres tarjetas nuevas:
  * «Frente a mantener»;
  * «Año a año»;
  * «Peores caídas».

### La regresión

* **Qué se regresa.** Por mínimos cuadrados, el rendimiento de cada vela de la estrategia sobre
  el de mantener: `r = a + b·m + e`.
  * Se empieza en la segunda vela: la primera es de la que parten las dos.
  * Hacen falta 20 velas.
  * Si mantener no se movió, no hay regresión: la alfa es la media, sin prueba.
* **La alfa.** Es `a` por las velas de un año de su mercado: aritmética, como el resto de
  cifras anualizadas.
* **Su error.** Es el de Newey y West:
  * núcleo de Bartlett;
  * retardo `floor(4·(T/100)^(2/9))`, el mismo que la comparación de Sharpe (ADR-0080);
  * corrección `n/(n − 2)`.

  La t sigue una Student de `n − 2` grados de libertad y la p es de dos colas.
* **El veredicto en la web.** La web solo llama a la alfa «positiva» o «negativa» con
  `p < 0,05`; en otro caso, «indistinguible del azar». Al lado avisa de que un backtest
  elegido entre muchos tiene la alfa sesgada al alza, y de que su p no descuenta la búsqueda:
  eso es trabajo del Laboratorio y su *N*.

### Lo demás

* **Rendimiento activo.** Es la media anual de `r − m`. El *tracking error* es su desviación
  típica muestral anualizada, y el ratio de información, el primero entre el segundo.
* **Captura.** En las velas en que mantener subió, la media de la estrategia entre la de
  mantener; lo mismo en las que bajó. Son medias por vela, no compuestas por mes.
* **Años.** Cada año natural, compuesto para las dos y con su diferencia. Un año es parcial si
  no tiene velas en enero y en diciembre. La web cuenta cuántos años completos batió a
  mantener.
* **Caídas.** Las cinco más profundas del capital, cada una con:
  * su máximo;
  * su mínimo;
  * su recuperación, o «aún no»;
  * su duración en velas.

### Paridad

El motor de backtest no cambia: los diez escenarios de `cryptoworld_backtest.json` siguen
idénticos. `held` es una serie más en el resultado, calculada con los mismos cierres que
`buy_and_hold`.

## Consecuencias

* Buenas:
  * Se ve si una estrategia añade algo o solo lleva menos (o más) mercado. Una beta de 0,4 con
    una alfa nula explica por sí sola que gane menos que mantener en un mercado alcista.
  * El error de la alfa no se deja engañar por posiciones largas: con residuos
    autocorrelacionados, la t es menor que la del error ordinario, y así lo comprueban las
    pruebas.
  * Años y caídas dicen dónde se ganó y cuánto se sufrió, con cifras al lado, sin gráfico
    que interpretar.
* Malas:
  * La referencia es el propio instrumento: una estrategia de un índice no se compara con la
    renta fija ni con un modelo de factores.
  * La beta es una sola cifra para una relación que cambia: dentro de mercado vale 1, fuera
    vale 0, y la regresión da la media.

## Qué no dice

* Que la alfa vaya a repetirse fuera de muestra. Un backtest elegido entre muchos la tiene
  sesgada al alza.
* La alfa de un modelo de factores, ni la que queda tras impuestos sobre las ganancias.
* Nada de la capacidad: a qué tamaño el deslizamiento se come la ventaja.

## Referencias

* Jensen, M. C. (1968). *The performance of mutual funds in the period 1945-1964*.
* Newey, W. K. y West, K. D. (1994). *Automatic lag selection in covariance matrix estimation*.
* Grinold, R. C. y Kahn, R. N. (2000). *Active Portfolio Management*.
