// T0028: vendors, the booking rules and German formatting. Shared by the server (API) and the form.

export type Vendor = {
  id: string; name: string; iban: string; bic: string; terms: string; currency: string; method: string; gl: string;
};

// the two "Nordlicht GmbH" differ only by IBAN: invoice 04 is V-104's
export const VENDORS: Vendor[] = [
  { id: "V-101", name: "Hafenblick Druck GmbH", iban: "DE00 2105 0170 0012 3456 78", bic: "", terms: "Net 30", currency: "EUR", method: "SEPA", gl: "6300" },
  { id: "V-102", name: "Bluebird Web Studio LLC", iban: "", bic: "", terms: "Net 30", currency: "USD", method: "ACH", gl: "6800" },
  { id: "V-103", name: "Kaffeerösterei Hansen KG", iban: "DE00 2004 1111 0987 6543 21", bic: "NOLADE21KIE", terms: "Net 14", currency: "EUR", method: "SEPA", gl: "6640" },
  { id: "V-104", name: "Nordlicht GmbH", iban: "DE00 1001 0010 0555 0001 11", bic: "", terms: "Net 30", currency: "EUR", method: "SEPA", gl: "0490" },
  { id: "V-105", name: "Nordlicht GmbH", iban: "DE00 3704 0044 0532 0130 00", bic: "", terms: "Net 30", currency: "EUR", method: "SEPA", gl: "0490" },
  { id: "V-106", name: "Thistle & Finch Ltd", iban: "GB00 NWBK 6016 1331 9268 19", bic: "", terms: "Net 30", currency: "GBP", method: "SWIFT", gl: "6600" },
  { id: "V-107", name: "Atelier Lumière SARL", iban: "FR00 3000 6000 0112 3456 7890 189", bic: "AGRIFRPP", terms: "Net 30", currency: "EUR", method: "SEPA", gl: "6600" },
];

export const CURRENCIES: Record<string, string> = { EUR: "€", USD: "$", GBP: "£" };
export const TAX_RATES = [0, 7, 8, 19, 20];
export const METHODS: Record<string, string> = { SEPA: "SEPA-Überweisung", SWIFT: "Auslandsüberweisung", ACH: "ACH (USA)" };
// values in the API stay English; the page shows the German label
export const TERM_LABELS: Record<string, string> = { "Net 14": "14 Tage netto", "Net 30": "30 Tage netto", "Due on receipt": "Sofort fällig" };
export const GL_ACCOUNTS: Record<string, string> = {
  "6300": "Bürobedarf", "6600": "Marketing und Design", "6640": "Bewirtung und Catering",
  "6800": "IT- und Webdienste", "0490": "Betriebs- und Geschäftsausstattung",
};

// POST /api/invoices fields (all strings); amounts may be "1.234,50 €" or "1,234.50"
export const FIELDS = [
  "vendor_id", "invoice_no", "date", "due", "description", "currency", "net", "tax_rate", "vat",
  "total", "method", "terms", "customer_no", "iban", "bic", "gl", "attachment",
] as const;
export type Field = (typeof FIELDS)[number];
export type Form = Record<Field, string>;

export type Invoice = {
  no: string; invoice_no: string; vendor_id: string; vendor: string; date: string; due: string;
  description: string; currency: string; net: string; tax_rate: number; vat: string; total: string;
  method: string; terms: string; customer_no: string; iban: string; bic: string; gl: string;
  attachment: string; booked_at: number;
};

/** A booking the ERP does not accept. kind "warn": something is missing; "bad": it is wrong. */
export class Refused extends Error {
  kind: "warn" | "bad";
  field: string;
  status: number;
  constructor(kind: "warn" | "bad", field: string, error: string, status = 422) {
    super(error);
    this.kind = kind;
    this.field = field;
    this.status = status;
  }
}

/** '1.234,50 €' / '€ 1,234.50' / '1234.5' -> cents; empty or unreadable -> null. */
export function parseAmount(s: unknown): number | null {
  let t = String(s ?? "").replace(/[€$£\s  ]/g, "");
  if (!t) return null;
  t = /,\d{1,2}$/.test(t) ? t.replace(/\./g, "").replace(",", ".") : t.replace(/,/g, "");
  if (!/^-?\d+(\.\d+)?$/.test(t)) return null;
  return Math.round(Number(t) * 100);
}

/** cents -> "1038.28", the API's amount format */
export const decimal = (c: number) => (c < 0 ? "-" : "") + `${Math.floor(Math.abs(c) / 100)}.${String(Math.abs(c) % 100).padStart(2, "0")}`;

/** "1038.28" or cents -> "1.038,28 €" */
export function money(amount: string | number | null | undefined, cur = "EUR"): string {
  if (amount === null || amount === undefined || amount === "") return "—";
  const c = typeof amount === "number" ? Math.round(amount) : parseAmount(amount);
  if (c === null) return "—";
  const [whole, frac] = decimal(c).replace("-", "").split(".");
  const grouped = whole.replace(/\B(?=(\d{3})+(?!\d))/g, ".");
  return `${c < 0 ? "-" : ""}${grouped},${frac} ${CURRENCIES[cur] ?? ""}`.trim();
}

/** ISO from the date picker; 14.11.2026 and 14/11/2026 are accepted too. */
export function parseDate(s: unknown): string | null {
  const t = String(s ?? "").trim();
  let m = /^(\d{4})-(\d{2})-(\d{2})$/.exec(t);
  let y: number, mo: number, d: number;
  if (m) [y, mo, d] = [Number(m[1]), Number(m[2]), Number(m[3])];
  else if ((m = /^(\d{1,2})[./](\d{1,2})[./](\d{4})$/.exec(t))) [d, mo, y] = [Number(m[1]), Number(m[2]), Number(m[3])];
  else return null;
  const dt = new Date(Date.UTC(y, mo - 1, d));
  if (dt.getUTCFullYear() !== y || dt.getUTCMonth() !== mo - 1 || dt.getUTCDate() !== d) return null;
  return dt.toISOString().slice(0, 10);
}

export const ibanKey = (s: unknown) => String(s ?? "").replace(/\s/g, "").toUpperCase();

/** The form's rules, in the form's order. Returns the clean invoice fields or throws Refused. */
export function check(data: Partial<Record<string, unknown>>, booked: Invoice[]): Omit<Invoice, "no" | "booked_at"> {
  const g = Object.fromEntries(FIELDS.map((k) => [k, String(data[k] ?? "").trim()])) as Form;
  const v = VENDORS.find((x) => x.id === g.vendor_id);
  if (!v) throw new Refused("warn", "vendor_id", "Wählen Sie einen Lieferanten aus.");
  if (!g.invoice_no) throw new Refused("warn", "invoice_no", "Geben Sie die Rechnungsnummer des Lieferanten ein.");
  const date = parseDate(g.date), due = parseDate(g.due);
  if (!date) throw new Refused("warn", "date", "Geben Sie das Rechnungsdatum ein.");
  if (!due) throw new Refused("warn", "due", "Geben Sie das Fälligkeitsdatum ein.");
  const currency = g.currency || v.currency;
  if (!Object.hasOwn(CURRENCIES, currency)) throw new Refused("warn", "currency", "Wählen Sie die Währung aus.");
  const net = parseAmount(g.net), vat = parseAmount(g.vat), total = parseAmount(g.total);
  if (net === null) throw new Refused("warn", "net", "Geben Sie den Nettobetrag ein.");
  const rate = g.tax_rate.replace(/%/g, "").trim();
  if (!/^\d+$/.test(rate) || !TAX_RATES.includes(Number(rate))) throw new Refused("warn", "tax_rate", "Wählen Sie den Steuersatz aus.");
  if (vat === null) throw new Refused("warn", "vat", "Geben Sie den Steuerbetrag ein.");
  if (total === null) throw new Refused("bad", "total", "Der Gesamtbetrag fehlt. Rechnungen ohne Gesamtbetrag können nicht gebucht werden.");
  if (net + vat !== total) throw new Refused("bad", "total", "Netto plus Steuer ergibt nicht den Gesamtbetrag.");
  const method = g.method || v.method;
  if (!Object.hasOwn(METHODS, method)) throw new Refused("warn", "method", "Wählen Sie die Zahlungsart aus.");
  if (method !== "ACH" && !g.iban) throw new Refused("warn", "iban", "Geben Sie die IBAN ein oder wählen Sie ACH als Zahlungsart.");
  if (method !== "ACH" && v.iban && ibanKey(g.iban) !== ibanKey(v.iban))
    throw new Refused("warn", "iban", `Diese IBAN passt nicht zu ${v.id}. Prüfen Sie, von welcher ${v.name} die Rechnung stammt.`);
  const terms = g.terms || v.terms;
  if (!Object.hasOwn(TERM_LABELS, terms)) throw new Refused("warn", "terms", "Wählen Sie die Zahlungsbedingungen aus.");
  const gl = g.gl || v.gl;
  if (!Object.hasOwn(GL_ACCOUNTS, gl)) throw new Refused("warn", "gl", "Wählen Sie das Sachkonto aus.");
  if (booked.some((b) => b.invoice_no.toLowerCase() === g.invoice_no.toLowerCase()))
    throw new Refused("bad", "invoice_no", `Rechnung ${g.invoice_no} ist bereits gebucht. Duplikat abgelehnt.`, 409);
  return {
    invoice_no: g.invoice_no, vendor_id: v.id, vendor: v.name, date, due, description: g.description,
    currency, net: decimal(net), tax_rate: Number(rate), vat: decimal(vat), total: decimal(total),
    method, terms, customer_no: g.customer_no, iban: g.iban, bic: g.bic, gl, attachment: g.attachment,
  };
}
