---
status: aceptado
date: 2026-12-27
decision-makers: Javier Fernández
---

# Puntuar las predicciones en vivo: habilidad frente a la tasa base, fiabilidad y lo que rinde seguirlas

## Contexto y problema

El registro de predicciones (ADR-0070, ADR-0071) mide dos cosas de las llamadas en vivo:

* si aciertan lo que prometieron;
* si sus conjuntos conformales cubren lo que dijeron.

Las dos son necesarias, pero no bastan para decidir si el modelo vale algo.

1. **Acertar no es tener habilidad.** En un mercado que sube el 55 % de las velas, decir
   siempre «sube» acierta el 55 %. Un modelo que acierta eso mismo cumple su promesa y no
   aporta nada que no diera ya la tasa base.
2. **La tasa de aciertos tira la probabilidad.** Un 51 % y un 90 % cuentan igual si aciertan.
   Las abstenciones, que también llevan probabilidad, no cuentan.
3. **Habilidad no es dinero.** Un modelo puede acertar más en las velas que se mueven poco y
   fallar en las que se mueven mucho. Lo que importa a quien lo sigue es el rendimiento de
   seguirlo y el coste a partir del cual deja de pagar.

CryptoWorld no mide nada de esto en vivo: solo la tasa de aciertos y la deriva con umbrales
fijos, que ya se cambió por una prueba (ADR-0070).

## Factores de decisión

* Comparar con lo que se sabía **al llamar**, nunca con el futuro: una referencia que conoce
  la tasa de toda la muestra parte con ventaja sobre el modelo.
* Una prueba, no un umbral: con pocas llamadas, una habilidad del 10 % no se distingue del
  azar.
* Las mismas llamadas independientes que ya usa el registro: dos llamadas que se solapan no
  son dos pruebas.
* Ninguna cifra sin su nota de metodología (ADR-0057).

## Opciones consideradas

* Seguir con la tasa de aciertos.
* Pérdida logarítmica en lugar de Brier.
* **Brier frente a una tasa base sin mirar al futuro, prueba de Diebold y Mariano, tabla de
  fiabilidad y rendimiento de seguir las llamadas** (elegida).

## Decisión

### Dónde vive

* `analytics/scoring.py` trabaja con listas de probabilidades, desenlaces y rendimientos. No
  conoce el dominio:
  * `base_rates`;
  * `brier_skill`;
  * `reliability`;
  * `follow`.
* `domain/predictions.track_record` les pasa las llamadas. El resultado va en `TrackRecord`:
  * `skill`;
  * `reliability`;
  * `followed`.
* La API lo publica en `GET /api/v1/predictions/track-record`:
  * `LiveSkillOut`;
  * `ReliabilityBandOut`;
  * `FollowedCallsOut`.
* Cada una tiene su nota:
  * `live_skill`;
  * `live_reliability`;
  * `live_follow`.
* La web lo enseña en «Predicciones», bajo el registro.

### La habilidad

**Sobre qué llamadas.** Las resueltas que no se solapan en su serie, **abstenciones
incluidas**. Una abstención no dice «sube» ni «baja», pero su probabilidad sí es una
predicción.

**Brier.** Es la media de `(p − y)²`, con `y = 1` si la vela subió. Brier y no la pérdida
logarítmica por dos razones:

* está acotado;
* una probabilidad de 0 o 1 no lo hace infinito.

Es una regla propia (Gneiting y Raftery): quien dice la probabilidad que cree minimiza su
valor esperado.

**La referencia.** Es la regla de sucesión de Laplace, `(subidas + 1) / (vistas + 2)`,
sobre las llamadas **anteriores** de la misma serie, ordenadas por vela.

* Empieza en una moneda (½) y aprende la tasa del mercado.
* Nunca conoce un desenlace posterior. Las llamadas de una serie no se solapan, así que el
  desenlace de la anterior ya se sabía cuando se hizo la siguiente.
* Cada serie tiene su propia referencia: lo que haga otro mercado nunca informa la tasa base
  de este.

**La habilidad.** Es `1 − Brier / referencia`:

* positiva si el modelo se equivoca menos;
* negativa si se equivoca más.

**La prueba.** Es la de Diebold y Mariano sobre `d = pérdida de la referencia − pérdida del
modelo`, de una cola, con la corrección de Harvey, Leybourne y Newbold (`t` de Student con
`n − 1` grados de libertad).

* Las llamadas no se solapan, así que no hace falta estimar la autocovarianza a largo plazo.
* Con menos de dos llamadas, o con todas las diferencias iguales, no hay prueba (`None`).

La web dice «bate a la tasa base» solo con una diferencia positiva y `p < 0,05`, y «peor que
la tasa base» con una habilidad negativa.

### La fiabilidad

Las probabilidades se agrupan en cinco tramos de 0,2. En cada tramo se publica:

* cuántas llamadas hay;
* su probabilidad media;
* con qué frecuencia subió la vela, con su intervalo de Wilson al 95 %.

Un tramo vacío no aparece: no se rellena. Es la tabla de un diagrama de fiabilidad. Dice en
qué zona miente el modelo, cosa que la habilidad, al ser una sola cifra, no dice.

### Seguir las llamadas

Sobre las llamadas **decididas** que no se solapan:

* se compra en «sube» y se vende en corto en «baja»;
* se cobra el cambio de precio de la vela de llegada, el mismo que resolvió la llamada.

Se publican:

* **El rendimiento medio por llamada**, con su prueba `t` de una cola contra cero.
* **El de mantener comprado esas mismas velas.** Es la referencia de quien no sigue al
  modelo.
* **El exceso sobre mantener**, con su prueba `t` pareada.
* **El coste de equilibrio.** Es el rendimiento bruto medio por llamada: el coste de ida y
  vuelta por llamada a partir del cual seguirlas deja de rendir. Si el rendimiento no es
  positivo, no hay coste que lo salve.

La web dice «seguirlas rinde, antes de costes» solo con `p < 0,05`, y «no rinde» si la media
no es positiva.

### Paridad

CryptoWorld no tiene nada de esto. Los aciertos, la cobertura y la deriva no cambian:
`cryptoworld_predictions.json` sigue igual. Sin llamadas resueltas, la habilidad y seguirlas
valen `None` y la fiabilidad no tiene tramos. Con una sola llamada hay cifras, pero no hay
prueba.

## Consecuencias

* Buenas:
  * El registro distingue «acierta» de «aporta». Un modelo que solo repite la tasa base se ve
    como tal aunque cumpla su promesa.
  * La probabilidad cuenta. Una llamada segura que falla pesa más que una dudosa que falla.
  * Quien sigue las llamadas sabe qué rendimiento tuvieron y qué coste aguantan antes de
    operar.
  * Las pruebas e2e graban llamadas **sintéticas** hechas hacia delante sobre `^GSPC` y
    resueltas en sus velas (`e2e/synthetic_predictions.py`). La pantalla se prueba con cifras
    medidas, no escritas a mano.
* Malas:
  * La referencia aprende solo de las llamadas registradas, no de toda la historia del
    mercado. Con pocas llamadas está cerca de ½, y un modelo que solo diga la tasa histórica
    puede parecer hábil al principio.
  * El rendimiento de seguirlas es bruto:
    * sin comisiones;
    * sin *funding*;
    * sin deslizamiento.

    El coste de equilibrio dice cuánto aguanta, no cuánto cuesta en ese mercado.

## Qué no dice

* Que el modelo vaya a seguir teniendo habilidad. Lo que mide es el pasado en vivo.
* El rendimiento de una cartera. Cada llamada pesa lo mismo; no hay dimensionado ni
  reinversión.
* Una prueba conjunta de varios mercados o modelos. Si se miran muchos, alguno saldrá «hábil»
  por azar, igual que en el Laboratorio.

## Referencias

* Brier, G. W. (1950). *Verification of forecasts expressed in terms of probability*.
* Gneiting, T. y Raftery, A. E. (2007). *Strictly proper scoring rules, prediction, and
  estimation*.
* Diebold, F. X. y Mariano, R. S. (1995). *Comparing predictive accuracy*.
* Harvey, D., Leybourne, S. y Newbold, P. (1997). *Testing the equality of prediction mean
  squared errors*.
