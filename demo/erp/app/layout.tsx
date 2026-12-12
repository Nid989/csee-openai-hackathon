import type { Metadata } from "next";
import type { ReactNode } from "react";
import { VENDORS } from "@/lib/erp";
import { loadState } from "@/lib/store";
import { Header, Nav } from "./shell";
import "./globals.css";

export const dynamic = "force-dynamic"; // every page reads the state file
export const metadata: Metadata = { title: { template: "%s · ACME Finanzen", default: "ACME Finanzen" } };

export default function RootLayout({ children }: { children: ReactNode }) {
  const count = loadState().invoices.length;
  return (
    <html lang="de">
      <head>
        <link rel="preconnect" href="https://fonts.googleapis.com" />
        <link
          rel="stylesheet"
          href="https://fonts.googleapis.com/css2?family=DM+Sans:opsz,wght@9..40,400;9..40,500;9..40,600;9..40,700&display=swap"
        />
      </head>
      <body>
        <div className="shell">
          <Nav count={count} vendors={VENDORS.length} />
          <div className="main">
            <Header />
            <main className="content">{children}</main>
          </div>
        </div>
      </body>
    </html>
  );
}
