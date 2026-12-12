# SOP: Enter supplier invoices into the ERP

Purpose: every supplier invoice in the folder is booked exactly once in the ERP as a new vendor bill, with the values printed on the invoice.

## Where things are
- Invoices: PDF files in Finder, folder {invoices_dir} (window "files"). One PDF = one invoice = one row; name a row by its file, e.g. "03 RE-24817". Ignore files that are not PDFs.
- Open a PDF by double-clicking its name in the "files" window. It opens in Preview (window "pdf"). Close it (cmd+w in "pdf") when that invoice is done.
- ERP "ACME Finanzen" in Chrome (window "browser") at {erp_origin}. "Rechnungen" lists the booked bills; "+ Neue Rechnung" opens the form "Neue Eingangsrechnung".

## Before you start
1. Look at the "browser" window. If a "Neue Eingangsrechnung" form is already partly filled, the human started an invoice and handed it to you:
   - find the invoice it belongs to (the open PDF in "pdf", and the values already in the form: invoice number, supplier, total);
   - keep every field that already equals the PDF; fill only the empty ones; finish a value that was half typed; correct a value that differs from the PDF;
   - book it (steps 4-6 below), then continue with the other invoices.
2. Otherwise start with the first PDF.

## Per invoice
1. Open the PDF and read: supplier, invoice number, invoice date, due date, net amount, tax amount, total, IBAN.
2. If it has no total: do not book; it is "skipped: no total". Go to the next invoice.
3. Open "+ Neue Rechnung" (skip when continuing a handed-over form) and fill, in any order:
   - Lieferant (a dropdown): use `choose` with the supplier name exactly as in the list. The ERP then fills Währung, Zahlungsart, IBAN, BIC and Sachkonto itself; leave those alone.
   - Rechnungsnr. des Lieferanten: as printed.
   - Rechnungsdatum and Fälligkeitsdatum: `type_text` at the field with the date as digits in German order DD.MM.YYYY (e.g. 12.11.2026); the date picker takes the digits.
   - Nettobetrag, Steuerbetrag, Gesamtbetrag (brutto): German format with 2 decimals, no currency sign (1.234,50).
   - Steuersatz (a dropdown): `choose` the rate that fits tax / net, e.g. "19 %".
   - Always give `type_text` the field's x, y so the text lands in that field.
   - Leave Beschreibung, Kundennr., BIC, Sachkonto and Anhang as they are: never click "auswählen" (no attachment).
4. Check before booking: net + tax = total; the IBAN the ERP shows below equals the PDF's IBAN (spaces do not matter; a US invoice may have none).
5. Click "Rechnung buchen" (bottom right; scroll down if needed). Booking cannot be undone.
6. Verify: a green box "Gebucht als …" appears. If the ERP shows a red message, read it, fix that field and book again.

## Exceptions
- No total on the invoice: skip, no question.
- Two suppliers with the same name in the Lieferant list (e.g. "Nordlicht GmbH"): `choose` one, compare the IBAN the ERP shows with the PDF's; if it differs, `choose` the other one. If neither matches, ask_human with both IBANs and the PDF's.
- The ERP says the invoice number is already booked: it is done; never book it twice.
- Net + tax differs from the total: ask_human with the three amounts as printed.

## Finish
Outcomes: booked (you saw "Gebucht als …"), already_booked, skipped (with reason), asked, unverified.
