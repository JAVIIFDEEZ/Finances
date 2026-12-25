---
status: aceptado
date: 2026-12-25
decision-makers: Javier Fernández
---

# Incubar una cartera: varias estrategias fijadas juntas y juzgadas hacia delante

## Contexto y problema

La cartera de campeonas (ADR-0089) junta las mejores estrategias de varios mercados. Decide
sus pesos con lo que se sabía cuando terminó la última búsqueda y los juzga en las sesiones
posteriores. Pero quien abre la pantalla ya ha visto esas sesiones: puede cambiar de
miembros, de pesos o de búsqueda hasta que la cifra le guste. Igual que el dosier de una
estrategia (ADR-0088), **no es un registro hacia delante**.

Para una estrategia sola eso ya está resuelto. La incubación (ADR-0074) la opera en papel
desde el momento en que se fija, y el servidor sella ese momento en una tabla que solo
admite `INSERT` (ADR-0075). Para una cartera falta lo mismo: fijar sus miembros y sus pesos
**antes** de las velas con que se la juzga, y aplicarle la misma puerta que a una
estrategia.

CryptoWorld no tiene nada parecido: su cartera de campeonas se calcula cada vez sobre las
500 velas más recientes y no se sigue hacia delante.

## Factores de decisión

* **El momento lo pone el servidor**, como en ADR-0075. Una cartera fijada después de ver las
  velas es un *backtest*.
* **La misma puerta que una estrategia**: días mínimos, operaciones mínimas, sin degradación
  y un PSR de al menos 0,95 sobre sus rendimientos diarios. Nunca una puerta más laxa que la
  de CryptoWorld.
* **No reiniciar el reloj.** Volver a fijar la misma cartera no puede borrar un mal comienzo.
* **No inventar datos ni perderlos.** Las reglas de la cartera de campeonas: un mercado
  cerrado es un hueco, y lo que movió el otro mercado ese día cae en la siguiente sesión
  compartida.
* **Nada que suponer sin decirlo**: ni costes de rebalanceo ni conversión de divisas.
* **Juntar estrategias reduce la volatilidad**, así que el PSR de una cartera puede ser más
  alto que el de cada miembro. Hay que medir cuántas carteras sin ventaja pasan la puerta.

## Opciones consideradas

1. **Incubar cada miembro por separado** (ADR-0075) y sumar sus veredictos. No dice nada de
   la cartera: dos estrategias sin ventaja propia pueden ser, juntas, una cartera estable o
   una que cae a la vez.
2. **Una sola serie de la cartera, rebalanceada cada día a sus pesos.** Obliga a suponer un
   coste de rebalanceo y un momento del día en que se rebalancea, ninguno de los cuales se
   puede comprobar.
3. **Cada miembro opera su parte sola, sin rebalanceo, y la cartera es la suma de sus
   valores en las sesiones compartidas**, juzgada con la puerta de una estrategia.

## Decisión

La opción 3.

### En el núcleo

`domain/portfolio_incubation.py`:

* **Plan.** `PortfolioIncubationPlan` contiene:
  * de 2 a 8 miembros (`PortfolioMember`). Cada uno lleva un símbolo, una estrategia, una
    frecuencia de un día o menos, los costes de su mercado y un peso mayor que cero;
  * pesos que suman uno, con una tolerancia de redondeo de 10⁻⁶;
  * un capital;
  * una `IncubationPolicy` que nunca pide menos que la puerta de CryptoWorld.

  Cada estrategia entra una vez por mercado y frecuencia.
* **Identidad.** `definition_hash` identifica la cartera por sus miembros y sus pesos, en
  cualquier orden. Los costes, el capital y la política no forman parte de él: fijar la misma
  cartera con otros costes es fijar la misma cartera, y vale la primera.
* **Cada miembro opera solo.** Opera su parte del capital con el simulador del *backtest*
  (ADR-0049), con los costes y el *funding* de su mercado. Empieza en la primera vela que
  abre en el momento fijado o después, leída a medianoche en la zona de su mercado, como
  `tk.incubation`. El capital se reparte una vez y no se rebalancea.
* **La cartera.** Su valor en una sesión es la suma de los valores de sus miembros:
  * el valor de cada miembro se lee una vez por sesión: el último de cada fecha de sesión;
  * solo cuentan las sesiones en que operaron todos los mercados, con las mismas reglas que
    la cartera de campeonas;
  * sus rendimientos diarios son logarítmicos y parten del capital fijado, así que la primera
    sesión compartida cuenta;
  * la degradación se mide en cada sesión compartida, con las operaciones que todos los
    miembros habían cerrado al final de ese día;
  * las operaciones son las que cerraron todos los miembros desde que se fijó.
* **Veredicto.** `judge_portfolio` aplica a la cartera la misma `evaluate` que a una
  estrategia (ADR-0074). Un año tiene las sesiones del mercado con menos sesiones. Junto al
  veredicto se publica lo que hizo cada miembro solo, sin puerta: solo se juzga la cartera.
  Mientras a un miembro no le haya abierto ninguna vela, la cartera no tiene registro.
* **Divisas.** Cada miembro está en la divisa de su mercado, como si la divisa estuviera
  cubierta. El capital es nocional y el resultado es la suma de los de los miembros. La
  divisa de la cartera solo se dice si todos comparten una.
* **Toolkit.** `tk.portfolio_incubation(plan, since=, as_of=)` descarga de nuevo las velas de
  cada miembro, que opera como en `tk.incubation`, y juzga la cartera. Un `since` sin zona
  horaria se lee en UTC, porque cada miembro puede tener la suya.

### Registro y API

Siguen a ADR-0075 pieza a pieza:

* **Tabla.** `portfolio_incubations` solo admite `INSERT` (`ddl.append_only`) y lleva:
  * el `owner_id` con `ddl.owner_isolation()`;
  * el momento `fixed_at`, que pone el servidor;
  * el plan completo en JSON;
  * una restricción única por propietario y `definition_hash`.

  Las restricciones de la base de datos repiten la puerta.
* **Puerto.** Hay un puerto `PortfolioIncubationStore` con `fix`, `get` y `list`. Sus
  implementaciones en memoria y en PostgreSQL pasan el mismo contrato.
* **API.**
  * Fijar una cartera devuelve 201 si es nueva y 200 con la que ya existía.
  * Antes de fijarla se comprueba que se podrá juzgar: las velas de cada miembro llegan y
    los costes de su mercado se resuelven (`Toolkit.incubation_costs`). Lo fijado no se
    borra, y fijarlo otra vez con otros costes devuelve lo primero, así que una cartera que
    nunca se pudiera juzgar se quedaría para siempre. Lo mismo vale desde ahora para una
    estrategia sola.
  * Juzgarla es un trabajo en segundo plano (`202 + Location`), con `since=fixed_at` y
    `as_of` el momento del juicio.
* **Web.** Desde la cartera de campeonas se fija la cartera con los pesos HRP que tiene en
  ese momento (o los equiponderados si no hay HRP), y su veredicto se ve junto a las
  incubaciones de estrategias.

### Mundos nulos

`tests/nightly/test_portfolio_incubation_null_worlds.py` cuenta cuántas carteras sin
ventaja incuban, como `test_incubation_null_worlds`.

* **Mundos.** Hay cien mundos SINTÉTICOS por tipo: paseo aleatorio, *bootstrap*
  estacionario y *momentum*.
* **Carteras.** Cada mundo tiene dos mercados independientes. Cada estrategia clásica opera
  la mitad del capital en cada uno, durante un año hacia delante.
* **Fallos.** La prueba falla si:
  * las carteras sin ventaja incuban más de un 5 % sin duda;
  * las carteras con ventaja no incuban, sin duda, más a menudo que las que no la tienen.

El informe se publica en el resumen del trabajo nocturno.

Al aceptar esta decisión, con 200 mundos por tipo:

| Mundo | Carteras juzgadas | Incuban | Tasa | IC 95 % |
| :--- | ---: | ---: | ---: | :--- |
| Paseo aleatorio | 1000 | 42 | 4,2 % | 3,1 % a 5,6 % |
| *Bootstrap* | 1019 | 48 | 4,7 % | 3,6 % a 6,2 % |
| *Momentum* | 580 | 286 | 49,3 % | 45,3 % a 53,4 % |

Una estrategia sola sin ventaja incuba en esos mismos mundos un 2 %, y una con ventaja, un
25 %. La cartera pasa más a menudo en los dos casos, y la razón es la misma:

* los rendimientos de una estrategia sola son casi todos días planos y unos pocos días
  grandes. El PSR corrige su asimetría y sus colas, y con ellos es conservador;
* los de una cartera se parecen más a una normal, así que su tasa se acerca al 5 % que un PSR
  de 0,95 deja pasar por construcción.

Por eso la prueba de carteras usa el doble de mundos que la de estrategias: con 100, una
tasa real del 4 % y otra del 6 % no se distinguen.

## Consecuencias

* **Buenas:**
  * una cartera tiene por fin un registro que nadie pudo elegir a posteriori, con la misma
    puerta que una estrategia;
  * cambiar costes o capital no reinicia el reloj, y cambiar los pesos es otra cartera;
  * nada se fija si no se puede juzgar: un símbolo que no existe o un mercado sin costes
    propios se rechazan al fijar, no al juzgar;
  * sin rebalanceo ni conversión de divisas no hay nada que suponer, y la cartera es la suma
    exacta de sus miembros;
  * se mide la tasa de carteras sin ventaja que incuban, que es justo el riesgo nuevo de
    juntar estrategias.
* **Malas:**
  * con una bolsa entre los miembros, una criptomoneda se lee solo en días hábiles;
  * sin rebalanceo, los pesos se alejan de los fijados con el tiempo. Una cartera real que
    rebalancea tendrá otras cifras;
  * la cartera no se convierte a una divisa: una que no cubre la divisa tendrá otro
    resultado;
  * una cartera sin ventaja incuba cerca del 5 % que permite un PSR de 0,95, el doble que
    una estrategia sola;
  * fijar muchas carteras y quedarse con la que incube es volver a buscar, y esas pruebas no
    se cuentan en ninguna N;
  * cada juicio descarga de nuevo las velas de hasta 8 mercados.

## Más información

* Incubación de una estrategia: ADR-0074. Incubaciones selladas por el servidor: ADR-0075.
  Cartera de campeonas: ADR-0089. Mundos nulos: ADR-0056.
* Bailey, D. H. y López de Prado, M. (2012). *The Sharpe Ratio Efficient Frontier*. Journal of
  Risk, 15(2).
* Lo que aún no se modela: el rebalanceo, la conversión de divisas y una caché de las velas
  descargadas.
