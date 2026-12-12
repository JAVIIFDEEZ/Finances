---
status: aceptado
date: 2026-12-01
decision-makers: Javier Fernández
---

# Metodología como código: una nota por cifra, y un test que la exige

## Contexto y problema

La plataforma publica cientos de cifras: el Sharpe de una serie, el VaR de una cartera, el
PBO de una búsqueda, el funding de un perpetuo, la alineación de los marcos temporales. Cada
una tiene una definición, unas decisiones (calendario, tipo libre de riesgo, costes) y unos
límites que no caben en una etiqueta. Hasta ahora vivían repartidas en los *docstrings*, los
ADR y la sección de metodología de los informes, que solo cubre los retornos, la anualización,
el Sharpe y el VaR.

CryptoWorld resolvió esto con `methodology.py`: notas junto al código, servidas por
`/api/methodology/` y su página `MethodologyPage`. Pero nada le obliga a escribir la nota de
una cifra nueva: la nota llega cuando alguien se acuerda. El plan pide portarlo en G3 «con un
test que exige una nota por cada cifra propia» (§4.18).

## Factores de decisión

* **Que una cifra sin nota no pueda publicarse**, igual que un requisito sin código ni test
  no pasa la matriz de trazabilidad de los módulos.
* **Bilingüe sin traducciones que falten**, como los informes
  ([ADR-0017](0017-bilingual-reports-and-charts.md)).
* **Una sola fuente** para la API, la web y la documentación.
* **Honesta sobre lo que no dice cada cifra**, no solo sobre cómo se calcula.

## Opciones consideradas

* **Una nota por servicio**, declarada en cada función que produce cifras. Dispersa: la misma
  cifra (la máxima caída) sale de varios servicios.
* **Las notas en `reporting/i18n.py`**, como pedía el plan. Mezclaría cerca de doscientos
  textos largos con las etiquetas cortas de los informes, y una nota se leería en cuatro
  sitios del catálogo.
* **Un catálogo de notas en `reporting/methodology.py`**, con sus textos en pares
  `(español, inglés)` junto a cada nota, y la API enlazando cada campo de sus respuestas con
  su nota.

## Decisión

La tercera.

### Qué hay

* **`MethodNote`** (`reporting/methodology.py`): clave estable, área, y en los dos idiomas el
  título, qué es, cómo se calcula y qué no dice; además, sus referencias y los ADR que la
  sostienen. Son 49 notas en diez áreas (rentabilidad, riesgo, significación, backtest,
  robustez, simulación, carteras, mercado, análisis técnico y datos). Una nota puede explicar
  una familia de cifras que se leen juntas (las estadísticas de las operaciones, el VaR y el
  CVaR).
* **Los textos van con su nota**, en pares `(español, inglés)`, como los textos de los
  módulos del máster. Un tipo `Bilingual` hace imposible una traducción que falte; un test
  exige que cada parte esté en los dos idiomas, traducida y terminada en punto.
* **`GET /api/v1/methodology?language=es|en`** sirve el catálogo. Cada nota lleva los campos
  de las respuestas que explica (`MetricsOut.sharpe_ratio`), para que la web enlace cada cifra
  con su nota.
* **`FIGURES` y `NOT_FIGURES`** (`investinglab_api/schemas/methodology.py`): cada campo
  numérico de una respuesta es una cifra con su nota, o se declara por qué no lo es: un valor
  tal como lo da su fuente (`observed`), una entrada devuelta (`input`), un número que nombra
  algo (`identifier`), el estado del servicio (`service`) o un punto de una serie (`series`).
* **`docs/guide/methodology.md`** se genera con `just methodology`, como la matriz de
  trazabilidad, y un test exige que esté al día.

### Lo que comprueban los tests

* Recorren las respuestas de todos los *routers*, también los modelos anidados (los
  resultados de un trabajo, la petición que devuelven): **todo campo numérico está en
  `FIGURES` o en `NOT_FIGURES`, y nunca en los dos**. La primera vez encontró diecisiete campos
  sin declarar, todos entradas devueltas por los trabajos y las estrategias.
* Toda entrada nombra un campo numérico que existe, y toda nota a la que apunta `FIGURES`
  existe. Toda nota explica algún campo salvo las declaradas generales (`null_worlds`, que
  explica cómo se calibra el veredicto).
* Los ADR que cita una nota existen, y sus referencias llevan año.

### Consecuencias

* Añadir un campo numérico a una respuesta obliga a decidir qué es: una cifra con su nota o
  una de las cinco excepciones. El error del test dice dónde añadirlo.
* La sección de metodología de los informes Markdown sigue siendo breve; el catálogo es la
  referencia completa.
* Queda para G4 la otra mitad de la página de CryptoWorld: las cifras de **esta** instalación
  (cuántas configuraciones se han probado de verdad, la campeona actual y su Sharpe frente a
  la curva del azar con ese N), que necesita el registro de pruebas del Laboratorio.
* La pantalla «Metodología» de la web (`/methodology`) muestra las notas por área, con un
  buscador. Cada nota tiene su dirección (`/methodology#pbo`) y las cifras de otras pantallas
  enlazan con ella mediante `noteHref`; la primera, la tabla de controles de la robustez.
