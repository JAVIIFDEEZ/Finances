---
status: aceptado
date: 2026-12-27
decision-makers: Javier Fernández
---

# Elegir a mano los miembros de una cartera, nunca sus pesos

## Contexto y problema

La cartera de campeonas (ADR-0089) junta la mejor estrategia validada de cada mercado y se
puede incubar (ADR-0090). Pero esa regla no es la única razonable: quien gestiona puede
querer dos estrategias de un mismo mercado, dejar fuera un mercado que ya tiene en otra
cuenta o incluir una candidata que la validación dejó a las puertas. La API ya medía
cualquier selección de estrategias guardadas (`?strategy=search_id:definition_hash`), pero la
web no tenía forma de elegirlas.

Elegir a mano abre dos puertas al sobreajuste:

1. **Los pesos.** Si se escriben a mano después de ver el tramo final, ese tramo deja de ser
   una prueba: los pesos se han ajustado a él.
2. **Los miembros.** La cartera se juzga en las sesiones posteriores a la última búsqueda, y
   la pantalla las enseña. Cambiar de miembros hasta que esa cifra guste reutiliza ese tramo
   para elegir: deja de ser una prueba y pasa a ser otra búsqueda. (La reserva de cada
   estrategia que enseña la tabla queda dentro de su búsqueda, antes de que se forme la
   cartera, y ya cuenta como cifra halagada.)

## Factores de decisión

* **Un número que no se ajustó a lo que lo juzga.** Lo que decide los pesos no puede ver las
  sesiones con que se juzga la cartera (ADR-0089).
* **La decisión de quién gestiona es suya**, y la herramienta no la sustituye: puede
  quedarse con una candidata o con dos estrategias de un mercado.
* **Decir lo que cuesta mirar.** Antes de medir, la pantalla dice que cambiar la selección a
  la vista del tramo posterior lo convierte en otra búsqueda.
* **Las mismas reglas que el núcleo.** La web no deja medir lo que la API rechazaría.

## Opciones consideradas

* **Miembros y pesos a mano.** Máxima libertad. Los pesos escritos a la vista del tramo final
  lo convierten en muestra de ajuste, y el PSR que enseña la pantalla deja de significar
  nada.
* **Miembros a mano, pesos por la regla de siempre** (elegida). Los pesos son los de la
  cartera de campeonas: partes iguales y paridad de riesgo jerárquica, decididos con las
  sesiones anteriores a que se pudiera formar; se incuba la que juzga la evidencia.
* **Solo las campeonas.** Sin sobreajuste en la elección, pero sin espacio para el criterio
  de quien gestiona.

## Decisión

* En «Estrategias guardadas», cada fila se puede elegir. Entre dos y ocho, y cada estrategia
  de un mercado una sola vez: la misma definición guardada por dos búsquedas del mismo
  mercado es una estrategia (`selectionProblem`, las reglas de `_distinct` en el núcleo). La
  selección sobrevive a los filtros de la tabla.
* «Medir juntas» abre la cartera con esas estrategias; desde ahí, «Incubar esta cartera» la
  fija como a la de campeonas (ADR-0090).
* **Nunca se escriben pesos.** Se incuba con los de la forma de tenerla que juzga la
  evidencia, decididos antes del tramo final.
* La pantalla dice, junto a la selección, que cambiarla después de ver cómo le fue a la
  cartera desde que se pudo formar convierte ese tramo en otra búsqueda. La prueba es la
  incubación, que empieza cuando se fija. La nota de metodología de la cartera de campeonas
  lo dice también.
* El e2e siembra búsquedas SINTÉTICAS para el propietario local
  (`apps/web/e2e/synthetic_searches.py`): cada cifra se mide con el mismo *backtest* sobre
  las velas sintéticas, y cada estrategia está validada exactamente cuando su Sharpe en la
  reserva es positivo. Así se prueban de extremo a extremo las estrategias guardadas, la
  cartera de campeonas y la elegida a mano.

## Consecuencias

* Bien, porque quien gestiona elige qué tener sin poder ajustar los pesos al tramo con que
  se juzga.
* Bien, porque la selección se valida con las reglas del núcleo antes de pedirla.
* Bien, porque el e2e cubre por fin la cartera de campeonas con datos, no solo su aviso.
* Mal, porque elegir miembros mirando el tramo posterior sigue siendo una selección que
  nadie cuenta: probar muchas combinaciones hasta que una apruebe es una búsqueda. Lo mitiga que
  la prueba que cuenta, la incubación, empieza al fijarla; queda como deuda contar en una
  *N* las carteras medidas y fijadas.
* Mal, porque no hay forma de expresar una convicción en los pesos. Si hace falta, será una
  regla de pesos más (por ejemplo, volatilidad inversa), decidida con las mismas sesiones
  anteriores, nunca un número escrito a mano.

## Más información

* ADR-0089, la cartera de campeonas; ADR-0090, su incubación.
* Bailey, D. H., Borwein, J., López de Prado, M. y Zhu, Q. J. (2014), «Pseudo-Mathematics
  and Financial Charlatanism», *Notices of the AMS* 61(5): reutilizar la muestra de prueba
  para elegir la convierte en muestra de ajuste.
