import { money, Refused } from "@/lib/erp";
import { book, invoices } from "@/lib/store";

export const dynamic = "force-dynamic";

// GET /api/invoices -> {"invoices": [invoice, ...]} newest first
export function GET() {
  return Response.json({ invoices: invoices() });
}

// POST /api/invoices -> 200 {ok, invoice, message, count} | 409/422 {ok: false, kind, field, error}
export async function POST(req: Request) {
  let data: unknown;
  try {
    data = await req.json();
  } catch {
    data = null;
  }
  if (!data || typeof data !== "object" || Array.isArray(data)) {
    return Response.json({ ok: false, kind: "bad", field: "", error: "bad json" }, { status: 400 });
  }
  try {
    const { invoice, count } = book(data as Record<string, unknown>);
    const message = `Gebucht als ${invoice.no} · ${money(invoice.total, invoice.currency)} an ${invoice.vendor}.`;
    return Response.json({ ok: true, invoice, message, count });
  } catch (e) {
    if (e instanceof Refused) {
      return Response.json({ ok: false, kind: e.kind, field: e.field, error: e.message }, { status: e.status });
    }
    throw e;
  }
}
