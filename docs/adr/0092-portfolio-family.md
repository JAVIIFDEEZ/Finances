---
status: aceptado
date: 2026-12-27
decision-makers: Javier Fernández
---

# Cada cartera fijada cuenta: el PSR que se pide sube con las carteras de su propietario

## Contexto y problema

Una cartera incubada (ADR-0090) se juzga con la misma puerta que una estrategia: un PSR de al
menos 0,95 sobre sus rendimientos diarios desde que se fijó. Ese 0,95 vale para **una**
prueba. Pero fijar una cartera no cuesta nada, y desde ADR-0091 cualquiera de las estrategias
guardadas puede formar una: quien fija diez y se queda con la que aprueba ha elegido entre
diez. Si ninguna tiene ventaja, que alguna pase por suerte es bastante más probable que un 5 %.

Los mundos nulos de la CI nocturna lo miden. Cada mundo hace de propietario y fija las siete
estrategias clásicas sobre dos mercados independientes, sin ventaja. Con cada cartera juzgada
sola, algún miembro de la familia incuba en el **14 % (paseo aleatorio) y el 17,5 %
(*bootstrap*)** de los mundos: tres veces lo que promete un PSR del 95 %.

## Factores de decisión

* **Lo que se elige se cuenta.** Es la regla del Laboratorio, cuyas búsquedas acumulan su *N*
  (ADR-0076). Lo que se incuba debe seguirla.
* **No depender de lo que el propietario decida contar.** El número lo pone el servidor, con
  las carteras que tiene guardadas, no el cliente.
* **Una sola cartera no cambia.** Con una, la puerta es la de siempre, y la paridad con
  CryptoWorld (que juzga una estrategia cada vez) se mantiene.
* **Medido en mundos sin ventaja y con ella.** La corrección no puede dejar pasar más del 5 %
  de familias sin ventaja, ni dejar de ver una ventaja fuerte.

## Opciones consideradas

* **No corregir y avisar.** Es lo que había: una nota de metodología que decía que fijar
  muchas era una búsqueda. Avisar no cambia la cifra que decide.
* **Sharpe deflactado (DSR).** El umbral sería el Sharpe máximo esperado entre *N* pruebas
  sin ventaja. Necesita la dispersión de los Sharpe de las pruebas, y las carteras de un
  propietario se juzgan sobre tramos distintos y con longitudes distintas. Además es más
  estricto que lo necesario para controlar la tasa de la familia.
* **Bonferroni.** Pedir un PSR de `1 − 0,05/N`. Es sencillo, pero con *N* grande es más
  estricto que Šidák sin ganar nada.
* **Šidák sobre el PSR** (elegida). Cada cartera debe alcanzar `0,95^(1/N)`. Si ninguna tiene
  ventaja y son independientes, la probabilidad de que no apruebe ninguna sigue siendo 0,95.
  No necesita estimar nada más, y con carteras positivamente dependientes (las que comparten
  estrategias o mercados) sigue controlando la tasa, de forma conservadora.

## Decisión

* `family_psr(min_psr, family)` en `domain/incubation.py`. `statistical_evidence`, `evaluate`,
  `judge_portfolio` y `Toolkit.portfolio_incubation` aceptan `family` (1 por defecto). La
  evidencia devuelve `family` y `required_psr`, y el historial mínimo se mide a ese PSR.
* La familia son **todas las carteras que el propietario ha fijado** cuando pide el juicio,
  esta incluida, también las que no aprobaron. Al encolar el juicio
  (`POST /api/v1/jobs/portfolio-incubation`), el servidor la cuenta en su almacén y la guarda
  en los parámetros del trabajo, para que se pueda auditar. Como las carteras fijadas no se
  borran, el número solo crece: fijar otra endurece también las anteriores. Así es como
  elegir deja de pasar por evidencia.
* Las estrategias incubadas solas siguen juzgándose como una sola prueba (familia 1).
* La web enseña el PSR que se pide, con tres decimales y, si hay más de una cartera, cuántas
  se han fijado y lo que pide la familia. La nota de metodología `incubation_family` lo
  explica.
* Los mundos nulos de la cartera (`tests/nightly/test_portfolio_incubation_null_worlds.py`)
  miden la tasa por familia, sin corregir y corregida. Rompen la *build* si la corregida
  supera el 5 % sin duda, o si con ventaja no queda por encima de sin ella.

## Consecuencias

* Bien, porque la tasa de familias sin ventaja en las que alguna cartera incuba baja del
  14–17,5 % al **3–3,5 %** (IC 95 % de 1,4 % a 7,0 %). Con ventaja (*momentum*) sigue
  incubando alguna en el **76 %** de las familias, frente al 81 % sin corregir.
* Bien, porque el número lo pone el servidor y queda en el trabajo: no hay forma de pedir el
  juicio de una cartera como si fuera la única.
* Mal, porque una cartera que ya aprobó puede dejar de aprobar al fijar otra. Es la
  consecuencia honesta de haber elegido entre más, y la pantalla dice por qué.
* Mal, porque con carteras que comparten miembros la corrección es más estricta de lo
  necesario. Un número efectivo de pruebas, a partir de las correlaciones de sus valores
  diarios, la afinaría. Queda como deuda.
* Mal, porque las carteras solo medidas (`GET /laboratory/portfolio`), que nunca se fijaron,
  no cuentan. Su juicio no es una prueba hacia delante, sino una cifra de las sesiones
  posteriores a la última búsqueda, y la pantalla ya lo dice (ADR-0091). Las estrategias
  incubadas solas tampoco cuentan en la familia de las carteras.

## Más información

* ADR-0074, la incubación; ADR-0076, el registro de búsquedas y su *N*; ADR-0090, la
  incubación de una cartera; ADR-0091, los miembros elegidos a mano.
* Šidák, Z. (1967), «Rectangular confidence regions for the means of multivariate normal
  distributions», *Journal of the American Statistical Association* 62(318).
* Bailey, D. H. y López de Prado, M. (2012), «The Sharpe ratio efficient frontier»,
  *Journal of Risk* 15(2).
