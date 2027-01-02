---
status: aceptado
date: 2026-11-30
decision-makers: Javier Fernández
---

# Los mundos nulos: cuántas veces aprueba el veredicto lo que no tiene ventaja

## Contexto y problema

El veredicto de robustez ([ADR-0054](0054-robustness-verdict-and-bias-checks.md),
[ADR-0055](0055-strategy-robustness-suite.md)) usa los pesos y los umbrales de CryptoWorld,
que son heurísticos. Lo que importa de él es cuántas veces dice «robusta» cuando no hay nada
que encontrar. El plan lo pone como condición de G3: «el test nocturno de mundos nulos está
en verde y publica su tasa», con un umbral del 5 %.

CryptoWorld lo aprendió por las malas. El experimento del 6 de agosto (`nullexp`, fuera de
su repositorio) mostró que su motor de entonces aprobaba estrategias sobre paseos aleatorios:
el 25 % de las ejecuciones tenía al menos un falso positivo. Desde entonces corrigió casi todo
lo que aquel informe señalaba, pero no volvió a medirlo, y su CI solo prueba un paseo aleatorio
con una semilla.

## Factores de decisión

* **Mundos sin ventaja por construcción**, que conserven lo que hace real a una serie (la
  volatilidad, las colas, la volatilidad agrupada) y quiten solo lo que una estrategia podría
  ganar.
* **Una tasa con su incertidumbre.** Con 30 mundos, un 7 % observado puede ser un 3 % real:
  romper la build por ruido haría ignorar el test.
* **Que se mida en cada cambio de lo que decide el veredicto**, no solo de noche.
* **Que la CI normal siga siendo rápida.**

## Opciones consideradas

1. **Tres generadores en `analytics/validation/null_worlds.py`, la medida en el dominio y un
   test `slow`** que corre cada noche y en los PR que tocan la búsqueda, la validación o la
   robustez.
2. **Solo paseos aleatorios**, como CryptoWorld.
3. **Calibrar los pesos del veredicto contra los mundos nulos.**

## Decisión

Opción 1. Los paseos aleatorios no tienen colas ni volatilidad agrupada: una estrategia que
explota la textura del mercado, no su dirección, podría engañar a un validador que solo los
conoce. Calibrar los pesos es el paso siguiente, cuando el laboratorio (G4) dé estrategias
de verdad con las que medir el otro error: rechazar lo que sí tiene ventaja.

### Qué hay

* **`null_returns(kind, returns, length, rng=…)`**, retornos sin ventaja construidos desde los
  de una serie real:
  * `random_walk`: retornos logarítmicos independientes con la volatilidad de la serie y
    media `-σ²/2`, así que el precio es una martingala;
  * `bootstrap`: un *bootstrap* estacionario (Politis y Romano) de sus retornos sin la media,
    con bloques de 10 velas de media. Conserva la volatilidad agrupada y las colas;
  * `block_permutation`: sus retornos sin la media, en bloques de 20 velas barajados. Conserva
    lo que ocurre dentro de unas pocas velas, no el orden de los regímenes.

  Ninguna estrategia, larga o corta, tiene ventaja en ellos antes de costes.
* **`null_series(serie, kind, rng=…)`**: una serie SINTÉTICA en el calendario de la real.
  * Cada vela abre en el cierre anterior.
  * Sus mechas, como fracción del cuerpo, y su volumen se sacan de las velas reales.
  * Su fuente dice `synthetic` y el mundo (`null-world:bootstrap:BTC/USDT`).
* **`false_positives(serie, estrategias, kind=…, procedure=…, worlds=…)`** cuenta las pruebas
  de robustez que salen «robustas» en `worlds` mundos nulos. Hay dos procedimientos:
  * `each`, cada estrategia sola, con el PBO y el DSR sobre sus vecinos;
  * `best`, la de mejor Sharpe, con todas como pruebas de su búsqueda.

  Da la tasa con su intervalo de Wilson. `exceeds(0.05)` solo es cierto si todo el intervalo
  supera el 5 %.
* **`tests/nightly/test_null_worlds.py`**, marcado `slow`. Mide los tres mundos y los dos
  procedimientos con las siete estrategias clásicas, 30 mundos cada uno, sobre la casete diaria
  de Binance (`binance/btc_usdt_1d_2025`, retornos reales). Falla si una tasa supera el 5 % sin
  duda y escribe la tabla en `$NULL_WORLDS_REPORT`.
* **`just null-worlds`** lo ejecuta. `pytest` deja fuera `slow` salvo con `-m slow`.
* **`.github/workflows/null-worlds.yml`** lo corre:
  * cada noche sobre `development`. Un horario se lee de la rama por defecto, `main`, así que
    empieza cuando esto llegue a una *release*;
  * a mano;
  * en cada PR que toque la búsqueda, el motor de backtest, la validación, la robustez o los
    propios mundos nulos.

  Publica la tabla en el resumen del trabajo y la guarda 90 días.

### La primera medida

La primera medida encontró un fallo, que es para lo que está el test. Se hizo sobre la casete
diaria de BTC/USDT, con 30 mundos de cada tipo y las siete clásicas:

* **Cada estrategia sola sale «robusta» menos del 2 % de las veces.**
* **La mejor de las siete salía «robusta» entre un 6,7 % y un 13,3 % de las veces.** En la
  permutación de bloques, 4 de 30, con todo el intervalo de Wilson (5,3 % a 29,7 %) por
  encima del 5 %, y el test rompió la build.

La causa: tres de los cinco controles no sabían que la estrategia había sido elegida.

* **La permutación comparaba a la elegida con sus propios barajados.** La suerte de ser la
  mejor de siete no se castigaba.
* **El *walk-forward* probaba fuera de muestra una estrategia elegida con toda la historia**,
  así que cada tramo ya lo había visto la selección.
* **Solo el PBO y el DSR miraban la búsqueda.**

Los retornos diarios de BTC no tienen autocorrelación apreciable (la del primer retardo es
-0,066, dentro de ±0,099), así que los mundos de bloques no regalan ventaja: el fallo era del
veredicto.

**La corrección.** Cuando `strategy_robustness` recibe las pruebas de la búsqueda, sus
estrategias son rivales de la elegida:

* **La permutación prueba la selección.** En cada barajado puntúa la mejor de todas: es la
  permutación de la selección de Masters, la idea del *Reality Check* de White.
* **El *walk-forward* camina la selección.** Antes de cada corte elige la mejor por su Sharpe
  dentro de muestra, y solo esa se prueba después (`WalkForwardFold.chosen`).

La segunda medida, con la corrección, sobre la misma serie y las mismas semillas:

| Mundo | Procedimiento | Mundos | Pruebas | Robustas | Tasa | IC 95 % |
| :--- | :--- | ---: | ---: | ---: | ---: | :--- |
| `random_walk` | `each` | 30 | 210 | 3 | 1,4 % | 0,5 % a 4,1 % |
| `random_walk` | `best` | 30 | 30 | 1 | 3,3 % | 0,6 % a 16,7 % |
| `bootstrap` | `each` | 30 | 210 | 4 | 1,9 % | 0,7 % a 4,8 % |
| `bootstrap` | `best` | 30 | 30 | 1 | 3,3 % | 0,6 % a 16,7 % |
| `block_permutation` | `each` | 30 | 210 | 4 | 1,9 % | 0,7 % a 4,8 % |
| `block_permutation` | `best` | 30 | 30 | 0 | 0,0 % | 0,0 % a 11,4 % |

Las seis pasan.

### Consecuencias

* Buenas:
  * la tasa de falsos positivos del veredicto se conoce y se publica; un cambio que la suba
    no se mergea;
  * los mundos conservan la textura del mercado, no solo su volatilidad;
  * el umbral es estadístico: no rompe la build por ruido, y con más mundos sería más fino.
* Malas:
  * **Mide un error, no los dos.** Un validador que nunca aprueba nada pasa este test. Lo que
    rechaza de lo que sí tiene ventaja se medirá con las estrategias del laboratorio (G4).
  * **Treinta mundos dan un intervalo ancho.** Una tasa real del 8 % podría pasar. Es un
    compromiso con el tiempo de CI (unos minutos por mundo y procedimiento), que se puede
    subir de noche.
  * **Las clásicas no son una búsqueda.** El procedimiento `best` elige entre siete; el
    laboratorio elegirá entre miles, y su tasa habrá que medirla con su propia búsqueda.
  * **Probar la selección cuesta más:** la permutación hace un backtest por rival y barajado
    (280 con la búsqueda de siete y el presupuesto `fast`).
