import type { Metadata } from "next";
import type { ReactNode } from "react";

import { AppShell } from "../components/app-shell";

import "./globals.css";

export const metadata: Metadata = {
  title: "Issue → PR Engineering Agent",
  description: "Observable, bounded engineering automation",
};

export default function RootLayout({ children }: Readonly<{ children: ReactNode }>) {
  return (
    <html lang="en">
      <body>
        <AppShell>{children}</AppShell>
      </body>
    </html>
  );
}
