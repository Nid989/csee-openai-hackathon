import { money, parseAmount } from "@/lib/erp";
import { invoices, loadState } from "@/lib/store";

export const metadata = { title: "Rechnungen" };

export default function Invoices() {
  const s = loadState();
  const rows = invoices(s);
  const eur = rows.filter((r) => r.currency === "EUR").reduce((a, r) => a + (parseAmount(r.total) ?? 0), 0);
  return (
    <>
      <div>
        <h1>Eingangsrechnungen</h1>
        <p className="sub">{rows.length} gebucht · {money(eur)} in diesem Quartal</p>
      </div>
      <div className="card scroll">
        <div className="card-head">
          <h2 className="h2">Gebuchte Rechnungen</h2>
          <span className="muted">Neueste zuerst</span>
        </div>
        <div className="row hd">
          <span>Nummer</span><span>Rechnungsnr.</span><span>Lieferant</span><span className="num">Gesamtbetrag</span><span>Status</span>
        </div>
        {rows.length === 0 && (
          <div className="row" style={{ display: "block" }} data-testid="erp-no-invoices">
            <span className="muted">Noch keine Rechnungen gebucht.</span>
          </div>
        )}
        {rows.map((r) => {
          const fresh = r.no === s.just_booked;
          return (
            <div key={r.no} className={`row${fresh ? " fresh" : ""}`} data-testid="erp-invoice-row" data-invoice-no={r.invoice_no}>
              <span className="strong">{r.no}</span>
              <span className="muted">{r.invoice_no}</span>
              <span>{r.vendor}</span>
              <span className="num">{money(r.total, r.currency)}</span>
              <span><span className={`pill${fresh ? " new" : ""}`}>{fresh ? "Gerade gebucht" : "Gebucht"}</span></span>
            </div>
          );
        })}
      </div>
    </>
  );
}
