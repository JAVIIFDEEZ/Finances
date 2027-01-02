---
status: aceptado
date: 2026-12-12
decision-makers: Javier Fernández
---

# La incubación: el registro hacia delante antes del dinero real

## Contexto y problema

Un *backtest*, por bien validado que esté, mide el pasado. Quien elige la estrategia ya ha
visto esas velas: la deflación, las particiones purgadas y los mundos nulos (ADR-0052 a
ADR-0056) acotan cuánto engaña esa selección, pero no la eliminan. La única evidencia que no
se puede sobreajustar es la que llega **después** de fijar la estrategia: su resultado en
velas que no existían cuando se eligió.

CryptoWorld lo resuelve con una puerta de incubación (versión 1.346,
`core/domain/services/incubation.py`) antes de pasar una cartera de *paper* a dinero real:

* catorce días funcionando y cinco operaciones cerradas;
* no haberse degradado: con cinco operaciones o más, una caída del 20 % desde el máximo o una
  pérdida del 10 % del capital (`_check_decay` de sus cuentas de *paper*; una vez degradada,
  lo queda);
* opcionalmente, un resultado realizado positivo;
* y lo que decide: un **Sharpe probabilístico** (PSR) de al menos 0,95 sobre los rendimientos
  diarios de su patrimonio, con el **MinTRL** convertido en «te faltan N días».

Su propia medición justifica cada pieza. Con solo catorce días y cinco operaciones pasaba el
100 % de las carteras con Sharpe real cero. Con el PSR sobre la curva cruda (una instantánea
cada quince minutos, autocorrelada mientras hay posición) pasaba hasta un tercio; remuestreada
a diaria, el 5 % nominal.

El plan la sitúa en G4 (fila 35, «Retests, SPP, incubación») y la exige como tercera llave
antes del dinero real (§4.11 y G7). Pero aquí aún no hay cuentas de *paper*: llegan en G7,
con el mismo simulador que el *backtest*.

## Factores de decisión

* **Ningún dato anterior a la decisión en el registro.** Una vela abierta antes de fijar la
  estrategia no es suya, aunque cierre después.
* **La puerta falla cerrada.** Sin curva, con una demasiado corta o con momentos degenerados,
  la prueba no pasa: la ausencia de evidencia no abre la puerta.
* **Nunca inventar datos.** Un día sin patrimonio se salta; rellenarlo sería un rendimiento de
  cero que no ocurrió.
* **La misma puerta que CryptoWorld**, comprobada por paridad.
* **Un «no» dice cuánto falta**: días, operaciones y días de evidencia. Un «no» a secas invita
  a rodearlo.

## Opciones consideradas

1. **Esperar a las cuentas de *paper* (G7).** La puerta es lógica pura y no depende de ellas;
   esperarlas deja sin juez a todo lo que el Laboratorio encuentre mientras tanto.
2. **Usar el tramo reservado del *backtest*.** No es hacia delante: quien elige ya pudo verlo,
   y el Laboratorio lo usa para confirmar (ADR-0060).
3. **Portar la puerta y juzgarla sobre el mismo simulador desde el momento en que se fijó la
   estrategia**: elegida. Es lo que hará la cuenta de *paper*, que el plan pide que comparta
   simulador con el *backtest*.

## Decisión

### Dónde vive

* `domain/incubation.py`, el núcleo puro:
  * `IncubationPolicy` y `DecayRule`, con los valores por defecto de CryptoWorld;
  * `daily_returns`: el último patrimonio de cada día UTC, encadenado en logaritmos;
  * `statistical_evidence`: el PSR, el MinTRL y los días que faltan;
  * `evaluate`: el veredicto (`IncubationVerdict`) con cada comprobación (`IncubationCheck`),
    lo que falta y cuánto;
  * `decayed_at`, `incubation_facts` y `first_bar_since`: el registro hacia delante.
* `tk.incubation(symbol, strategy, since=…, as_of=…, policy=…)`, en el `Toolkit`.

La tabla que guarda cuándo se fijó cada estrategia, el trabajo que la juzga y la pantalla
llegan después, como en el resto de piezas del Laboratorio.

### El registro hacia delante

* Es el mismo *backtest* que `tk.backtest`: calentamiento, costes del mercado y *funding*.
* Opera desde **la primera vela que abre en `since` o después** (`first_bar_since`), como lo
  habría hecho una cuenta de *paper*.
* Una vela sin zona horaria (una sesión diaria) se lee como abierta a medianoche **en la zona
  de su mercado**. Ninguna sesión abre antes, así que el registro puede empezar una sesión
  tarde, nunca pronto. En cripto, la medianoche UTC es su apertura exacta.
  * Leerla en UTC fallaba en las dos direcciones: en Nueva York se perdía una sesión que sí
    era suya, y en Oceanía se tomaba una que había abierto antes.
* En `tk.incubation`, un `since` sin zona se lee también en la del mercado:
  `since="2026-11-02"` es la sesión de ese día en su bolsa.
* Cuenta solo lo cerrado desde `since`. Una posición abierta al acabar los datos no es una
  operación (`END_OF_DATA`).
* Los rendimientos diarios parten del capital con que empezó el **día UTC** de su primera
  vela, para que ese primer día cuente sea cual sea la hora de la vela.
* La degradación se juzga en cada vela, con las operaciones cerradas hasta ella, como
  CryptoWorld en cada evaluación de su cuenta. Se guarda la vela en que ocurrió.
* El año del PSR es el del mercado (`sessions_per_year`): 252 sesiones en bolsa, 365 días en
  cripto. Contra un umbral de cero no cambia nada; contra uno positivo, sí.

### La prueba estadística

* Con menos de catorce rendimientos diarios, o momentos sin Sharpe, no pasa.
* Pasa si el PSR alcanza la probabilidad pedida (`min_psr`, 0,95).
* El MinTRL da cuántos rendimientos harían falta al Sharpe observado. Si faltan más de un año
  (`RUNWAY_HORIZON_DAYS`), no se da la cifra: se dice que a ese ritmo no converge.
* Solo se juzgan diarios o más finos: con velas semanales, el «día» de la prueba sería una
  semana.

### Paridad

`fixtures/parity/cryptoworld_incubation.json` guarda lo que da el código de CryptoWorld
(`just record-parity`) sobre datos SINTÉTICOS:

* los rendimientos diarios de cuatro curvas: instantáneas cada cuarto de hora con tres días
  sin datos y un instante repetido, horarias, horarias que tocan cero y una sola;
* la evidencia de diez series de rendimientos (demasiado cortas, constantes, ruido, una
  ventaja clara, una en el borde de la probabilidad, plazos dentro y fuera del horizonte,
  perdedoras y colas gruesas) con cuatro políticas;
* el veredicto en una rejilla de días, operaciones, resultados, degradación y rendimientos;
* la regla de degradación en una rejilla de operaciones, caídas y rendimientos.

`test_cryptoworld_incubation_parity.py` comprueba las mismas cifras dentro del redondeo con
que CryptoWorld las publica: cuatro decimales en el PSR y uno en los días.

Dos diferencias son a propósito:

* **El PSR se compara sin redondear.** CryptoWorld lo redondea a cuatro decimales antes de
  compararlo con 0,95. Así, uno de 0,94996 le pasa; aquí no.
* **El plazo se mide a la probabilidad pedida.** CryptoWorld siempre lo calcula a 0,95,
  aunque la política pida otra: con `min_psr=0.9` diría que faltan días cuando ya pasa.

### Mundos nulos

`tests/nightly/test_incubation_null_worlds.py` corre cada noche y en los PR que tocan la
puerta, sobre mundos SINTÉTICOS de dos años:

* Cada estrategia clásica se fija a un año del final y se juzga sobre ese año, con la
  política por defecto.
* Solo cuentan las que cerraron cinco operaciones.

Lo medido al escribirla:

| Mundo | Juzgadas | Incuban | Tasa | IC 95 % |
|---|---|---|---|---|
| Caminos aleatorios | 281 | 6 | 2,1 % | 1,0 % a 4,6 % |
| *Bootstraps* | 298 | 7 | 2,3 % | 1,1 % a 4,8 % |
| Momento fuerte | 171 | 42 | 24,6 % | 18,7 % a 31,5 % |

La prueba rompe la build si sin ventaja incuba más del 5 % sin duda, o si con momento no
incuba más que sin él, también sin duda.

## Consecuencias

* Buena: lo que el Laboratorio encuentre tiene ya un juez que no puede sobreajustarse, con la
  misma puerta que CryptoWorld y sin esperar a las cuentas de *paper*.
* Buena: un «no» dice cuánto falta: días, operaciones y días de evidencia.
* Buena: sin ventaja incuba menos del 5 %, medido cada noche.
* Mala: es exigente. Con momento fuerte y un año entero, incuba una de cada cuatro
  estrategias que operan. Un falso positivo es dinero real detrás de una estrategia sin
  ventaja; un falso negativo es esperar.
* Mala: el registro se reconstruye con las velas de hoy. Si una vela se revisa después (un
  dividendo, un *split*), cambia el pasado del registro. Una cuenta de *paper* guarda lo que
  ocurrió en su momento.

## Qué no dice

* **Que `since` sea de verdad anterior a las velas.** Solo un momento registrado antes de que
  existieran las velas siguientes hace el registro hacia delante; uno elegido después de
  mirarlas es un *backtest* más. Por eso la API guardará ese momento al fijar la estrategia,
  en una tabla que solo admite `INSERT`, y no aceptará uno anterior.
* **Que la estrategia no haya cambiado.** El registro juzga la definición de hoy desde
  `since`. Si se retocó entre medias, el registro corresponde a una estrategia que nadie
  operó.
* **Las estrategias de un mismo activo no son independientes.** Incubar diez variantes de la
  misma idea y quedarse con la que pasa vuelve a ser una selección; la puerta juzga cada una
  por separado.

## Más información

* ADR-0052 (significación), ADR-0056 (mundos nulos), ADR-0060 (la puntuación del
  Laboratorio).
* Bailey, D. H. y López de Prado, M. (2012). The Sharpe ratio efficient frontier. *Journal of
  Risk*, 15(2), 3-44.
