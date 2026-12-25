"use client";

import { ArrowLeft } from "lucide-react";
import Link from "next/link";
import { useSearchParams } from "next/navigation";
import { Suspense } from "react";

import { StrategyDossierView } from "@/components/analysis/dossier";
import { useI18n } from "@/components/providers";
import { Card, PageHeader, ProblemAlert, Skeleton } from "@/components/ui";
import { problemKind, useStrategyDossier } from "@/lib/api/queries";
import { dossierOf } from "@/lib/util/dossier";

/**
 * A saved strategy's dossier (ADR-0088): measured when it is opened, on bars downloaded afresh.
 * Its address names the search and the strategy's hash: the registry keeps nothing else.
 */
function DossierContent() {
  const { t } = useI18n();
  const params = useSearchParams();
  const target = dossierOf(params.get("search"), params.get("hash"));
  const dossier = useStrategyDossier(target);
  const back = (
    <Link href="/laboratory" className="inline-flex items-center gap-1 text-[13px] text-accent hover:underline">
      <ArrowLeft aria-hidden className="size-3.5" />
      {t("dossier.back")}
    </Link>
  );

  return (
    <>
      <PageHeader title={t("dossier.title")} subtitle={t("dossier.subtitle")} actions={back} />
      {target === null ? (
        <Card>
          <p className="text-[13px] leading-relaxed text-text-2">{t("dossier.none")}</p>
        </Card>
      ) : problemKind(dossier.error) === "persistence-not-configured" ? (
        <Card>
          <p role="alert" className="text-[13px] leading-relaxed text-text-2">
            {t("dossier.off")}
          </p>
        </Card>
      ) : problemKind(dossier.error) === "not-found" ? (
        <Card>
          <p role="alert" className="text-[13px] leading-relaxed text-text-2">
            {t("dossier.gone")}
          </p>
        </Card>
      ) : dossier.isLoading ? (
        <Card>
          <p className="mb-3 text-[13px] text-text-2" role="status">
            {t("dossier.measuring")}
          </p>
          <Skeleton className="h-64" />
        </Card>
      ) : dossier.isError ? (
        <ProblemAlert error={dossier.error} onRetry={() => void dossier.refetch()} />
      ) : dossier.data ? (
        <StrategyDossierView data={dossier.data} />
      ) : null}
    </>
  );
}

export default function DossierPage() {
  return (
    <Suspense fallback={<Skeleton className="h-[400px]" />}>
      <DossierContent />
    </Suspense>
  );
}
