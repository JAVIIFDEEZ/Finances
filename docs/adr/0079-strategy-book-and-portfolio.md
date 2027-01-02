---
status: aceptado
date: 2026-12-13
decision-makers: Javier Fernández
---

# El libro del Laboratorio: variantes, correlaciones y la cartera HRP medida en el tramo final

## Contexto y problema

Una búsqueda del Laboratorio puede dejar varias estrategias robustas, y la pantalla las
enseñaba como si fueran apuestas distintas. Suelen no serlo: el algoritmo genético cruza y muta
las mejores, así que dos finalistas pueden ser la misma regla escrita de dos formas. Tener las
dos es tener una estrategia dos veces.

CryptoWorld resuelve esto en dos piezas:

* `decorrelate_finalists`, el libro descorrelacionado: recorre las finalistas de mejor a peor y
  aparta como variante la que se mueve con otra mejor (|ρ| ≥ 0,7). Ya está portado, con su
  paridad (`analytics/search/book.py`, `cryptoworld_book.json`,
  [ADR-0060](0060-laboratory-fitness-and-gate.md)), pero el Laboratorio no lo usaba.
* `strategy_portfolio.py` con `hrp.py`: vuelve a ejecutar las campeonas sobre las velas
  recientes, mide sus correlaciones y las reparte por paridad de riesgo jerárquica (HRP),
  con la cartera equiponderada como referencia.

La cartera de CryptoWorld decide los pesos y los mide sobre las mismas velas: la cifra de la
cartera está dentro de la muestra.

## Factores de decisión

* Que las variantes no se pierdan: pasaron la misma puerta, y elegir entre una y otra es
  decisión del usuario.
* Que los pesos se decidan con lo que la búsqueda vio y se midan con lo que nadie vio.
* No suponer costes que no se modelan.
* Reutilizar lo que ya existe: el libro portado y la HRP de `analytics/optimization.py`.

## Opciones consideradas

* **La cartera de CryptoWorld tal cual**: las campeonas de varios mercados, ejecutadas de
  nuevo sobre datos recientes. Para eso hace falta guardar las estrategias de cada búsqueda y
  descargar varios mercados en un trabajo. Además, mide dentro de la muestra.
* **Reequilibrar cada vela con los pesos fijos**: es la media ponderada de los rendimientos.
  Supone un reequilibrio continuo que nadie hace gratis, y su coste no se modela.
* **El libro de cada búsqueda, con los pesos de la búsqueda medidos en el tramo final**, el
  capital repartido una sola vez.

## Decisión

La tercera. `strategy_book(finalists)` (`domain/strategy_book.py`), y `Laboratory.book` lo
aplica a sus finalistas:

* **El libro**: el de CryptoWorld sobre los rendimientos vela a vela de cada finalista en la
  historia buscada, con su umbral (0,7). Cada variante dice de qué miembro lo es y con qué
  correlación. `correlations()` (`analytics/search/book.py`) da la matriz de los miembros
  medida igual que el libro: un par sin 20 velas en común, con una serie plana o con un hueco
  no se mide (`None`).
* **Los pesos**, con dos miembros o más: a partes iguales, la referencia, y por HRP sobre la
  covarianza de sus rendimientos en la búsqueda. Si un miembro no se movió en la búsqueda, no
  hay riesgo que repartir y la HRP no se publica.
* **La medida**: el tramo final, que ni las estrategias ni los pesos vieron. El capital se
  reparte una vez en su primera vela y cada estrategia opera su parte sola, como en cuentas
  separadas: el valor conjunto es la suma ponderada de cada valor sobre su capital inicial.
  De él salen el rendimiento y el peor *drawdown*, que cuenta el capital inicial. Lo que
  hizo cada miembro solo se mide igual.
* **Ninguna cifra sin su incertidumbre ni su muestra.** El Sharpe del tramo final, anualizado
  con el calendario del mercado, se publica como el de un backtest
  ([ADR-0052](0052-significance-and-purged-validation.md)): con su intervalo al 95 %, la
  probabilidad de que el verdadero supere cero (PSR), el historial mínimo para afirmarlo y
  las velas sobre las que se mide. Con un tramo final corto el intervalo es ancho, y si
  ninguna línea lo deja entero por encima de cero la pantalla dice que el tramo no distingue
  ninguna de la suerte.
* **La concentración y la diversificación de cada cartera**, sobre la historia con la que se
  decidieron los pesos: el número efectivo de apuestas (`1 / Σw²`, la nota `effective_assets`
  que ya usan las carteras) y el ratio de diversificación de Choueifaty y Coignard (2008),
  `Σ w·vol / vol_p`. El primero solo mira los pesos; el segundo, también las correlaciones:
  dos miembros a partes iguales que se mueven igual son dos apuestas en el número efectivo y
  un ratio de 1.

La API lo publica en el resultado del Laboratorio (`book`): cada registro del tramo final con
su `significance`, la misma que la de un backtest, y cada cartera con `effective_bets` y
`diversification`. Sus notas de metodología son `laboratory_book`,
`laboratory_book_holdings` y la nueva `diversification_ratio`. La web lo enseña en la pantalla
del Laboratorio: los miembros con sus pesos, las dos carteras frente a cada miembro en el
tramo final con su Sharpe, su intervalo y su PSR, las velas que lo miden, la concentración de
cada cartera, las variantes y la matriz de correlaciones.

## Lo que no se porta de CryptoWorld

* Las campeonas de varios mercados y su nueva ejecución sobre datos recientes: queda pendiente
  para cuando el registro de búsquedas guarde las estrategias y no solo su `hash`.
* Su HRP. Agrupa con enlace simple directamente sobre la distancia √((1 − ρ)/2). La de Finances
  sigue a López de Prado (2016): enlace simple sobre la distancia euclídea entre las columnas
  de esa matriz. El orden de las hojas puede cambiar, y con él los pesos. No hay test de
  paridad: la HRP no es una de las piezas cuya paridad se exige, y la de Finances ya tiene sus
  propias pruebas.
* El redondeo de los pesos a cuatro decimales: la API publica los pesos sin redondear y la web
  los formatea.

## Consecuencias

* Buena: una finalista que duplica a otra se ve como variante, con su correlación, en lugar de
  parecer una segunda apuesta.
* Buena: la cartera se mide fuera de la muestra y sin un coste de reequilibrio supuesto.
* Buena: cada Sharpe del tramo final lleva su intervalo y su muestra, y cada cartera dice
  cuántas apuestas hace de verdad: una cifra buena en pocas velas no se lee como una prueba.
* Mala: todas las estrategias operan el mismo mercado. Diversifican entre reglas, no entre
  activos, y un libro de un solo miembro es lo normal.
* Mala: el tramo final es corto y es uno solo. Una cartera que gana en él no queda validada.
* Neutral: con la política calibrada pocas búsquedas dejan dos robustas. En ese caso la
  tarjeta dice que no hay nada que diversificar.
