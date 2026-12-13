---
status: aceptado
date: 2026-12-10
decision-makers: Javier Fernández
---

# Importancia MDA por grupos, fuera de muestra

## Contexto y problema

El modelo de dirección (§4.9 del plan) tiene que decir qué rasgos le sirven. La importancia
que un bosque aleatorio da por sí mismo (MDI, la impureza que redujo cada rasgo) se mide
**dentro de la muestra**. Premia igual a un rasgo que memoriza ruido que a uno que informa, y
favorece a los que tienen muchos valores distintos. CryptoWorld la usó hasta la 1.330 y la
cambió por la **caída media de acierto fuera de muestra** (MDA; López de Prado, *Advances in
Financial Machine Learning*, cap. 8) en `feature_importance.py`. El plan la sitúa en la fila
41 (G4).

La MDA tiene un problema propio: dos rasgos que dicen casi lo mismo se sustituyen. Si se
baraja uno, el modelo sigue leyendo el otro, y los dos parecen inútiles (el efecto
sustitución; *Machine Learning for Asset Managers*, cap. 6). Por eso CryptoWorld agrupa los
rasgos correlacionados y los baraja juntos.

Al portarla apareció un fallo en esa agrupación: no cumple lo que promete.

## Factores de decisión

* **Las mismas cifras que CryptoWorld** donde el cálculo es el mismo.
* **Que la garantía que se anuncia sea verdad.** El agrupamiento existe para que ningún par
  sustituto quede separado. Si lo deja, la importancia de ese par se infravalora.
* **Un control que no puede medir no aprueba.** Una caída sin error medible no es
  significativa.
* **La importancia, de lo que el modelo responde.** Nunca se lee de sus tripas, así sirve para
  cualquier modelo.

## Opciones consideradas

1. **La MDI del bosque, o la `permutation_importance` de `scikit-learn`.** La primera es la
   que CryptoWorld abandonó. La segunda baraja rasgo a rasgo, dentro de la muestra que se le
   pase, y no agrupa.
2. **Copiar `feature_importance.py` tal cual.** Hereda el fallo del agrupamiento.
3. **El cálculo de CryptoWorld, con un agrupamiento de enlace simple de verdad**: elegida.

## Decisión

### Dónde vive

`analytics/importance.py`, NumPy y SciPy, sin `scikit-learn`:

* `absolute_correlations(values)`: la correlación absoluta de cada par de columnas, con las
  filas que ese par conoce. Una columna constante, o un par con menos de tres filas comunes,
  no correlaciona con nada (0).
* `cluster_columns(values, threshold)`: los grupos de columnas que dicen casi lo mismo.
* `permutation_drops(model, rows, targets, clusters, rng=…)`: en un tramo de prueba, el
  acierto que se pierde al barajar cada grupo.
* `cluster_importance(names, clusters, drops)`: las caídas de todos los tramos, como
  `ClusterImportance`, de mayor a menor.

El modelo es cualquier cosa con `predict` (el `Protocol` `Predictor`).

### Las reglas

* **Dos columnas van juntas desde una correlación absoluta de 0,7**, el umbral del libro y de
  CryptoWorld.
* **Las columnas de un grupo se barajan con la misma permutación.** Se rompe su relación con
  el objetivo y se conserva la que hay entre ellas.
* **Tres barajadas por tramo y grupo.** Promedian el sorteo; la incertidumbre está entre
  tramos. El generador se pasa explícito y se consume en orden: grupo y, dentro, barajada.
* **La importancia de un grupo es la media de sus caídas entre tramos**, con su error estándar
  entre tramos.
* **Se contrasta con una t de una cola** (¿la caída es mayor que cero?), y las de todos los
  grupos se corrigen con Benjamini-Hochberg a una tasa de falsos descubrimientos del 10 %.
* **Una caída negativa es información, no importancia.** El modelo acierta más sin ese grupo.
* **El nombre de un grupo es el de su primera columna.**

### Lo que cambia respecto a CryptoWorld, a propósito

* **Los grupos son las componentes conexas de «correlaciona al umbral o más».** Ningún par
  así queda separado, sea cual sea el orden de las columnas.

  CryptoWorld promete lo mismo, pero hace una sola pasada voraz: cada columna entra en el
  primer grupo que toca. Si una columna enlaza dos grupos formados antes que ella, entra en
  el primero y queda separada del segundo, aunque correlacione con él por encima del umbral.
  Y los grupos dependen del orden de las columnas.

  Con dos columnas incorreladas y su suma, que correlaciona 1/√2 (0,707) con cada una:

  | Orden de las columnas | CryptoWorld | Finances |
  | --- | --- | --- |
  | la suma al final | {0, suma} y {1}: el par (1, suma) separado | {0, 1, suma} |
  | la suma en medio | {0, suma, 1} | {0, suma, 1} |

  Barajar el grupo {1} deja intacta la suma, que lo sustituye, y su importancia se
  infravalora: es justo el efecto que el agrupamiento debía evitar.

  El enlace simple encadena: dos columnas incorreladas acaban juntas si una tercera las une.
  Es el precio de la garantía, y es el lado seguro. Un grupo demasiado grande hace perder
  detalle; un par sustituto separado da una cifra falsa.
* **Lo que no se puede contrastar no tiene p-valor.** Un grupo con un solo tramo, o con tramos
  que coinciden exactamente, no tiene error medible. Aquí su p-valor es `None` y nunca es
  significativo; CryptoWorld le da un 1. Sigue contando en la familia sobre la que se corrige.
* **Entradas válidas o error.** Son un `ValueError`:
  * valores que no son una tabla;
  * un umbral fuera de (0, 1];
  * un objetivo por fila que no cuadra;
  * un grupo con columnas que no existen;
  * cero barajadas;
  * caídas que no tienen una columna por grupo.
* **Las cifras sin redondear.** CryptoWorld redondea a cinco decimales.

### Paridad

* **Cómo se graba.** `just record-parity` ejecuta el `feature_importance` de CryptoWorld
  sobre rasgos SINTÉTICOS, grabados con él (`cryptoworld_importance.json`):
  * una señal, una copia cercana y una lejana;
  * una segunda señal y su inversa;
  * una tercera señal;
  * ruido con un 10 % de huecos;
  * una constante.

  El modelo es una regla lineal fija, grabada también, para que no decida el resultado el
  modelo de ninguna librería. Son cuatro tramos y dos umbrales (0,7 y 0,5). Se graban además
  las dos ordenaciones del puente: dos columnas incorreladas y su suma.
* **Qué exige el test:**
  * las mismas correlaciones, con huecos;
  * los mismos grupos;
  * las mismas caídas en cada tramo, con la misma semilla;
  * la misma media, el mismo error, el mismo p-valor y la misma significación de cada grupo,
    dentro del redondeo de CryptoWorld;
  * en un solo tramo, o con tramos iguales, ningún p-valor donde CryptoWorld da un 1, y nada
    significativo en ninguno de los dos;
  * en el puente, un único grupo en los dos órdenes, y el par que CryptoWorld separa cuando
    la suma va al final.

En los datos grabados, a 0,7 son significativos la primera señal con su copia (0,196 de caída)
y la segunda con su inversa (0,063). La tercera (0,014) no lo es. La copia lejana, el ruido y la
constante no cuestan nada.

## Consecuencias

* Buena: la importancia que se publique será la que el modelo pierde fuera de muestra, con su
  incertidumbre y corregida por comparaciones múltiples.
* Buena: un par de rasgos sustitutos nunca se separa, y el resultado no depende del orden de
  las columnas.
* Buena: no necesita `scikit-learn` y sirve para cualquier modelo con `predict`.
* Mala: tres barajadas son un sorteo pequeño. En los datos grabados, la tercera señal pasa de
  0,014 a 0,021 entre los dos umbrales solo porque cambia el orden en que se consume el
  generador, y a 0,5 sale significativa. Con pocos tramos, la significación de un grupo
  pequeño es frágil; hay que enseñarla con su error.
* Mala: el enlace simple puede juntar rasgos que no se parecen si otro los une.
* Neutra: aún no la usa nadie. El modelo de dirección (§4.9) la usará para decir qué le sirve,
  en su propio PR.

## Más información

* Marcos López de Prado, *Advances in Financial Machine Learning* (2018), cap. 8: MDI frente a
  MDA.
* Marcos López de Prado, *Machine Learning for Asset Managers* (2020), cap. 6: el efecto
  sustitución y la importancia por grupos.
* Yoav Benjamini y Yosef Hochberg, «Controlling the False Discovery Rate» (1995).
* La fase G4, la fila 41 y §4.9 del plan de integración con CryptoWorld.
