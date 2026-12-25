"use client";

/**
 * The platform's charts, built on {@link EChart} with the data-viz rules: 2px lines, ~10%
 * area washes, solid hairline grids, a crosshair tooltip listing every series (values lead,
 * names follow, keyed by a short stroke), a legend from two series up with selective end
 * labels, the 2px surface gap between bars, a 2px surface ring on dots and colours that
 * follow the entity. Text never wears a series colour.
 */

import { useMemo } from "react";

import { EChart, type ChartOption } from "@/components/charts/echart";
import { base, heading, legend, row, timeAxis, tooltip, valueAxis, type AxisParam, type Format } from "@/components/charts/parts";
import { useI18n, useTheme } from "@/components/providers";
import { extent, spreadLabels } from "@/lib/util/chart";

// ── Time series ──────────────────────────────────────────────────────

export interface TimeLine {
  name: string;
  color: string;
  points: { time: string; value: number | null }[];
  area?: boolean;
  /** ``bars`` for an amount per period (a volume): a line would join amounts that are not a path. */
  kind?: "line" | "bars";
}

/** A point worth naming on the chart (the trough of a drawdown): a ringed dot and its text. */
export interface TimeMark {
  time: string;
  value: number;
  label: string;
}

/** How many lines can carry their name at their end before the names crowd each other. */
const END_LABELS = 4;

/** Lines (and washes) over time, one axis only; ``reference`` draws a baseline (e.g. 100). */
export function TimeSeriesChart({
  lines,
  format,
  label,
  height = 300,
  reference,
  zone,
  marks = NO_MARKS,
}: {
  lines: TimeLine[];
  format: Format;
  label: string;
  height?: number;
  reference?: number;
  /** A band to shade with its bounds drawn (an oscillator's conventional zone). */
  zone?: readonly [number, number] | null;
  marks?: readonly TimeMark[];
}) {
  const { tokens } = useTheme();
  const { fmt } = useI18n();
  const option = useMemo<ChartOption>(() => {
    const multi = lines.length > 1;
    // Each line is named at its end while the names fit (they step apart if two ends meet);
    // with more lines the legend, the tooltip and the table next to the chart carry identity.
    const endLabels = multi && lines.length <= END_LABELS;
    // Where each name would sit, to step apart those that would meet. The plot's height and
    // scale are estimated from the data (the axis rounds them a little): enough to space names.
    const lasts = lines.map((line) => line.points.findLast((p) => p.value !== null)?.value ?? null);
    const range = extent([...lines.flatMap((line) => line.points.map((p) => p.value)), reference]);
    const plot = height - 64;
    const places = lasts.map((last) => (range && last !== null && range[1] > range[0] ? ((range[1] - last) / (range[1] - range[0])) * plot : 0));
    const nudges = endLabels ? spreadLabels(places, 13) : [];
    return {
      ...base(tokens),
      grid: { left: 4, right: endLabels ? 84 : 16, top: multi ? 32 : 12, bottom: 4, containLabel: true },
      legend: legend(tokens, lines.map((l) => l.name)),
      tooltip: tooltip(tokens, {
        trigger: "axis",
        axisPointer: { type: "line", lineStyle: { color: tokens.axis } },
        formatter: (params: AxisParam[]) => {
          const first = params[0];
          if (!first) return "";
          const time = Array.isArray(first.value) ? String(first.value[0]) : String(first.axisValue);
          return (
            heading(fmt.date(time), tokens.muted) +
            params
              .map((p) => {
                const value = Array.isArray(p.value) ? (p.value[1] as number | null) : null;
                return row(p.color, value === null ? "—" : format(value), p.seriesName, tokens.muted);
              })
              .join("")
          );
        },
      }),
      xAxis: timeAxis(tokens),
      // A named point has its text under it: the axis leaves room below the lowest value.
      yAxis: valueAxis(tokens, format, marks.length > 0 ? { boundaryGap: ["16%", 0] } : {}),
      dataZoom: [{ type: "inside", zoomOnMouseWheel: "ctrl", moveOnMouseMove: true }],
      series: lines.map((line, index) => {
        const data = line.points.map((p) => [p.time, p.value]);
        if (line.kind === "bars") {
          return {
            name: line.name,
            type: "bar",
            barMaxWidth: 10,
            barCategoryGap: "25%",
            itemStyle: { color: line.color, opacity: 0.75, borderRadius: [2, 2, 0, 0] },
            emphasis: { itemStyle: { opacity: 1 } },
            data,
          };
        }
        return {
          name: line.name,
          type: "line",
          showSymbol: false,
          symbol: "circle",
          symbolSize: 8,
          sampling: "lttb",
          connectNulls: false,
          lineStyle: { width: 2, color: line.color, cap: "round", join: "round" },
          itemStyle: { color: line.color, borderColor: tokens.surface, borderWidth: 2 },
          areaStyle: line.area ? { color: line.color, opacity: 0.1 } : undefined,
          // A long name is shortened with an ellipsis within the margin kept for it, never cut.
          endLabel: endLabels ? { show: true, formatter: "{a}", color: tokens.text2, fontSize: 11, distance: 6, width: 74, overflow: "truncate", offset: [0, nudges[index] ?? 0] } : undefined,
          emphasis: { focus: "none", lineStyle: { width: 2 } },
          markPoint:
            index === 0 && marks.length > 0
              ? {
                  silent: true,
                  animation: false,
                  symbol: "circle",
                  symbolSize: 9,
                  itemStyle: { color: tokens.surface, borderColor: line.color, borderWidth: 2 },
                  label: { show: true, position: "bottom", distance: 6, color: tokens.text2, fontSize: 11, textBorderColor: tokens.surface, textBorderWidth: 3, formatter: (p: { name: string }) => p.name },
                  data: marks.map((mark) => ({ name: mark.label, coord: [mark.time, mark.value] })),
                }
              : undefined,
          markLine:
            index === 0 && (reference !== undefined || zone)
              ? {
                  silent: true,
                  symbol: "none",
                  label: zone ? { show: true, position: "insideEndTop", color: tokens.muted, fontSize: 10, formatter: (p: { value: number }) => format(p.value) } : { show: false },
                  lineStyle: { color: tokens.axis, width: 1, type: zone ? "dashed" : "solid" },
                  data: [...(reference !== undefined ? [{ yAxis: reference }] : []), ...(zone ? zone.map((y) => ({ yAxis: y })) : [])],
                }
              : undefined,
          markArea:
            index === 0 && zone
              ? { silent: true, itemStyle: { color: tokens.muted, opacity: 0.1 }, data: [[{ yAxis: zone[0] }, { yAxis: zone[1] }]] }
              : undefined,
          data,
        };
      }),
    };
  }, [lines, format, tokens, fmt, reference, zone, marks, height]);
  return <EChart option={option} height={height} label={label} />;
}

const NO_MARKS: readonly TimeMark[] = [];

// ── Correlation ──────────────────────────────────────────────────────

/** A diverging heat map of −1…+1 around a neutral grey, each cell labelled while it fits. */
export function CorrelationHeatmap({
  labels: names,
  values,
  label,
  height,
}: {
  labels: string[];
  values: (number | null)[][];
  label: string;
  height?: number;
}) {
  const { tokens } = useTheme();
  const { fmt } = useI18n();
  const size = height ?? Math.max(220, 56 * names.length + 72);
  const option = useMemo<ChartOption>(() => {
    // An asset against itself is 1 by definition: left off the colour scale, so that the eye
    // goes to the pairs, which are the finding.
    const data: { value: [number, number, number | null]; visualMap?: false; itemStyle?: { color: string }; label?: { color: string } }[] = [];
    values.forEach((rowValues, y) =>
      rowValues.forEach((value, x) =>
        data.push(x === y ? { value: [x, y, value], visualMap: false, itemStyle: { color: tokens.surface }, label: { color: tokens.muted } } : { value: [x, y, value] }),
      ),
    );
    const axis = (inverse: boolean) => ({
      type: "category",
      data: names,
      inverse,
      axisLine: { show: false },
      axisTick: { show: false },
      splitArea: { show: false },
      axisLabel: { color: tokens.text2, fontFamily: '"JetBrains Mono Variable", monospace', fontSize: 11 },
    });
    return {
      ...base(tokens),
      grid: { left: 4, right: 8, top: 4, bottom: 44, containLabel: true },
      tooltip: tooltip(tokens, {
        trigger: "item",
        formatter: (p: { value: [number, number, number | null] }) => {
          const [x, y, value] = p.value;
          return heading(`${names[y] ?? ""} × ${names[x] ?? ""}`, tokens.muted) + `<strong style="font-variant-numeric:tabular-nums">${value === null ? "—" : fmt.number(value, 2)}</strong>`;
        },
      }),
      xAxis: axis(false),
      yAxis: axis(true),
      visualMap: {
        min: -1,
        max: 1,
        calculable: false,
        orient: "horizontal",
        left: "center",
        bottom: 0,
        itemWidth: 10,
        itemHeight: 160,
        text: ["+1", "−1"],
        textStyle: { color: tokens.muted, fontSize: 11 },
        inRange: { color: [tokens.diverging.negative, tokens.diverging.neutral, tokens.diverging.positive] },
      },
      series: [
        {
          type: "heatmap",
          data,
          itemStyle: { borderColor: tokens.surface, borderWidth: 2, borderRadius: 3 },
          label: { show: names.length <= 8, color: tokens.text, fontSize: 11, formatter: (p: { value: [number, number, number | null] }) => (p.value[2] === null ? "—" : fmt.number(p.value[2], 2)) },
          emphasis: { itemStyle: { borderColor: tokens.text, borderWidth: 1 } },
        },
      ],
    };
  }, [names, values, tokens, fmt]);
  return <EChart option={option} height={size} label={label} />;
}

// ── Fans (Monte Carlo, savings plans) ────────────────────────────────

export interface FanBand {
  name: string;
  lower: number[];
  upper: number[];
  opacity: number;
}

/** Percentile bands as stacked washes of one hue, the median as a 2px line, extras as lines. */
export function FanChart({
  steps,
  bands,
  median,
  medianName,
  extras = [],
  goal,
  format,
  stepLabel,
  axisLabel,
  axisName,
  label,
  height = 340,
}: {
  steps: number[];
  bands: FanBand[];
  median: number[];
  medianName: string;
  extras?: { name: string; color: string; values: number[] }[];
  goal?: { value: number; name: string };
  format: Format;
  /** The step as the tooltip names it ("Session 28", "3 years"). */
  stepLabel: (step: number) => string;
  /** The step on the axis; ``null`` hides that tick (defaults to ``stepLabel``). */
  axisLabel?: (step: number) => string | null;
  axisName?: string;
  label: string;
  height?: number;
}) {
  const { tokens } = useTheme();
  const option = useMemo<ChartOption>(() => {
    const hue = tokens.series[0] ?? tokens.text;
    const series: unknown[] = [];
    bands.forEach((band, index) => {
      series.push({
        name: `${band.name}-base`,
        type: "line",
        stack: `band${index}`,
        data: band.lower,
        lineStyle: { opacity: 0 },
        showSymbol: false,
        silent: true,
        tooltip: { show: false },
      });
      series.push({
        name: band.name,
        type: "line",
        stack: `band${index}`,
        data: band.upper.map((upper, i) => upper - (band.lower[i] ?? 0)),
        lineStyle: { opacity: 0 },
        showSymbol: false,
        areaStyle: { color: hue, opacity: band.opacity },
        itemStyle: { color: hue, opacity: band.opacity * 2 },
        silent: true,
      });
    });
    series.push({
      name: medianName,
      type: "line",
      data: median,
      showSymbol: false,
      lineStyle: { width: 2, color: hue },
      itemStyle: { color: hue },
      markLine: goal
        ? {
            silent: true,
            symbol: "none",
            lineStyle: { color: tokens.text2, width: 1, type: "solid" },
            label: { formatter: goal.name, color: tokens.text2, position: "insideEndTop", fontSize: 11 },
            data: [{ yAxis: goal.value }],
          }
        : undefined,
    });
    extras.forEach((extra) =>
      series.push({
        name: extra.name,
        type: "line",
        data: extra.values,
        showSymbol: false,
        lineStyle: { width: 2, color: extra.color },
        itemStyle: { color: extra.color },
      }),
    );
    const names = [...bands.map((b) => b.name), medianName, ...extras.map((e) => e.name)];
    return {
      ...base(tokens),
      grid: { left: 4, right: 16, top: 32, bottom: axisName ? 24 : 4, containLabel: true },
      legend: { ...legend(tokens, names, "rect"), data: names.map((name) => ({ name, icon: name === medianName || extras.some((e) => e.name === name) ? "rect" : "roundRect", itemStyle: undefined })) },
      tooltip: tooltip(tokens, {
        trigger: "axis",
        axisPointer: { type: "line", lineStyle: { color: tokens.axis } },
        formatter: (params: AxisParam[]) => {
          const first = params[0];
          if (!first) return "";
          const i = first.dataIndex;
          const lines: string[] = [];
          const outer = bands[0];
          const inner = bands[1];
          if (outer) lines.push(row(hue, `${format(outer.lower[i] ?? 0)} – ${format(outer.upper[i] ?? 0)}`, outer.name, tokens.muted));
          if (inner) lines.push(row(hue, `${format(inner.lower[i] ?? 0)} – ${format(inner.upper[i] ?? 0)}`, inner.name, tokens.muted));
          lines.push(row(hue, format(median[i] ?? 0), medianName, tokens.muted));
          extras.forEach((e) => lines.push(row(e.color, format(e.values[i] ?? 0), e.name, tokens.muted)));
          if (goal) lines.push(row(tokens.text2, format(goal.value), goal.name, tokens.muted));
          return heading(stepLabel(steps[i] ?? i), tokens.muted) + lines.join("");
        },
      }),
      xAxis: {
        type: "category",
        data: steps,
        boundaryGap: false,
        name: axisName,
        nameLocation: "middle",
        nameGap: 26,
        nameTextStyle: { color: tokens.muted, fontSize: 11 },
        axisLine: { lineStyle: { color: tokens.axis } },
        axisTick: { show: false },
        axisLabel: {
          color: tokens.muted,
          hideOverlap: true,
          interval: axisLabel ? (_index: number, value: string) => axisLabel(Number(value)) !== null : "auto",
          formatter: (value: string) => (axisLabel ? axisLabel(Number(value)) ?? "" : stepLabel(Number(value))),
        },
      },
      yAxis: valueAxis(tokens, format),
      series,
    };
  }, [steps, bands, median, medianName, extras, goal, format, stepLabel, axisLabel, axisName, tokens]);
  return <EChart option={option} height={height} label={label} />;
}

// ── Distribution ─────────────────────────────────────────────────────

/** A histogram with threshold markers (VaR, CVaR, initial value) labelled on the chart. */
export function HistogramChart({
  bins,
  markers,
  format,
  label,
  height = 300,
}: {
  bins: { lower: number; upper: number; count: number }[];
  markers: { value: number; name: string; color: string }[];
  format: Format;
  label: string;
  height?: number;
}) {
  const { tokens } = useTheme();
  const { fmt } = useI18n();
  const option = useMemo<ChartOption>(() => {
    const hue = tokens.series[0] ?? tokens.text;
    const index = (value: number) => {
      const found = bins.findIndex((bin) => value >= bin.lower && value < bin.upper);
      return found === -1 ? (value < (bins[0]?.lower ?? 0) ? 0 : bins.length - 1) : found;
    };
    return {
      ...base(tokens),
      grid: { left: 4, right: 16, top: 28, bottom: 4, containLabel: true },
      tooltip: tooltip(tokens, {
        trigger: "item",
        formatter: (p: { dataIndex: number }) => {
          const bin = bins[p.dataIndex];
          if (!bin) return "";
          return heading(`${format(bin.lower)} – ${format(bin.upper)}`, tokens.muted) + `<strong style="font-variant-numeric:tabular-nums">${fmt.number(bin.count, 0)}</strong>`;
        },
      }),
      xAxis: {
        type: "category",
        data: bins.map((bin) => (bin.lower + bin.upper) / 2),
        axisLine: { lineStyle: { color: tokens.axis } },
        axisTick: { show: false },
        axisLabel: { color: tokens.muted, hideOverlap: true, formatter: (value: string) => format(Number(value)) },
      },
      yAxis: valueAxis(tokens, (v) => fmt.number(v, 0), { scale: false }),
      series: [
        {
          type: "bar",
          data: bins.map((bin) => bin.count),
          barCategoryGap: 2,
          barMaxWidth: 24,
          itemStyle: { color: hue, borderRadius: [3, 3, 0, 0] },
          emphasis: { itemStyle: { color: tokens.series[0], opacity: 0.85 } },
          markLine: {
            silent: true,
            symbol: "none",
            label: { show: false },
            data: markers.map((marker) => ({
              xAxis: index(marker.value),
              lineStyle: { color: marker.color, width: 2, type: "solid" },
            })),
          },
        },
      ],
    };
  }, [bins, markers, format, tokens, fmt]);
  return (
    <div className="flex flex-col gap-2">
      <EChart option={option} height={height} label={label} />
      <ul className="flex flex-wrap gap-x-5 gap-y-1 text-xs">
        {markers.map((marker) => (
          <li key={marker.name} className="flex items-center gap-2">
            <span aria-hidden className="h-0.5 w-3 rounded-full" style={{ background: marker.color }} />
            <strong className="tabular font-semibold text-text">{format(marker.value)}</strong>
            <span className="text-text-2">{marker.name}</span>
          </li>
        ))}
      </ul>
    </div>
  );
}

// ── Bars ─────────────────────────────────────────────────────────────

/** Horizontal grouped bars (≤ 3 series), values at the tips, 2px gap between neighbours. */
export function GroupedBars({
  categories,
  series,
  format,
  axisFormat,
  label,
  height,
}: {
  categories: string[];
  series: { name: string; color: string; values: number[] }[];
  format: Format;
  /** Format of the axis ticks when coarser than the bars' (``10 %`` rather than ``10,0 %``). */
  axisFormat?: Format;
  label: string;
  height?: number;
}) {
  const { tokens } = useTheme();
  const size = height ?? Math.max(180, categories.length * series.length * 18 + categories.length * 14 + 48);
  const ticks = axisFormat ?? format;
  const option = useMemo<ChartOption>(
    () => ({
      ...base(tokens),
      grid: { left: 4, right: 56, top: series.length > 1 ? 30 : 8, bottom: 4, containLabel: true },
      legend: legend(tokens, series.map((s) => s.name), "rect"),
      tooltip: tooltip(tokens, {
        trigger: "axis",
        axisPointer: { type: "shadow", shadowStyle: { color: "rgba(127,127,127,0.08)" } },
        formatter: (params: AxisParam[]) => {
          const first = params[0];
          if (!first) return "";
          return heading(String(first.axisValue ?? ""), tokens.muted) + params.map((p) => row(p.color, format(Number(p.value)), p.seriesName, tokens.muted)).join("");
        },
      }),
      xAxis: valueAxis(tokens, ticks, { scale: false, splitNumber: 3, axisLabel: { color: tokens.muted, hideOverlap: true, formatter: (value: number) => ticks(value) } }),
      yAxis: {
        type: "category",
        data: categories,
        inverse: true,
        axisLine: { lineStyle: { color: tokens.axis } },
        axisTick: { show: false },
        axisLabel: { color: tokens.text2, fontFamily: '"JetBrains Mono Variable", monospace', fontSize: 11 },
      },
      series: series.map((s) => ({
        name: s.name,
        type: "bar",
        data: s.values,
        barMaxWidth: 14,
        barGap: "20%",
        itemStyle: { color: s.color, borderRadius: [0, 4, 4, 0] },
        label: { show: true, position: "right", color: tokens.text2, fontSize: 11, formatter: (p: { value: number }) => format(p.value) },
      })),
    }),
    [categories, series, format, ticks, tokens],
  );
  return <EChart option={option} height={size} label={label} />;
}

// ── Intervals ────────────────────────────────────────────────────────

/** An estimate with its interval, and whether the claim it supports holds once corrected. */
export interface IntervalRow {
  name: string;
  point: number;
  low: number;
  high: number;
  holds: boolean;
}

/**
 * Estimates with their intervals on one axis around a reference line (zero): a forest plot.
 * The whisker is the interval and the dot its point: filled when the claim holds, a ring when
 * it does not, so what is read does not hang on colour alone.
 */
export function IntervalChart({
  rows,
  format,
  label,
  color,
  reference = 0,
  height,
}: {
  rows: IntervalRow[];
  format: Format;
  label: string;
  color: string;
  reference?: number;
  height?: number;
}) {
  const { tokens } = useTheme();
  const size = height ?? Math.max(140, rows.length * 40 + 48);
  const option = useMemo<ChartOption>(
    () => ({
      ...base(tokens),
      grid: { left: 4, right: 24, top: 8, bottom: 4, containLabel: true },
      tooltip: tooltip(tokens, {
        trigger: "item",
        formatter: (p: { dataIndex: number }) => {
          const r = rows[p.dataIndex];
          return r ? heading(r.name, tokens.muted) + row(color, format(r.point), `${format(r.low)} – ${format(r.high)}`, tokens.muted) : "";
        },
      }),
      xAxis: valueAxis(tokens, format, { scale: false, splitNumber: 4 }),
      yAxis: {
        type: "category",
        data: rows.map((r) => r.name),
        inverse: true,
        axisLine: { show: false },
        axisTick: { show: false },
        axisLabel: { color: tokens.text2, fontSize: 11 },
      },
      series: [
        {
          type: "scatter",
          symbol: "circle",
          symbolSize: 11,
          z: 3,
          data: rows.map((r, index) => ({
            value: [r.point, index],
            itemStyle: r.holds ? { color, borderColor: tokens.surface, borderWidth: 2 } : { color: tokens.surface, borderColor: color, borderWidth: 2 },
          })),
          markLine: {
            silent: true,
            animation: false,
            symbol: ["none", "none"],
            label: { show: false },
            data: [
              { xAxis: reference, lineStyle: { color: tokens.axis, width: 1, type: "solid" } },
              ...rows.map((r, index) => [
                { coord: [r.low, index], lineStyle: { color, width: 2, type: "solid", opacity: 0.85 } },
                { coord: [r.high, index] },
              ]),
            ],
          },
        },
      ],
    }),
    [rows, format, color, reference, tokens],
  );
  return <EChart option={option} height={size} label={label} />;
}

// ── Frontier ─────────────────────────────────────────────────────────

export interface FrontierPoint {
  volatility: number;
  expectedReturn: number;
}

/** Risk–return plane: frontier line, holdings as labelled dots, optimal portfolios as marked points. */
export function FrontierChart({
  frontier,
  assets,
  highlights,
  names,
  format,
  label,
  height = 380,
}: {
  frontier: FrontierPoint[];
  assets: (FrontierPoint & { symbol: string })[];
  highlights: (FrontierPoint & { name: string; color: string; shape: "circle" | "diamond" | "triangle" })[];
  names: { frontier: string; assets: string; volatility: string; expectedReturn: string };
  format: Format;
  label: string;
  height?: number;
}) {
  const { tokens } = useTheme();
  const option = useMemo<ChartOption>(() => {
    const frontierColor = tokens.series[0] ?? tokens.text;
    const pointTooltip = (name: string, point: FrontierPoint) =>
      heading(name, tokens.muted) +
      row(tokens.axis, format(point.volatility), names.volatility, tokens.muted) +
      row(tokens.axis, format(point.expectedReturn), names.expectedReturn, tokens.muted);
    const legendNames = [names.frontier, ...highlights.map((h) => h.name), names.assets];
    return {
      ...base(tokens),
      grid: { left: 24, right: 24, top: 36, bottom: 24, containLabel: true },
      legend: { ...legend(tokens, legendNames, "rect"), icon: undefined },
      tooltip: tooltip(tokens, { trigger: "item" }),
      xAxis: valueAxis(tokens, format, { name: names.volatility, nameLocation: "middle", nameGap: 26, nameTextStyle: { color: tokens.muted, fontSize: 11 } }),
      yAxis: valueAxis(tokens, format, { name: names.expectedReturn, nameLocation: "middle", nameRotate: 90, nameGap: 44, nameTextStyle: { color: tokens.muted, fontSize: 11 } }),
      series: [
        {
          name: names.frontier,
          type: "line",
          smooth: true,
          showSymbol: false,
          lineStyle: { width: 2, color: frontierColor },
          itemStyle: { color: frontierColor },
          data: frontier.map((p) => [p.volatility, p.expectedReturn]),
          tooltip: { show: false },
          z: 2,
        },
        {
          name: names.assets,
          type: "scatter",
          symbolSize: 9,
          itemStyle: { color: tokens.muted, borderColor: tokens.surface, borderWidth: 2 },
          label: { show: true, position: "right", color: tokens.text2, fontSize: 11, formatter: (p: { dataIndex: number }) => assets[p.dataIndex]?.symbol ?? "" },
          // A holding's label gives way to an optimal portfolio's; its tooltip keeps it.
          labelLayout: { hideOverlap: true },
          tooltip: { formatter: (p: { dataIndex: number }) => { const a = assets[p.dataIndex]; return a ? pointTooltip(a.symbol, a) : ""; } },
          data: assets.map((a) => [a.volatility, a.expectedReturn]),
          z: 3,
        },
        ...highlights.map((h, index) => ({
          name: h.name,
          type: "scatter",
          symbol: h.shape,
          symbolSize: h.shape === "circle" ? 12 : 14,
          itemStyle: { color: h.color, borderColor: tokens.surface, borderWidth: 2 },
          label: { show: true, position: index === 0 ? "bottom" : "top", distance: 8, color: tokens.text, fontSize: 11, fontWeight: 600, textBorderColor: tokens.surface, textBorderWidth: 3, formatter: h.name },
          tooltip: { formatter: () => pointTooltip(h.name, h) },
          data: [[h.volatility, h.expectedReturn]],
          z: 4,
        })),
      ],
    };
  }, [frontier, assets, highlights, names, format, tokens]);
  return <EChart option={option} height={height} label={label} />;
}

// ── Luck of a search ─────────────────────────────────────────────────

/**
 * The luck of a search (ADR-0053): the best Sharpe ratio expected of N trials without edge,
 * against N on a logarithmic axis, and each candidate at the N it was judged by. ``alone``
 * marks where this search's own trials end when earlier searches count too.
 */
export function LuckChart({
  curve,
  candidates,
  alone,
  names,
  format,
  label,
  height = 320,
}: {
  curve: { trials: number; expected: number }[];
  candidates: { name: string; trials: number; sharpe: number }[];
  alone: number | null;
  names: { curve: string; candidates: string; trials: string; sharpe: string; alone: string };
  format: Format;
  label: string;
  height?: number;
}) {
  const { tokens } = useTheme();
  const { fmt } = useI18n();
  const option = useMemo<ChartOption>(() => {
    const curveColor = tokens.series[0] ?? tokens.text;
    const pointColor = tokens.series[1] ?? tokens.text;
    const count = (value: number) => fmt.number(value, 0);
    return {
      ...base(tokens),
      grid: { left: 24, right: 24, top: 36, bottom: 24, containLabel: true },
      legend: { ...legend(tokens, [names.curve, names.candidates], "rect"), icon: undefined },
      tooltip: tooltip(tokens, { trigger: "item" }),
      xAxis: valueAxis(tokens, count, {
        type: "log",
        logBase: 10,
        min: 1,
        scale: false,
        name: names.trials,
        nameLocation: "middle",
        nameGap: 26,
        nameTextStyle: { color: tokens.muted, fontSize: 11 },
      }),
      yAxis: valueAxis(tokens, format, { scale: false, name: names.sharpe, nameLocation: "middle", nameRotate: 90, nameGap: 44, nameTextStyle: { color: tokens.muted, fontSize: 11 } }),
      series: [
        {
          name: names.curve,
          type: "line",
          smooth: true,
          showSymbol: false,
          lineStyle: { width: 2, color: curveColor },
          itemStyle: { color: curveColor },
          areaStyle: { color: curveColor, opacity: 0.1 },
          data: curve.map((point) => [point.trials, point.expected]),
          tooltip: { show: false },
          markLine:
            alone === null
              ? undefined
              : {
                  silent: true,
                  symbol: "none",
                  lineStyle: { color: tokens.axis, width: 1, type: "dashed" },
                  label: { color: tokens.muted, fontSize: 11, formatter: names.alone },
                  data: [{ xAxis: Math.max(alone, 1) }],
                },
          z: 2,
        },
        {
          name: names.candidates,
          type: "scatter",
          symbolSize: 10,
          itemStyle: { color: pointColor, borderColor: tokens.surface, borderWidth: 2 },
          tooltip: {
            formatter: (p: { dataIndex: number }) => {
              const found = candidates[p.dataIndex];
              if (!found) return "";
              return heading(found.name, tokens.muted) + row(pointColor, format(found.sharpe), names.sharpe, tokens.muted) + row(tokens.axis, count(found.trials), names.trials, tokens.muted);
            },
          },
          data: candidates.map((found) => [Math.max(found.trials, 1), found.sharpe]),
          z: 3,
        },
      ],
    };
  }, [curve, candidates, alone, names, format, tokens, fmt]);
  return <EChart option={option} height={height} label={label} />;
}

/** A strategy of a search's frontier, as {@link ParetoChart} draws it. */
export interface ParetoPoint {
  name: string;
  /** Worst drawdown: a non-positive fraction, the x axis. */
  drawdown: number;
  /** Out-of-sample Sharpe ratio, the y axis. */
  sharpe: number;
  /** What its Sharpe ratio lost out of sample: in the tooltip, the third objective. */
  gap: number;
  /** Whether the gate tested it: its own series, in the candidates' colour. */
  gated: boolean;
}

/**
 * The frontier of a search on two of its three objectives: drawdown across, Sharpe up, so the
 * best corner is the top right. The third (what the Sharpe ratio lost out of sample) is in
 * the tooltip and the table beside it: on this plane a point of the frontier may look beaten.
 */
export function ParetoChart({
  points,
  names,
  formats,
  label,
  height = 320,
}: {
  points: ParetoPoint[];
  names: { frontier: string; gated: string; drawdown: string; sharpe: string; gap: string };
  /** `axis` labels the drawdown axis: shorter than `drawdown`, so a phone fits its ticks. */
  formats: { drawdown: Format; axis: Format; sharpe: Format };
  label: string;
  height?: number;
}) {
  const { tokens } = useTheme();
  const option = useMemo<ChartOption>(() => {
    const frontierColor = tokens.series[0] ?? tokens.text;
    const gatedColor = tokens.series[1] ?? tokens.text;
    const groups = [
      { name: names.frontier, color: frontierColor, points: points.filter((point) => !point.gated) },
      { name: names.gated, color: gatedColor, points: points.filter((point) => point.gated) },
    ];
    return {
      ...base(tokens),
      grid: { left: 24, right: 24, top: 36, bottom: 24, containLabel: true },
      legend: { ...legend(tokens, groups.map((group) => group.name), "rect"), icon: undefined },
      tooltip: tooltip(tokens, { trigger: "item" }),
      xAxis: valueAxis(tokens, formats.axis, { max: 0, splitNumber: 4, name: names.drawdown, nameLocation: "middle", nameGap: 26, nameTextStyle: { color: tokens.muted, fontSize: 11 } }),
      yAxis: valueAxis(tokens, formats.sharpe, { name: names.sharpe, nameLocation: "middle", nameRotate: 90, nameGap: 44, nameTextStyle: { color: tokens.muted, fontSize: 11 } }),
      series: groups.map((group, index) => ({
        name: group.name,
        type: "scatter",
        symbolSize: 10,
        itemStyle: { color: group.color, borderColor: tokens.surface, borderWidth: 2 },
        tooltip: {
          formatter: (p: { dataIndex: number }) => {
            const found = group.points[p.dataIndex];
            if (!found) return "";
            return (
              heading(found.name, tokens.muted) +
              row(group.color, formats.sharpe(found.sharpe), names.sharpe, tokens.muted) +
              row(tokens.axis, formats.drawdown(found.drawdown), names.drawdown, tokens.muted) +
              row(tokens.axis, formats.sharpe(found.gap), names.gap, tokens.muted)
            );
          },
        },
        data: group.points.map((point) => [point.drawdown, point.sharpe]),
        z: 2 + index,
      })),
    };
  }, [points, names, formats, tokens]);
  return <EChart option={option} height={height} label={label} />;
}

// ── Sparkline ────────────────────────────────────────────────────────

/** A 12-point-style trend: the line in the de-emphasis hue, the latest value in the accent. */
export function Sparkline({ values, label, height = 40 }: { values: number[]; label: string; height?: number }) {
  const { tokens } = useTheme();
  const option = useMemo<ChartOption>(() => {
    const accent = tokens.series[0] ?? tokens.text;
    const last = values.length - 1;
    return {
      ...base(tokens),
      animation: false,
      grid: { left: 2, right: 6, top: 4, bottom: 4 },
      xAxis: { type: "category", show: false, data: values.map((_, i) => i), boundaryGap: false },
      yAxis: { type: "value", show: false, scale: true },
      series: [
        {
          type: "line",
          data: values,
          showSymbol: false,
          lineStyle: { width: 1.5, color: tokens.muted },
          areaStyle: { color: tokens.muted, opacity: 0.08 },
          silent: true,
          markPoint: last >= 0 ? { symbol: "circle", symbolSize: 7, itemStyle: { color: accent, borderColor: tokens.surface, borderWidth: 2 }, label: { show: false }, data: [{ coord: [last, values[last]] }] } : undefined,
        },
      ],
    };
  }, [values, tokens]);
  return <EChart option={option} height={height} label={label} />;
}
