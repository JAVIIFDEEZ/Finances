---
status: aceptado
date: 2027-01-02
decision-makers: Javier Fernández
---

# Una cartera en incubación frente a su backtest y frente a mantener sus instrumentos

## Contexto y problema

ADR-0095 compara una estrategia incubada con su backtest de antes de fijarla y con mantener
su instrumento. Las carteras en incubación (ADR-0090) se quedaron sin esa comparación. Una
cartera responde a las mismas dos preguntas:

* ¿rinde lo que prometían sus estrategias juntas antes de fijarla?
* ¿añade algo a comprar sus instrumentos con sus mismos pesos?

Pero su respuesta no es la de cada miembro por separado. La cartera se juzga sobre su valor
conjunto, y lo que promete es ese valor conjunto, no la media de lo que prometía cada uno.

## Factores de decisión

* **Lo mismo que juzga la puerta.** La promesa de una cartera se construye como su registro
  hacia delante: cada miembro con su parte del capital, unidos en las sesiones que comparten
  todos sus mercados (`portfolio_facts`). Así, las dos series que se comparan son la misma
  medida en dos tramos.
* **La cesta justa.** Mantener una cartera de SAN.MC al 60 % y ^GSPC al 40 % es comprar los
  dos con esos pesos, no uno de ellos.
* **Sin cambiar la puerta** y **point-in-time**, como en ADR-0095.

## Opciones consideradas

* Comparar cada miembro con su propio backtest. Da tantas cifras como miembros, y ninguna
  dice si la cartera rinde lo que prometía: la diversificación está precisamente en lo que
  ocurre entre ellos.
* Usar como referencia un índice. La cartera puede mezclar mercados, así que ningún índice es
  neutral, y el proyecto no tiene todavía índices de referencia.
* **Su backtest conjunto y la cesta de sus instrumentos con sus pesos** (elegida).

## Decisión

### La promesa

* Cada miembro se prueba con `tk.backtest` en los **1.095 días** anteriores al día en que
  se fijó la cartera (`PROMISE_DAYS`). Usa sus costes y su parte del capital, como en
  ADR-0095.
* Esas pruebas se unen con `portfolio_facts` desde la primera vela de cualquiera de ellas
  hasta el momento de fijarla. Esa es la misma unión que da el registro hacia delante: las
  sesiones compartidas y los rendimientos logarítmicos del valor conjunto.
* `sharpe_consistency` compara los dos Sharpe, anualizados con las sesiones del mercado con
  menos sesiones (como la puerta de la cartera).
* Si a algún miembro le falta historia, la cartera no tiene promesa. Nunca se promete con
  una parte de sus miembros.

### Frente a mantener

* **La cesta.** Cada instrumento se compra con su peso en la primera sesión compartida tras
  fijar la cartera. Su valor en cada sesión compartida es `Σ peso · precio / precio
  inicial`, con el cierre de la última vela de la sesión en su mercado. No tiene costes,
  como el «mantener» de ADR-0094.
* **La regresión.** `relative_performance` regresa los rendimientos del valor de la cartera
  sobre los de la cesta en las mismas sesiones. Da la alfa con su t de Newey y West, la
  beta, el *tracking error* y el ratio de información.
* **Los huecos.** Si a un instrumento le falta el precio en una sesión compartida, no hay
  comparación: nunca se rellena.

### Dónde vive

* **Dominio.** `portfolio_comparison` está en `domain/portfolio_incubation.py`. Devuelve el
  veredicto con `IncubationVerdict.comparison` rellena, y la puerta no la mira.
* **Toolkit.** `tk.portfolio_incubation` calcula los backtests de la promesa.
* **API.** `PortfolioIncubationVerdictOut` gana `promise` y `relative`, con los esquemas de
  ADR-0095 y valor por defecto: un veredicto guardado antes sigue leyéndose.
* **Metodología.** Las notas `incubation_promise` y `backtest_relative` dicen cómo se
  construyen para una cartera.
* **Web.** El veredicto de una cartera enseña la tarjeta «Frente a su backtest y a
  mantener», con «Frente a mantener sus instrumentos con sus pesos».

## Consecuencias

* Buenas:
  * Una cartera tiene la misma lectura que una estrategia: si su backtest conjunto merecía
    confianza y qué aporta frente a comprar lo que opera.
  * La puerta, sus mundos nulos (ADR-0090 y ADR-0092) y la paridad con CryptoWorld no
    cambian.
* Malas:
  * Cada juicio hace un backtest más por miembro, de tres años de velas.
  * La cesta no se rebalancea: con el tiempo, sus pesos se separan de los fijados. Tampoco
    rebalancea la cartera, cuyos miembros operan cada uno con su capital; así, las dos
    series se comparan en igualdad.

## Qué no dice

* **No descuenta la búsqueda.** Como en ADR-0095, los backtests que eligieron los miembros
  están sesgados al alza, y más aún los pesos elegidos con ellos.
* **No mide la diversificación prometida.** Compara el Sharpe conjunto, no las
  correlaciones entre miembros antes y después.
* **No juzga.** Nada de esto cambia si la cartera incuba.

## Referencias

* Mertens, E. (2002). *Comments on variance of the IID estimator in Lo (2002)*.
* Lo, A. W. (2002). *The statistics of Sharpe ratios*. Financial Analysts Journal, 58(4).
* Jensen, M. C. (1968). *The performance of mutual funds in the period 1945–1964*. Journal
  of Finance, 23(2).
