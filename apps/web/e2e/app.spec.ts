import { expect, test, type Page } from "@playwright/test";

/** Uncaught errors fail the test; failed requests (an offline source) are allowed. */
function trackErrors(page: Page): string[] {
  const errors: string[] = [];
  page.on("pageerror", (error) => errors.push(error.message));
  return errors;
}

test.beforeEach(async ({ context }) => {
  await context.addCookies([{ name: "investinglab.locale", value: "es", url: "http://127.0.0.1:3000" }]);
});

test("the overview shows the markets, the portfolio and the platform", async ({ page }) => {
  const errors = trackErrors(page);
  await page.goto("/");

  await expect(page.getByRole("heading", { level: 1, name: "Visión general" })).toBeVisible();
  await expect(page.getByRole("link", { name: /IBEX 35/ })).toBeVisible();
  await expect(page.getByText("Rentabilidad anualizada").first()).toBeVisible();
  const header = page.getByRole("banner");
  await expect(header.getByText("API conectada").or(header.getByText("Modo sin red"))).toBeVisible();
  // Offline there is no source of the crypto Fear & Greed Index: the card says so.
  await expect(page.getByRole("heading", { name: "Miedo y codicia cripto" })).toBeVisible();
  await expect(page.getByText("No disponible: el índice viene de alternative.me", { exact: false })).toBeVisible();
  // Nor of the crypto market's snapshot: the card says so instead of failing.
  await expect(page.getByRole("heading", { name: "Mercado cripto" })).toBeVisible();
  await expect(page.getByText("No disponible: el mercado cripto viene de CoinGecko", { exact: false })).toBeVisible();
  // The sources' heartbeat: without a database nobody checks them; with one, the worker
  // checks every source with a canary, and the owner's own files are never among them.
  const sources = process.env.INVESTINGLAB_E2E_DATABASE_URL
    ? "Ficheros propios: no se comprueban."
    : "Sin base de datos nadie comprueba las fuentes";
  await expect(page.getByText(sources, { exact: false })).toBeVisible();
  expect(errors).toEqual([]);
});

test("when the API does not answer, one banner says so and the screens recover by themselves", async ({ page }) => {
  const errors = trackErrors(page);
  // Another program on the API's port: it answers, but not with InvestingLab's Problem Details.
  const foreign = (route: Parameters<Parameters<Page["route"]>[1]>[0]) =>
    route.fulfill({ status: 404, contentType: "text/html", body: "<h1>Not Found</h1>" });
  await page.route("**/health/**", foreign);
  await page.route("**/api/v1/**", foreign);
  await page.goto("/");

  const banner = page.getByRole("alert").filter({ hasText: "API sin conexión" });
  await expect(banner).toContainText("ningún otro programa ocupe su puerto");
  await expect(page.getByText("La API no responde.").first()).toBeVisible();
  await expect(page.getByText("Ningún proveedor tiene ese instrumento.")).toHaveCount(0);

  await page.unrouteAll();
  await expect(banner).toBeHidden({ timeout: 20_000 });
  await expect(page.getByText("Rentabilidad anualizada").first()).toBeVisible({ timeout: 30_000 });
  await expect(page.getByText("La API no responde.")).toHaveCount(0);
  expect(errors).toEqual([]);
});

test("an instrument is found with the search and explored", async ({ page }) => {
  const errors = trackErrors(page);
  await page.goto("/markets");
  await page.getByRole("button", { name: /Buscar instrumento/ }).click();
  await page.getByRole("combobox").fill("ITX.MC");
  await page.keyboard.press("Enter");

  await expect(page).toHaveURL(/symbol=ITX\.MC/);
  await expect(page.getByRole("main").getByText("ITX.MC", { exact: true }).first()).toBeVisible();
  await expect(page.getByRole("img", { name: "Precio ITX.MC" })).toBeVisible();
  await expect(page.getByRole("heading", { level: 2, name: "Calidad de datos" })).toBeVisible();
  expect(errors).toEqual([]);
});

test("the technical indicators of any instrument, and those its data cannot have", async ({ page }) => {
  const errors = trackErrors(page);
  await page.goto("/markets?symbol=ITX.MC");

  await expect(page.getByRole("heading", { name: "Análisis técnico" })).toBeVisible();
  // The oscillators are panes under the prices, on the same bars.
  const price = page.getByRole("region", { name: "Precio", exact: true });
  const panes = price.getByRole("group", { name: "Paneles" });
  await expect(panes.getByRole("button", { name: "RSI" })).toHaveAttribute("aria-pressed", "true");
  await expect(price.getByText("RSI (14)", { exact: true })).toBeVisible();
  await expect(page.getByRole("rowheader", { name: /^Fuerza relativa\s*RSI \(14\)$/ })).toBeVisible();
  const summary = page.getByRole("region", { name: "Resumen técnico" });
  await expect(summary.getByText(/^RSI \d/)).toBeVisible();
  await expect(summary.getByText(/^Precio (sobre|bajo) la media de 50$/)).toBeVisible();
  await panes.getByRole("button", { name: "MACD" }).click();
  await expect(price.getByText("MACD (12, 26, 9)", { exact: true })).toBeVisible();
  await expect(price.getByText("Histograma")).toBeVisible();
  // Closes only: no pane needs highs and lows, and there are no candles to choose.
  await expect(panes.getByRole("button", { name: "ADX" })).toHaveCount(0);
  await expect(price.getByRole("radiogroup", { name: "Tipo de gráfico" })).toHaveCount(0);
  // The synthetic file of ITX.MC holds closes and volumes only: indicators of highs and lows say so.
  const technical = page.getByRole("region", { name: "Análisis técnico" });
  await expect(technical.getByText("No disponibles para esta serie")).toBeVisible();
  await expect(technical.getByText(/^Necesitan máximos y mínimos: .*ADX/)).toBeVisible();
  expect(errors).toEqual([]);
});

test("the price workspace: candles or line, a log scale and the bar under the cursor", async ({ page }) => {
  const errors = trackErrors(page);
  await page.goto("/markets?symbol=SAN.MC"); // synthetic opens, highs and lows

  const price = page.getByRole("region", { name: "Precio", exact: true });
  const chart = price.getByRole("img", { name: "Precio SAN.MC" });
  const readout = price.getByTestId("price-readout");
  // Without a cursor the readout is the last bar: its four prices, its change and the averages drawn.
  await expect(readout).toContainText(/A [\d.,]+\s*Máx [\d.,]+\s*Mín [\d.,]+\s*C [\d.,]+/);
  await expect(readout).toContainText("SMA (50)");
  await expect(price.getByText("Volumen", { exact: true }).last()).toBeVisible();
  const last = await readout.textContent();

  await chart.scrollIntoViewIfNeeded();
  const box = await chart.boundingBox();
  if (!box) throw new Error("the price chart has no box");
  await page.mouse.move(box.x + box.width * 0.3, box.y + 120);
  await expect(readout).not.toHaveText(last ?? "");
  await page.mouse.move(0, 0);

  const scale = price.getByRole("radiogroup", { name: "Escala de precios" });
  await scale.getByRole("radio", { name: "Log" }).click();
  await expect(scale.getByRole("radio", { name: "Log" })).toHaveAttribute("aria-checked", "true");
  const kind = price.getByRole("radiogroup", { name: "Tipo de gráfico" });
  await kind.getByRole("radio", { name: "Línea" }).click();
  await expect(kind.getByRole("radio", { name: "Línea" })).toHaveAttribute("aria-checked", "true");
  await expect(chart).toBeVisible();
  // A pane is taken off and put back.
  const panes = price.getByRole("group", { name: "Paneles" });
  await panes.getByRole("button", { name: "RSI" }).click();
  await expect(price.getByText("RSI (14)", { exact: true })).toHaveCount(0);
  expect(errors).toEqual([]);
});

test("the card of an instrument: the pillars its asset class has", async ({ page }) => {
  const errors = trackErrors(page);
  await page.goto("/markets?symbol=SAN.MC");

  const card = page.getByRole("region", { name: "Ficha del activo", exact: true });
  const technical = card.getByRole("region", { name: "Técnico", exact: true });
  await expect(technical.getByText(/Marcos alineados al alza|Marcos alineados a la baja|Marcos en conflicto|Sin dirección clara/)).toBeVisible();
  await expect(technical.getByRole("meter", { name: "Dirección" })).toHaveAttribute("aria-valuetext", /^[+-]?\d,\d\d$/);
  await expect(technical.getByText("Tendencia de fondo")).toBeVisible();
  const risk = card.getByRole("region", { name: "Riesgo", exact: true });
  await expect(risk.getByText("Volatilidad anualizada")).toBeVisible();
  await expect(risk.getByText("Describe", { exact: true })).toBeVisible(); // it points nowhere
  await expect(card.getByRole("region", { name: "Calidad de datos", exact: true }).getByText("Observaciones")).toBeVisible();
  // A share has no perpetual swap: the card says which pillar it has not.
  await expect(card.getByText("Pilares que esta clase de activo no tiene: Derivados")).toBeVisible();
  // It has an issuer with accounts, but offline no source serves them: the pillar and the
  // section of its accounts say so, instead of failing.
  const accounts = card.getByRole("region", { name: "Fundamentales", exact: true });
  await expect(accounts.getByText("Ninguna fuente sirve las cuentas de este emisor.")).toBeVisible();
  await expect(page.getByText(/Ninguna fuente tiene cuentas de este emisor con esta periodicidad/)).toBeVisible();
  await expect(page.getByRole("radio", { name: "Trimestral" })).toBeVisible();
  // Nor its valuation, which needs those accounts: the section says so.
  await expect(page.getByText(/Sin cuentas o sin precios del emisor no hay valoración/)).toBeVisible();
  await expect(page.getByRole("radio", { name: "10 a" })).toBeVisible();

  await page.goto("/markets?symbol=BTC-USD"); // crypto: it has the pillar, but no source serves it offline
  const derivatives = card.getByRole("region", { name: "Derivados", exact: true });
  await expect(derivatives.getByText("Ninguna fuente sirve el funding ni el posicionamiento de su perpetuo.")).toBeVisible();
  // A coin has no issuer: no pillar and no section of accounts.
  await expect(card.getByText("Pilares que esta clase de activo no tiene: Fundamentales")).toBeVisible();
  await expect(page.getByText(/Ninguna fuente tiene cuentas de este emisor/)).toHaveCount(0);
  await expect(page.getByText(/no hay valoración/)).toHaveCount(0);
  expect(errors).toEqual([]);
});

test("the price patterns of an instrument, marked on its price chart", async ({ page }) => {
  const errors = trackErrors(page);
  await page.goto("/markets?symbol=SAN.MC"); // synthetic opens, highs and lows

  await expect(page.getByRole("heading", { name: "Patrones de precio" })).toBeVisible();
  await expect(page.getByRole("table", { name: "Velas" })).toBeVisible();
  await expect(page.getByRole("table", { name: "Liquidez y estructura" })).toBeVisible();
  const crt = page.getByRole("button", { name: /Toma del rango previo \(CRT\)/ });
  await crt.click();
  await expect(crt).toHaveAttribute("aria-pressed", "true");
  await expect(page.getByText(/^En el gráfico: Toma del rango previo \(CRT\) \(\d+\)$/)).toBeVisible();
  await page.getByRole("button", { name: "Quitar del gráfico" }).click();
  await expect(crt).toHaveAttribute("aria-pressed", "false");
  await expect(page.getByText("Últimos sucesos")).toBeVisible();
  // Daily bars: the session patterns need intraday ones.
  await expect(page.getByText(/^Necesitan barras intradía: Ruptura al alza de la apertura/)).toBeVisible();

  await page.goto("/markets?symbol=ITX.MC"); // closes only
  const patterns = page.getByRole("region", { name: "Patrones de precio" });
  await expect(patterns.getByText("Ningún patrón con estas velas.")).toBeVisible();
  await expect(patterns.getByText(/^Necesitan máximos, mínimos y aperturas: .*Doji/)).toBeVisible();
  expect(errors).toEqual([]);
});

test("overlays and the price structure over the price chart", async ({ page }) => {
  const errors = trackErrors(page);
  await page.goto("/markets?symbol=SAN.MC"); // synthetic opens, highs and lows

  const overlays = page.getByRole("group", { name: "Sobre el precio" });
  await expect(overlays.getByRole("button", { name: "Medias" })).toHaveAttribute("aria-pressed", "true");
  const levels = overlays.getByRole("button", { name: "Soportes y resistencias" });
  await levels.click();
  await expect(levels).toHaveAttribute("aria-pressed", "true");
  await overlays.getByRole("button", { name: "Bollinger" }).click();
  await expect(overlays.getByRole("button", { name: "Bollinger" })).toHaveAttribute("aria-pressed", "true");

  const structure = page.getByRole("region", { name: "Estructura de precio" });
  await expect(structure.getByRole("table", { name: "Soporte / Resistencia" })).toBeVisible();
  await expect(structure.getByRole("heading", { name: "Divergencias RSI/precio" })).toBeVisible();
  await expect(structure.getByRole("table", { name: "Fibonacci del último swing" })).toBeVisible();
  await expect(structure.getByText(/^Swing (alcista|bajista): /)).toBeVisible();
  expect(errors).toEqual([]);
});

test("the confluence across timeframes, frame by frame", async ({ page }) => {
  const errors = trackErrors(page);
  await page.goto("/markets?symbol=SAN.MC"); // 1 600 synthetic sessions: daily, weekly and monthly

  const confluence = page.getByRole("region", { name: "Confluencia entre marcos" });
  await expect(confluence.getByText(/Marcos alineados al alza|Marcos alineados a la baja|Marcos en conflicto|Sin dirección clara/)).toBeVisible();
  const daily = confluence.getByRole("button", { name: "Diario: Ver sus reglas" });
  const monthly = confluence.getByRole("button", { name: "Mensual: Ver sus reglas" });
  await expect(daily).toHaveAttribute("aria-pressed", "true");
  await expect(confluence.getByRole("heading", { name: "Reglas del marco diario" })).toBeVisible();
  await expect(confluence.getByRole("table", { name: /^Siguen la tendencia/ })).toBeVisible();
  await expect(confluence.getByRole("table", { name: /^Buscan el giro/ })).toBeVisible();
  await monthly.click();
  await expect(monthly).toHaveAttribute("aria-pressed", "true");
  await expect(confluence.getByRole("heading", { name: "Reglas del marco mensual" })).toBeVisible();
  await expect(confluence.getByText("agregado de las velas diarias", { exact: false })).toBeVisible();

  // The synthetic files are daily: no source serves intraday frames, and one frame is no consensus.
  await confluence.getByRole("radio", { name: "Intradía" }).click();
  await expect(confluence.getByText("Sin datos en este marco").first()).toBeVisible();
  await expect(confluence.getByText("Sin marcos suficientes")).toBeVisible();
  expect(errors).toEqual([]);
});

test("every instrument shows its flow, or why it has none", async ({ page }) => {
  const errors = trackErrors(page);
  await page.goto("/markets?symbol=ITX.MC");

  await expect(page.getByRole("heading", { name: "Flujo por vela" })).toBeVisible();
  await expect(page.getByRole("img", { name: "Volumen por vela" })).toBeVisible();
  await expect(page.getByText("La fuente no dice quién agredió", { exact: false })).toBeVisible();
  await expect(page.getByText("Volumen total")).toBeVisible();

  await page.goto("/markets?symbol=EURUSD%3DX");
  await expect(page.getByText("Ninguna fuente publica el flujo", { exact: false })).toBeVisible();
  await expect(page.getByRole("heading", { name: "Funding del perpetuo" })).toHaveCount(0);
  await expect(page.getByRole("heading", { name: "Posicionamiento del perpetuo" })).toHaveCount(0);
  await expect(page.getByRole("heading", { name: "Profundidad del libro" })).toHaveCount(0);
  // The tape is a venue's pair's: a currency pair of Yahoo has none.
  await expect(page.getByRole("heading", { name: "Cinta de operaciones" })).toHaveCount(0);
  expect(errors).toEqual([]);
});

test("instruments are compared", async ({ page }) => {
  await page.goto("/markets?view=compare");

  await expect(page.getByRole("img", { name: "Rendimiento (base 100)" })).toBeVisible();
  await expect(page.getByRole("img", { name: "Correlación de rentabilidades" })).toBeVisible();
  await expect(page.getByRole("cell", { name: "BBVA.MC" })).toBeVisible();
});

test("the portfolio is validated live and analysed", async ({ page }) => {
  const errors = trackErrors(page);
  await page.goto("/portfolio");

  await expect(page.getByText("Composición válida")).toBeVisible();
  await page.getByLabel("Peso SAN.MC").fill("10");
  await expect(page.getByText("Revisa la composición")).toBeVisible();
  await expect(page.getByRole("button", { name: "Analizar cartera" })).toBeDisabled();
  await page.getByRole("button", { name: "Normalizar a 100 %" }).click();
  await expect(page.getByText("Composición válida")).toBeVisible();

  await page.getByRole("button", { name: "Analizar cartera" }).click();
  await expect(page.getByRole("img", { name: "Valor de la cartera (base 100)" })).toBeVisible();
  await expect(page.getByRole("img", { name: "Peso frente a contribución al riesgo" })).toBeVisible();
  await expect(page.getByRole("button", { name: /Informe en español/ })).toBeVisible();
  expect(errors).toEqual([]);
});

test("a portfolio is saved, changed, reopened and deleted", async ({ page }) => {
  test.skip(!process.env.INVESTINGLAB_E2E_DATABASE_URL, "needs PostgreSQL (INVESTINGLAB_E2E_DATABASE_URL)");
  const errors = trackErrors(page);
  const name = `E2E ${Date.now()}`;
  await page.goto("/portfolio");
  const saved = page.locator("section").filter({ has: page.getByRole("heading", { name: "Carteras guardadas" }) });

  // Save the analysed portfolio under a new name.
  await page.getByLabel("Nombre de la cartera").fill(name);
  await page.getByRole("button", { name: "Analizar cartera" }).click();
  await saved.getByRole("button", { name: /Guardar cartera|Guardar como nueva/ }).click();
  await expect(saved.getByRole("status")).toHaveText("Guardada.");
  const row = saved.getByRole("listitem").filter({ hasText: name });
  await expect(row).toContainText("abierta");

  // A second save with the same name is refused and explained, not an error page.
  await saved.getByRole("button", { name: "Guardar como nueva" }).click();
  await expect(saved.getByRole("alert")).toContainText("Ya tienes una cartera con ese nombre");

  // Change it: the saved record moves to a new version.
  await page.getByLabel("Nombre de la cartera").fill(`${name} v2`);
  await page.getByRole("button", { name: "Analizar cartera" }).click();
  await saved.getByRole("button", { name: "Guardar cambios" }).click();
  await expect(saved.getByRole("listitem").filter({ hasText: `${name} v2` })).toBeVisible();

  // It survives a reload, and opening it restores the definition.
  await page.getByLabel("Nombre de la cartera").fill("Otra");
  await page.getByRole("button", { name: "Analizar cartera" }).click();
  await page.reload();
  await page.getByRole("button", { name: `Abrir ${name} v2` }).click();
  await expect(page.getByLabel("Nombre de la cartera")).toHaveValue(`${name} v2`);

  // Delete it, with a confirmation.
  await page.getByRole("button", { name: `Borrar ${name} v2` }).click();
  await saved.getByRole("button", { name: "¿Borrar?" }).click();
  await expect(saved.getByRole("listitem").filter({ hasText: name })).toHaveCount(0);
  expect(errors).toEqual([]);
});

test("Monte Carlo, optimisation and savings plans run", async ({ page }) => {
  const errors = trackErrors(page);
  await page.goto("/simulation");
  await expect(page.getByRole("img", { name: "Abanico de percentiles" })).toBeVisible();
  await expect(page.getByText("Probabilidad de pérdida")).toBeVisible();
  // Recalculated with other parameters (the form submits with its default capital).
  await page.getByLabel("Trayectorias").fill("1000");
  await page.getByRole("button", { name: "Calcular" }).click();
  await expect(page.getByText(/^1[.\s]?000 trayectorias/)).toBeVisible();

  await page.goto("/optimization");
  await expect(page.getByRole("img", { name: "Frontera eficiente" })).toBeVisible();
  await page.getByRole("button", { name: "Usar estos pesos en la cartera" }).click();
  await expect(page.getByText("Pesos aplicados a la cartera")).toBeVisible();

  await page.goto("/planning");
  await expect(page.getByRole("img", { name: "Patrimonio en dinero de hoy" })).toBeVisible();
  await expect(page.getByText("Probabilidad de éxito")).toBeVisible();
  expect(errors).toEqual([]);
});

test("a classic strategy is backtested with the costs of its market", async ({ page }) => {
  const errors = trackErrors(page);
  await page.goto("/backtest");
  // SAN.MC (SYNTHETIC) on the Bolsa de Madrid: its ITF is presumed, its commission assumed.
  await expect(page.getByRole("img", { name: "Patrimonio" })).toBeVisible();
  await expect(page.getByText("ITF presumido", { exact: false })).toBeVisible();
  await expect(page.getByText("la comisión", { exact: false })).toBeVisible();
  await expect(page.getByRole("columnheader", { name: "Motivo" })).toBeVisible();
  // Its Sharpe ratio, with how sure it is.
  await expect(page.getByText(/^IC 95\s%: /)).toBeVisible(); // a no-break space before %
  await expect(page.getByText("Prob. de que su Sharpe supere 0")).toBeVisible();
  // Against holding SAN.MC: its alpha with how sure it is, each year and its deepest falls.
  const relative = page.getByRole("region", { name: "Frente a mantener" });
  await expect(relative.getByText(/^t = -?\d+,\d{2} · p = \d,\d{3} \(Newey-West\)$/)).toBeVisible();
  await expect(relative.getByText(/^Alfa (positiva|negativa|indistinguible)/)).toBeVisible();
  await expect(relative.getByRole("link", { name: "Alfa" })).toHaveAttribute("href", "/methodology#backtest_alpha");
  const years = page.getByRole("region", { name: "Año a año" });
  await expect(years.getByText(/^Batió a mantener en \d+ de \d+ años completos$/)).toBeVisible();
  await expect(years.getByText("parcial").first()).toBeVisible();
  const falls = page.getByRole("region", { name: "Peores caídas" });
  await expect(falls.getByRole("link", { name: "Caída" })).toHaveAttribute("href", "/methodology#drawdown");
  await expect(falls.getByRole("row").nth(1)).toContainText("%");

  // Another classic, with your broker's commission.
  await page.getByLabel("Estrategia").selectOption("rsi_reversal");
  await page.getByLabel("Tu comisión (pb)").fill("2");
  await page.getByRole("button", { name: "Calcular" }).click();
  await expect(page.getByText("2,0 pb")).toBeVisible(); // the commission charged: yours
  expect(errors).toEqual([]);
});

test("a leader's trades are copied after they were published, and what is lost on the way is said", async ({ page }) => {
  const errors = trackErrors(page);
  await page.goto("/copy");
  await expect(page.getByRole("heading", { level: 1, name: "Copiar a un líder" })).toBeVisible();
  await expect(page.getByText("Una simulación: nada se firma ni se envía a ningún mercado.")).toBeVisible();

  // A line that cannot be read is said, and nothing is sent.
  await page.getByLabel("Operaciones", { exact: true }).fill("2024-03-04T10:15:00, buy, 1, 4");
  await page.getByRole("button", { name: "Calcular" }).click();
  await expect(page.getByRole("alert").filter({ hasText: "Línea 1" })).toContainText("Línea 1: la fecha necesita su zona horaria");

  await page.getByRole("button", { name: "Cargar un ejemplo sintético" }).click();
  await page.getByRole("button", { name: "Calcular" }).click();
  const gap = page.getByRole("region", { name: "Dónde se queda lo que ganó el líder" });
  await expect(gap).toContainText("El líder, a sus precios");
  await expect(gap).toContainText("Copiando en la apertura siguiente");
  await expect(gap).toContainText("Con los costes del mercado");
  await expect(gap).toContainText("Esperando 5 velas más");
  await expect(gap.getByRole("link", { name: "El líder, a sus precios" })).toHaveAttribute("href", "/methodology#copy_leader");
  const decay = page.getByRole("region", { name: "La copia según el retraso" });
  await expect(decay.getByRole("row")).toHaveCount(7); // the header, and no delay to 5 bars
  await expect(page.getByRole("region", { name: "Lo que no se pudo copiar" })).toBeVisible();
  await expect(page.getByText("Si elegiste a este líder por lo bien que le fue")).toBeVisible();
  expect(errors).toEqual([]);
});

test("strategies are compared in pairs, and a leader is named only beyond noise", async ({ page }) => {
  const errors = trackErrors(page);
  await page.goto("/compare");
  await expect(page.getByRole("heading", { level: 1, name: "Comparar estrategias" })).toBeVisible();

  // Three strategies: three pairs, each with its difference, its p-value and Holm's.
  const verdict = page.getByRole("region", { name: "Veredicto" });
  await expect(verdict).toContainText("Pares distinguidos");
  await expect(verdict.getByRole("link", { name: "Cómo se decide quién lidera" })).toHaveAttribute("href", "/methodology#holm_correction");
  const pairs = page.getByRole("region", { name: "Pares: diferencia de Sharpe" });
  await expect(pairs.getByRole("row")).toHaveCount(4); // the header and A − B, A − C, B − C
  await expect(pairs.getByRole("link", { name: "p (Holm)" })).toHaveAttribute("href", "/methodology#holm_correction");
  await expect(pairs.getByRole("link", { name: "Diferencia (IC 95 %)" })).toHaveAttribute("href", "/methodology#sharpe_difference");
  await expect(page.getByRole("region", { name: "Las estrategias" }).getByRole("row")).toHaveCount(4);

  // A fourth strategy: six pairs, each charged for the others.
  await page.getByLabel("Estrategia D").selectOption("bollinger_bounce");
  await page.getByRole("button", { name: "Calcular" }).click();
  await expect(pairs.getByRole("row")).toHaveCount(7);

  // The same strategy twice is not a comparison: nothing is sent.
  await page.getByLabel("Estrategia B").selectOption("sma_crossover");
  await page.getByLabel("Estrategia C").selectOption("");
  await page.getByLabel("Estrategia D").selectOption("");
  await page.getByRole("button", { name: "Calcular" }).click();
  await expect(page.getByRole("alert").filter({ hasText: "Elige al menos dos estrategias distintas." })).toBeVisible();
  expect(errors).toEqual([]);
});

test("a simulation larger than a request goes to the background, or says what it needs", async ({ page }) => {
  test.skip(Boolean(process.env.INVESTINGLAB_E2E_DATABASE_URL), "with a database the job runs (next test)");
  const errors = trackErrors(page);
  await page.goto("/simulation");
  await page.getByLabel("Trayectorias").fill("30000");
  await expect(page.getByRole("button", { name: "Calcular" })).toBeDisabled();
  await expect(page.getByText("no caben en una petición")).toBeVisible();

  await page.getByRole("button", { name: "En segundo plano" }).click();
  await expect(page.getByRole("alert").filter({ hasText: "necesitan una base de datos" })).toBeVisible();
  await page.goto("/jobs");
  await expect(page.getByText("necesitan una base de datos")).toBeVisible();
  expect(errors).toEqual([]);
});

test("a large simulation runs in the background, is followed to its result and deleted", async ({ page }) => {
  test.skip(!process.env.INVESTINGLAB_E2E_DATABASE_URL, "needs PostgreSQL and its worker (INVESTINGLAB_E2E_DATABASE_URL)");
  const errors = trackErrors(page);
  await page.goto("/simulation");
  await page.getByLabel("Trayectorias").fill("30000");
  await page.getByLabel("Horizonte (sesiones)").fill("60");
  await page.getByRole("button", { name: "En segundo plano" }).click();

  // The job's page follows it: queued, running with its progress, then its result.
  await expect(page).toHaveURL(/\/jobs\?id=/);
  await expect(page.getByRole("heading", { name: "Simulación de Monte Carlo" })).toBeVisible();
  await expect(page.getByText("Terminado").first()).toBeVisible({ timeout: 60_000 });
  await expect(page.getByRole("img", { name: "Abanico de percentiles" })).toBeVisible();
  await expect(page.getByText("30.000 trayectorias")).toBeVisible();

  // Deleted, with a confirmation: the page says it no longer exists.
  await page.getByRole("button", { name: "Borrar" }).click();
  await page.getByRole("button", { name: "¿Borrar? Confirmar" }).click();
  await expect(page).toHaveURL(/\/jobs$/);
  await expect(page.getByText("Elige un trabajo de la lista")).toBeVisible();
  expect(errors).toEqual([]);
});

test("a backtest runs in the background and its job shows what it did", async ({ page }) => {
  test.skip(!process.env.INVESTINGLAB_E2E_DATABASE_URL, "needs PostgreSQL and its worker (INVESTINGLAB_E2E_DATABASE_URL)");
  const errors = trackErrors(page);
  await page.goto("/backtest");
  await page.getByLabel("Estrategia").selectOption("donchian_breakout");
  await page.getByRole("button", { name: "En segundo plano" }).click();

  await expect(page).toHaveURL(/\/jobs\?id=/);
  await expect(page.getByRole("heading", { name: "Backtest" }).first()).toBeVisible();
  await expect(page.getByText("Ruptura de Donchian en tendencia")).toBeVisible(); // its parameters
  await expect(page.getByText("Terminado").first()).toBeVisible({ timeout: 60_000 });
  await expect(page.getByRole("img", { name: "Patrimonio" })).toBeVisible(); // its result
  await expect(page.getByText("ITF presumido", { exact: false })).toBeVisible();
  expect(errors).toEqual([]);
});

test("a strategy's robustness runs in the background and its job gives the verdict and why", async ({ page }) => {
  test.skip(!process.env.INVESTINGLAB_E2E_DATABASE_URL, "needs PostgreSQL and its worker (INVESTINGLAB_E2E_DATABASE_URL)");
  const errors = trackErrors(page);
  await page.goto("/backtest");
  await page.getByLabel("Estrategia").selectOption("donchian_breakout");
  await page.getByLabel("Comprobación de robustez").selectOption("fast");
  await page.getByRole("button", { name: "Comprobar su robustez" }).click();

  await expect(page).toHaveURL(/\/jobs\?id=/);
  await expect(page.getByRole("heading", { name: "Robustez de una estrategia" }).first()).toBeVisible();
  await expect(page.getByText("Rápida (decenas de backtests)")).toBeVisible(); // its parameters
  // Its own result, not «Terminado»: the list beside it shows the jobs that finished before.
  await expect(page.getByText("Veredicto de robustez")).toBeVisible({ timeout: 120_000 });
  await expect(page.getByText(/^\d{1,3}\/100$/)).toBeVisible();
  await expect(page.getByRole("cell", { name: "Permutación (p-valor)" })).toBeVisible();
  await expect(page.getByRole("link", { name: "Permutación (p-valor)" })).toHaveAttribute("href", "/methodology#permutation");
  await expect(page.getByText(/percentil \d{1,3}\s%/).first()).toBeVisible(); // where it stands in its null
  const nullCard = page.getByRole("region", { name: "Frente a su nulo" });
  await expect(nullCard.getByText("Percentil frente al nulo", { exact: true })).toBeVisible();
  await expect(nullCard.getByRole("img", { name: /Histograma del mejor Sharpe/ })).toBeVisible();
  await expect(nullCard.getByText("Esta estrategia")).toBeVisible();
  await expect(nullCard.getByRole("link", { name: "Cómo se calcula" })).toHaveAttribute("href", "/methodology#permutation_null");
  await expect(page.getByText("miden su sensibilidad a los parámetros", { exact: false })).toBeVisible();
  await expect(page.getByText("calibrados en mundos sintéticos", { exact: false })).toBeVisible(); // the policy that judged
  await expect(page.getByRole("link", { name: "Cómo se calibró" })).toHaveAttribute("href", "/methodology#verdict_calibration");
  await expect(page.getByRole("img", { name: "Patrimonio" })).toBeVisible(); // the backtest it judged
  expect(errors).toEqual([]);
});

test("a strategy's retests run in the background and its job says which it passed and why", async ({ page }) => {
  test.skip(!process.env.INVESTINGLAB_E2E_DATABASE_URL, "needs PostgreSQL and its worker (INVESTINGLAB_E2E_DATABASE_URL)");
  const errors = trackErrors(page);
  await page.goto("/backtest");
  await page.getByLabel("Estrategia").selectOption("donchian_breakout");
  await page.getByRole("button", { name: "Pasar los retests" }).click();

  await expect(page).toHaveURL(/\/jobs\?id=/);
  await expect(page.getByRole("heading", { name: "Retests de una estrategia" }).first()).toBeVisible();
  await expect(page.getByText("Terminado").first()).toBeVisible({ timeout: 120_000 });
  await expect(page.getByText("Historias con ruido", { exact: true })).toBeVisible(); // its parameters
  const checks = page.getByRole("region", { name: "Cada retest", exact: true });
  await expect(checks.getByRole("row")).toHaveCount(6); // the header and the five retests
  await expect(checks.getByRole("link", { name: "Ruido en los precios" })).toHaveAttribute("href", "/methodology#retest_noise");
  await expect(page.getByRole("link", { name: "Cómo se lee" }).first()).toHaveAttribute("href", "/methodology#retest_cascade");
  await expect(page.getByText(/^(Sobrevive|No sobrevive|Sin medir del todo)$/)).toBeVisible();
  await expect(page.getByRole("img", { name: "Patrimonio" })).toBeVisible(); // the backtest it started from
  expect(errors).toEqual([]);
});

test("a strategy's parameter space runs in the background and its job sets the median against the best", async ({ page }) => {
  test.skip(!process.env.INVESTINGLAB_E2E_DATABASE_URL, "needs PostgreSQL and its worker (INVESTINGLAB_E2E_DATABASE_URL)");
  const errors = trackErrors(page);
  await page.goto("/backtest");
  await page.getByLabel("Estrategia").selectOption("donchian_breakout");
  await page.getByRole("button", { name: "Recorrer sus parámetros" }).click();

  await expect(page).toHaveURL(/\/jobs\?id=/);
  await expect(page.getByRole("heading", { name: "Espacio de parámetros" }).first()).toBeVisible();
  await expect(page.getByText("Terminado").first()).toBeVisible({ timeout: 180_000 });
  await expect(page.getByText("Valores por número", { exact: true })).toBeVisible(); // its parameters
  await expect(page.getByText(/^(La mediana gana|La mediana no gana|Sin medir)$/)).toBeVisible();
  await expect(page.getByRole("img", { name: "El Sharpe en todo el espacio" })).toBeVisible();
  const figures = page.getByRole("region", { name: "Lo que dicen los Sharpe", exact: true });
  await expect(figures.getByRole("link", { name: "Mediana" })).toHaveAttribute("href", "/methodology#parameter_space");
  await expect(figures.getByRole("link", { name: "Brecha de la mejor" })).toHaveAttribute("href", "/methodology#parameter_space_gap");
  const axes = page.getByRole("region", { name: "Los números que mueve", exact: true });
  expect(await axes.getByRole("row").count()).toBeGreaterThan(1); // the header and each number
  await expect(page.getByRole("link", { name: "Cómo se lee" }).first()).toHaveAttribute("href", "/methodology#parameter_space");
  expect(errors).toEqual([]);
});

test("a strategy sized by conviction runs in the background and its job says whether its meta-model earned it", async ({ page }) => {
  test.skip(!process.env.INVESTINGLAB_E2E_DATABASE_URL, "needs PostgreSQL and its worker (INVESTINGLAB_E2E_DATABASE_URL)");
  const errors = trackErrors(page);
  await page.goto("/backtest");
  await page.getByLabel("Estrategia").selectOption("ema_trend"); // enough signals to train on
  await page.getByRole("button", { name: "Dimensionar por convicción" }).click();

  await expect(page).toHaveURL(/\/jobs\?id=/);
  await expect(page.getByRole("heading", { name: "Convicción" }).first()).toBeVisible();
  await expect(page.getByText("Terminado").first()).toBeVisible({ timeout: 180_000 });
  await expect(page.getByText("Barreras", { exact: true })).toBeVisible(); // its parameters
  await expect(page.getByText(/^(No aplicado|Sin medir|Mejora fuera de muestra|No mejora)$/)).toBeVisible();
  const labels = page.getByRole("region", { name: "Triple barrera", exact: true });
  await expect(labels.getByRole("link", { name: "Etiquetadas" })).toHaveAttribute("href", "/methodology#triple_barrier");
  const model = page.getByRole("region", { name: "Meta-modelo", exact: true });
  await expect(model.getByRole("link", { name: "Operaciones juzgadas" })).toHaveAttribute("href", "/methodology#meta_model");
  await expect(model.getByText(/^(Utilizable|No utilizable)$/)).toBeVisible();
  await expect(page.getByRole("link", { name: "Cómo se calcula" }).first()).toHaveAttribute("href", "/methodology#conviction_sizing");
  expect(errors).toEqual([]);
});

test("a job that fails says why in the reader's language, what to do, and offers again only what can help", async ({ page }) => {
  test.skip(!process.env.INVESTINGLAB_E2E_DATABASE_URL, "needs PostgreSQL and its worker (INVESTINGLAB_E2E_DATABASE_URL)");
  const errors = trackErrors(page);
  const submitted = await page.request.post("/api/v1/jobs/backtests", { data: { symbol: "NOWHERE.MC", strategy: "sma_crossover" } });
  expect(submitted.status()).toBe(202);
  const { id } = (await submitted.json()) as { id: string };
  await page.goto(`/jobs?id=${id}`);

  const failure = page.getByRole("alert").filter({ hasText: "Qué hacer" });
  await expect(failure.getByText("No hay datos para lo que se pidió")).toBeVisible({ timeout: 60_000 });
  await expect(failure.getByText("Comprueba el símbolo, las fechas y la frecuencia", { exact: false })).toBeVisible();
  await expect(failure.getByText("Detalle técnico")).toBeVisible(); // the API's own words, folded
  await expect(failure.getByRole("button", { name: "Volver a lanzarlo" })).toHaveCount(0); // it would fail the same
  await expect(page.getByText("Toda la historia disponible")).toBeVisible(); // no «… – …»
  expect(errors).toEqual([]);
});

test("the direction model runs in the background and its job says what its answers are worth", async ({ page }) => {
  test.skip(!process.env.INVESTINGLAB_E2E_DATABASE_URL, "needs PostgreSQL and its worker (INVESTINGLAB_E2E_DATABASE_URL)");
  const errors = trackErrors(page);
  // No screen submits it yet: the API does, and the job's page follows it.
  const submitted = await page.request.post("/api/v1/jobs/directions", { data: { symbol: "SAN.MC", horizon: 5 } });
  expect(submitted.status()).toBe(202);
  const { id } = (await submitted.json()) as { id: string };
  await page.goto(`/jobs?id=${id}`);

  await expect(page.getByRole("heading", { name: "Modelo de dirección" }).first()).toBeVisible();
  await expect(page.getByText("Horizonte (velas)")).toBeVisible(); // its parameters
  await expect(page.getByText("Terminado").first()).toBeVisible({ timeout: 120_000 });
  await expect(page.getByText("Predicción en la última vela")).toBeVisible(); // its result
  await expect(page.getByText("no una recomendación", { exact: false })).toBeVisible();
  await expect(page.getByRole("link", { name: "Tasa de acierto fuera de muestra" })).toHaveAttribute("href", "/methodology#direction_hit_rate");
  await expect(page.getByRole("link", { name: "Persistencia" })).toHaveAttribute("href", "/methodology#direction_persistence");
  await expect(page.getByRole("link", { name: "Cómo se entrena y se juzga" })).toHaveAttribute("href", "/methodology#direction_model");
  await expect(page.getByRole("heading", { name: "Importancia por grupos (MDA fuera de muestra)" })).toBeVisible();
  // Its call on the latest bar went into the record, to be resolved when its bar closes.
  await expect(page.getByText(/Guardada en el registro de predicciones|el registro conserva la primera predicción/)).toBeVisible();
  const record = await page.request.get("/api/v1/predictions", { params: { symbol: "SAN.MC" } });
  expect(record.status()).toBe(200);
  const { calls } = (await record.json()) as { calls: { horizon: number; outcome: { status: string } }[] };
  expect(calls.some((call) => call.horizon === 5)).toBe(true);
  expect(errors).toEqual([]);
});

test("without a database the predictions screen says what the record needs", async ({ page }) => {
  test.skip(Boolean(process.env.INVESTINGLAB_E2E_DATABASE_URL), "with a database the record is there (next test)");
  const errors = trackErrors(page);
  await page.goto("/predictions");

  await expect(page.getByRole("heading", { level: 1, name: "Predicciones" })).toBeVisible();
  await expect(page.getByRole("alert").filter({ hasText: "necesita una base de datos" })).toBeVisible();
  await page.getByLabel("Horizonte (velas)").fill("61");
  await expect(page.getByText("El horizonte va de 1 a 60 velas.")).toBeVisible();
  await expect(page.getByRole("button", { name: "Entrenar en segundo plano" })).toBeDisabled();
  expect(errors).toEqual([]);
});

test("a call asked for on the predictions screen is kept, followed and listed in the record", async ({ page }) => {
  test.skip(!process.env.INVESTINGLAB_E2E_DATABASE_URL, "needs PostgreSQL and its worker (INVESTINGLAB_E2E_DATABASE_URL)");
  const errors = trackErrors(page);
  await page.goto("/predictions");
  await expect(page.getByRole("heading", { name: "Registro en vivo" })).toBeVisible();
  await page.getByLabel("Instrumento").fill("SAN.MC");
  await page.getByLabel("Horizonte (velas)").fill("3");
  await page.getByRole("button", { name: "Entrenar en segundo plano" }).click();

  await expect(page).toHaveURL(/\/jobs\?id=/);
  await expect(page.getByText("Terminado").first()).toBeVisible({ timeout: 120_000 });
  await expect(page.getByText(/Guardada en el registro de predicciones|el registro conserva la primera predicción/)).toBeVisible();

  await page.goto("/predictions");
  await page.getByLabel("Símbolo", { exact: true }).fill("SAN.MC"); // the record of this symbol
  const history = page.getByRole("region", { name: "Historial" });
  await expect(history.getByRole("cell", { name: "SAN.MC" }).first()).toBeVisible();
  await expect(history.getByRole("cell", { name: /a 3 velas/ }).first()).toBeVisible(); // under the symbol on a phone
  await expect(page.getByRole("link", { name: "Cómo se mide", exact: true })).toHaveAttribute("href", "/methodology#live_hit_rate");
  await expect(page.getByRole("region", { name: "Registro en vivo" }).getByText("SAN.MC")).toBeVisible();
  expect(errors).toEqual([]);
});

test("the record scores the probabilities against the base rate and what following the calls returned", async ({ page }) => {
  test.skip(!process.env.INVESTINGLAB_E2E_DATABASE_URL, "needs PostgreSQL (INVESTINGLAB_E2E_DATABASE_URL)");
  const errors = trackErrors(page);
  // SYNTHETIC calls made walking forward on ^GSPC's bars and resolved on them (e2e/synthetic_predictions.py)
  await page.goto("/predictions");
  await page.getByLabel("Símbolo", { exact: true }).fill("^GSPC");

  const scoring = page.getByRole("region", { name: "¿Valen sus probabilidades?" });
  await expect(scoring.getByText("Brier", { exact: true })).toBeVisible();
  await expect(scoring.getByText(/^Tasa base: 0,\d{3} · 16 predicciones sin solaparse$/)).toBeVisible();
  await expect(scoring.getByText(/^Mantener comprado: .+ · exceso p = .+ · \d+ predicciones$/)).toBeVisible();
  await expect(scoring.getByRole("link", { name: "Cómo se mide la habilidad" })).toHaveAttribute("href", "/methodology#live_skill");
  await expect(scoring.getByRole("link", { name: "Cómo se mide seguirlas" })).toHaveAttribute("href", "/methodology#live_follow");
  const bands = page.getByRole("region", { name: "Fiabilidad" });
  await expect(bands.getByRole("link", { name: "Probabilidad de subida" })).toHaveAttribute("href", "/methodology#live_reliability");
  const rows = bands.getByRole("row");
  await expect(rows.nth(1)).toContainText("%"); // at least one band, with how often it rose
  expect(errors).toEqual([]);
});

test("without a database the incubation screen says what it needs, and never asks less than the floor", async ({ page }) => {
  test.skip(Boolean(process.env.INVESTINGLAB_E2E_DATABASE_URL), "with a database incubations are kept (next tests)");
  const errors = trackErrors(page);
  await page.goto("/incubation");

  await expect(page.getByRole("heading", { level: 1, name: "Incubación" })).toBeVisible();
  await expect(page.getByRole("alert").filter({ hasText: "necesita una base de datos" })).toBeVisible();
  await page.getByLabel("Días mínimos").fill("13");
  await expect(page.getByText("Los días van de 14 a 3650.")).toBeVisible();
  await expect(page.getByRole("button", { name: "Fijar ahora" })).toBeDisabled();
  await expect(page.getByRole("region", { name: "Carteras en incubación" })).toHaveCount(0); // the strategies' list says what is needed
  expect(errors).toEqual([]);
});

test("a strategy fixed on the incubation screen keeps its moment and is judged in the background", async ({ page }) => {
  test.skip(!process.env.INVESTINGLAB_E2E_DATABASE_URL, "needs PostgreSQL and its worker (INVESTINGLAB_E2E_DATABASE_URL)");
  const errors = trackErrors(page);
  await page.goto("/incubation");
  await page.getByLabel("Instrumento").fill("IBE.MC");
  await page.getByLabel("Estrategia", { exact: true }).selectOption("ema_trend");
  await page.getByLabel("Días mínimos").fill("30");
  await page.getByRole("button", { name: "Fijar ahora" }).click();

  // On a retry it is already fixed: the same incubation, its clock untouched.
  await expect(page.getByRole("status").filter({ hasText: /Fijada el|Ya estaba fijada desde el/ })).toBeVisible();
  await expect(page).toHaveURL(/\/incubation\?id=/);
  const current = page.getByRole("region", { name: "Estrategias en incubación" }).locator('li[aria-current="true"]');
  await expect(current).toContainText("IBE.MC");
  await expect(current).toContainText("≥ 30 días");
  await page.getByRole("button", { name: "Fijar ahora" }).click(); // fixing it again does not restart it
  await expect(page.getByRole("status").filter({ hasText: "Ya estaba fijada desde el" })).toBeVisible();

  await current.getByRole("button", { name: /^Juzgar IBE\.MC/ }).click();
  await expect(page).toHaveURL(/\/jobs\?id=/);
  await expect(page.getByRole("heading", { name: "Veredicto de una incubación" }).first()).toBeVisible();
  await expect(page.getByText("Fijada", { exact: true })).toBeVisible(); // its parameters
  await expect(page.getByText("Terminado").first()).toBeVisible({ timeout: 120_000 });
  await expect(page.getByText(/^(Incubada|Deteriorada|Incubando)$/)).toBeVisible();
  const requirements = page.getByRole("region", { name: "Requisitos" });
  await expect(requirements.getByRole("link", { name: "Días en incubación" })).toHaveAttribute("href", "/methodology#incubation_gate");
  await expect(requirements.getByRole("link", { name: "Ventaja estadística" })).toHaveAttribute("href", "/methodology#incubation_evidence");
  const evidence = page.getByRole("region", { name: "Evidencia estadística" });
  await expect(evidence.getByRole("link", { name: "Retornos diarios" })).toHaveAttribute("href", "/methodology#incubation_evidence");
  await expect(page.getByRole("link", { name: "Cómo se juzga" })).toHaveAttribute("href", "/methodology#incubation_gate");
  // Against its backtest and holding: the SYNTHETIC bars end before it was fixed, so not yet.
  const compared = page.getByRole("region", { name: "Frente a su backtest y a mantener" });
  await expect(compared.getByText(/^Aún sin comparación con su backtest/)).toBeVisible();
  await expect(compared.getByText(/^Aún sin comparación con mantener/)).toBeVisible();
  await expect(compared.getByText(/^Ninguna de las dos entra en la puerta\./)).toBeVisible();
  expect(errors).toEqual([]);
});

test("a backtest is incubated from its screen and lands on its incubation", async ({ page }) => {
  test.skip(!process.env.INVESTINGLAB_E2E_DATABASE_URL, "needs PostgreSQL (INVESTINGLAB_E2E_DATABASE_URL)");
  const errors = trackErrors(page);
  await page.goto("/backtest");
  await page.getByLabel("Instrumento").fill("BBVA.MC");
  await page.getByRole("button", { name: "Incubar esta estrategia" }).click();

  await expect(page).toHaveURL(/\/incubation\?id=/);
  const current = page.getByRole("region", { name: "Estrategias en incubación" }).locator('li[aria-current="true"]');
  await expect(current).toContainText("BBVA.MC");
  await expect(current).toContainText("Cruce de medias (20/50)");
  await expect(current).toContainText("≥ 14 días"); // under the floor
  expect(errors).toEqual([]);
});

test("a portfolio fixed to incubate is listed with its weights and judged in the background", async ({ page }) => {
  test.skip(!process.env.INVESTINGLAB_E2E_DATABASE_URL, "needs PostgreSQL and its worker (INVESTINGLAB_E2E_DATABASE_URL)");
  const errors = trackErrors(page);
  // Its screen fixes the champion portfolio, which needs strategies validated in two markets and
  // these SYNTHETIC searches never give: fixed here as that screen does, through the API.
  const members = [
    { symbol: "SAN.MC", strategy: "sma_crossover", weight: 0.6 },
    { symbol: "^GSPC", strategy: "ema_trend", weight: 0.4, profile: "XNYS" }, // another calendar, with costs named: an index has none of its own
  ];
  // A member that could never be judged is refused, not kept for good: an index has no costs of its own.
  const costless = members.map(({ symbol, strategy, weight }) => ({ symbol, strategy, weight }));
  const refused = await page.request.post("/api/v1/portfolio-incubations", { data: { members: costless } });
  expect(refused.status()).toBe(422);
  expect(((await refused.json()) as { detail: string }).detail).toContain("No cost profile for ^GSPC");
  const fixed = await page.request.post("/api/v1/portfolio-incubations", { data: { members } });
  expect([200, 201]).toContain(fixed.status()); // on a retry it is already fixed: the first, untouched
  const { id } = (await fixed.json()) as { id: string };
  // Another portfolio of the same owner (other weights): each is judged among every one fixed.
  const other = members.map((member, i) => ({ ...member, weight: i === 0 ? 0.4 : 0.6 }));
  expect([200, 201]).toContain((await page.request.post("/api/v1/portfolio-incubations", { data: { members: other } })).status());

  await page.goto(`/incubation?portfolio=${id}`);
  const current = page.getByRole("region", { name: "Carteras en incubación" }).locator('li[aria-current="true"]');
  await expect(current).toContainText("SAN.MC · 1d · Cruce de medias (20/50)");
  await expect(current).toContainText("60,0 %");
  await expect(current).toContainText("≥ 14 días"); // under the floor
  await expect(page.getByRole("link", { name: "Ir a la cartera de campeonas" })).toHaveAttribute("href", "/laboratory/portfolio");
  await current.getByRole("button", { name: "Juzgar la cartera SAN.MC + ^GSPC" }).click();

  await expect(page).toHaveURL(/\/jobs\?id=/);
  await expect(page.getByText("Miembro 2", { exact: true })).toBeVisible(); // its parameters
  const table = page.getByRole("region", { name: "Miembros" });
  await expect(table).toBeVisible({ timeout: 120_000 }); // its own result: the list beside it shows earlier jobs
  await expect(page.getByText("Incubando", { exact: true })).toBeVisible();
  // Fixed now, after the last SYNTHETIC session: nothing to judge yet, and no value to draw.
  await expect(page.getByText(/^Aún no ha cerrado ninguna sesión en la que operasen todos sus mercados/)).toBeVisible();
  await expect(page.getByText("Aún no hay sesiones compartidas que dibujar.")).toBeVisible();
  await expect(page.getByText(/^Sus miembros operan en divisas distintas/)).toBeVisible(); // EUR and USD, unconverted
  const record = page.getByRole("region", { name: "Lo que lleva" });
  await expect(record.getByRole("link", { name: "Sesiones compartidas" })).toHaveAttribute("href", "/methodology#portfolio_incubation");
  await expect(page.getByRole("link", { name: "Cómo se juzga" })).toHaveAttribute("href", "/methodology#portfolio_incubation");
  await expect(table.getByRole("row").filter({ hasText: "SAN.MC" })).toContainText("60,0 %");
  await expect(table.getByRole("row").filter({ hasText: "^GSPC" })).toContainText("40,0 %");
  // Against its backtest and holding its instruments (ADR-0096): nothing forward to compare yet.
  const compared = page.getByRole("region", { name: "Frente a su backtest y a mantener" });
  await expect(compared.getByText(/^Aún sin comparación con su backtest/)).toBeVisible();
  await expect(compared.getByRole("heading", { name: "Frente a mantener sus instrumentos con sus pesos" })).toBeVisible();
  await expect(compared.getByText(/^Su backtest son sus estrategias antes de fijarla/)).toBeVisible();
  // Judged among the owner's portfolios: the PSR it asks rises with them (ADR-0092).
  const evidence = page.getByRole("region", { name: "Evidencia estadística" });
  await expect(evidence.getByRole("link", { name: "Carteras fijadas" })).toHaveAttribute("href", "/methodology#incubation_family");
  await expect(evidence.getByText(/^pide al menos 0,9[7-9]\d$/)).toBeVisible();
  await expect(page.getByText(/\(es una de \d+ carteras fijadas: así la familia pide 0,95\)\./)).toBeVisible();
  expect(errors).toEqual([]);
});

test("without a database the Laboratory says what it needs, and checks the search before queuing it", async ({ page }) => {
  test.skip(Boolean(process.env.INVESTINGLAB_E2E_DATABASE_URL), "with a database searches run (next test)");
  const errors = trackErrors(page);
  await page.goto("/laboratory");

  await expect(page.getByRole("heading", { level: 1, name: "Laboratorio" })).toBeVisible();
  await expect(page.getByRole("region", { name: "Mercados buscados" }).getByRole("alert")).toContainText("necesita una base de datos");
  await page.getByLabel("Semilla").fill("-1");
  await expect(page.getByText("La semilla es un número entero no negativo.")).toBeVisible();
  await expect(page.getByRole("button", { name: "Buscar en segundo plano" })).toBeDisabled();
  await expect(page.getByRole("region", { name: "Vigilancias" })).toHaveCount(0);
  await expect(page.getByRole("region", { name: "Estrategias guardadas" })).toHaveCount(0);
  await page.getByRole("button", { name: "Vigilar cada noche" }).click(); // the seed does not count: each night draws one
  await expect(page.getByRole("region", { name: "Buscar estrategias" }).getByRole("alert").filter({ hasText: "necesita una base de datos" })).toBeVisible();
  expect(errors).toEqual([]);
});

test("a strategy's dossier says what it needs: a strategy that a search kept", async ({ page }) => {
  const errors = trackErrors(page);
  await page.goto("/laboratory/dossier");
  await expect(page.getByRole("heading", { level: 1, name: "Dosier de estrategia" })).toBeVisible();
  await expect(page.getByText("Elige una estrategia en «Estrategias guardadas»")).toBeVisible();
  await expect(page.getByRole("link", { name: "Volver al Laboratorio" })).toHaveAttribute("href", "/laboratory");

  // A strategy that no search kept: without a database there are none; with one, it is not there.
  await page.goto("/laboratory/dossier?search=0b7d3c3e-2f7a-4f0e-9f6c-6a1d2a3b4c5d&hash=abcabcabcabc");
  const missing = process.env.INVESTINGLAB_E2E_DATABASE_URL ? "Ninguna de tus búsquedas guardó esa estrategia" : "necesita la base de datos";
  await expect(page.getByRole("alert").filter({ hasText: missing })).toBeVisible();
  expect(errors).toEqual([]);
});

test("the champion portfolio holds the champions of two markets, or says what it needs", async ({ page }) => {
  const errors = trackErrors(page);
  await page.goto("/laboratory/portfolio");
  await expect(page.getByRole("heading", { level: 1, name: "Cartera de campeonas" })).toBeVisible();
  await expect(page.getByRole("link", { name: "Volver al Laboratorio" })).toHaveAttribute("href", "/laboratory");
  if (process.env.INVESTINGLAB_E2E_DATABASE_URL) {
    // The SYNTHETIC searches validate strategies in two markets: their champions, held together.
    await expect(page.getByRole("region", { name: "El juicio de hoy" })).toBeVisible({ timeout: 60_000 });
    const members = page.getByRole("region", { name: "Estrategias" });
    await expect(members.getByRole("row").filter({ hasText: "IBE.MC" })).toBeVisible();
    await expect(members.getByRole("row").filter({ hasText: "BBVA.MC" })).toBeVisible();
  } else {
    await expect(page.getByRole("alert").filter({ hasText: "necesita la base de datos" })).toBeVisible();
  }

  // An address that names no strategy that can exist is not even asked for.
  await page.goto("/laboratory/portfolio?strategy=not-a-pick");
  await expect(page.getByRole("alert").filter({ hasText: "no nombra estrategias que puedan existir" })).toBeVisible();
  await expect(page.getByRole("link", { name: "Ver las campeonas" })).toHaveAttribute("href", "/laboratory/portfolio");
  expect(errors).toEqual([]);
});

test("strategies picked by hand are measured together and incubated, never the same one twice", async ({ page }) => {
  test.skip(!process.env.INVESTINGLAB_E2E_DATABASE_URL, "needs PostgreSQL and its SYNTHETIC searches (INVESTINGLAB_E2E_DATABASE_URL)");
  const errors = trackErrors(page);
  await page.goto("/laboratory");
  const saved = page.getByRole("region", { name: "Estrategias guardadas" });
  const sma = "c36340118843"; // the moving-average crossover, kept by both SYNTHETIC searches of BBVA.MC
  const ema = "6c7e00a48880";
  await saved.getByRole("checkbox", { name: `Elegir ${sma} en BBVA.MC · 1d para una cartera` }).first().check();
  const selection = page.getByRole("region", { name: "Cartera elegida a mano" });
  await expect(selection.getByRole("status")).toHaveText("Elige al menos 2: una sola no diversifica nada.");
  await expect(selection.getByRole("button", { name: "Medir juntas" })).toBeDisabled();
  await expect(selection).toContainText("La prueba es incubarla."); // choosing again in sight of what came after is another search

  // The same strategy of the same market, kept by two searches, is one strategy.
  await saved.getByRole("checkbox", { name: `Elegir ${sma} en BBVA.MC · 1d para una cartera` }).nth(1).check();
  await expect(selection.getByRole("status")).toContainText("la misma estrategia del mismo mercado dos veces");
  await saved.getByRole("checkbox", { name: `Elegir ${sma} en BBVA.MC · 1d para una cartera` }).nth(1).uncheck();
  await saved.getByRole("checkbox", { name: `Elegir ${ema} en IBE.MC · 1d para una cartera` }).check(); // a candidate too: the choice is the user's
  await expect(selection).toContainText("Elegidas: 2 de 8 · mercados: 2");
  await selection.getByRole("link", { name: "Medir juntas" }).click();

  await expect(page).toHaveURL(new RegExp(`/laboratory/portfolio\\?strategy=[0-9a-f-]{36}%3A${sma}&strategy=[0-9a-f-]{36}%3A${ema}$`));
  await expect(page.getByText("Las estrategias que elegiste.", { exact: false })).toBeVisible();
  await expect(page.getByRole("region", { name: "El juicio de hoy" })).toBeVisible({ timeout: 60_000 });
  await page.getByRole("button", { name: "Incubar esta cartera" }).click();

  await expect(page).toHaveURL(/\/incubation\?portfolio=/);
  const current = page.getByRole("region", { name: "Carteras en incubación" }).locator('li[aria-current="true"]');
  await expect(current).toContainText("BBVA.MC");
  await expect(current).toContainText("IBE.MC");
  await expect(current).toContainText("Precio sobre su EMA (26)");
  expect(errors).toEqual([]);
});

test("a Laboratory search runs in the background and counts for the next search of its market", async ({ page }) => {
  test.skip(!process.env.INVESTINGLAB_E2E_DATABASE_URL, "needs PostgreSQL and its worker (INVESTINGLAB_E2E_DATABASE_URL)");
  test.setTimeout(360_000); // hundreds of backtests on the worker
  const errors = trackErrors(page);
  await page.goto("/laboratory");
  await page.getByLabel("Instrumento").fill("itx.mc");
  await page.getByLabel("Semilla").fill("11"); // a search with near misses on these SYNTHETIC bars
  await expect(page.getByRole("status").filter({ hasText: /ITX\.MC|este mercado/ })).toBeVisible();
  await page.getByRole("button", { name: "Buscar en segundo plano" }).click();

  await expect(page).toHaveURL(/\/jobs\?id=/);
  await expect(page.getByText("ITX.MC", { exact: true }).first()).toBeVisible(); // its parameters, as the API counts the market
  const result = page.getByRole("region", { name: "Laboratorio" });
  // Its own result, not «Terminado»: the list beside it shows the jobs that finished before.
  await expect(result.getByText("N de la deflación")).toBeVisible({ timeout: 300_000 });
  await expect(result.getByRole("link", { name: "Cómo se calcula" })).toHaveAttribute("href", "/methodology#laboratory_trials");
  const luck = page.getByRole("region", { name: "La suerte de buscar" });
  await expect(luck.getByText("Mejor Sharpe esperado sin ventaja", { exact: true })).toBeVisible();
  await expect(luck.getByRole("img", { name: /frente al número de pruebas/ })).toBeVisible();
  await expect(luck.getByRole("link", { name: "Cómo se calcula" })).toHaveAttribute("href", "/methodology#laboratory_luck");
  const missed = page.getByRole("region", { name: "Casi aprobadas" });
  await expect(missed.getByRole("row").filter({ hasText: "Inestabilidad recursiva" }).first()).toBeVisible();
  await expect(missed.getByRole("link", { name: "Cómo se calcula" })).toHaveAttribute("href", "/methodology#laboratory_near_miss");
  const nullCard = page.getByRole("region", { name: "Frente a su nulo" });
  await expect(nullCard.getByText("Percentil frente al nulo", { exact: true })).toBeVisible();
  await expect(nullCard.getByText(/En cada uno, la mejor de \d+ estrategias/)).toBeVisible(); // against what the gate sampled
  await expect(nullCard.getByRole("img", { name: /Histograma del mejor Sharpe/ })).toBeVisible();
  await expect(nullCard.getByRole("link", { name: "Cómo se calcula" })).toHaveAttribute("href", "/methodology#permutation_null");
  const frontier = page.getByRole("region", { name: "Frontera de lo probado" });
  await expect(frontier.getByText("Estrategias en la frontera", { exact: true })).toBeVisible();
  await expect(frontier.getByRole("img", { name: /frente al drawdown máximo/ })).toBeVisible();
  await expect(frontier.getByRole("row").filter({ hasText: "Probada" }).first()).toBeVisible(); // the gate tested some of it
  await expect(frontier.getByRole("link", { name: "Cómo se calcula" })).toHaveAttribute("href", "/methodology#laboratory_frontier");
  const book = page.getByRole("region", { name: "Libro de estrategias" });
  await expect(book.getByText("Ninguna estrategia robusta: no hay libro que formar.")).toBeVisible(); // none robust on these SYNTHETIC bars
  await expect(book.getByRole("link", { name: "Cómo se calcula" })).toHaveAttribute("href", "/methodology#laboratory_book");

  await page.goto("/laboratory");
  const markets = page.getByRole("region", { name: "Mercados buscados" });
  await expect(markets.getByRole("row").filter({ hasText: "ITX.MC" })).toBeVisible();
  await expect(markets.getByRole("link", { name: "Estrategias probadas" })).toHaveAttribute("href", "/methodology#laboratory_trials");
  await expect(page.getByRole("region", { name: "Búsquedas recientes" }).getByRole("row").filter({ hasText: "ITX.MC" }).first()).toBeVisible();
  await expect(page.getByRole("region", { name: "Estrategias guardadas" })).toBeVisible(); // none robust here: only those that pass are kept
  await page.getByLabel("Instrumento").fill("ITX.MC");
  await expect(page.getByRole("status").filter({ hasText: "Búsquedas anteriores de ITX.MC (diario)" })).toBeVisible();
  expect(errors).toEqual([]);
});

test("a watched market waits for its night, keeps it when watched again and can be stopped", async ({ page }) => {
  test.skip(!process.env.INVESTINGLAB_E2E_DATABASE_URL, "needs PostgreSQL (INVESTINGLAB_E2E_DATABASE_URL)");
  const errors = trackErrors(page);
  await page.goto("/laboratory");
  const watches = page.getByRole("region", { name: "Vigilancias" });
  await expect(watches).toContainText("01:00 UTC");
  await page.getByLabel("Instrumento").fill(" san.mc ");
  await page.getByLabel("Búsqueda", { exact: true }).selectOption("balanced");
  await page.getByRole("button", { name: "Vigilar cada noche" }).click();

  await expect(page.getByRole("status").filter({ hasText: "SAN.MC queda vigilado: su primera noche es" })).toBeVisible();
  const row = watches.getByRole("row").filter({ hasText: "SAN.MC" });
  await expect(row).toContainText("Equilibrada");
  await expect(row).toContainText("Aún ninguna"); // its first night has not come
  await expect(row.getByText("Atrasada")).toHaveCount(0);
  await page.setViewportSize({ width: 390, height: 844 }); // its table scrolls inside its card, never the page
  const { content, screenWidth } = await page.evaluate(() => ({ content: document.documentElement.scrollWidth, screenWidth: document.documentElement.clientWidth }));
  expect(content).toBeLessThanOrEqual(screenWidth);
  await page.setViewportSize({ width: 1440, height: 1000 });

  await page.getByLabel("Búsqueda", { exact: true }).selectOption("fast");
  await page.getByRole("button", { name: "Vigilar cada noche" }).click();
  await expect(page.getByRole("status").filter({ hasText: "SAN.MC ya se vigilaba" })).toBeVisible();
  await expect(row).toContainText("Rápida");

  await row.getByRole("button", { name: "Dejar de vigilar SAN.MC" }).click();
  await expect(watches.getByText("Ningún mercado vigilado.")).toBeVisible();
  expect(errors).toEqual([]);
});

test("the methodology says how each figure is computed, and an address lands on its note", async ({ page }) => {
  const errors = trackErrors(page);
  await page.goto("/methodology#deflated_sharpe");

  await expect(page.getByRole("heading", { level: 1, name: "Metodología" })).toBeVisible();
  const deflated = page.getByRole("article", { name: "Sharpe deflactado (DSR)" });
  await expect(deflated).toBeInViewport();
  await expect(deflated.getByText("Qué no dice")).toBeVisible();
  await expect(deflated.getByRole("link", { name: "ADR-0053" })).toHaveAttribute("href", /docs\/adr\/0053-robustness-of-a-selection\.md$/);

  const search = page.getByLabel("Buscar una cifra");
  await search.fill("sortino");
  await expect(page.getByRole("article", { name: "Ratio de Sortino" })).toBeVisible();
  await expect(deflated).toHaveCount(0);
  await search.fill("palabras que ninguna nota tiene");
  await expect(page.getByText("Ninguna nota contiene esas palabras.")).toBeVisible();
  expect(errors).toEqual([]);
});

test("the calibration of the verdict shows its weights, its false positives and its power", async ({ page }) => {
  const errors = trackErrors(page);
  await page.goto("/methodology#verdict_calibration");

  const note = page.getByRole("article", { name: "Calibración del veredicto" });
  await expect(note.getByRole("heading", { name: "Cómo se calibró el veredicto" })).toBeVisible();
  await expect(note.getByRole("table", { name: "Pesos y umbrales" })).toBeVisible();
  await expect(note.getByRole("table", { name: /Falsos positivos en mundos nulos/ })).toBeVisible();
  await expect(note.getByText("≤ 5 % sin duda").first()).toBeVisible();
  await expect(note.getByRole("img", { name: /según la ventaja verdadera/ })).toBeVisible(); // the power, with its table
  await expect(note.getByRole("columnheader", { name: "Sharpe verdadero" }).first()).toBeVisible();
  await note.getByRole("radio", { name: "Cada estrategia" }).click();
  await expect(note.getByText("Cuántos datos hacen falta", { exact: false })).toBeVisible();
  expect(errors).toEqual([]);
});

test("language and theme are switched and remembered", async ({ page }) => {
  await page.goto("/modules");
  await expect(page.getByRole("heading", { level: 1, name: "Módulos del máster" })).toBeVisible();

  await page.getByRole("radio", { name: "EN" }).click();
  await expect(page.getByRole("heading", { level: 1, name: "Master's modules" })).toBeVisible();
  const theme = await page.locator("html").getAttribute("data-theme");
  await page.getByRole("button", { name: theme === "dark" ? "Light theme" : "Dark theme" }).click();
  await expect(page.locator("html")).toHaveAttribute("data-theme", theme === "dark" ? "light" : "dark");

  await page.reload();
  await expect(page.getByRole("heading", { level: 1, name: "Master's modules" })).toBeVisible();
  await expect(page.locator("html")).toHaveAttribute("data-theme", theme === "dark" ? "light" : "dark");
  // The language is chosen here, never by the browser's translator, which would rewrite the
  // text React renders before it hydrates.
  await expect(page.locator("html")).toHaveAttribute("translate", "no");
  await expect(page.locator('meta[name="google"]')).toHaveAttribute("content", "notranslate");
});
