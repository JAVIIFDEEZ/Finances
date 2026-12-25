---
status: aceptado
date: 2026-12-11
decision-makers: Javier Fernández
---

# El registro de predicciones: cada llamada, resuelta en su vela, y la deriva como prueba

## Contexto y problema

Fuera de muestra (ADR-0069), el modelo de dirección se juzga en velas con las que no se
entrenó. Pero quien elige el modelo, el horizonte o el activo sí las ha visto todas. La única
medida libre de esa selección es la del uso real: la llamada se apunta **cuando se hace**,
antes de que exista su desenlace, y se resuelve cuando cierra la vela sobre la que se hizo
(etiquetado diferido).

CryptoWorld lo tiene en `track_predictions`:

* `log_prediction` guarda la llamada con el precio del momento y una fecha de resolución.
* `ResolvePredictionsUseCase` la resuelve con el cierre de la vela de esa fecha.
* `PredictionTrackRecordUseCase` mide la tasa de aciertos, también por veredicto.
* `PredictionMonitoringUseCase` compara esa tasa con la prometida fuera de muestra.

El plan lo sitúa en el Laboratorio (§4.8 bis, punto 9: *drift* y aciertos en vivo). Al
portarlo aparecieron cuatro fallos.

1. **Resuelve en otra vela.** Toma el momento de la llamada más `horizon` intervalos y luego
   la primera vela que **abre** en ese instante o después. Así cae `horizon` velas después de
   la vela llamada **más cada vela empezada desde que esa vela abrió**.
   * Solo una llamada hecha en la apertura exacta de la vela llamada, antes de que tenga
     cierre, cae en la vela correcta.
   * Una llamada sobre una vela terminada cae al menos una vela tarde.
   * CryptoWorld llama además sobre la vela en curso. Su precio de partida es un cierre
     parcial, y la vela de llegada suele estar también a medias cuando se resuelve.
2. **Mezcla dos series.** Compara un cierre descargado al resolver con otro descargado al
   llamar. Si entre medias el precio se ajusta (un dividendo, un *split*), aparece un
   rendimiento que nunca existió.
3. **No guarda las abstenciones** y solo admite una llamada pendiente por activo.
   * Sin las abstenciones, los conjuntos conformales no se pueden comprobar en vivo.
   * Qué llamadas entran depende de cuándo miró alguien.
4. **La deriva usa umbrales fijos**: ocho y quince puntos por debajo de lo prometido, a
   partir de diez desenlaces.
   * Con diez desenlaces, quince puntos por debajo ocurren por azar una vez de cada seis.
   * Con mil, seis puntos por debajo ya están fuera de toda duda, pero pasan por estables.

Cuánto pesa el primer fallo se mide en las casetes de BTC de Binance. En su mejor caso
(llamada justo al cierre de la vela) CryptoWorld resuelve una vela tarde, y el desenlace no
coincide con la etiqueta que el modelo aprendió en esta proporción de las velas:

| Serie | `h = 5` | `h = 1` |
|---|---|---|
| Diaria (2025) | 12,1 % | 23,6 % |
| Horaria (octubre de 2026) | 12,1 % | 24,3 % |

Una llamada hecha a mitad de la vela siguiente cae dos velas tarde: entonces difieren el 18 %
y el 33 % en la serie diaria. Si el cambio no depende de la llamada, la tasa medida se acerca
a la mitad. Un modelo que acierta el 55 % con un 12 % de desenlaces cambiados mide un 53,8 %.
El registro esconde una ventaja que existe y da por deriva lo que es un error de medida.

## Factores de decisión

* **Que el desenlace sea el que el modelo aprendió a predecir**: `close[t + h] > close[t]`.
* **Nunca inventar datos.** Una vela que falta es un hueco, no la siguiente.
* **Ningún dato de hoy en una cifra de ayer.** Los dos cierres salen de la misma serie.
* **Todas las llamadas**, también las que se abstienen.
* **La deriva, más allá del azar**, con la muestra que de verdad es independiente.

## Opciones consideradas

1. **Copiar `track_predictions` tal cual.** Hereda los cuatro fallos.
2. **Resolver a una hora de reloj, pero con la vela anterior a ella.** Corrige el desfase en
   mercados que no cierran, pero no en los que sí: cinco sesiones de bolsa no son cinco días.
3. **Resolver en la vela, no a una hora**: elegida.

## Decisión

### Dónde vive

* `analytics/monitoring.py`: la estadística pura.
  * `poisson_binomial_cdf`: la probabilidad de como mucho `k` aciertos cuando cada ensayo
    tiene la suya.
  * `shortfall`: los aciertos frente a lo prometido, con el p-valor exacto unilateral.
  * `independent`: los tramos que no se solapan.
* `domain/predictions.py`: el registro.
  * `PredictionRecord` y `record_call`: la llamada.
  * `resolve`: su desenlace.
  * `hit` y `covered`: si acertó y si su conjunto conformal contenía lo ocurrido.
  * `track_record` (`TrackRecord`): lo que valen las llamadas resueltas.

Es el núcleo puro. La tabla, el trabajo que resuelve las pendientes y la API llegaron
después ([ADR-0071](0071-append-only-prediction-store.md)), como en el resto de piezas del
Laboratorio; la pantalla, la última.

### La llamada

Se apunta desde el `DirectionModel` y los cierres con los que se ajustó: la vela llamada es la
última de esos cierres.

* Guarda la llamada: arriba, abajo, ambas, ninguna o neutral.
* Guarda la probabilidad calibrada, el veredicto y lo **prometido**: la tasa de aciertos
  fuera de muestra del modelo que llamó.
* Con la regla conformal, guarda también su conjunto y su `alpha`.
* Su clave es símbolo, frecuencia, horizonte, modelo y vela: una llamada por vela. Volver a
  llamar la misma vela no es otra llamada.
* La valida al crearla:
  * fecha con zona y, si la vela tiene hora, posterior a su cierre: no se llama sobre la vela
    en curso;
  * probabilidades en [0, 1];
  * conjunto conformal solo con su `alpha`, y coherente con la llamada.

Lo prometido es la tasa global fuera de muestra. Las llamadas decididas son las de más
confianza y deberían acertar al menos eso. Quedar por debajo es, por tanto, un fallo
inequívoco.

### La resolución

* **La vela de llegada es la de `horizon` velas después.** Es la etiqueta del entrenamiento.
* **En un mercado que no cierra** (cripto), es exactamente la de `horizon` periodos después.
  * Si falta y ya hay velas posteriores, es un **hueco** (`GAP`): ni se resuelve ni se toma
    la siguiente.
  * Si faltan velas intermedias, se resuelve igual en la suya.
* **En un mercado que cierra**, se cuentan sus propias sesiones: cinco sesiones después de un
  jueves es el jueves siguiente.
* **Solo velas terminadas.** Los proveedores ya no sirven la vela en curso.
  * Mientras la vela de llegada no está, la llamada queda **pendiente**.
  * Si la vela llamada ya no está en la serie, la llamada está **perdida** (`LOST`).
* **Los dos cierres salen de la serie con la que se resuelve.** El cierre del momento de la
  llamada se guarda solo para marcar que la vela se revisó (`revised`).
* Un empate no es una subida, como en la etiqueta.

### El registro

Toda tasa se mide en las llamadas que **no se solapan** dentro de su serie (mismo símbolo,
frecuencia, horizonte y modelo).

* Dos llamadas a cinco velas hechas en velas seguidas comparten cuatro de sus cinco
  rendimientos. Contarlas como ensayos independientes encoge cualquier p-valor.
* Se toman en orden de tiempo: la primera, y luego la primera que empieza cuando o después de
  que acabe la última tomada. Dos tramos que solo se tocan no comparten rendimiento, y
  cuentan los dos.

Con esas llamadas:

* **Aciertos** de las decididas frente a lo que prometió cada una: un Poisson-binomial
  exacto, porque llamadas de modelos distintos prometen tasas distintas.
* Lo mismo **por veredicto** (EDGE, WEAK, NO_EDGE: ¿acierta más cuando dijo tener ventaja?),
  **por símbolo** y en **ocho tramos de tiempo**.
* **Cobertura** de los conjuntos conformales frente a `1 - alpha`, con la misma prueba. Las
  abstenciones también cuentan: una con los dos sentidos siempre cubre, una vacía nunca.
* **Deriva**:

| Estado | Cuándo |
|---|---|
| `insufficient` | Menos de diez llamadas decididas independientes |
| `drift` | Los aciertos quedan por debajo de lo prometido con p < 0,01 |
| `watch` | Con p < 0,05 |
| `ok` | El resto |

Se cuentan también las pendientes, los huecos, las perdidas, las revisadas y las
abstenciones. Dos registros de la misma vela, modelo y horizonte son un error.

### Paridad

`fixtures/parity/cryptoworld_predictions.json` guarda lo que da el código de CryptoWorld
(`just record-parity`) en las casetes diaria y horaria:

* llamadas sobre treinta velas, a cinco velas y a una;
* hechas en cuatro momentos: en la apertura de la vela llamada, a su mitad, en su cierre y a
  mitad de la siguiente;
* el instante en que las resuelve (con su tabla de minutos por intervalo) y el cierre que
  toma entonces su `_price_at`;
* los umbrales de su monitor.

`test_cryptoworld_predictions_parity.py` comprueba:

* que toma la primera vela que abre en ese instante o después;
* que esa vela es `horizon + ⌈momento⌉` velas después de la llamada, y que solo cae en la
  correcta la llamada hecha antes de que exista el cierre;
* que aquí la resolución es la etiqueta de `direction_dataset` en cada vela;
* la tabla de arriba;
* sus umbrales, y los dos casos en que discrepan: diez llamadas quince puntos por debajo (para
  CryptoWorld es deriva; aquí, p = 0,17, `ok`) y mil llamadas seis puntos por debajo (para
  CryptoWorld es estable; aquí, p = 7·10⁻⁵, `drift`).

## Consecuencias

* Buena: el registro en vivo mide lo que el modelo predice, en la vela sobre la que lo
  predice. Una ventaja real no se diluye por un error de medida.
* Buena: la deriva es una prueba con su nivel. Con pocas llamadas no da falsas alarmas, y con
  muchas no deja pasar una caída real.
* Buena: los conjuntos conformales se comprueban en vivo, con sus abstenciones.
* Mala: con llamadas en cada vela, quedarse con las que no se solapan deja una de cada
  `horizon`. Es el tamaño de muestra que hay de verdad, pero tarda más en concluir.
* Mala: en mercados que cierran se confía en que la serie tenga todas sus sesiones. Una
  sesión que falte sin que nada lo marque desplaza la vela de llegada. Los calendarios de
  mercado están en `adapters/`, fuera del alcance del dominio.

## Qué no dice

* **Las llamadas de activos distintos no son independientes.** BTC y ETH se mueven juntos, y
  la prueba los suma como si no. El desglose por símbolo lo deja ver.
* **El estado de deriva es de todo el historial.** Un modelo que fue bien un año y falla
  desde hace un mes queda diluido. Los tramos de tiempo lo muestran, pero el estado no los
  usa.
* **Lo prometido es la tasa global fuera de muestra**, no la de las llamadas decididas. Un
  modelo que acierte como prometió pero no mejor en sus llamadas de confianza pasa por
  estable.

## Más información

* ADR-0067 (predicción conformal), ADR-0069 (el modelo de dirección).
* Hong, Y. (2013). On computing the distribution function for the Poisson binomial
  distribution. *Computational Statistics & Data Analysis*, 59, 41-51.
