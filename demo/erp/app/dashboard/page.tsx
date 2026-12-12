import { money, parseAmount, VENDORS } from "@/lib/erp";
import { loadState } from "@/lib/store";

export const metadata = { title: "Übersicht" };

export default function Dashboard() {
  const s = loadState();
  const eur = s.invoices.filter((i) => i.currency === "EUR").reduce((a, i) => a + (parseAmount(i.total) ?? 0), 0);
  const fx = s.invoices.filter((i) => i.currency !== "EUR").length;
  const hour = new Date().getHours();
  const hello = hour < 11 ? "Guten Morgen" : hour < 18 ? "Guten Tag" : "Guten Abend";
  const stats: [string, string | number][] = [
    ["Gebuchte Rechnungen", s.invoices.length], ["Gebucht in EUR", money(eur)], ["In Fremdwährung", fx], ["Lieferanten", VENDORS.length],
  ];
  return (
    <>
      <div>
        <h1>{hello}, Herr Weber</h1>
        <p className="sub">So stehen die Verbindlichkeiten heute.</p>
      </div>
      <div className="stats">
        {stats.map(([k, v]) => (
          <div key={k} className="card stat"><span className="lbl">{k}</span><div className="v">{v}</div></div>
        ))}
      </div>
      <div className="card act-card">
        <h2 className="h2">Aktivität</h2>
        {s.log.slice(0, 12).map((line, i) => (
          <div key={i} className="act"><span className="dot" />{line}</div>
        ))}
      </div>
    </>
  );
}
