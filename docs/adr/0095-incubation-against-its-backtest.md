---
status: aceptado
date: 2027-01-02
decision-makers: Javier Fernández
---

# La incubación frente a su backtest y frente a mantener: lo que prometía, lo que rinde y lo que añade al mercado

## Contexto y problema

Una incubación (ADR-0074) juzga si una estrategia fijada en un momento ha ganado dinero real
en las velas que vinieron después: días, operaciones, deterioro y un PSR sobre su
rendimiento diario. Es una puerta **absoluta**: mide la estrategia contra un Sharpe de
referencia, no contra lo que se esperaba de ella. Por eso deja sin contestar dos preguntas
que un comité hace antes de poner capital:

1. **¿Rinde lo que prometía su backtest?** La estrategia se eligió por su backtest. Si hacia
   delante rinde muy por debajo, el backtest estaba sobreajustado, y todo lo que se eligió
   con el mismo método merece menos confianza. Si rinde dentro de lo esperable, el backtest
   era una guía razonable, aunque todavía no haya pasado la puerta.
2. **¿Añade algo al mercado que opera?** Una incubación puede aprobar en un mercado alcista
   solo por estar dentro. Comparada con mantener el instrumento en las mismas velas, una
   beta de 1 y una alfa nula dicen que no aporta nada que no diera comprarlo.

## Factores de decisión

* **Honestidad estadística.** Unas semanas hacia delante dicen poco. La comparación tiene
  que llevar el error de los dos periodos y no declarar «por debajo» lo que es ruido.
* **Sin cambiar la puerta.** Su calibración contra mundos nulos (ADR-0056) y la paridad con
  CryptoWorld descansan en lo que decide. Lo nuevo informa; no decide.
* **Point-in-time.** El backtest de la promesa solo usa velas anteriores al momento en que
  se fijó, con los mismos costes que la incubación.
* **Sin rellenar nada.** Sin historia antes de fijarla (un valor nuevo), no hay promesa.

## Opciones consideradas

* Guardar al fijar la estrategia el Sharpe de su backtest. Exige migrar la tabla de
  incubaciones, que solo admite `INSERT` (ADR-0075), y no cambia la cifra mientras los datos
  no se revisen.
* Comparar los dos Sharpe con un umbral fijo de retención, como «el 50 %». Es una regla
  de oficio sin error: con diez días, cualquier cifra es posible.
* **Recalcular al juzgar el backtest de los tres años anteriores y comparar los dos Sharpe
  con la suma de sus errores, más la comparación con mantener de ADR-0094** (elegida).

## Decisión

### La promesa

* **El backtest.** Es la misma estrategia, con los mismos costes (perfil, comisión,
  impuesto y deslizamiento) y el mismo capital, sobre los **1.095 días** anteriores al día
  en que se fijó (`PROMISE_DAYS`): hasta la sesión anterior, nunca la del día de fijarla.
  * Si el mercado no tiene esa historia, o la tiene demasiado corta para un backtest, no
    hay promesa.
  * Se recalcula en cada juicio: es determinista para las mismas velas.
* **La comparación** (`sharpe_consistency` en `analytics/validation/comparison.py`).
  * **Qué se compara.** Los dos Sharpe sobre rendimientos diarios, anualizados con las
    sesiones de su mercado, como la puerta.
  * **El error de la diferencia.** Cada Sharpe tiene el error de Mertens (2002), con su
    asimetría y su curtosis. Los periodos no se solapan, así que son independientes y la
    varianza de la diferencia es la suma de las dos.
  * **Las cifras:**
    * `z`: la diferencia entre su error;
    * `p_below`: de una cola, `Φ(z)`;
    * la banda: `SR_backtest ± z_{0,975} · error`, anualizada. Es donde caería el Sharpe
      hacia delante, a las longitudes medidas, si hubiera mantenido el del backtest.
  * **Las etiquetas.** «Por debajo» pide `p_below < 0,05`. «Por encima» quiere decir por
    encima de la banda.
  * **La retención.** Es el cociente de los dos Sharpe, solo si el del backtest es
    positivo.
  * **El mínimo.** Hacen falta 20 rendimientos en cada periodo (`MIN_COMMON`).

### Frente a mantener

Los rendimientos vela a vela desde la primera vela operada hacia delante, contra los de
mantener el instrumento en las mismas velas, con `BacktestResult.relative(since=...)` de
ADR-0094:

* la alfa con su t de Newey y West;
* la beta;
* el *tracking error*;
* el ratio de información.

### Dónde vive

* **Dominio.** `domain/incubation.py` tiene `ForwardComparison` y `forward_comparison`.
  `IncubationVerdict.comparison` vale `None` por defecto, y la puerta (`checks`, `missing`
  e `incubated`) no la mira.
* **Toolkit.** `tk.incubation` calcula el backtest de la promesa con `tk.backtest`.
* **API.** `IncubationVerdictOut.promise` (`IncubationPromiseOut`) y
  `IncubationVerdictOut.relative` (`RelativeOut`) tienen valor por defecto, así que un
  veredicto guardado antes sigue leyéndose.
* **Metodología.** La promesa tiene su nota, `incubation_promise`; lo de mantener usa las
  notas de ADR-0094.
* **Web.** El veredicto tiene una tarjeta nueva, «Frente a su backtest y a mantener».

## Consecuencias

* Buenas:
  * Se ve si el backtest que eligió la estrategia merece confianza, con el error de los dos
    periodos y no con un umbral fijo. La banda dice cuánto cabe esperar de pocas semanas.
  * Una incubación que aprueba por estar dentro de un mercado alcista queda a la vista: su
    beta y su alfa frente a mantener.
  * La puerta, sus mundos nulos y la paridad con CryptoWorld no cambian.
* Malas:
  * Cada juicio hace un backtest más: tres años de velas que ya suelen estar en la caché.
  * Si el proveedor revisa precios antiguos (dividendos o *splits* ajustados), la promesa
    cambia con ellos. Guardarla al fijar evitaría eso, a costa de migrar una tabla que solo
    admite `INSERT`.

## Qué no dice

* **No descuenta la búsqueda.** Un backtest elegido entre muchos está sesgado al alza, así
  que «por debajo» es lo esperable. La comparación no descuenta cuántas estrategias se
  probaron antes (la N del Laboratorio); una retención esperada que lo haga queda pendiente.
* **No sirve para carteras.** Las carteras en incubación (ADR-0090) la tienen con su
  backtest conjunto y la cesta de sus instrumentos (ADR-0096).
* **No juzga.** Una estrategia por debajo de su backtest puede haber ganado, y una que rinde
  menos que mantener puede haber llevado menos riesgo.

## Referencias

* Mertens, E. (2002). *Comments on variance of the IID estimator in Lo (2002)*.
* Lo, A. W. (2002). *The statistics of Sharpe ratios*. Financial Analysts Journal, 58(4).
* Bailey, D. H. y López de Prado, M. (2014). *The deflated Sharpe ratio*.
