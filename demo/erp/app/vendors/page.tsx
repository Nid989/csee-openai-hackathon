import { TERM_LABELS, VENDORS } from "@/lib/erp";

export const metadata = { title: "Lieferanten" };

export default function Vendors() {
  return (
    <>
      <h1>Lieferanten</h1>
      <div className="card scroll">
        <div className="row vend hd" style={{ borderTop: 0 }}>
          <span>ID</span><span>Lieferant</span><span>IBAN</span><span>Zahlungsziel</span><span>Währung</span>
        </div>
        {VENDORS.map((v) => (
          <div key={v.id} className="row vend" data-testid={`erp-vendor-row-${v.id}`}>
            <span className="muted">{v.id}</span>
            <span className="strong">{v.name}</span>
            <span className="mono">{v.iban || "keine (ACH)"}</span>
            <span>{TERM_LABELS[v.terms]}</span>
            <span>{v.currency}</span>
          </div>
        ))}
      </div>
    </>
  );
}
