import { reset } from "@/lib/store";

export const dynamic = "force-dynamic";

// POST /__reset (rewritten here): empty; ?seed=1: invoices 01 and 03 already booked by hand
export function POST(req: Request) {
  const seed = new URL(req.url).searchParams.get("seed") === "1";
  return Response.json({ ok: true, invoices: reset(seed).invoices.length });
}
