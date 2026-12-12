// T0028: the ERP's state, a JSON file read on every request (ERP_STATE_FILE, default demo/erp/.erp-state.json).
// A missing file means the seeded start: invoices 01 and 03 booked by hand.
import fs from "node:fs";
import path from "node:path";
import { check, money, type Form, type Invoice } from "./erp";

export type State = { invoices: Invoice[]; just_booked: string | null; log: string[] };

const FILE = process.env.ERP_STATE_FILE || path.join(process.cwd(), ".erp-state.json");
const FIRST_NO = 430; // our booking numbers: INV-2026-00430, 00431, ...

// demo invoices 01 and 03 (demo/make_invoices.py), as the person booked them before the demo
const SEED: Partial<Form>[] = [
  { vendor_id: "V-101", invoice_no: "INV-2026-001", date: "2026-11-03", due: "2026-12-03", description: "Business cards, 500 pcs",
    currency: "EUR", net: "872.50", tax_rate: "19", vat: "165.78", total: "1038.28", method: "SEPA", terms: "Net 30",
    iban: "DE00 2105 0170 0012 3456 78", gl: "6300", attachment: "01-INV-2026-001.pdf" },
  { vendor_id: "V-103", invoice_no: "RE-24817", date: "2026-11-12", due: "2026-11-26", description: "Espresso Bohnen 1 kg",
    currency: "EUR", net: "840.00", tax_rate: "19", vat: "159.60", total: "999.60", method: "SEPA", terms: "Net 14",
    iban: "DE00 2004 1111 0987 6543 21", bic: "NOLADE21KIE", gl: "6640", attachment: "03-RE-24817.pdf" },
];

function save(s: State): void {
  fs.writeFileSync(`${FILE}.tmp`, JSON.stringify(s, null, 1));
  fs.renameSync(`${FILE}.tmp`, FILE);
}

function bookInto(s: State, data: Partial<Record<string, unknown>>): Invoice {
  const inv: Invoice = {
    ...check(data, s.invoices),
    no: `INV-2026-${String(FIRST_NO + s.invoices.length).padStart(5, "0")}`,
    booked_at: Date.now(),
  };
  s.invoices.push(inv);
  s.just_booked = inv.no;
  const att = inv.attachment ? ` · ${inv.attachment} angehängt` : "";
  s.log.unshift(`${inv.no} · ${inv.vendor} · ${money(inv.total, inv.currency)}${att}`);
  return inv;
}

export function reset(seed: boolean): State {
  const s: State = { invoices: [], just_booked: null, log: [] };
  if (seed) SEED.forEach((f) => bookInto(s, f));
  s.just_booked = null;
  s.log = [`Demo zurückgesetzt · ${s.invoices.length} Rechnungen bereits gebucht`];
  save(s);
  return s;
}

export function loadState(): State {
  try {
    const s = JSON.parse(fs.readFileSync(FILE, "utf8"));
    if (Array.isArray(s.invoices)) return { just_booked: null, log: [], ...s };
  } catch {
    // missing or broken: start seeded
  }
  return reset(true);
}

/** Book one invoice, or throw Refused. Node runs this without interruption, so no lock is needed. */
export function book(data: Partial<Record<string, unknown>>): { invoice: Invoice; count: number } {
  const s = loadState();
  const invoice = bookInto(s, data);
  save(s);
  return { invoice, count: s.invoices.length };
}

/** Newest first. */
export const invoices = (s: State = loadState()) => [...s.invoices].reverse();
