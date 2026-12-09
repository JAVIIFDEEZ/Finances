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

  await page.goto("/markets?symbol=BTC-USD"); // crypto: it has the pillar, but no source serves it offline
  const derivatives = card.getByRole("region", { name: "Derivados", exact: true });
  await expect(derivatives.getByText("Ninguna fuente sirve el funding ni el posicionamiento de su perpetuo.")).toBeVisible();
  await expect(card.getByText(/Pilares que esta clase de activo no tiene/)).toHaveCount(0);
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

  // Another classic, with your broker's commission.
  await page.getByLabel("Estrategia").selectOption("rsi_reversal");
  await page.getByLabel("Tu comisión (pb)").fill("2");
  await page.getByRole("button", { name: "Calcular" }).click();
  await expect(page.getByText("2,0 pb")).toBeVisible(); // the commission charged: yours
  expect(errors).toEqual([]);
});

test("a strategy written as data is backtested, and what cannot be read is said", async ({ page }) => {
  const errors = trackErrors(page);
  await page.goto("/backtest");
  await page.getByLabel("Estrategia").selectOption("own");
  await expect(page.getByLabel("Definición (JSON)")).toHaveValue(/"indicator": "RSI"/); // an example to start from
  await page.getByRole("button", { name: "Calcular" }).click();
  await expect(page.getByRole("img", { name: "Patrimonio" })).toBeVisible();

  // What is not JSON is said before asking; what the API rejects, it says where.
  await page.getByLabel("Definición (JSON)").fill("{ entry: RSI < 30");
  await page.getByRole("button", { name: "Calcular" }).click();
  await expect(page.getByRole("alert").filter({ hasText: "no es un objeto JSON" })).toBeVisible();
  await page.getByLabel("Definición (JSON)").fill('{"entry": {"conditions": []}}');
  await page.getByRole("button", { name: "Calcular" }).click();
  await expect(page.getByRole("alert").filter({ hasText: "strategy.definition.exit: Field required" })).toBeVisible();

  // A link (a Laboratory's candidate) opens it on its symbol.
  const strategy = { entry: { conditions: [{ type: "threshold", indicator: "RSI", params: { window: 10 }, op: "lt", threshold: 25 }] }, exit: { conditions: [{ type: "threshold", indicator: "RSI", params: { window: 10 }, op: "gt", threshold: 60 }] } };
  await page.goto(`/backtest?${new URLSearchParams({ strategy: JSON.stringify(strategy), symbol: "BBVA.MC" }).toString()}`);
  await expect(page.getByLabel("Instrumento", { exact: true })).toHaveValue("BBVA.MC");
  await expect(page.getByLabel("Definición (JSON)")).toHaveValue(/"threshold": 25/);
  await expect(page.getByRole("img", { name: "Patrimonio" })).toBeVisible();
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
  await expect(page.getByText("Terminado").first()).toBeVisible({ timeout: 120_000 });
  await expect(page.getByText("Veredicto de robustez")).toBeVisible(); // its result
  await expect(page.getByText(/^\d{1,3}\/100$/)).toBeVisible();
  await expect(page.getByRole("cell", { name: "Permutación (p-valor)" })).toBeVisible();
  await expect(page.getByRole("link", { name: "Permutación (p-valor)" })).toHaveAttribute("href", "/methodology#permutation");
  await expect(page.getByText("miden su sensibilidad a los parámetros", { exact: false })).toBeVisible();
  await expect(page.getByText("calibrados en mundos sintéticos", { exact: false })).toBeVisible(); // the policy that judged
  await expect(page.getByRole("link", { name: "Cómo se calibró" })).toHaveAttribute("href", "/methodology#verdict_calibration");
  // Where it ranks against its null: the Sharpe ratio of each shuffle, with its own marked.
  await expect(page.getByText(/\(percentil \d{1,3} de 40 permutaciones\)/)).toBeVisible();
  await expect(page.getByRole("heading", { name: "Frente a su distribución nula" })).toBeVisible();
  await expect(page.getByText(/^Gana a \d+ de los 40 barajados de su historia: queda en el percentil \d{1,3} de su nulo\./)).toBeVisible();
  await expect(page.getByRole("img", { name: "Distribución nula del Sharpe" })).toBeVisible();
  // What the luck of its comparisons explains: the best Sharpe expected without edge, by trials.
  await expect(page.getByRole("heading", { name: "Lo que explica la suerte de la búsqueda" })).toBeVisible();
  await expect(page.getByText(/^Su Sharpe, -?\d+,\d{2}, (no )?supera el -?\d+,\d{2} que darían por suerte \d+ pruebas sin ventaja/)).toBeVisible();
  await expect(page.getByRole("img", { name: "Mejor Sharpe esperado sin ventaja, según las pruebas" })).toBeVisible();
  await expect(page.getByRole("img", { name: "Patrimonio" })).toBeVisible(); // the backtest it judged
  expect(errors).toEqual([]);
});

test("the Laboratory needs the background jobs, and says so", async ({ page }) => {
  test.skip(Boolean(process.env.INVESTINGLAB_E2E_DATABASE_URL), "with a database the search runs (next test)");
  const errors = trackErrors(page);
  await page.goto("/laboratory");
  await expect(page.getByRole("heading", { level: 1, name: "Laboratorio de estrategias" })).toBeVisible();
  await expect(page.getByRole("link", { name: "Cómo se calcula" }).first()).toHaveAttribute("href", "/methodology#laboratory_fitness");

  await page.getByRole("button", { name: "Buscar estrategias" }).click();
  await expect(page.getByRole("alert").filter({ hasText: "necesitan una base de datos" })).toBeVisible();
  expect(errors).toEqual([]);
});

test("the Laboratory searches in the background and its job says what it found and why", async ({ page }) => {
  test.skip(!process.env.INVESTINGLAB_E2E_DATABASE_URL, "needs PostgreSQL and its worker (INVESTINGLAB_E2E_DATABASE_URL)");
  const errors = trackErrors(page);
  await page.goto("/laboratory");
  // About three years of SYNTHETIC sessions: enough for the search, the gate and the holdout.
  const start = new Date(Date.now() - 1_100 * 86_400_000).toISOString().slice(0, 10);
  await page.getByLabel("Desde").fill(start);
  await page.getByLabel("Presupuesto").selectOption("fast");
  await page.getByRole("button", { name: "Buscar estrategias" }).click();

  await expect(page).toHaveURL(/\/jobs\?id=/);
  await expect(page.getByRole("heading", { name: "Laboratorio de estrategias" }).first()).toBeVisible();
  await expect(page.getByText("Rápido (cientos de backtests)")).toBeVisible(); // its parameters
  // Its own card says when it finished (the list may hold other jobs, finished before).
  const job = page.getByRole("region", { name: "Laboratorio de estrategias" });
  await expect(job.getByText("Terminado")).toBeVisible({ timeout: 240_000 });
  await expect(page.getByRole("heading", { name: "Lo que encontró" })).toBeVisible(); // its result
  await expect(page.getByRole("note").filter({ hasText: /Ninguna (validada|robusta)|Validadas: / })).toBeVisible();
  await expect(page.getByRole("link", { name: "Aptitud", exact: true })).toHaveAttribute("href", "/methodology#laboratory_fitness");
  await expect(page.getByRole("link", { name: "p final" })).toHaveAttribute("href", "/methodology#holdout_confirmation");
  await expect(page.getByRole("img", { name: "La búsqueda, generación a generación" })).toBeVisible();

  // A candidate opened: against its null, and a link to try it on this market or another.
  await page.locator("details summary").first().click();
  const searched = page.getByRole("region", { name: "En la búsqueda, con lo que probó" });
  await expect(searched.getByRole("img", { name: /^Distribución nula del Sharpe/ })).toBeVisible();
  const luck = page.getByRole("region", { name: "La suerte de la búsqueda" });
  await expect(luck.getByRole("img", { name: /^Mejor Sharpe esperado sin ventaja/ })).toBeVisible();
  const tryIt = page.getByRole("link", { name: "Probarla en el backtest, en este u otro mercado" });
  await expect(tryIt).toHaveAttribute("href", /^\/backtest\?strategy=.+&symbol=SAN\.MC$/);
  await tryIt.click();
  await expect(page).toHaveURL(/\/backtest\?strategy=/);
  await expect(page.getByLabel("Estrategia")).toHaveValue("own");
  await expect(page.getByRole("img", { name: "Patrimonio" })).toBeVisible();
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
});
