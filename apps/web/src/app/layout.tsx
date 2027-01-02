import "@fontsource-variable/inter";
import "@fontsource-variable/jetbrains-mono";
import "./globals.css";

import type { Metadata, Viewport } from "next";
import { cookies } from "next/headers";
import type { ReactNode } from "react";

import { Providers } from "@/components/providers";
import { AppShell } from "@/components/shell";
import { asLocale, asTheme, LOCALE_COOKIE, THEME_COOKIE } from "@/lib/preferences";

export const metadata: Metadata = {
  title: { default: "InvestingLab", template: "%s · InvestingLab" },
  description: "Market data, portfolio analytics, Monte Carlo simulation, optimisation and savings plans.",
  appleWebApp: { capable: true, title: "InvestingLab", statusBarStyle: "black-translucent" },
  // Chrome's own switch; the others read `translate="no"` on <html>.
  other: { google: "notranslate" },
};

export const viewport: Viewport = {
  themeColor: [
    { media: "(prefers-color-scheme: dark)", color: "#0d0d0d" },
    { media: "(prefers-color-scheme: light)", color: "#f9f9f7" },
  ],
};

export default async function RootLayout({ children }: { children: ReactNode }) {
  const preferences = await cookies();
  const theme = asTheme(preferences.get(THEME_COOKIE)?.value);
  const locale = asLocale(preferences.get(LOCALE_COOKIE)?.value);
  // The interface speaks Spanish and English itself. A browser translator rewrites the text
  // nodes React put there (Edge and Chrome wrap each one in <font>), so the page no longer
  // matches what the server sent and every later update of that text can fail.
  return (
    <html lang={locale} data-theme={theme} translate="no">
      <body>
        <Providers theme={theme} locale={locale}>
          <AppShell>{children}</AppShell>
        </Providers>
      </body>
    </html>
  );
}
