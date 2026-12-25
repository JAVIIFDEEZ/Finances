"use client";

/**
 * The tape of a pair (ADR-0073): its last minutes of trades one by one, read as one-minute
 * candles with the session VWAP and its bands, the large prints marked on the bar they hit,
 * and the prints themselves. The venues come from the API (``/market/venues``).
 */

import Link from "next/link";
import { useMemo, useState } from "react";

import { PriceChart, type IndicatorPane, type PriceEvent, type PriceOverlay } from "@/components/charts/price";
import { useI18n, useTheme } from "@/components/providers";
import { Card, ProblemAlert, Refreshing, Segmented, Skeleton, Stat } from "@/components/ui";
import { isNotFound, useTape, useVenues } from "@/lib/api/queries";
import { fill, isMessageKey } from "@/lib/i18n/messages";
import { seriesColor } from "@/lib/theme/tokens";
import { noteHref } from "@/lib/util/methodology";
import { chosenVenue, venueLabel } from "@/lib/util/positioning";
import {
  chosenThreshold,
  clockTime,
  deltaValues,
  largeMarks,
  largestPrints,
  markDirection,
  startsWithWindow,
  TAPE_WINDOWS,
  thresholdQuery,
  thresholdsFor,
  vwapLines,
  type TapePrint,
  type TapeWindow,
  type Threshold,
} from "@/lib/util/tape";

const LARGEST = 10;
const LATEST = 12;

/** A figure's name that leads to its note of the methodology (ADR-0057). */
function Explained({ note, children }: { note: string; children: string }) {
  const { t } = useI18n();
  return (
    <Link href={noteHref(note)} title={t("methodology.link")} className="underline decoration-dotted underline-offset-2 hover:text-accent">
      {children}
    </Link>
  );
}

function PrintsTable({ caption, prints, digits, quote }: { caption: string; prints: readonly TapePrint[]; digits: number; quote: string }) {
  const { t, fmt } = useI18n();
  const side = (buy: boolean | null | undefined) => (buy === true ? t("markets.tapeBuy") : buy === false ? t("markets.tapeSell") : "—");
  return (
    <div className="flex min-w-0 flex-col gap-2">
      <p className="text-xs font-medium text-text-2">{caption}</p>
      <div className="overflow-x-auto">
        <table className="w-full min-w-[420px] text-[13px]">
          <caption className="sr-only">{caption}</caption>
          <thead>
            <tr className="text-left text-xs text-muted">
              <th scope="col" className="py-1 font-medium">{t("markets.tapeTime")}</th>
              <th scope="col" className="py-1 font-medium">{t("markets.tapeSide")}</th>
              <th scope="col" className="py-1 text-right font-medium">{t("markets.price")}</th>
              <th scope="col" className="py-1 text-right font-medium">{t("markets.tapeQuantity")}</th>
              <th scope="col" className="py-1 text-right font-medium">{fill(t("markets.tapeValue"), { quote })}</th>
              <th scope="col" className="py-1 text-right font-medium">{t("markets.tapeJoined")}</th>
            </tr>
          </thead>
          <tbody className="tabular">
            {prints.map((item, index) => (
              <tr key={`${item.time}-${index}`} className="border-t hairline text-text-2">
                <th scope="row" className="py-1.5 text-left font-medium text-text">{clockTime(item.time)}</th>
                <td className="py-1.5">{side(item.buy)}</td>
                <td className="py-1.5 text-right">{fmt.number(item.price, digits)}</td>
                <td className="py-1.5 text-right">{fmt.number(item.quantity, 4)}</td>
                <td className="py-1.5 text-right text-text">{fmt.compact(item.notional)}</td>
                <td className="py-1.5 text-right">{fmt.number(item.trades, 0)}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
      {prints.length === 0 ? <p className="text-[13px] text-text-2">{t("markets.tapeNoPrints")}</p> : null}
    </div>
  );
}

export function TapeCard({ symbol, digits }: { symbol: string; digits: number }) {
  const { t, fmt } = useI18n();
  const { tokens } = useTheme();
  const venues = useVenues(symbol, "trades");
  const [picked, setPicked] = useState<string | null>(null);
  const venue = chosenVenue(venues.data?.venues, picked);
  const [minutes, setMinutes] = useState<TapeWindow>("15");
  const offered = thresholdsFor(symbol);
  const [wanted, setWanted] = useState<Threshold>("p99");
  const threshold = chosenThreshold(offered, wanted);
  const query = thresholdQuery(threshold);
  const tape = useTape(venue === null ? null : symbol, venue, Number(minutes), query);
  const data = tape.data;
  const quote = data?.instrument.currency ?? symbol.split("/")[1] ?? "";
  const vwapColor = seriesColor(tokens, 1);

  const overlays = useMemo<PriceOverlay[]>(() => {
    if (!data) return [];
    const lines = vwapLines(data.bars);
    return [
      { name: "VWAP", color: vwapColor, values: lines.vwap },
      ...lines.bands.flatMap((band) => [
        { name: `VWAP +${band.k}σ`, color: vwapColor, values: band.upper, style: "dashed" as const },
        { name: `VWAP −${band.k}σ`, color: vwapColor, values: band.lower, style: "dashed" as const },
      ]),
    ];
  }, [data, vwapColor]);
  const events = useMemo<PriceEvent[]>(
    () =>
      data
        ? largeMarks(data.large.prints, data.bars, 1).map((mark) => ({
            time: mark.time,
            direction: markDirection(mark),
            label: fill(t(mark.count === 1 ? "markets.tapeMarkOne" : "markets.tapeMarkMany"), { count: fmt.number(mark.count, 0), value: fmt.compact(mark.bought + mark.sold) }),
          }))
        : [],
    [data, t, fmt],
  );
  const panes = useMemo<IndicatorPane[]>(
    () => (data?.has_aggressor_side ? [{ id: "delta", title: t("markets.tapeDelta"), lines: [], histogram: { name: "Delta", values: deltaValues(data.bars) }, digits: 3 }] : []),
    [data, t],
  );
  const labels = useMemo(
    () => ({
      price: t("markets.price"),
      volume: t("markets.volume"),
      open: t("markets.open"),
      high: t("markets.high"),
      low: t("markets.low"),
      close: t("markets.close"),
      short: { open: t("markets.o"), high: t("markets.h"), low: t("markets.l"), close: t("markets.c") },
      change: t("markets.change"),
    }),
    [t],
  );
  const format = useMemo(() => (v: number) => fmt.number(v, digits), [fmt, digits]);
  const none = (name: string) => {
    const known = `markets.tapeNone.${name}`;
    return isMessageKey(known) ? t(known) : fill(t("markets.tapeNone"), { venue: venueLabel(name) });
  };
  const thresholdLabel = (value: Threshold) => t(`markets.tapeThreshold.${value}`);
  const large = data?.large;
  const since = data ? (startsWithWindow(data) ? t("markets.tapeSinceWindow") : fill(t("markets.tapeSinceSession"), { time: clockTime(data.vwap.since ?? "") })) : undefined;

  return (
    <Card
      title={t("markets.tape")}
      subtitle={data ? `${symbol} · ${venueLabel(data.source.provider)} · ${clockTime(data.start).slice(0, 5)}–${clockTime(data.end).slice(0, 5)} UTC` : symbol}
      actions={
        <div className="flex flex-wrap items-center gap-2">
          <Segmented label={t("markets.tapeWindow")} value={minutes} onChange={setMinutes} options={TAPE_WINDOWS.map((value) => ({ value, label: `${value} min` }))} />
          <Segmented label={t("markets.tapeThreshold")} value={threshold} onChange={setWanted} options={offered.map((value) => ({ value, label: thresholdLabel(value) }))} />
          {venues.data && venues.data.venues.length > 1 && venue !== null ? (
            <Segmented label={t("markets.tapeVenue")} value={venue} onChange={setPicked} options={venues.data.venues.map((value) => ({ value, label: venueLabel(value) }))} />
          ) : null}
        </div>
      }
    >
      {venues.isLoading || tape.isLoading ? (
        <Skeleton className="h-[420px]" />
      ) : venues.isError ? (
        <ProblemAlert error={venues.error} onRetry={() => void venues.refetch()} />
      ) : venue === null ? (
        <p className="text-[13px] text-text-2">{t("markets.tapeNoVenue")}</p>
      ) : tape.isError && isNotFound(tape.error) ? (
        <p className="text-[13px] text-text-2">{none(venue)}</p>
      ) : tape.isError ? (
        <ProblemAlert error={tape.error} onRetry={() => void tape.refetch()} />
      ) : data && large ? (
        <div className="flex flex-col gap-6">
          <dl className="grid grid-cols-2 gap-x-6 gap-y-5 sm:grid-cols-3 xl:grid-cols-6">
            <Stat label={t("markets.tapeTrades")} value={fmt.compact(data.trades)} detail={fill(t("markets.tapeVolume"), { value: fmt.compact(data.notional), quote })} />
            <Stat label="VWAP" value={fmt.number(data.vwap.vwap, digits)} detail={since} />
            <Stat
              label={t("markets.tapeDistance")}
              value={data.vwap.distance == null ? "—" : `${fmt.number(data.vwap.distance, 2)} σ`}
              detail={fill(t("markets.tapeLast"), { price: fmt.number(data.vwap.last_price, digits) })}
            />
            <Stat label={t("markets.tapeLarge")} value={fmt.number(large.count, 0)} detail={fill(t("markets.tapeFrom"), { value: fmt.compact(large.min_notional), quote })} />
            <Stat label={t("markets.tapeShare")} value={fmt.percent(large.share, 1)} detail={fill(t("markets.tapeLargeValue"), { value: fmt.compact(large.notional), quote })} />
            <Stat label={t("markets.tapeImbalance")} value={large.imbalance == null ? "—" : fmt.number(large.imbalance, 2)} detail={t("markets.tapeImbalanceHint")} />
          </dl>
          <Refreshing active={tape.isFetching}>
            {data.bars.length > 0 ? (
              <PriceChart
                bars={data.bars}
                format={format}
                label={fill(t("markets.tapeChart"), { symbol })}
                color={seriesColor(tokens, 0)}
                labels={labels}
                events={events}
                overlays={overlays}
                panes={panes}
                zoomKey={`${symbol}|${venue}|${minutes}`}
              />
            ) : (
              <p className="text-[13px] text-text-2">{t("markets.tapeNoBars")}</p>
            )}
          </Refreshing>
          <p className="text-xs text-muted">
            <Explained note="session_vwap">{t("markets.tapeVwapNote")}</Explained> · <Explained note="large_trades">{t("markets.tapeLargeNote")}</Explained>
          </p>
          <div className="grid grid-cols-1 gap-6 xl:grid-cols-2">
            <PrintsTable caption={fill(t("markets.tapeLargest"), { count: String(Math.min(LARGEST, large.count)) })} prints={largestPrints(large.prints, LARGEST)} digits={digits} quote={quote} />
            <PrintsTable caption={t("markets.tapeLatest")} prints={data.recent.slice(0, LATEST)} digits={digits} quote={quote} />
          </div>
        </div>
      ) : null}
    </Card>
  );
}
