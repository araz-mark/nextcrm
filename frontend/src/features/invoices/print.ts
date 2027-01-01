import { formatInvoiceMoney } from '@/features/invoices/helpers'
import type { PrintableInvoice } from '@/features/invoices/helpers'

/**
 * Print / Save-as-PDF for invoices.
 *
 * Renders a standalone white-paper A4 document (tenant logo behind the content
 * as a 20% watermark, footer pinned to the page bottom) into a hidden iframe
 * and opens the browser print dialog, where the user can print or pick
 * "Save as PDF". `print-color-adjust: exact` keeps the light paper and the
 * watermark when printing or exporting.
 */

const PRINT_FRAME_ID = 'invoice-print-frame'

function escapeHtml(value: string | null | undefined): string {
  return (value ?? '')
    .replace(/&/g, '&amp;')
    .replace(/</g, '&lt;')
    .replace(/>/g, '&gt;')
    .replace(/"/g, '&quot;')
    .replace(/'/g, '&#39;')
}

function formatQuantity(value: number): string {
  if (!Number.isFinite(value)) {
    return '0'
  }
  return Number.isInteger(value) ? String(value) : String(Number(value.toFixed(2)))
}

function companyInitials(name: string): string {
  const parts = name.trim().split(/\s+/).filter(Boolean)
  if (parts.length === 0) {
    return 'IN'
  }
  const first = parts[0]?.charAt(0) ?? ''
  const last = parts.length > 1 ? (parts[parts.length - 1]?.charAt(0) ?? '') : ''
  return `${first}${last}`.toUpperCase()
}

export function resolveLogoUrl(url: string | null): string | null {
  if (!url) {
    return null
  }
  if (/^(https?:|data:)/i.test(url)) {
    return url
  }
  if (url.startsWith('//')) {
    return `${window.location.protocol}${url}`
  }
  try {
    return new URL(url, window.location.origin).toString()
  } catch {
    return url
  }
}

/** Builds the standalone HTML document printed for an invoice. */
export function buildInvoicePrintHtml(data: PrintableInvoice): string {
  const { company } = data
  const money = (value: number) => escapeHtml(formatInvoiceMoney(value, data.currency))
  const logoUrl = resolveLogoUrl(company.logoUrl)

  const companyLines = [company.address, company.email, company.phone, company.website]
    .filter((line): line is string => Boolean(line && line.trim() !== ''))
    .map((line) => escapeHtml(line))
    .join('<br />')

  const logoMarkup = logoUrl
    ? `<img class="logo" src="${escapeHtml(logoUrl)}" alt="" />`
    : `<div class="logo logo-fallback">${escapeHtml(companyInitials(company.name))}</div>`

  const watermarkMarkup = logoUrl
    ? `<div class="watermark"><img src="${escapeHtml(logoUrl)}" alt="" /></div>`
    : `<div class="watermark"><span class="watermark-monogram">${escapeHtml(companyInitials(company.name))}</span></div>`

  const customerLines = [data.customerEmail, data.customerPhone, data.customerAddress]
    .filter((line): line is string => Boolean(line && line.trim() !== ''))
    .map((line) => escapeHtml(line))
    .join('<br />')

  const itemRows =
    data.items.length > 0
      ? data.items
          .map(
            (item, index) => `
              <tr>
                <td class="index">${index + 1}</td>
                <td class="description">${escapeHtml(item.description)}</td>
                <td class="num">${escapeHtml(formatQuantity(item.quantity))}</td>
                <td class="num">${money(item.unitPrice)}</td>
                <td class="num strong">${money(item.amount)}</td>
              </tr>`,
          )
          .join('')
      : `<tr><td colspan="5" class="empty">No line items.</td></tr>`

  const dueDateRow = data.dueDate
    ? `<tr><th>Due date</th><td>${escapeHtml(data.dueDate)}</td></tr>`
    : ''

  const notesSection = data.notes
    ? `<section class="notes">
         <div class="label">Notes</div>
         <div class="notes-body">${escapeHtml(data.notes)}</div>
       </section>`
    : ''

  return `<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="utf-8" />
<title>${escapeHtml(data.invoiceNumber)} — Invoice</title>
<style>
  @page { size: A4; margin: 12mm; }
  * { box-sizing: border-box; }
  html { -webkit-print-color-adjust: exact; print-color-adjust: exact; }
  body {
    margin: 0;
    padding: 24px;
    background: #f4f3ef;
    color: #111111;
    font-family: 'Inter Variable', Inter, system-ui, -apple-system, 'Segoe UI', Roboto, sans-serif;
    font-size: 13px;
    line-height: 1.5;
    -webkit-print-color-adjust: exact;
    print-color-adjust: exact;
  }
  .sheet {
    position: relative;
    display: flex;
    flex-direction: column;
    max-width: 820px;
    min-height: 266mm;
    margin: 0 auto;
    background: #ffffff;
    border: 1px solid #ddd9d0;
    border-radius: 16px;
    padding: 36px 40px 28px;
    overflow: hidden;
  }
  .sheet > *:not(.watermark) { position: relative; }
  .watermark {
    position: absolute;
    inset: 0;
    display: flex;
    align-items: center;
    justify-content: center;
    pointer-events: none;
    z-index: 0;
  }
  .watermark img {
    width: 55%;
    max-width: 420px;
    max-height: 60%;
    object-fit: contain;
    opacity: 0.2;
  }
  .watermark-monogram {
    font-weight: 700;
    font-size: 190px;
    line-height: 1;
    letter-spacing: 0.04em;
    color: #eceae4;
  }
  header {
    display: flex;
    justify-content: space-between;
    align-items: flex-start;
    gap: 24px;
    padding-bottom: 22px;
    border-bottom: 1px solid #ddd9d0;
  }
  .company { display: flex; align-items: flex-start; gap: 14px; min-width: 0; }
  .logo {
    width: 56px; height: 56px; border-radius: 12px; object-fit: contain;
    background: #f6f5f1; padding: 6px; flex-shrink: 0;
  }
  .logo-fallback {
    background: #ffd400; color: #0d0d0d; display: flex; align-items: center;
    justify-content: center; font-weight: 700; font-size: 18px; letter-spacing: 0.04em;
    padding: 0;
  }
  .company-name { font-size: 19px; font-weight: 700; letter-spacing: -0.01em; line-height: 1.3; }
  .company-lines { margin-top: 5px; color: #787f8c; font-size: 12px; line-height: 1.7; }
  .title-block { text-align: right; flex-shrink: 0; }
  .title { font-size: 26px; font-weight: 700; letter-spacing: 0.16em; line-height: 1; }
  .number {
    margin-top: 10px; font-family: ui-monospace, SFMono-Regular, Menlo, Consolas, monospace;
    font-size: 13px; letter-spacing: 0.08em; color: #7a5f00;
  }
  .parties { display: flex; justify-content: space-between; gap: 32px; margin-top: 26px; }
  .label {
    font-size: 10px; font-weight: 600; letter-spacing: 0.16em; text-transform: uppercase;
    color: #787f8c; margin-bottom: 8px;
  }
  .billed-to { flex: 1 1 auto; min-width: 0; }
  .customer-name { font-size: 16px; font-weight: 600; line-height: 1.35; }
  .customer-lines { margin-top: 6px; color: #3e444e; font-size: 12.5px; line-height: 1.65; }
  .meta { flex: 0 0 220px; }
  .meta table { width: 100%; border-collapse: collapse; }
  .meta th {
    text-align: left; font-weight: 400; font-size: 12px; color: #787f8c;
    padding: 3px 0;
  }
  .meta td { text-align: right; font-weight: 600; font-size: 12.5px; padding: 3px 0; }
  .items { width: 100%; border-collapse: collapse; margin-top: 28px; }
  .items thead th {
    font-size: 10px; font-weight: 600; letter-spacing: 0.14em; text-transform: uppercase;
    color: #787f8c; text-align: left; padding: 10px 8px; border-bottom: 1px solid #ddd9d0;
  }
  .items tbody td { padding: 12px 8px; border-bottom: 1px solid #e8e6df; vertical-align: top; }
  .items tbody tr:last-child td { border-bottom: none; }
  .items .index { width: 28px; color: #787f8c; font-size: 12px; }
  .items .description { font-weight: 500; }
  .items .num { text-align: right; white-space: nowrap; font-variant-numeric: tabular-nums; }
  .items .strong { font-weight: 600; }
  .items .empty { text-align: center; color: #787f8c; padding: 24px 8px; }
  .totals { margin-top: 18px; margin-left: auto; width: 320px; }
  .totals-row {
    display: flex; justify-content: space-between; align-items: baseline;
    gap: 16px; padding: 5px 0; color: #3e444e; font-size: 13px;
  }
  .totals-row .amount { color: #111111; font-weight: 600; font-variant-numeric: tabular-nums; }
  .grand {
    display: flex; justify-content: space-between; align-items: baseline; gap: 16px;
    margin-top: 10px; padding-top: 12px; border-top: 1px solid #ddd9d0;
  }
  .grand .label { margin: 0; }
  .grand .value {
    font-size: 21px; font-weight: 700; color: #7a5f00; font-variant-numeric: tabular-nums;
  }
  .notes {
    margin-top: 30px; padding-top: 18px; border-top: 1px solid #e2dfd7;
  }
  .notes-body { color: #3e444e; font-size: 12.5px; line-height: 1.7; white-space: pre-line; }
  .footer {
    margin-top: auto;
    padding-top: 14px;
    border-top: 1px solid #ddd9d0;
    display: grid;
    grid-template-columns: 1fr auto 1fr;
    align-items: center;
    gap: 12px;
    color: #787f8c;
    font-size: 11px;
    letter-spacing: 0.04em;
  }
  .footer-thanks { text-align: center; }
  .footer-page { text-align: right; }
  @media print {
    body { padding: 0; background: #ffffff; }
    .sheet {
      max-width: none;
      border: none;
      border-radius: 0;
      padding: 0 0 6mm;
    }
  }
</style>
</head>
<body>
  <div class="sheet">
    ${watermarkMarkup}
    <header>
      <div class="company">
        ${logoMarkup}
        <div>
          <div class="company-name">${escapeHtml(company.name)}</div>
          ${companyLines ? `<div class="company-lines">${companyLines}</div>` : ''}
        </div>
      </div>
      <div class="title-block">
        <div class="title">INVOICE</div>
        <div class="number">${escapeHtml(data.invoiceNumber)}</div>
      </div>
    </header>
    <div class="parties">
      <div class="billed-to">
        <div class="label">Billed To</div>
        <div class="customer-name">${escapeHtml(data.customerName)}</div>
        ${customerLines ? `<div class="customer-lines">${customerLines}</div>` : ''}
      </div>
      <div class="meta">
        <table>
          <tr><th>Invoice #</th><td>${escapeHtml(data.invoiceNumber)}</td></tr>
          <tr><th>Date</th><td>${escapeHtml(data.issueDate)}</td></tr>
          ${dueDateRow}
          <tr><th>Currency</th><td>${escapeHtml(data.currency)}</td></tr>
        </table>
      </div>
    </div>
    <table class="items">
      <thead>
        <tr>
          <th>#</th>
          <th>Description</th>
          <th class="num">Qty</th>
          <th class="num">Unit Price</th>
          <th class="num">Amount</th>
        </tr>
      </thead>
      <tbody>${itemRows}</tbody>
    </table>
    <div class="totals">
      <div class="totals-row"><span>Subtotal</span><span class="amount">${money(data.subtotal)}</span></div>
      <div class="totals-row"><span>Discount (${escapeHtml(formatQuantity(data.discountPercent))}%)</span><span class="amount">&#8722;${money(data.discountAmount)}</span></div>
      <div class="totals-row"><span>GST (${escapeHtml(formatQuantity(data.taxPercent))}%)</span><span class="amount">+${money(data.taxAmount)}</span></div>
      <div class="grand"><span class="label">Total</span><span class="value">${money(data.total)}</span></div>
    </div>
    ${notesSection}
    <footer class="footer">
      <span class="footer-number">${escapeHtml(data.invoiceNumber)}</span>
      <span class="footer-thanks">Thank you for your business.</span>
      <span class="footer-page"></span>
    </footer>
  </div>
</body>
</html>`
}

/** Opens the browser print dialog with the invoice document (print or save as PDF). */
export function printInvoice(data: PrintableInvoice): void {
  const existing = document.getElementById(PRINT_FRAME_ID)
  if (existing) {
    existing.remove()
  }

  const iframe = document.createElement('iframe')
  iframe.id = PRINT_FRAME_ID
  iframe.setAttribute('aria-hidden', 'true')
  iframe.style.position = 'fixed'
  iframe.style.right = '0'
  iframe.style.bottom = '0'
  iframe.style.width = '0'
  iframe.style.height = '0'
  iframe.style.border = '0'
  document.body.appendChild(iframe)

  const doc = iframe.contentDocument
  const win = iframe.contentWindow
  if (!doc || !win) {
    iframe.remove()
    return
  }

  doc.open()
  doc.write(buildInvoicePrintHtml(data))
  doc.close()

  let printed = false
  const trigger = () => {
    if (printed) {
      return
    }
    printed = true
    try {
      win.focus()
      win.print()
    } finally {
      window.setTimeout(() => iframe.remove(), 1000)
    }
  }

  const images = Array.from(doc.images)
  const pending = images.filter((image) => !image.complete)
  if (pending.length === 0) {
    window.setTimeout(trigger, 180)
    return
  }

  let remaining = pending.length
  const onSettled = () => {
    remaining -= 1
    if (remaining <= 0) {
      window.setTimeout(trigger, 120)
    }
  }
  pending.forEach((image) => {
    image.addEventListener('load', onSettled, { once: true })
    image.addEventListener('error', onSettled, { once: true })
  })
  // Safety net: never leave the dialog unopened if an image event is missed.
  window.setTimeout(trigger, 3000)
}
