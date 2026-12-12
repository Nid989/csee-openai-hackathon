"use client";

// The New invoice form. It checks live in the browser, but the server decides (POST /api/invoices runs lib/erp check()).
import { useRouter } from "next/navigation";
import { useEffect, useState, type ChangeEvent, type FormEvent } from "react";
import { CURRENCIES, GL_ACCOUNTS, METHODS, money, parseAmount, TAX_RATES, TERM_LABELS, VENDORS, type Form } from "@/lib/erp";

const EMPTY: Form = {
  vendor_id: "", invoice_no: "", date: "", due: "", description: "", currency: "EUR", net: "", tax_rate: "", vat: "",
  total: "", method: "SEPA", terms: "Net 30", customer_no: "", iban: "", bic: "", gl: "6300", attachment: "",
};
type Msg = { kind: "ok" | "warn" | "bad"; text: string; field?: string };

export default function InvoiceForm() {
  const router = useRouter();
  const [f, setF] = useState<Form>(EMPTY);
  const [msg, setMsg] = useState<Msg | null>(null);
  const [busy, setBusy] = useState(false);
  const [ready, setReady] = useState(false); // Book stays off until React runs, so no plain browser submit happens
  useEffect(() => setReady(true), []);

  const set = (k: keyof Form) => (e: ChangeEvent<HTMLInputElement | HTMLSelectElement>) => {
    const value = e.target.value;
    setF((cur) => ({ ...cur, [k]: value }));
    setMsg(null);
  };
  const pickVendor = (e: ChangeEvent<HTMLSelectElement>) => {
    const v = VENDORS.find((x) => x.id === e.target.value);
    setF((cur) => (v ? { ...cur, vendor_id: v.id, iban: v.iban, bic: v.bic, terms: v.terms, currency: v.currency, method: v.method, gl: v.gl } : { ...cur, vendor_id: "" }));
    setMsg(null);
  };
  const pickFile = (name: string) => {
    setF((cur) => ({ ...cur, attachment: name }));
    setMsg(null);
  };

  const vendor = VENDORS.find((v) => v.id === f.vendor_id);
  const twins = vendor ? VENDORS.filter((v) => v.name === vendor.name).length : 0;
  const ibanNote = f.method === "ACH" ? "(bei ACH nicht nötig)" : vendor?.iban ? "(aus dem Lieferantenstamm · mit der Rechnung abgleichen)" : "";
  const n = parseAmount(f.net), t = parseAmount(f.vat), g = parseAmount(f.total), r = f.tax_rate === "" ? null : Number(f.tax_rate);
  const checks: [string, string][] = [];
  if (n !== null && t !== null && g !== null)
    checks.push(n + t === g ? ["ok", "Netto + Steuer ergibt den Gesamtbetrag"] : ["no", `Netto + Steuer ergibt ${money(n + t, f.currency)}, nicht ${money(g, f.currency)}`]);
  if (n !== null && t !== null && r !== null)
    checks.push(Math.abs((n * r) / 100 - t) < 2 ? ["ok", `${r} % vom Netto entsprechen dem Steuerbetrag`] : ["no", `${r} % vom Netto wären ${money((n * r) / 100, f.currency)}`]);

  async function submit(e: FormEvent) {
    e.preventDefault();
    if (busy) return;
    setBusy(true);
    try {
      const res = await fetch("/api/invoices", { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(f) });
      const j = await res.json();
      if (j.ok) {
        setMsg({ kind: "ok", text: j.message });
        router.refresh(); // the menu's invoice count
      } else {
        setMsg({ kind: j.kind ?? "bad", text: j.error, field: j.field });
        document.getElementById(ID[j.field as keyof Form] ?? "")?.focus();
      }
    } catch {
      setMsg({ kind: "bad", text: "Das ERP ist nicht erreichbar. Es wurde nichts gebucht." });
    } finally {
      setBusy(false);
    }
  }

  const cls = (k: keyof Form, extra = "") => `in${extra}${msg?.field === k ? " err" : ""}`;
  const input = (k: keyof Form, placeholder = "", extra: Record<string, string> = {}, more = "") => (
    <input id={ID[k]} data-testid={ID[k]} name={k} className={cls(k, more)} placeholder={placeholder} autoComplete="off"
      value={f[k]} onChange={set(k)} {...extra} />
  );
  const select = (k: keyof Form, options: [string, string][]) => (
    <select id={ID[k]} data-testid={ID[k]} name={k} className={cls(k)} value={f[k]} onChange={set(k)}>
      {options.map(([v, label]) => <option key={v} value={v}>{label}</option>)}
    </select>
  );
  const dec = { inputMode: "decimal" };

  return (
    <form className="card" aria-label="Rechnungsdaten" method="post" onSubmit={submit} noValidate>
      <div className="sec">
        <h2>Rechnung</h2>
        <div>
          <label className="lbl" htmlFor="erp-vendor">Lieferant</label>
          <select id="erp-vendor" data-testid="erp-vendor" name="vendor_id" className={cls("vendor_id")} value={f.vendor_id} onChange={pickVendor}>
            <option value="">Lieferant auswählen…</option>
            {VENDORS.map((v) => <option key={v.id} value={v.id} data-testid={`erp-vendor-option-${v.id}`}>{v.name}</option>)}
          </select>
          {twins > 1 && vendor && (
            <p className="hint">Zwei Lieferanten heißen {vendor.name}. Vergleichen Sie die IBAN auf der Rechnung mit der unten angezeigten.</p>
          )}
        </div>
        <div className="g g3">
          <div><label className="lbl" htmlFor="erp-invoice-no">Rechnungsnr. des Lieferanten</label>{input("invoice_no", "NL-2026-0458")}</div>
          <div><label className="lbl" htmlFor="erp-date">Rechnungsdatum</label>{input("date", "", { type: "date" })}</div>
          <div><label className="lbl" htmlFor="erp-due">Fälligkeitsdatum</label>{input("due", "", { type: "date" })}</div>
        </div>
        <div><label className="lbl" htmlFor="erp-description">Beschreibung</label>{input("description", "LED-Panels und Montage")}</div>
      </div>

      <div className="sec">
        <h2>Beträge</h2>
        <div className="g g4">
          <div><label className="lbl" htmlFor="erp-currency">Währung</label>{select("currency", Object.entries(CURRENCIES).map(([c, s]) => [c, `${c} ${s}`]))}</div>
          <div><label className="lbl" htmlFor="erp-net">Nettobetrag</label>{input("net", "0,00", dec)}</div>
          <div><label className="lbl" htmlFor="erp-tax-rate">Steuersatz</label>{select("tax_rate", [["", "Auswählen…"], ...TAX_RATES.map((x): [string, string] => [String(x), `${x} %`])])}</div>
          <div><label className="lbl" htmlFor="erp-vat">Steuerbetrag</label>{input("vat", "0,00", dec)}</div>
        </div>
        <div><label className="lbl" htmlFor="erp-total">Gesamtbetrag (brutto)</label>{input("total", "0,00", dec, " total-in")}</div>
        {checks.length > 0 && <div className="checks">{checks.map(([c, text]) => <p key={text} className={c}>{text}</p>)}</div>}
      </div>

      <div className="sec">
        <h2>Zahlung</h2>
        <div className="g g3">
          <div><label className="lbl" htmlFor="erp-method">Zahlungsart</label>{select("method", Object.entries(METHODS))}</div>
          <div><label className="lbl" htmlFor="erp-terms">Zahlungsbedingungen</label>{select("terms", Object.entries(TERM_LABELS))}</div>
          <div><label className="lbl" htmlFor="erp-customer-no">Unsere Kundennr. <small>(optional)</small></label>{input("customer_no", "K-1042")}</div>
        </div>
        <div className="g g2">
          <div><label className="lbl" htmlFor="erp-iban">IBAN <small>{ibanNote}</small></label>{input("iban", "DE00 0000 0000 0000 0000 00", {}, " mono")}</div>
          <div><label className="lbl" htmlFor="erp-bic">BIC <small>(optional)</small></label>{input("bic", "NOLADE21KIE", {}, " mono")}</div>
        </div>
      </div>

      <div className="sec">
        <h2>Buchung</h2>
        <div><label className="lbl" htmlFor="erp-gl">Sachkonto</label>{select("gl", Object.entries(GL_ACCOUNTS).map(([k, v]) => [k, `${k} · ${v}`]))}</div>
        <div>
          <span className="lbl">Anhang</span>
          {f.attachment ? (
            <div className="file">
              <span className="tag">PDF</span>
              <span className="file-name" data-testid="erp-attach-name">{f.attachment}</span>
              <button type="button" className="btn sm" onClick={() => pickFile("")}>Entfernen</button>
            </div>
          ) : (
            <label htmlFor="erp-attach" className="drop" onDragOver={(e) => e.preventDefault()}
              onDrop={(e) => { e.preventDefault(); const x = e.dataTransfer.files[0]; if (x) pickFile(x.name); }}>
              Rechnungs-PDF hierher ziehen oder <u>auswählen</u>
            </label>
          )}
          <input id="erp-attach" data-testid="erp-attach" type="file" accept="application/pdf" className="attach-input"
            onChange={(e) => { const x = e.target.files?.[0]; if (x) pickFile(x.name); e.target.value = ""; }} />
        </div>
      </div>

      {msg && (
        <div role="status" className={`msg ${msg.kind}`} data-testid={msg.kind === "ok" ? "erp-booked" : "erp-error"}>{msg.text}</div>
      )}
      <div className="foot">
        <button type="button" className="btn" data-testid="erp-clear" onClick={() => { setF(EMPTY); setMsg(null); }}>Leeren</button>
        <button type="submit" className="btn pri" data-testid="erp-book" disabled={busy || !ready}>Rechnung buchen</button>
      </div>
    </form>
  );
}

const ID: Record<keyof Form, string> = {
  vendor_id: "erp-vendor", invoice_no: "erp-invoice-no", date: "erp-date", due: "erp-due", description: "erp-description",
  currency: "erp-currency", net: "erp-net", tax_rate: "erp-tax-rate", vat: "erp-vat", total: "erp-total", method: "erp-method",
  terms: "erp-terms", customer_no: "erp-customer-no", iban: "erp-iban", bic: "erp-bic", gl: "erp-gl", attachment: "erp-attach",
};
