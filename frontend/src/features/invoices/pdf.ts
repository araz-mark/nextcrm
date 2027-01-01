import type { jsPDF as JsPdfDocument } from 'jspdf'
import { companyInitials, formatInvoiceMoney } from '@/features/invoices/helpers'
import type { PrintableInvoice } from '@/features/invoices/helpers'
import { resolveLogoUrl } from '@/features/invoices/print'

/**
 * Client-side PDF export for invoices (jsPDF, dynamically imported).
 *
 * Draws a white-paper A4 invoice (tenant logo stamped behind the content as a
 * 20% watermark, footer pinned to the page bottom) and returns the PDF as a
 * Blob plus its file name (`INV-0001.pdf`). The invoice drawer downloads this
 * blob and, when the invoice belongs to a lead, uploads it to the lead's
 * documents automatically.
 */

type Rgb = [number, number, number]
type PdfDoc = JsPdfDocument

const FONT = 'helvetica'

// White-paper palette: the rendered invoice is a client-facing document, so it
// stays light regardless of the app's dark theme.
const PAPER: Rgb = [255, 255, 255]
const PANEL: Rgb = [246, 245, 241]
const BORDER: Rgb = [221, 218, 210]
const ROW_BORDER: Rgb = [232, 230, 223]
const ACCENT: Rgb = [255, 212, 0]
const ACCENT_INK: Rgb = [122, 95, 0]
const ACCENT_TEXT: Rgb = [13, 13, 13]
const TEXT: Rgb = [17, 17, 17]
const BODY: Rgb = [62, 68, 78]
const MUTED: Rgb = [120, 128, 140]
const WATERMARK_TEXT: Rgb = [236, 234, 228]
const WATERMARK_OPACITY = 0.2
/** Longest edge (mm) of the centered logo watermark. */
const WATERMARK_SIZE = 90

export interface GeneratedInvoicePdf {
  blob: Blob
  fileName: string
  byteSize: number
}

interface LogoAsset {
  dataUrl: string
  format: 'PNG' | 'JPEG'
}

interface WatermarkAsset {
  dataUrl: string
  width: number
  height: number
}

/** Keeps text inside the built-in Helvetica/WinAnsi glyph set. */
function sanitizeText(value: string | null | undefined): string {
  return (value ?? '')
    .replace(/\u00a0/g, ' ')
    .replace(/[\u2013\u2014\u2212]/g, '-')
    .replace(/\u2026/g, '...')
    .replace(/\r\n?/g, '\n')
    .trim()
}

function formatQuantity(value: number): string {
  if (!Number.isFinite(value)) {
    return '0'
  }
  return Number.isInteger(value) ? String(value) : String(Number(value.toFixed(2)))
}

function pdfMoney(value: number, currency: string): string {
  return sanitizeText(formatInvoiceMoney(value, currency)).replace(/\s+/g, ' ')
}

function setFont(
  doc: PdfDoc,
  size: number,
  style: 'normal' | 'bold' = 'normal',
  color: Rgb = TEXT,
): void {
  doc.setFont(FONT, style)
  doc.setFontSize(size)
  doc.setTextColor(color[0], color[1], color[2])
}

/** Wraps text to `width` (mm) using the doc's current font. */
function wrapText(doc: PdfDoc, value: string, width: number): string[] {
  const cleaned = sanitizeText(value)
  if (!cleaned) {
    return []
  }
  return doc.splitTextToSize(cleaned, width) as string[]
}

function fileToDataUrl(blob: Blob): Promise<string | null> {
  return new Promise((resolve) => {
    const reader = new FileReader()
    reader.onload = () => resolve(typeof reader.result === 'string' ? reader.result : null)
    reader.onerror = () => resolve(null)
    reader.readAsDataURL(blob)
  })
}

function loadImageElement(source: string): Promise<HTMLImageElement | null> {
  return new Promise((resolve) => {
    const image = new Image()
    image.onload = () => resolve(image)
    image.onerror = () => resolve(null)
    image.src = source
  })
}

/** Converts other raster formats (e.g. WebP) to PNG through a canvas. */
async function rasterToPngDataUrl(source: string): Promise<string | null> {
  const image = await loadImageElement(source)
  if (!image) {
    return null
  }
  try {
    const canvas = document.createElement('canvas')
    canvas.width = image.naturalWidth || 256
    canvas.height = image.naturalHeight || 256
    const context = canvas.getContext('2d')
    if (!context) {
      return null
    }
    context.drawImage(image, 0, 0)
    return canvas.toDataURL('image/png')
  } catch {
    return null
  }
}

/**
 * Re-draws the tenant logo onto a canvas at 20% alpha so it can be stamped
 * behind the page content as a watermark (jsPDF supports alpha PNGs).
 */
async function loadWatermarkAsset(logo: LogoAsset): Promise<WatermarkAsset | null> {
  const image = await loadImageElement(logo.dataUrl)
  if (!image) {
    return null
  }
  try {
    const naturalWidth = image.naturalWidth || 512
    const naturalHeight = image.naturalHeight || 512
    const scale = Math.min(1, 1024 / Math.max(naturalWidth, naturalHeight))
    const canvas = document.createElement('canvas')
    canvas.width = Math.max(1, Math.round(naturalWidth * scale))
    canvas.height = Math.max(1, Math.round(naturalHeight * scale))
    const context = canvas.getContext('2d')
    if (!context) {
      return null
    }
    context.globalAlpha = WATERMARK_OPACITY
    context.drawImage(image, 0, 0, canvas.width, canvas.height)
    return { dataUrl: canvas.toDataURL('image/png'), width: canvas.width, height: canvas.height }
  } catch {
    return null
  }
}

/** Fetches the tenant logo so it can be embedded; falls back to null (initials). */
async function loadLogoAsset(url: string | null): Promise<LogoAsset | null> {
  const resolved = resolveLogoUrl(url)
  if (!resolved) {
    return null
  }
  try {
    const response = await fetch(resolved)
    if (!response.ok) {
      return null
    }
    const blob = await response.blob()
    const type = blob.type.toLowerCase()
    if (!type.startsWith('image/') || type === 'image/svg+xml') {
      return null
    }
    const dataUrl = await fileToDataUrl(blob)
    if (!dataUrl) {
      return null
    }
    if (type === 'image/png') {
      return { dataUrl, format: 'PNG' }
    }
    if (type === 'image/jpeg' || type === 'image/jpg') {
      return { dataUrl, format: 'JPEG' }
    }
    const png = await rasterToPngDataUrl(dataUrl)
    return png ? { dataUrl: png, format: 'PNG' } : null
  } catch {
    return null
  }
}

/** File name used for downloads and the auto-saved lead document. */
export function invoicePdfFileName(invoiceNumber: string): string {
  const base = sanitizeText(invoiceNumber)
    .replace(/[^A-Za-z0-9._-]+/g, '-')
    .replace(/^[-.]+|[-.]+$/g, '')
  return `${base || 'invoice'}.pdf`
}

/** Triggers a browser download for an in-memory blob. */
export function downloadBlob(blob: Blob, fileName: string): void {
  const url = URL.createObjectURL(blob)
  const link = document.createElement('a')
  link.href = url
  link.download = fileName
  link.rel = 'noopener'
  document.body.appendChild(link)
  link.click()
  link.remove()
  window.setTimeout(() => URL.revokeObjectURL(url), 1000)
}

/** Renders the printable invoice into a dark A4 PDF. */
export async function generateInvoicePdf(data: PrintableInvoice): Promise<GeneratedInvoicePdf> {
  const { jsPDF } = await import('jspdf')
  const doc = new jsPDF({ unit: 'mm', format: 'a4', orientation: 'portrait' })
  const pageW = doc.internal.pageSize.getWidth()
  const pageH = doc.internal.pageSize.getHeight()
  const margin = 12
  const contentRight = pageW - margin
  const contentWidth = pageW - margin * 2
  const pageBottom = pageH - 20

  const logo = await loadLogoAsset(data.company.logoUrl)
  const watermark = logo ? await loadWatermarkAsset(logo) : null

  /** Faint logo stamped centered on the page, behind all other content. */
  const drawWatermark = () => {
    if (watermark) {
      try {
        const ratio = watermark.width / watermark.height
        const width = ratio >= 1 ? WATERMARK_SIZE : WATERMARK_SIZE * ratio
        const height = ratio >= 1 ? WATERMARK_SIZE / ratio : WATERMARK_SIZE
        doc.addImage(
          watermark.dataUrl,
          'PNG',
          (pageW - width) / 2,
          (pageH - height) / 2,
          width,
          height,
        )
        return
      } catch {
        // Fall through to the initials monogram when the image cannot be embedded.
      }
    }
    setFont(doc, 150, 'bold', WATERMARK_TEXT)
    doc.text(companyInitials(data.company.name || 'Invoice'), pageW / 2, pageH / 2 + 22, {
      align: 'center',
    })
  }

  const paintPage = () => {
    doc.setFillColor(PAPER[0], PAPER[1], PAPER[2])
    doc.rect(0, 0, pageW, pageH, 'F')
    drawWatermark()
  }
  const addPage = () => {
    doc.addPage()
    paintPage()
  }
  const strokeLine = (x1: number, y: number, x2: number, color: Rgb, width = 0.25) => {
    doc.setDrawColor(color[0], color[1], color[2])
    doc.setLineWidth(width)
    doc.line(x1, y, x2, y)
  }

  paintPage()

  // --- Header: company identity (left) + INVOICE / number (right) -----------
  const logoSize = 16
  const logoX = margin
  const logoY = margin + 2
  const drawLogoFallback = () => {
    doc.setFillColor(ACCENT[0], ACCENT[1], ACCENT[2])
    doc.roundedRect(logoX, logoY, logoSize, logoSize, 3, 3, 'F')
    setFont(doc, 12, 'bold', ACCENT_TEXT)
    doc.text(
      companyInitials(data.company.name || 'Invoice'),
      logoX + logoSize / 2,
      logoY + logoSize / 2 + 1.4,
      { align: 'center' },
    )
  }
  let logoDrawn = false
  if (logo) {
    try {
      doc.addImage(logo.dataUrl, logo.format, logoX, logoY, logoSize, logoSize)
      logoDrawn = true
    } catch {
      logoDrawn = false
    }
  }
  if (!logoDrawn) {
    drawLogoFallback()
  }

  const companyX = margin + logoSize + 4
  const companyWidth = contentRight - 50 - companyX
  let companyY = logoY + 4
  setFont(doc, 13, 'bold', TEXT)
  const companyNameLines = wrapText(doc, data.company.name || 'Your company', companyWidth).slice(
    0,
    2,
  )
  if (companyNameLines.length > 0) {
    doc.text(companyNameLines, companyX, companyY)
    companyY += 1.2 + companyNameLines.length * 4.6
  }
  const companyLines = [
    data.company.address,
    data.company.email,
    data.company.phone,
    data.company.website,
  ]
    .flatMap((entry) => sanitizeText(entry).split('\n'))
    .map((line) => line.trim())
    .filter(Boolean)
  if (companyLines.length > 0) {
    setFont(doc, 8, 'normal', MUTED)
    for (const line of companyLines.slice(0, 5)) {
      const wrapped = wrapText(doc, line, companyWidth).slice(0, 2)
      doc.text(wrapped, companyX, companyY)
      companyY += wrapped.length * 3.6 + 0.6
    }
  }

  setFont(doc, 19, 'bold', TEXT)
  doc.text('INVOICE', contentRight, logoY + 6.5, { align: 'right' })
  setFont(doc, 9.5, 'bold', ACCENT_INK)
  doc.text(sanitizeText(data.invoiceNumber), contentRight, logoY + 13.5, { align: 'right' })

  const headerBottom = Math.max(logoY + logoSize, companyY, logoY + 15)
  strokeLine(margin, headerBottom, contentRight, BORDER, 0.3)
  let y = headerBottom + 8

  // --- Parties: billed to (left) + meta box (right) -------------------------
  const metaW = 70
  const metaX = contentRight - metaW
  const metaRows: { label: string; value: string; accent?: boolean }[] = [
    { label: 'Invoice #', value: data.invoiceNumber, accent: true },
    { label: 'Date', value: data.issueDate },
  ]
  if (data.dueDate) {
    metaRows.push({ label: 'Due date', value: data.dueDate })
  }
  metaRows.push({ label: 'Currency', value: data.currency })
  const metaRowH = 6
  const metaH = metaRows.length * metaRowH + 4
  const metaTop = y
  doc.setFillColor(PANEL[0], PANEL[1], PANEL[2])
  doc.setDrawColor(BORDER[0], BORDER[1], BORDER[2])
  doc.setLineWidth(0.25)
  doc.roundedRect(metaX, metaTop, metaW, metaH, 2, 2, 'FD')
  metaRows.forEach((row, index) => {
    const baseline = metaTop + 5.2 + metaRowH * index
    setFont(doc, 8, 'normal', MUTED)
    doc.text(row.label, metaX + 4, baseline)
    setFont(doc, 8.5, 'bold', row.accent ? ACCENT_INK : TEXT)
    doc.text(sanitizeText(row.value), metaX + metaW - 4, baseline, { align: 'right' })
  })

  const leftColWidth = metaX - margin - 8
  let partyY = y
  setFont(doc, 7.5, 'bold', MUTED)
  doc.text('BILLED TO', margin, partyY + 3)
  partyY += 7
  setFont(doc, 12, 'bold', TEXT)
  const customerNameLines = wrapText(doc, data.customerName || 'Customer', leftColWidth).slice(0, 3)
  if (customerNameLines.length > 0) {
    doc.text(customerNameLines, margin, partyY + 3)
    partyY += 1.2 + customerNameLines.length * 4.8
  }
  const customerLines = [
    data.customerEmail,
    data.customerPhone,
    ...sanitizeText(data.customerAddress).split('\n'),
  ]
    .map((line) => (line ?? '').trim())
    .filter(Boolean)
  if (customerLines.length > 0) {
    setFont(doc, 8.5, 'normal', BODY)
    partyY += 1
    for (const line of customerLines.slice(0, 7)) {
      const wrapped = wrapText(doc, line, leftColWidth).slice(0, 2)
      doc.text(wrapped, margin, partyY + 3.2)
      partyY += 0.4 + wrapped.length * 4
    }
  }
  y = Math.max(partyY, metaTop + metaH) + 8

  // --- Items table ----------------------------------------------------------
  const colIndex = margin
  const colDesc = margin + 9
  const colQtyRight = margin + 116
  const colPriceRight = margin + 152
  const colAmountRight = contentRight - 3
  const descWidth = colQtyRight - colDesc - 16

  const drawTableHeader = (top: number): number => {
    doc.setFillColor(PANEL[0], PANEL[1], PANEL[2])
    doc.rect(margin, top, contentWidth, 8, 'F')
    setFont(doc, 7, 'bold', MUTED)
    doc.text('#', colIndex + 1, top + 5.2)
    doc.text('DESCRIPTION', colDesc, top + 5.2)
    doc.text('QTY', colQtyRight, top + 5.2, { align: 'right' })
    doc.text('UNIT PRICE', colPriceRight, top + 5.2, { align: 'right' })
    doc.text('AMOUNT', colAmountRight, top + 5.2, { align: 'right' })
    return top + 8
  }

  let rowY = drawTableHeader(y)
  if (data.items.length === 0) {
    setFont(doc, 9, 'normal', MUTED)
    doc.text('No line items.', pageW / 2, rowY + 8, { align: 'center' })
    rowY += 12
  } else {
    data.items.forEach((item, index) => {
      setFont(doc, 9, 'normal', TEXT)
      const wrapped = wrapText(doc, item.description || `Item ${index + 1}`, descWidth)
      const descLines = wrapped.length > 0 ? wrapped : [`Item ${index + 1}`]
      const rowHeight = Math.max(9, descLines.length * 4.2 + 4)

      if (rowY + rowHeight > pageBottom) {
        addPage()
        rowY = drawTableHeader(margin + 4)
      }

      const midBaseline = rowY + rowHeight / 2 + 1.2
      setFont(doc, 8.5, 'normal', MUTED)
      doc.text(String(index + 1), colIndex + 1, midBaseline)
      setFont(doc, 9, 'normal', TEXT)
      doc.text(descLines, colDesc, descLines.length === 1 ? midBaseline : rowY + 4.8)
      setFont(doc, 9, 'normal', BODY)
      doc.text(formatQuantity(item.quantity), colQtyRight, midBaseline, { align: 'right' })
      doc.text(pdfMoney(item.unitPrice, data.currency), colPriceRight, midBaseline, {
        align: 'right',
      })
      setFont(doc, 9, 'bold', TEXT)
      doc.text(pdfMoney(item.amount, data.currency), colAmountRight, midBaseline, {
        align: 'right',
      })

      rowY += rowHeight
      strokeLine(margin, rowY, contentRight, ROW_BORDER, 0.2)
    })
  }
  y = rowY + 7

  // --- Totals ---------------------------------------------------------------
  const totalsW = 76
  const totalsLeft = contentRight - totalsW
  if (y + 34 > pageBottom) {
    addPage()
    y = margin + 6
  }
  const totalsRow = (label: string, value: string, offset: number, grand = false) => {
    setFont(doc, grand ? 8 : 9, grand ? 'bold' : 'normal', grand ? MUTED : BODY)
    doc.text(label, totalsLeft + 2, y + offset)
    setFont(doc, grand ? 15 : 9, 'bold', grand ? ACCENT_INK : TEXT)
    doc.text(value, colAmountRight, y + offset, { align: 'right' })
  }
  totalsRow('Subtotal', pdfMoney(data.subtotal, data.currency), 4)
  totalsRow(
    `Discount (${formatQuantity(data.discountPercent)}%)`,
    `-${pdfMoney(data.discountAmount, data.currency)}`,
    10,
  )
  totalsRow(
    `GST (${formatQuantity(data.taxPercent)}%)`,
    `+${pdfMoney(data.taxAmount, data.currency)}`,
    16,
  )
  strokeLine(totalsLeft, y + 19.5, contentRight, BORDER, 0.3)
  totalsRow('TOTAL', pdfMoney(data.total, data.currency), 27.5, true)
  y += 33

  // --- Notes ----------------------------------------------------------------
  if (data.notes) {
    y += 3
    if (y + 14 > pageBottom) {
      addPage()
      y = margin + 6
    }
    strokeLine(margin, y, contentRight, BORDER, 0.25)
    y += 6
    setFont(doc, 7.5, 'bold', MUTED)
    doc.text('NOTES', margin, y)
    y += 5.4
    setFont(doc, 9, 'normal', BODY)
    const noteLines = wrapText(doc, data.notes, contentWidth)
    for (const line of noteLines) {
      if (y > pageBottom) {
        addPage()
        y = margin + 8
        setFont(doc, 9, 'normal', BODY)
      }
      doc.text(line, margin, y)
      y += 4.2
    }
  }

  // --- Page footers: invoice number / thanks / page count -------------------
  const pageCount = doc.getNumberOfPages()
  for (let page = 1; page <= pageCount; page += 1) {
    doc.setPage(page)
    strokeLine(margin, pageH - 15, contentRight, BORDER, 0.25)
    setFont(doc, 7.5, 'normal', MUTED)
    doc.text(sanitizeText(data.invoiceNumber), margin, pageH - 10)
    doc.text('Thank you for your business.', pageW / 2, pageH - 10, { align: 'center' })
    doc.text(`Page ${page} of ${pageCount}`, contentRight, pageH - 10, { align: 'right' })
  }

  const blob = doc.output('blob') as Blob
  return {
    blob,
    fileName: invoicePdfFileName(data.invoiceNumber),
    byteSize: blob.size,
  }
}
