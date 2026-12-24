"use client";

import { ArrowLeft } from "lucide-react";
import Link from "next/link";
import { useSearchParams } from "next/navigation";
import { Suspense } from "react";

import { ChampionPortfolioView } from "@/components/analysis/champions";
import { useI18n } from "@/components/providers";
import { Card, PageHeader, ProblemAlert, Skeleton } from "@/components/ui";
import { problemKind, useChampionPortfolio } from "@/lib/api/queries";
import { picksOf, portfolioHref } from "@/lib/util/champions";

function Notice({ children }: { children: string }) {
  return (
    <Card>
      <p role="alert" className="text-[13px] leading-relaxed text-text-2">
        {children}
      </p>
    </Card>
  );
}

/**
 * Saved strategies of several markets held together (ADR-0089): measured when it is opened, on
 * bars downloaded afresh. Its address names the strategies picked; without any, the champions.
 */
function PortfolioContent() {
  const { t } = useI18n();
  const params = useSearchParams();
  const picks = picksOf(params.getAll("strategy"));
  const portfolio = useChampionPortfolio(picks);
  const champions = picks !== null && picks.length === 0;
  const kind = problemKind(portfolio.error);
  const actions = (
    <span className="flex flex-wrap items-center gap-3 text-[13px]">
      {champions ? null : (
        <Link href={portfolioHref()} className="text-accent hover:underline">
          {t("champions.toChampions")}
        </Link>
      )}
      <Link href="/laboratory" className="inline-flex items-center gap-1 text-accent hover:underline">
        <ArrowLeft aria-hidden className="size-3.5" />
        {t("champions.back")}
      </Link>
    </span>
  );

  return (
    <>
      <PageHeader title={t("champions.title")} subtitle={`${t("champions.subtitle")} ${t(champions ? "champions.champions" : "champions.picked")}`} actions={actions} />
      {picks === null ? (
        <Notice>{t("champions.bad")}</Notice>
      ) : kind === "persistence-not-configured" ? (
        <Notice>{t("champions.off")}</Notice>
      ) : kind === "not-found" ? (
        <Notice>{t("champions.gone")}</Notice>
      ) : champions && kind === "invalid-request" ? (
        <Notice>{t("champions.few")}</Notice>
      ) : portfolio.isLoading ? (
        <Card>
          <p className="mb-3 text-[13px] text-text-2" role="status">
            {t("champions.measuring")}
          </p>
          <Skeleton className="h-64" />
        </Card>
      ) : portfolio.isError ? (
        <ProblemAlert error={portfolio.error} onRetry={() => void portfolio.refetch()} />
      ) : portfolio.data ? (
        <ChampionPortfolioView data={portfolio.data} />
      ) : null}
    </>
  );
}

export default function ChampionPortfolioPage() {
  return (
    <Suspense fallback={<Skeleton className="h-[400px]" />}>
      <PortfolioContent />
    </Suspense>
  );
}
