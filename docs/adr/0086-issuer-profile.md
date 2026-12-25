---
status: aceptado
date: 2026-12-18
decision-makers: Javier Fernández
---

# Perfil del emisor: quién es, dónde está y qué ha presentado

## Contexto y problema

La ficha de un activo da su análisis técnico, sus cuentas y su valoración
([ADR-0082](0082-point-in-time-financial-statements.md),
[ADR-0083](0083-point-in-time-valuation.md)), pero no dice quién está detrás: su nombre legal,
su sector, dónde está constituido y dónde tiene su sede, cuándo cierra su ejercicio, en qué
bolsas cotiza, cómo se llamaba antes ni qué ha presentado últimamente al regulador. Son los
datos con que un analista empieza a mirar una empresa, y los que explican una cifra rara (un
ejercicio que cierra en septiembre, una sociedad israelí que presenta 20-F en lugar de 10-K).

EDGAR publica sin clave, en `data.sec.gov/submissions`, todo eso de cada emisor que presenta
ante la SEC, con sus últimas presentaciones (hasta mil, o un año). Para los demás (`SAN.MC`,
`ITX.MC`), la búsqueda pública de Yahoo da el nombre, la bolsa y, de una acción, su sector y su
industria, también sin clave ni sesión.

## Factores de decisión

* Las reglas de datos: nunca inventar. Un campo vacío es un campo ausente, no una suposición.
* *Point-in-time*: un sector o un domicilio no traen fecha. Usarlos en el pasado (agrupar por
  sector el universo de un *backtest*) es leer algo que entonces no se sabía.
* Dos clasificaciones distintas (SIC de la SEC, la de Yahoo) no se pueden mezclar ni traducir
  una a otra sin una tabla que nadie publica.
* La misma política de la SEC que las cuentas ([ADR-0085](0085-sec-edgar-as-first-reported.md)):
  un *User-Agent* con nombre y correo y diez peticiones por segundo.

## Opciones consideradas

* **Ampliar el puerto de las cuentas** con el perfil: obligaría a toda fuente de cuentas a dar
  un perfil, y a toda fuente de perfiles a dar cuentas. Rechazada.
* **Fusionar las fuentes** (el SIC de EDGAR con el sector de Yahoo): un perfil con dos
  esquemas y dos días de lectura. Rechazada: la primera fuente que responde da el perfil
  entero, como en el resto de datos.
* **Traducir el SIC a GICS o a la clasificación de Yahoo:** no hay tabla oficial y cualquier
  correspondencia sería nuestra. Rechazada.
* **Un puerto propio, `IssuerProfileProvider`, con EDGAR y Yahoo** (elegida).

## Decisión

* **Dominio** (`domain/issuer.py`): `IssuerProfile` con su nombre, sus identificadores (`cik`,
  `ein`, `lei`), su sector y su industria (`Classification`, con el esquema del que son), el
  cierre de su ejercicio (`FiscalYearEnd`), dónde está constituido y dónde tiene su sede
  (`Domicile`), su categoría de presentador, sus *tickers* (`Listing`), sus nombres anteriores
  con sus fechas (`FormerName`) y sus últimas presentaciones (`Filing`), de la más reciente a
  la más antigua por el momento en que se aceptaron.
* **Puerto** (`ports/profile.py`): `IssuerProfileProvider.fetch_profile(ProfileRequest)`, con
  el número de presentaciones pedidas (de 0 a 100; 20 por defecto). Un tipo de dato nuevo,
  `Dataset.PROFILE`, y su enrutado en el registro. El servicio lo guarda un día, como las
  cuentas, y comprueba que el perfil es del símbolo pedido y no trae más presentaciones de
  las pedidas.
* **EDGAR** (`adapters/providers/sec/submissions.py`), primero para un *ticker* de EE. UU.
  cuando hay *User-Agent*:
    * la industria es el código SIC con su descripción; el sector, su división SIC (las diez
      del manual de 1987, por los dos primeros dígitos);
    * un código de estado de EE. UU. (`CA`) es una región de Estados Unidos; cualquier otro es
      el código de EDGAR de un país, cuyo nombre da EDGAR (`L3`, Israel);
    * la sede es la dirección de negocio, o la postal si EDGAR no da otra;
    * un campo vacío, o lleno de ceros (el número de empleador de un emisor extranjero), no
      aparece;
    * solo las presentaciones que un inversor lee sobre la empresa: informes anuales,
      trimestrales y de hechos relevantes, convocatorias de junta, registros, avisos de
      retraso y sus enmiendas. Los formularios de directivos y accionistas (3, 4, 5, 144,
      13D, 13G) se quedan fuera;
    * cada presentación enlaza con su documento principal, o con su índice si EDGAR no lo
      nombra. En una convocatoria, la fecha del periodo es la de la junta, posterior a la
      presentación.
* **Yahoo** (`adapters/providers/yahoo/profile.py`), para el resto: el resultado de su
  búsqueda cuyo símbolo es exactamente el pedido (un parecido como `AAPL.TO` no vale), solo si
  es una acción, un ETF o un fondo. Un índice, una divisa o un criptoactivo no tienen emisor y
  se rechazan. Su sector y su industria llevan el esquema `yahoo`.
* **Toolkit:** `tk.profile("AAPL")`, con `filings_of("8-K")` y `last_report()` sobre las
  presentaciones listadas.

## Consecuencias

* La ficha puede decir quién es la empresa y enlazar con lo último que presentó, con el día y
  la hora en que se hizo público.
* El perfil es una foto del día en que se leyó: el sector, el domicilio o la bolsa son los de
  hoy. Solo los nombres anteriores y las presentaciones llevan fecha. Un estudio por sectores
  en el pasado necesitaría la clasificación de cada fecha, que ninguna de las dos fuentes da.
* Dos esquemas conviven sin traducirse: comparar el sector de `AAPL` (división SIC
  «Manufacturing») con el de `ITX.MC` (Yahoo «Consumer Cyclical») no tiene sentido, y el
  esquema viaja con cada clase para que nadie lo haga sin verlo.
* Un emisor extranjero presenta muchos 6-K entre dos 20-F: en una lista corta puede no haber
  ningún informe anual, y `last_report()` lo dice con `None` en vez de buscar más.
* Yahoo da menos que un regulador: sin identificadores, domicilio, ejercicio ni
  presentaciones. Un perfil europeo completo necesitaría el registro de cada país (CNMV, AMF…)
  o GLEIF, fuera de este alcance.
