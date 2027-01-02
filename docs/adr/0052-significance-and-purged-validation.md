---
status: aceptado
date: 2026-11-29
decision-makers: Javier Fernández
---

# La incertidumbre de cada cifra y la validación purgada

## Contexto y problema

Un backtest da un Sharpe, pero «Sharpe 1,8» no es una afirmación completa. Medido sobre 60
velas es compatible con que no haya ventaja ninguna; sobre 3 000, no. El plan de G3 pide «la
incertidumbre de cada cifra» junto a ella, y una validación fuera de muestra sin fugas.

CryptoWorld ya lo tenía en dos módulos:

- `significance`: el error estándar del Sharpe corregido por asimetría y curtosis, su
  intervalo, el PSR, el histórico mínimo, Wilson, la prueba de ventaja, Benjamini-Hochberg y
  McNemar;
- `purged_cv`: particiones hacia delante con purga y embargo.

Sus funciones devuelven diccionarios con cifras redondeadas y frases en español mezcladas.

## Factores de decisión

* **Que las cifras signifiquen lo mismo en las dos plataformas.** Comprobado contra el propio
  código de CryptoWorld, como el resto de G1-G3.
* **Nunca una certeza inventada.** Una serie corta o constante no tiene intervalo, ni cero
  ni otro número.
* **Números sin palabras en el núcleo.** Las frases, bilingües, son de los informes y de la web.
* **Sin duplicar.** `analytics/risk.py` ya tenía un error estándar del Sharpe.

## Opciones consideradas

1. **Portar a `analytics/validation/`** como funciones puras que devuelven *dataclasses*
   congeladas con las cifras sin redondear, comprobadas contra CryptoWorld.
2. **Fundirlo todo en `analytics/risk.py`.**
3. **Usar una librería** (`statsmodels`, `mlfinlab`).

## Decisión

Opción 1.

### Qué hay

* **`significance.py`:**
  * `sharpe_moments` y `sharpe_standard_error`: el Sharpe por periodo con su asimetría y su
    curtosis, y su error, `√[(1 − γ₃·SR + (γ₄ − 1)/4·SR²) / (T − 1)]`;
  * `sharpe_confidence_interval`: el intervalo, calculado por periodo y anualizado al final;
  * `probabilistic_sharpe_ratio`: la probabilidad de que el Sharpe verdadero supere un umbral;
  * `min_track_record_length`: las observaciones que harían falta para afirmarlo;
  * `wilson_interval` y `edge_test`: una proporción con su intervalo y si supera a su base;
  * `benjamini_hochberg`: qué pruebas sobreviven a una tasa de falsos descubrimientos;
  * `mcnemar`: dos clasificadores sobre las mismas filas, con la binomial exacta.
* **`purging.py`:** `purged_splits` (ventana expansiva con purga por horizonte y embargo) y
  `leakage_report` (cuántas filas retira la corrección).
* **En el dominio,** `BacktestResult.significance()` da el Sharpe de un backtest con su
  intervalo, el PSR y el histórico mínimo, anualizados con el calendario de su mercado. La
  API lo devuelve en `significance`, y la pantalla «Backtest» lo muestra junto al Sharpe:
  avisa cuando el intervalo incluye el cero.

### Lo que no se toca

* `analytics/risk.sharpe_ratio_standard_error` es la misma varianza sobre `T` observaciones,
  la forma de Mertens. La de aquí divide por `T − 1`, la de Bailey y López de Prado, con la
  que se definen su PSR y su histórico mínimo. Conviven y lo dicen sus docstrings: cambiar la
  primera movería las cifras de las métricas que ya se publican.

### Diferencias con CryptoWorld, a propósito

* **Sin redondeo ni frases.**
* **Una serie constante** se reconoce por su rango, no por su desviación típica, que en coma
  flotante puede salir 1e-19 y dar una asimetría absurda.
* **Los extremos de Wilson** son exactamente 0 y 1 con 0 o `n` aciertos (allí salía 1e-17,
  oculto por el redondeo).
* **El histórico mínimo** es infinito cuando el Sharpe no supera el umbral: ningún histórico
  basta. CryptoWorld devolvía `None`, lo mismo que cuando no se puede estimar.

### Paridad

* **Cómo se graba.** `just record-parity` ejecuta `significance` y `purged_cv` de CryptoWorld.
  La receta añade `scipy==1.13.1`, el de su `requirements.txt`. Lo graba sobre:
  * los retornos de cortes de las dos casetes de Binance;
  * retornos SINTÉTICOS: normales, con asimetría negativa, de colas gordas, perdedores,
    constantes y demasiado cortos;
  * proporciones, familias de p-valores y pares de clasificadores SINTÉTICOS;
  * cinco configuraciones de particiones.
* **Qué exige el test:** cada cifra dentro del redondeo con que CryptoWorld la publica. El
  error estándar, que no redondea, a 1e-12. Coinciden los 53 casos.

### Consecuencias

* Buenas:
  * cada Sharpe de un backtest lleva su intervalo y su PSR, también en la web;
  * las particiones fuera de muestra no filtran etiquetas, y su informe dice cuánto retiran;
  * los tests de propiedades comprueban:
    * que ninguna fila de entrenamiento llega a su test;
    * que Wilson queda en [0, 1];
    * que BH respeta el orden de los p-valores;
    * que el PSR es una probabilidad que baja al subir el umbral.
* Malas:
  * **Dos errores estándar del Sharpe** en el núcleo (`T` y `T − 1`). Para muestras de cientos
    de velas difieren menos que el redondeo, pero hay que saber cuál se usa.
  * **La prueba de ventaja trata la base como conocida**, aunque sale de la misma muestra. Es
    la lectura generosa: si ni así el extremo inferior la supera, «no hay ventaja» es sólido.
