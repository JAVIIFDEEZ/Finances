---
status: aceptado
date: 2026-12-07
decision-makers: Javier Fernández
---

# El Laboratorio en mundos nulos: cuántas ejecuciones aprueban algo sin ventaja

## Contexto y problema

El Laboratorio ([ADR-0060](0060-laboratory-fitness-and-gate.md)) busca cientos de estrategias
y pasa las mejores por el veredicto de robustez. El veredicto tiene su tasa de falsos
positivos medida ([ADR-0056](0056-null-worlds.md), [ADR-0058](0058-calibrated-verdict.md)),
pero la de una prueba suelta, no la de una búsqueda entera:

* **La permutación de la selección no repite la búsqueda.** Puntúa el salón de la fama, que
  son las mejores de cientos de pruebas. Subestima la suerte de haber elegido la mejor.
* **La puerta prueba varias candidatas por ronda**, y `balanced` y `thorough` hacen varias
  rondas. Cada candidata es una ocasión más de aprobar algo por azar.

El experimento del 6 de agosto de CryptoWorld lo midió en su motor de entonces: el 25 % de
las ejecuciones aprobaba al menos una estrategia en paseos aleatorios, entre el 23 % y el 90 %
según el *preset*. El criterio de cierre de G4 es repetirlo aquí y que dé menos del 5 % en
todos los *presets*. El plan pide además la tasa de cada *preset* medida y publicada, y que
la build se rompa si deja de ser cierta.

## Factores de decisión

* **Medir lo que corre el usuario:** el Laboratorio entero (búsqueda, puerta y tramo final),
  con los *presets* tal cual.
* **Sin duda.** Una tasa medida con pocas ejecuciones no dice nada. El límite se cumple si
  el extremo alto del intervalo de Wilson no pasa del 5 %, como en la calibración.
* **Atada a lo que mide.** Una tasa medida con otros *presets*, otra política del veredicto
  u otro código no vale para estos.
* **Coste.** Una ejecución de `thorough` sobre tres años de velas diarias tarda minutos.

## Opciones consideradas

1. **Grabar un conjunto de ejecuciones y publicar su tasa,** con la huella de la
   configuración en cada fila y una comprobación nocturna de que el código aún las
   reproduce.
2. **Medirla cada noche en la CI,** con mundos nuevos.
3. **Medir solo la puerta,** con una búsqueda fija.

## Decisión

Opción 1.

* La 2 necesita horas de CPU cada noche para `thorough`, y una tasa que cambia cada noche no
  se puede publicar.
* La 3 no mide lo que más preocupa: la suerte de haber buscado.

### La medida (`domain/laboratory_null.py`)

* **Los mundos.** Son paseos aleatorios y *bootstraps* estacionarios de los retornos sin
  media de BTC/USDT diario (la casete grabada). Tienen 1.188 velas, tres veces la casete y
  unos tres años. La permutación de bloques no puede alargarse, porque reordena la serie,
  así que queda fuera.
  * `null_series` acepta ahora `length`, la longitud del mundo.
  * La calibración la usa en vez de su propio atajo, y sus mundos salen idénticos bit a bit.
* **Una ejecución** es `laboratory(mundo, config=preset)`:
  * los tres *presets* corren sobre los mismos mundos;
  * cada ejecución busca con su propia semilla (la del *preset* más el índice del mundo), así
    que la tasa es la del Laboratorio y no la de una primera población.
* **Qué es un falso positivo.** Una ejecución es un falso positivo si su puerta aprueba al
  menos una estrategia, es decir, si la llama robusta en la búsqueda. Es lo que contó el
  experimento del 6 de agosto. Aparte se cuentan las ejecuciones con una estrategia además
  validada en el tramo final.
* **Cuántas.** Son 75 mundos de cada tipo, 150 ejecuciones por *preset*.
  * Con 73 ejecuciones, el límite solo se cumple si no aprueba ninguna.
  * Con 150, se cumple aunque aprueben dos.
* **Sin costes y solo largos**, la dirección por defecto. Los costes solo restan a una
  estrategia que opera, así que la tasa sin ellos es la más alta.

### La puerta, corregida: todo lo probado compite con la elegida

La primera ejecución grabada lo enseñó. En un *bootstrap* sin ventaja, `thorough` aprobó 6 de
sus 12 candidatas, la mejor con p = 3/251.

* **La causa.** Los rivales de la selección eran el salón de la fama: 24 estrategias casi
  iguales, porque la búsqueda converge. En un barajado se comportan como una sola. El máximo
  de los barajados era el de una prueba, no el de las mil que había probado la búsqueda.
* **Lo que supuso la calibración.** El umbral del veredicto (p ≤ 1/41,
  [ADR-0058](0058-calibrated-verdict.md)) se eligió con todas las pruebas de la selección como
  rivales (el procedimiento `best`). Con solo las mejores, ese umbral no vale.
* **La corrección.** Los rivales son el salón de la fama y la muestra uniforme de las pruebas
  (hasta 300), la misma que ya usaban el PBO y la deflación. Es el *reality check* de White
  sobre una muestra de lo probado: en cada barajado, la elegida compite con lo mejor de todo
  lo que se probó. El *walk-forward* de la selección elige entre los mismos.
* **Lo que cambia.** En ese mismo mundo ya no sale robusta ninguna candidata, y la mejor p es
  6/251. En otros tres mundos de `thorough` (casi 3.000 pruebas y 54 candidatas en cada uno),
  la mejor p queda entre 0,17 y 0,25.
* **Lo que no resuelve.** Una muestra de 300 de casi 3.000 pruebas aún subestima el máximo de
  todas. Por eso se mide la tasa: es la medida la que dice si basta.

### La huella y la grabación

* **La huella.** `laboratory_fingerprint()` son doce cifras de un SHA-256. Cubre:
  * los *presets*;
  * la política por defecto del veredicto;
  * la versión del espacio de búsqueda;
  * la semilla y la longitud de los mundos.
* **La grabación.** `just record-laboratory` graba cada ejecución con su huella en
  `tests/fixtures/synthetic/laboratory_null_worlds.csv` (SINTÉTICO). Se reanuda donde se
  paró, y descarta lo grabado con otra huella.
* **La publicación.** `just laboratory-null-worlds` se niega a publicar un conjunto de otra
  huella. Si es de esta, escribe dos cosas generadas:
  * `domain/laboratory_measured.py`;
  * la página `docs/guide/laboratory-null-worlds.md`.
* **Tres comprobaciones:**
  * **Los tests unitarios** exigen tres cosas:
    * que la huella del conjunto sea la del código;
    * que lo publicado sea lo grabado;
    * que cada *preset* cumpla el límite. Es el criterio de cierre de G4, convertido en test.
  * **El trabajo nocturno de los mundos nulos** repite las dos primeras ejecuciones de `fast`,
    una de cada tipo de mundo, y exige la fila grabada. Un cambio en la búsqueda, la puerta o
    el veredicto que las cambie obliga a regrabar.
  * **El *workflow*** corre también en los PR que tocan el Laboratorio.

### El coste, y lo que se hizo para bajarlo

Medida antes de optimizar, una ejecución de `balanced` tardaba de 9 a 12 minutos. Cinco
cambios lo bajan, y los cinco dan las mismas cifras bit a bit (comprobado sobre todas las
cifras de la puerta en mundos de `fast` y de `balanced`). Cada uno tiene un test que lo exige
idéntico; los que se comparten, otro que rechaza hacerlo con otra historia u otro mercado:

* **Los barajados compartidos** (`Shuffles`). Las candidatas de una búsqueda se prueban en
  los mismos barajados y contra los mismos rivales. El Sharpe de cada estrategia en cada
  barajado se calcula una vez por búsqueda, no una vez por candidata.
* **Los cortes compartidos** (`Folds`). El *walk-forward* de la puntuación y el de la puerta
  usan los mismos cortes: el Sharpe de cada estrategia antes y después de cada corte se
  calcula una vez. Los rivales de la puerta ya se puntuaron en la búsqueda, así que su
  *walk-forward* sale gratis.
* **Los indicadores, una vez por historia** (`Computed` en el compilador, `Readings` en el
  dominio). Las estrategias de una búsqueda leen muchos de los mismos indicadores. Sobre una
  misma historia (la del tramo buscado, cada corte, cada barajado), cada indicador se calcula
  una vez y se guarda de solo lectura.
* **Los momentos del Sharpe, una vez.** El intervalo, el PSR y el registro mínimo los
  calculaban cuatro veces por *backtest*.
* **Cortar una serie sin revalidarla** (`head`, `between`). Un tramo de velas válidas es
  válido; el *walk-forward* y el detector de *look-ahead* cortan la misma serie cientos de
  veces.

Con todos y los rivales de antes, `fast` baja de 32 s a 7 s y `balanced` de unos 10 minutos
a uno. La corrección de la puerta encarece la permutación: cada barajado opera ahora unos 300
rivales, no 24. Lo que tarda cada *preset* con ella está en «Lo que midió».

### Lo que midió

Se completa al publicar el conjunto.

## Consecuencias

* Buena: el criterio de cierre de G4 es un test, y la tasa de cada *preset* se publica con su
  intervalo.
* Buena: la medida está atada a lo que midió. Si cambian los *presets*, la política del
  veredicto o el espacio de búsqueda, los tests fallan hasta regrabarla, y el trabajo
  nocturno detecta los cambios de código que la alteran.
* Buena: la puerta deja de tratar a la mejor de mil pruebas como si fuera la única. Es lo que
  el umbral calibrado suponía.
* Buena: la búsqueda y la puerta son varias veces más rápidas para todos, con los mismos
  resultados.
* Mala: la puerta corregida cuesta más: cada barajado opera unos 300 rivales.
* Mala: regrabar lleva horas, sobre todo `thorough`. Cualquier cambio de la búsqueda o de la
  puerta lo exige, igual que la calibración.
* Mala: los mundos son estacionarios y de un solo activo. La tasa no dice nada de un cambio
  de régimen; de eso se ocupan el tramo final y el *walk-forward*.

## Más información

* Masters, T. (2018). *Testing and Tuning Market Trading Systems*. Apress (la permutación de
  la selección).
* White, H. (2000). *A Reality Check for Data Snooping*. Econometrica, 68(5).
* Wilson, E. B. (1927). *Probable inference, the law of succession, and statistical
  inference*. JASA, 22(158).
