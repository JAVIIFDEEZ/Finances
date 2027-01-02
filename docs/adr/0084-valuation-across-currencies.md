---
status: aceptado
date: 2026-12-16
decision-makers: Javier Fernández
---

# Valoración entre divisas: las cuentas al fixing de cada sesión

## Contexto y problema

La valoración *point-in-time* ([ADR-0083](0083-point-in-time-valuation.md)) rechazaba toda
acción que presenta sus cuentas en una divisa y cotiza en otra: ASML, SAP y Novo Nordisk en
Nueva York, Shell y Rio Tinto en Londres (cuentas en dólares, precio en libras) o TSMC (cuentas
en dólares taiwaneses). Son muchas de las mayores empresas del mundo. Para valorarlas hace
falta decidir dos cosas:

* **Qué tipo de cambio usar.** El precio de una sesión y las cuentas se tienen que medir en una
  misma divisa y en un mismo día.
* **Cuántas acciones hay detrás de cada título.** Un recibo de depósito (ADR) puede representar
  varias acciones: cada ADR de TSMC son cinco. Yahoo da las acciones ordinarias y el precio del
  ADR, pero no la proporción entre ambos, ni en el gráfico ni en las series de cuentas.

## Factores de decisión

* Las reglas de divisas de la plataforma ([ADR-0014](0014-currency-conversion-and-risk-free-rate.md)):
  el último fixing publicado, *as-of*, y la observación sin fixing se descarta, no se rellena.
* Nunca publicar una cifra que sabemos que puede estar multiplicada por un factor desconocido
  sin decirlo.
* Los importes, en la divisa en que se negocia el título: la que ve quien lo compra.

## Opciones consideradas

* **Convertir el precio a la divisa de las cuentas** (`FxRates.convert`): da los mismos
  múltiplos, pero la capitalización queda en la divisa de las cuentas y el cierre deja de ser el
  que se negoció. Rechazada.
* **Convertir cada cifra al cierre de su periodo:** mezcla el tipo de cambio de una fecha con el
  precio de otra, y los múltiplos se mueven con divisas pasadas. Rechazada.
* **Convertir cada cifra con el fixing de cada sesión** (elegida).
* **Deducir la proporción de un ADR comparándolo con su cotización local:** exige el título
  local, su divisa y su calendario para cada ADR, y falla cuando no cotiza en otro sitio.
  Aplazada.

## Decisión

* `valuation(statements, prices, splits, *, fx=None, shares_per_unit=1.0, max_staleness=…)`.
  * Si las divisas coinciden, `fx` se ignora.
  * Si no coinciden, cada importe de las cuentas (beneficio, ventas, patrimonio, deuda, caja,
    flujos, dividendos, recompras) se multiplica por el fixing del par conocido en esa sesión
    (`FxRates.rates_at`, siete días de antigüedad como máximo). El par sirve en cualquiera de
    sus dos sentidos. Las acciones no se convierten: son un número.
  * La sesión sin fixing se descarta. Si no queda ninguna, o los fixings son de otro par, la
    valoración se rechaza con un `DomainError`, que en la API es un 422.
* `Valuation` guarda la divisa de las cuentas (`reporting_currency`), el par (`fx_pair`), el
  fixing de cada sesión (`fx_rate`) y su fuente. Su `currency` es la del precio, que es también
  la de la capitalización y el valor de empresa.
* `shares_per_unit` es la proporción de un recibo de depósito: las acciones se dividen por ella.
  Es un dato de entrada, uno por defecto, porque la fuente no lo publica.
* `tk.valuation` pide los fixings del par al servicio de divisas (`CurrencyService.get_rates`,
  diez días antes de la primera sesión) solo cuando las divisas difieren.
* `GET /api/v1/market/valuation` acepta `shares_per_unit` (de 0 a 1000) y devuelve:
  `reporting_currency`, `conversion` (el par y la fuente), `shares_per_unit` y el `fx_rate` de
  cada sesión. La nota de metodología `valuation_currency` explica la conversión.
* En la tarjeta «Valoración», una acción convertida dice en qué divisa presenta sus cuentas, con
  qué par y fixing se convirtieron, y pide las acciones por título con un aviso de lo que pasa
  si no se indican.

## Consecuencias

* Bueno: se pueden valorar las acciones que presentan cuentas en otra divisa. Comprobado con
  Yahoo:

  | Acción | Divisas | Resultado |
  |---|---|---|
  | ASML | EUR→USD | capitalización de 490.000 M USD, PER 47,5 |
  | NVO | DKK→USD | PER 12,0 |
  | SAP | EUR→USD | PER 29,6 |
  | SHEL.L | USD→GBP | PER 14,3 |
  | TSM, con 5 acciones por ADR | TWD→USD | capitalización de 1,65 billones USD, PER 32,1 |

* Bueno: las ratios entre dos cifras de las cuentas, como márgenes o deuda sobre EBITDA, no
  cambian; solo los múltiplos, que comparan con el precio del día, llevan tipo de cambio.
* Malo: para un ADR que representa varias acciones, la proporción la tiene que indicar el
  usuario. Sin ella, la capitalización y todos los múltiplos quedan multiplicados por esa
  proporción; la tarjeta lo advierte.
* Malo: el percentil de una acción convertida mezcla la evolución de su valoración con la de su
  divisa, porque el PER de hoy se compara con PER medidos a otros tipos de cambio.
