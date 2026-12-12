"use client";

import Link from "next/link";
import { usePathname } from "next/navigation";

const CRUMBS: Record<string, string> = {
  "/dashboard": "Übersicht", "/invoices": "Rechnungen", "/invoices/new": "Neue Rechnung", "/vendors": "Lieferanten",
};

export function Nav({ count, vendors }: { count: number; vendors: number }) {
  const path = usePathname();
  const items: [string, string, string | number][] = [
    ["dashboard", "Übersicht", ""], ["invoices", "Rechnungen", count], ["vendors", "Lieferanten", vendors],
  ];
  return (
    <nav className="side" aria-label="Main">
      <div className="brand">
        <div className="logo">A</div>
        <div>
          <div className="brand-name">ACME</div>
          <div className="muted small">Finanzen</div>
        </div>
      </div>
      {items.map(([k, label, badge]) => (
        <Link key={k} href={`/${k}`} data-testid={`nav-${k}`} className={`nav${path.startsWith(`/${k}`) ? " on" : ""}`}>
          {label}
          <span className="badge" data-testid={k === "invoices" ? "nav-invoices-count" : undefined}>{badge}</span>
        </Link>
      ))}
      <div className="me">
        <div className="avatar">KW</div>
        <div>Klaus Weber<div className="muted small">Kreditorenbuchhaltung</div></div>
      </div>
    </nav>
  );
}

export function Header() {
  const path = usePathname();
  return (
    <header className="top">
      <div className="crumb">
        Kreditoren <span style={{ margin: "0 6px" }}>/</span> <b>{CRUMBS[path] ?? "Rechnungen"}</b>
      </div>
      <Link className="btn pri" href="/invoices/new" data-testid="erp-new">+ Neue Rechnung</Link>
    </header>
  );
}
