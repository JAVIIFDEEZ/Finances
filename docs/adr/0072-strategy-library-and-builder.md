---
status: aceptado
date: 2026-12-11
decision-makers: Javier Fernández
---

# La biblioteca de estrategias publicadas y el creador, en la misma gramática

## Contexto y problema

El backtest solo ofrecía las siete clásicas de CryptoWorld (ADR-0050). Son las semillas del
generador y las comprueba la paridad, así que no pueden crecer ni cambiar. Quien quiere
probar una regla conocida (las tortugas, el RSI(2) de Connors, el modelo de Faber, la ruptura
de Bollinger…) tenía que escribir su JSON a mano, sin saber qué indicadores, parámetros y
condiciones acepta la gramática.

El plan (G4 de la integración con CryptoWorld) pide además un creador de estrategias: una
pantalla para montar una estrategia condición a condición, comprobarla y llevarla al
backtest, a la robustez o al Laboratorio.

## Factores de decisión

* **Una estrategia es un dato** (ADR-0050): con su JSON, su *hash*, sus vecinos y sus
  mutaciones, también la que viene de un libro.
* **La paridad no se toca**: ni las clásicas ni el catálogo de indicadores del que sortea el
  generador (ADR-0059).
* **Nada de reglas inventadas**: cada una dice dónde se publicó y, si la gramática solo la
  aproxima, en qué se aparta del original.
* **La web no copia la gramática**: la lee de la API, para que una sola fuente diga qué es
  válido.

## Opciones consideradas

1. **Una clase de Python por estrategia**, como hacen muchos *frameworks* de backtest. Sin
   *hash* ni JSON, el generador no podría mutarlas ni la robustez perturbarlas.
2. **Ampliar el catálogo** con los indicadores que faltan para escribir cada regla al pie de
   la letra (Supertrend, RSI de Connors, +DI/−DI…). Cambia lo que sortea el generador y
   rompe la paridad.
3. **Una biblioteca en la gramática actual**, con su origen y lo que aproxima: elegida.

## Decisión

### La biblioteca

`analytics/search/library.py` reúne 43 reglas publicadas en seis familias (tendencia,
ruptura, reversión a la media, *momentum*, volumen y acción del precio), escritas con los
indicadores, patrones y gestión del riesgo de la gramática. Cada `NamedStrategy` lleva:

* `family` y `origin`: el autor, el libro o el artículo;
* `approximation`: en qué se aparta del original, o nada si la gramática la escribe tal
  cual. Una regla que la gramática no puede escribir se queda fuera; no se deforma hasta
  que encaje.

`STRATEGIES` pone primero las siete clásicas, intactas, y después la biblioteca: 50
estrategias con nombre, todas con *hash* distinto. Son largas salvo las que el original
opera en los dos sentidos (el SAR parabólico como sistema de reversión y la regla de las
cuatro semanas), porque la mayoría de los mercados de contado no admiten cortos.

Un test opera cada una sobre un mundo SINTÉTICO de 1500 velas (todas operan al menos dos
veces) y sobre las velas reales de bitcoin grabadas (al menos 47 de las 50 operan).

### La API

* `GET /api/v1/strategies`: la biblioteca, cada una con su familia, origen, aproximación,
  JSON y *hash*.
* `POST /api/v1/backtests` acepta el nombre de cualquiera de ellas, no solo el de una
  clásica.
* `GET /api/v1/strategies/grammar`: los indicadores con sus columnas, sus parámetros (el
  valor por defecto y el rango de la búsqueda) y si admiten umbral; los patrones con su
  familia, su calentamiento y si necesitan velas intradía; los límites de un bloque.
* `POST /api/v1/strategies/check`: valida una estrategia sin operarla y devuelve su forma
  canónica, su *hash* y los indicadores que lee; una mal formada responde `422` con el
  campo que falla.

### El creador

La pantalla del backtest abre cualquier estrategia de la biblioteca en el creador, que edita
los bloques de entrada y salida (condiciones, cómo se combinan, negaciones), la dirección,
el filtro de régimen, el riesgo y el tamaño. Las opciones salen de la gramática de la API y
cada cambio se comprueba con `/strategies/check`. El borrador se guarda en el navegador,
como el de la cartera; lo que se opera es siempre el JSON comprobado.

## Consecuencias

* Buenas: cualquier regla conocida está a un clic del backtest, de la robustez y del
  Laboratorio, con su origen a la vista; el creador no puede producir una estrategia que la
  API rechace sin decir por qué.
* Malas: algunas reglas son aproximaciones (Faber en velas diarias, Ichimoku sin nube,
  tortugas sin piramidar); cada una lo declara, y el backtest no es el del artículo.
* Deuda: las estrategias del creador viven en el navegador. Guardarlas en el servidor exige
  una tabla con `owner_id` (ADR-0029). Ampliar el catálogo con indicadores que el generador
  no sortee, como ya se hace con los patrones, permitiría escribir más reglas al pie de la
  letra sin romper la paridad.

## Más información

* ADR-0050 (la gramática), ADR-0059 (el generador), ADR-0060 (el Laboratorio).
* Las fuentes de cada regla, en su `origin`: Wilder (1978), Donchian, Faith (las tortugas,
  2007), Connors y Alvarez (2008 y 2009), Faber (2007), Bollinger (2001), Nison (1991),
  Moskowitz, Ooi y Pedersen (2012), entre otras.
