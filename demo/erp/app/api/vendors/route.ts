import { VENDORS } from "@/lib/erp";

// GET /api/vendors -> {"vendors": [{id, name, iban, bic, terms, currency, method, gl}]}
export function GET() {
  return Response.json({ vendors: VENDORS });
}
