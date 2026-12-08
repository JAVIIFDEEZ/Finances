---
status: aceptado
date: 2026-12-07
decision-makers: Javier Fernández
---

# El Laboratorio en mundos nulos: cuántas ejecuciones validan algo sin ventaja

## Contexto y problema

El Laboratorio ([ADR-0060](0060-laboratory-fitness-and-gate.md)) busca cientos de estrategias
y pasa las mejores por el veredicto de robustez. El veredicto tiene su tasa de falsos
positivos medida ([ADR-0056](0056-null-worlds.md), [ADR-0058](0058-calibrated-verdict.md)),
pero la de una prueba suelta, no la de una búsqueda entera:

* **La permutación de la selección no repite la búsqueda.** Compara la elegida con un
  conjunto fijo de rivales. Una búsqueda genética no prueba un conjunto fijo: va hacia lo que
  puntúa bien en esa historia, y en un barajado no lo habría hecho igual.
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
* **Una garantía, no solo una medida.** Una tasa medida en mundos sintéticos vale para esos
  mundos. Si además se cumple por construcción, vale fuera de ellos.
* **Potencia.** Una puerta que nunca aprueba nada cumple el límite y no sirve. Hay que medir
  también lo que encuentra donde sí hay algo.
* **Sin duda.** Una tasa medida con pocas ejecuciones no dice nada. El límite se cumple si
  el extremo alto del intervalo de Wilson no pasa del 5 %, como en la calibración.
* **Atada a lo que mide.** Una tasa medida con otros *presets*, otra política del veredicto
  u otro código no vale para estos.
* **Coste.** Una ejecución de `thorough` sobre tres años de velas diarias tarda minutos.

## Opciones consideradas

Para medir:

1. **Grabar un conjunto de ejecuciones y publicar su tasa,** con la huella de la
   configuración en cada fila y una comprobación nocturna de que el código aún las
   reproduce.
2. **Medirla cada noche en la CI,** con mundos nuevos.
3. **Medir solo la puerta,** con una búsqueda fija.

Para que el Laboratorio cumpla el límite (las cuatro primeras se midieron o se descartaron
antes de elegir la quinta):

1. **Todas las pruebas como rivales de la selección:** el *reality check* de White exacto
   sobre lo que se probó.
2. **Corregir la p de la puerta** por las pruebas que los rivales no cubren (la cota de la
   unión).
3. **Calibrar el umbral de la puerta** en mundos nulos, *preset* a *preset*.
4. **Repetir la búsqueda entera en cada barajado:** la permutación exacta de todo el
   procedimiento.
5. **Confirmar en el tramo final:** las candidatas robustas, todas a la vez, contra
   barajados de las velas que ni la búsqueda ni la puerta vieron.

## Decisión

Para medir, la opción 1:

* La 2 necesita horas de CPU cada noche para `thorough`, y una tasa que cambia cada noche no
  se puede publicar.
* La 3 no mide lo que más preocupa: la suerte de haber buscado.

Para cumplir el límite, la opción 5. Lo que decide es el tramo final, y la puerta de la
búsqueda pasa a ser un filtro.

### Por qué la puerta sola no basta

La primera grabación lo enseñó. En los primeros mundos de `thorough` sin ventaja:

* **Con el salón de la fama como rivales,** en un *bootstrap* aprobó 6 de sus 12 candidatas,
  la mejor con p = 3/251. Los rivales eran 24 estrategias casi iguales, porque la búsqueda
  converge, y en un barajado se comportan como una sola.
* **Con el salón de la fama y una muestra de 300 pruebas** (abajo), 4 de 9 ejecuciones
  tuvieron una candidata robusta, y en dos de ellas también ganó en el tramo final.
* **Con todas las pruebas como rivales** (la opción 1, 968 en el peor mundo), ese mundo
  siguió aprobando: p = 4/251, por debajo del umbral de 1/41. Y tarda más de una hora por
  ejecución.

La causa no es el número de rivales, sino que se adaptan a los datos. La búsqueda genética
fue hacia lo que puntuaba bien en esa historia; en un barajado, esas mismas estrategias son
casi al azar, y la búsqueda habría encontrado otras. Ningún conjunto fijo de rivales mide la
suerte de una búsqueda adaptativa. Las demás opciones no lo resuelven:

* **La 2** es conservadora, pero con la resolución de 251 barajados solo podría aprobar en
  la primera ronda.
* **La 3** no tiene margen: en 5 de los 9 mundos la mejor p ya era 1/41 o menos, y `thorough`
  no puede bajar de 1/251.
* **La 4** es exacta, pero multiplica la búsqueda por el número de barajados: horas para
  `fast`, días para `thorough`.

### Lo que decide: la confirmación en el tramo final

La búsqueda y la puerta solo ven el 80 % inicial de la historia. El 20 % final se reserva, y
ahí se decide:

* **La familia.** Son las candidatas que la puerta llamó robustas, como mucho `finalists`.
  Se conocen antes de mirar el tramo final, así que no se eligen sobre él.
* **La prueba** (`permutation_test(..., since=inicio_del_tramo)`). Se barajan las velas del
  tramo final y solo ellas: cada una con su forma y su volumen, compuestas desde el último
  cierre anterior. Las velas anteriores quedan en su orden, así que la búsqueda y su elección
  son las mismas en cada barajado. Cada barajado puntúa la mejor de la familia (el *reality
  check* de White, sobre una familia fija). Una candidata se compara con eso.
* **El umbral** (`HOLDOUT_LEVEL`) es de p ≤ 1 %, con 199 barajados
  (`HOLDOUT_PERMUTATIONS`). Una candidata que lo alcanza queda **validada**. Una robusta que
  no lo alcanza, que pierde o que no opera queda como **candidata**. Una configuración cuyo
  número de barajados no puede llegar al umbral se rechaza.
* **Por qué vale.** Si los retornos del tramo final no tienen ventaja y son intercambiables
  (un paseo aleatorio lo es), su orden real es uno más de sus barajados. Esto se cumple
  sabiendo lo que pasó antes, que es lo que decidió la familia. Así que una ejecución valida
  algo por suerte, como mucho, en el 1 % de los casos, se buscara lo que se buscara y con
  tantas rondas como hubiera.
* **Por qué el 1 % y no el 5 %.** El límite es el 5 % *sin duda*. Con 150 ejecuciones, eso
  admite dos validadas, así que la tasa real tiene que rondar el 1 %. El umbral se fija de
  antemano por esa cuenta, no después de ver los datos.
* **CryptoWorld** validaba una robusta que ganara en el tramo final, es decir, con un Sharpe
  positivo. Sin ventaja, eso pasa la mitad de las veces; aquí se exige la prueba.

### La puerta de la búsqueda: todo lo probado compite con la elegida

La puerta sigue filtrando, y de forma más honrada:

* **Los rivales.** Son el salón de la fama y la muestra uniforme de las pruebas (hasta 300),
  la misma que ya usaban el PBO y la deflación. Es el *reality check* sobre una muestra de lo
  probado. El *walk-forward* de la selección elige entre los mismos.
* **Lo que supuso la calibración.** El umbral del veredicto (p ≤ 1/41,
  [ADR-0058](0058-calibrated-verdict.md)) se eligió con todas las pruebas de la selección
  como rivales (el procedimiento `best`). Con solo las mejores, ese umbral no valía.
* **Lo que cambia.** En el mundo que aprobó 6 de 12 ya no sale robusta ninguna, y la mejor p
  es 6/251. En `fast`, ninguno de los 24 mundos sin ventaja de un piloto tuvo una candidata.
* **Por qué se queda.** Una familia corta da más potencia al tramo final, y una candidata
  robusta significa algo al mostrarla. Pero no es lo que decide.

### La medida (`domain/laboratory_null.py`)

* **Los mundos sin ventaja.** Son paseos aleatorios y *bootstraps* estacionarios de los
  retornos sin media de BTC/USDT diario (la casete grabada). Tienen 1.188 velas, tres veces
  la casete y unos tres años. La permutación de bloques no puede alargarse, porque reordena
  la serie, así que queda fuera.
  * `null_series` acepta ahora `length`, la longitud del mundo.
  * La calibración la usa en vez de su propio atajo, y sus mundos salen idénticos bit a bit.
* **Los mundos con ventaja.** Tienen momento con la persistencia del trabajo nocturno (0,8),
  con la misma textura y la misma longitud. Miden la potencia.
* **Una ejecución** es `laboratory(mundo, config=preset)`:
  * los tres *presets* corren sobre los mismos mundos;
  * cada ejecución busca con su propia semilla (la del *preset* más el índice del mundo), así
    que la tasa es la del Laboratorio y no la de una primera población.
* **Qué es un falso positivo.** Una ejecución sin ventaja es un falso positivo si valida al
  menos una estrategia. Aparte se cuentan las que tienen una candidata robusta en la
  búsqueda. Es lo que contó el experimento del 6 de agosto y sirve para compararlo, pero no
  es lo que decide.
* **Cuántas.** Son 75 mundos sin ventaja de cada tipo (150 ejecuciones) y 30 con momento por
  *preset*: 540 en total.
  * Con 73 ejecuciones sin ventaja, el límite solo se cumple si no valida ninguna.
  * Con 150, se cumple aunque validen dos.
* **Dos tests.** Cada *preset* tiene que cumplir el límite sin ventaja. Además, tiene que
  validar con momento más a menudo que sin ventaja, sin duda: el extremo bajo de un intervalo
  por encima del alto del otro.
* **Sin costes y solo largos**, la dirección por defecto. Los costes solo restan a una
  estrategia que opera, así que la tasa sin ellos es la más alta.

### La huella y la grabación

* **La huella.** `laboratory_fingerprint()` son doce cifras de un SHA-256. Cubre:
  * los *presets*, con el umbral y los barajados del tramo final;
  * la política por defecto del veredicto;
  * la versión del espacio de búsqueda;
  * los tipos, la semilla, la longitud y la persistencia de los mundos.
* **La grabación.** `just record-laboratory` graba cada ejecución con su huella en
  `tests/fixtures/synthetic/laboratory_null_worlds.csv` (SINTÉTICO). Se reanuda donde se
  paró, y descarta lo grabado con otra huella.
* **La publicación.** `just laboratory-null-worlds` se niega a publicar un conjunto de otra
  huella. Si es de esta, escribe dos cosas generadas:
  * `domain/laboratory_measured.py`;
  * la página `docs/guide/laboratory-null-worlds.md`.
* **Tres comprobaciones:**
  * **Los tests unitarios** exigen cuatro cosas:
    * que la huella del conjunto sea la del código;
    * que lo publicado sea lo grabado;
    * que cada *preset* cumpla el límite. Es el criterio de cierre de G4, convertido en
      test;
    * que cada *preset* encuentre el momento más a menudo de lo que valida sin ventaja.
  * **El trabajo nocturno de los mundos nulos** repite la primera ejecución de `fast` de
    cada tipo de mundo y exige la fila grabada. Un cambio en la búsqueda, la puerta, el
    veredicto o la prueba del tramo final que las cambie obliga a regrabar.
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
a uno. La puerta corregida encarece la permutación, porque cada barajado opera unos 300
rivales y no 24. La confirmación cuesta poco: 199 barajados del tramo final por candidata
robusta, y solo cuando las hay. Lo que tarda cada *preset* está en «Lo que midió».

### Lo que midió

Se completa al publicar el conjunto.

## Consecuencias

* Buena: el criterio de cierre de G4 es un test, y la tasa de cada *preset* se publica con su
  intervalo, junto a lo que encuentra donde hay ventaja.
* Buena: el límite se cumple por construcción. Sin ventaja, una ejecución valida algo como
  mucho en el 1 % de los casos, aunque la búsqueda cambie; la medida lo comprueba.
* Buena: la medida está atada a lo que midió. Si cambian los *presets*, la política del
  veredicto, el espacio de búsqueda o los mundos, los tests fallan hasta regrabarla, y el
  trabajo nocturno detecta los cambios de código que la alteran.
* Buena: la búsqueda y la puerta son varias veces más rápidas para todos, con los mismos
  resultados.
* Mala: el tramo final, unas 240 velas en tres años diarios, solo confirma una ventaja
  grande. Una ventaja pequeña queda como candidata aunque sea real; para verla hace falta
  más historia.
* Mala: «validada» ya no significa lo mismo que en CryptoWorld; ganar en el tramo final no
  basta.
* Mala: la puerta corregida cuesta más: cada barajado opera unos 300 rivales.
* Mala: regrabar lleva horas, sobre todo `thorough`. Cualquier cambio de la búsqueda, la
  puerta o la confirmación lo exige, igual que la calibración.
* Mala: los mundos son estacionarios y de un solo activo. La tasa no dice nada de un cambio
  de régimen; de eso se ocupan el tramo final y el *walk-forward*.

## Más información

* Masters, T. (2018). *Testing and Tuning Market Trading Systems*. Apress (la permutación de
  la selección).
* White, H. (2000). *A Reality Check for Data Snooping*. Econometrica, 68(5).
* Romano, J. P. y Wolf, M. (2005). *Stepwise Multiple Testing as Formalized Data Snooping*.
  Econometrica, 73(4) (la familia contra el máximo de sus barajados).
* Wilson, E. B. (1927). *Probable inference, the law of succession, and statistical
  inference*. JASA, 22(158).
