---
status: aceptado
date: 2026-12-13
decision-makers: Javier Fernández
---

# Casi aprobadas: la única cosa que dejó fuera a una candidata, y por cuánto

## Contexto y problema

El Laboratorio rechaza a la mayoría de las candidatas que pasan por su puerta, y la pantalla
solo dice «Rechazada». Eso tapa la diferencia entre quedarse a un punto de «robusta» y
quedarse a cincuenta. Son situaciones distintas: la primera dice que quizá merezca otra
búsqueda con más historia u otra semilla; la segunda, que no.

CryptoWorld lo resuelve con `near_miss`: una candidata que falló un solo control de su
*gating* (operaciones mínimas, eficiencia *walk-forward*, PBO, percentil 5 del Monte Carlo),
con lo que midió, lo que se pedía y el margen relativo al umbral. La de un control con umbral
cero se escala con la mediana de su distribución. Una fuga de futuro no tiene margen: es una
descalificación. `NearMissesCard` las enseña de más cerca a más lejos y avisa de que el umbral
no se mueve.

La puerta de Finances no es una lista de controles que se aprueban o no. Es una puntuación de
0 a 100 con pesos y umbrales
([ADR-0054](0054-robustness-verdict-and-bias-checks.md)), los de la política calibrada
([ADR-0058](0058-calibrated-verdict.md)), con tres salvaguardas por encima de la media: un PBO
alto la recorta, la inestabilidad recursiva le quita un 10 % y una fuga de futuro la hunde. La
regla de CryptoWorld no se puede copiar tal cual.

## Factores de decisión

* Que no cambie ningún veredicto ni ningún umbral. Elegir la vara después de ver a quién deja
  fuera es el sesgo que la puerta existe para frenar.
* Que «una sola causa» quiera decir lo mismo que en CryptoWorld: quitando eso, la candidata
  habría sido robusta.
* Que el margen compare obstáculos medidos en unidades distintas.
* Que un control que no pudo medir no apruebe ni suspenda por una cantidad.

## Opciones consideradas

* **Las debilidades del veredicto** (`Finding`): casi aprobada la que tiene una sola. Pero una
  debilidad no siempre es lo que la deja fuera. Con la política calibrada, un Sharpe
  deflactado bajo no pesa nada, y una candidata puede tener una sola debilidad y una
  puntuación robusta, o ninguna y quedarse corta.
* **Un margen de puntos sin más**: casi aprobada la que se queda a menos de *k* puntos. Es
  otro umbral elegido a mano, y no dice qué la dejó fuera.
* **Obstáculos de la propia puerta.** Se cuenta lo que, por sí solo, niega «robusta».

## Decisión

La tercera. `near_miss(diagnostics, policy)` (`analytics/validation/verdict.py`) cuenta tres
obstáculos, cada uno suficiente por sí solo:

* **La puntuación** (`score`): la media ponderada de los controles que pesan, antes de las
  salvaguardas, queda por debajo de `robust_from`. Mide los puntos que obtuvo frente a los que
  pide la política.
* **El sobreajuste** (`overfitting`): un PBO por encima de `pbo_not_robust` (50 %), que deja
  cualquier puntuación por debajo de «robusta». Mide el PBO frente a ese límite.
* **La inestabilidad** (`instability`): la inestabilidad recursiva baja de «robusta» una
  puntuación que lo era. Es un sí o un no: no tiene escala.

Con uno solo es casi aprobada, y se publica ese obstáculo con lo medido, lo exigido, la
distancia y la distancia sobre el umbral. Con ninguno es robusta; con dos o más no hay una
causa que señalar. Igual que en CryptoWorld, no hay margen en dos casos: la fuga de futuro,
que descalifica, y la candidata sin ningún control que pese medido.

El margen relativo es la distancia dividida por el umbral, como en CryptoWorld. Ningún umbral
del Laboratorio es cero, así que no hace falta su escala de reserva. `Laboratory.near_misses`
las ordena de más cerca a más lejos, y las que no tienen escala van al final.

El obstáculo se mide con la política con la que se dio el veredicto
(`StrategyRobustness.near_miss`). La API lo publica por candidata en el resultado del
Laboratorio (`gated[].near_miss`), con su nota de metodología (`laboratory_near_miss`). La web
lo enseña en «Trabajos», en su propia tarjeta.

## Lo que no se porta de CryptoWorld

* Los controles de su *gating*: la puerta de Finances es otra. No hay test de paridad, porque
  no hay cifras comparables.
* El control por lado (`sides_stand_alone`): aquí no existe.
* La escala con la mediana para umbrales cero: aquí no los hay.

## Consecuencias

* Buena: una candidata rechazada dice qué la dejó fuera y por cuánto, sin tocar el veredicto.
* Buena: una propiedad lo comprueba. Si se quita el obstáculo (el límite del PBO o la
  inestabilidad), la candidata sale robusta; y una robusta nunca es casi aprobada.
* Mala: con la política calibrada, la puntuación es solo la permutación, así que «la
  puntuación» quiere decir «el p-valor de la permutación». La tarjeta enseña los puntos; el
  p-valor está en el veredicto de la candidata.
* Neutral: si la calibración cambia los pesos, el significado de la puntuación cambia con
  ellos, y el obstáculo lo sigue sin tocar este código.
