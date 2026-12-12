import Link from "next/link";
import InvoiceForm from "./form";

export const metadata = { title: "Neue Rechnung" };

export default function NewInvoice() {
  return (
    <>
      <div className="head">
        <div>
          <h1>Neue Eingangsrechnung</h1>
          <p className="sub">Erfassen Sie die Lieferantenrechnung und hängen Sie das PDF an.</p>
        </div>
        <Link className="btn" href="/invoices" data-testid="erp-cancel">Abbrechen</Link>
      </div>
      <InvoiceForm />
    </>
  );
}
