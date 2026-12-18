---
status: aceptado
date: 2026-12-18
decision-makers: Javier Fernández
---

# SEC EDGAR: las cuentas tal como se presentaron, con su día

## Contexto y problema

Las cuentas *point-in-time* ([ADR-0082](0082-point-in-time-financial-statements.md)) venían
solo de Yahoo, que tiene tres carencias para un trabajo serio:

* **No dice cuándo se publicó un periodo.** Se fecha por el plazo legal (120 días tras el
  cierre del ejercicio): siempre tarde. Un *backtest* fundamental pierde meses de cada dato.
* **Guarda unos cuatro años.** Un percentil de valoración o un estudio de factores necesitan
  más de un ciclo.
* **Da las cifras de hoy.** Si una empresa reexpresó un ejercicio, Yahoo sirve la cifra nueva
  para el pasado: un sesgo de anticipación que no se puede detectar.

La SEC publica sin clave, en `data.sec.gov`, todas las cifras que un emisor ha etiquetado en
XBRL desde 2009 (*company facts*), cada una con la presentación que la contenía: formulario,
número de registro y día de presentación. Cada informe repite el ejercicio anterior como
comparativo, a veces reexpresado, así que un mismo periodo tiene varias cifras.

## Factores de decisión

* Las reglas de datos: nunca inventar, *point-in-time*, los fundamentales por fecha de
  presentación.
* Un puerto que ya existe (`FundamentalsProvider`) y un dominio que ya acepta la fecha de
  presentación (`Publication.FILED`): nada fuera del adaptador debería cambiar.
* La política de la SEC: un *User-Agent* que diga quién pregunta (nombre y correo de
  contacto) y como mucho diez peticiones por segundo.
* El límite de 1 MB por fichero del repositorio, también para las casetes.

## Opciones consideradas

* **La última cifra de cada periodo** (la del informe más reciente): es lo que da Yahoo, con
  las reexpresiones llevadas al pasado. Rechazada.
* **Un conjunto *point-in-time* completo** (cada versión con su día): exigiría que el dominio
  guarde varias cifras por periodo y que cada lectura elija la vigente; mucho más de lo que
  necesita la valoración. Aplazada.
* **La primera cifra presentada, con su día** (elegida): lo que un inversor pudo leer, cuando
  pudo leerlo.
* **Un concepto XBRL por petición** (`companyconcept`): unas 45 peticiones por emisor, la
  mayoría 404. Rechazada en favor de una sola petición (`companyfacts`).

## Decisión

Un adaptador nuevo, `adapters/providers/sec/`, implementa `FundamentalsProvider`:

* **El emisor**, por su *ticker* estadounidense, en la lista de la SEC
  (`www.sec.gov/include/ticker.txt`, que se lee una vez); los símbolos con sufijo de mercado
  (`SAN.MC`) ni se preguntan.
* **Cada cifra, la de la primera presentación** que la contenía (en un mismo día, el original
  antes que su enmienda). **Cada periodo, el día de la primera presentación** que informó de
  una cifra que termina en él.
* **Solo lo sabido entonces:** una cifra que el emisor empezó a etiquetar después de publicar
  el periodo se queda fuera, no se lleva hacia atrás.
* **Trimestres de los informes:** un 10-Q da los flujos de caja acumulados desde el inicio del
  ejercicio y el 10-K el año; un trimestre es la diferencia de dos acumulados con el mismo
  inicio, presentados ya. El cuarto es el año menos nueve meses.
* **Una lista de conceptos por cifra**, en orden de preferencia, en la taxonomía US GAAP o en
  la IFRS (los emisores extranjeros con 20-F: ASML, TSMC). EBIT y flujo de caja libre se
  construyen como los define Yahoo (beneficio antes de impuestos más gastos financieros; flujo
  de operaciones menos inversión), de cifras presentadas.
* **Las acciones**, el recuento del balance al cierre; si el emisor no lo etiqueta, el de la
  portada de la misma presentación, si es una sola cifra.
* **Una divisa:** la de la mayoría de los importes; una traducción de conveniencia a otra se
  descarta.
* **Sin *splits*:** EDGAR no los publica; los da la fuente siguiente (Yahoo).
* **Solo si se dice quién pregunta:** el ajuste `INVESTINGLAB_SEC_USER_AGENT` (tratado como
  credencial porque lleva un correo). Sin él no se registra. Con él, va antes que Yahoo para
  las cuentas de las acciones estadounidenses, y Yahoo responde cuando EDGAR no puede (un
  emisor sin XBRL, los trimestres de un emisor extranjero).
* **Sin canario:** su respuesta más pequeña son las cifras de un emisor entero (megabytes);
  preguntarla cada cuarto de hora no compensa.

## Consecuencias

* Las cuentas de las empresas estadounidenses tienen desde 2009, con el día real en que se
  publicaron: la valoración y la ficha leen un periodo al día siguiente de presentarse, no
  meses después.
* La cifra es la que se presentó: una reexpresión posterior ya no reescribe el pasado.
* Un periodo anterior a las presentaciones en XBRL de un emisor (de 2009 a 2011) se fecha por
  el informe siguiente, que lo repite: tarde, nunca pronto.
* Se fecha por día: una presentación tras el cierre cuenta desde la sesión siguiente, como ya
  hace la valoración ([ADR-0083](0083-point-in-time-valuation.md)).
* Si la portada da las acciones semanas después del cierre y entre medias hubo un *split*, el
  ajuste de la valoración lo aplica dos veces. Es raro y queda como deuda.
* Las casetes son de emisores pequeños: las cifras de una gran empresa pasan de 1 MB. Las
  reglas se prueban además con cifras SINTÉTICAS escritas a mano.
