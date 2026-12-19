/**
 * Client-side vector PDF export (browser print engine) and format capability matrix.
 * Zero external PDF server dependencies; preserves crisp vector text, tables, and 16:9 PPTX SVG slides.
 */

export type EditableProductFormat = 'md' | 'html' | 'csv' | 'tsv' | 'json' | 'txt' | 'pptx'

export type ConvertTargetOption = {
  format: string
  label: string
  description: string
  clientPrintPdf?: boolean
}

export function detectProductFormat(fileName: string, mediaType?: string | null): EditableProductFormat | 'xlsx' | 'docx' | 'pdf' | null {
  const lower = (fileName || '').trim().toLowerCase()
  if (lower.endsWith('.md') || lower.endsWith('.markdown')) return 'md'
  if (lower.endsWith('.html') || lower.endsWith('.htm')) return 'html'
  if (lower.endsWith('.pptx')) return 'pptx'
  if (lower.endsWith('.csv')) return 'csv'
  if (lower.endsWith('.tsv')) return 'tsv'
  if (lower.endsWith('.xlsx')) return 'xlsx'
  if (lower.endsWith('.docx')) return 'docx'
  if (lower.endsWith('.pdf')) return 'pdf'
  if (lower.endsWith('.json')) return 'json'
  if (lower.endsWith('.txt')) return 'txt'
  const mt = (mediaType || '').split(';')[0].trim().toLowerCase()
  if (mt === 'text/markdown') return 'md'
  if (mt === 'text/html') return 'html'
  if (mt.includes('presentationml')) return 'pptx'
  if (mt === 'text/csv') return 'csv'
  if (mt === 'text/tab-separated-values') return 'tsv'
  if (mt.includes('spreadsheetml')) return 'xlsx'
  if (mt.includes('wordprocessingml')) return 'docx'
  if (mt === 'application/pdf') return 'pdf'
  if (mt === 'application/json') return 'json'
  if (mt === 'text/plain') return 'txt'
  return null
}

export function isEditableFormat(fmt: ReturnType<typeof detectProductFormat>): fmt is EditableProductFormat {
  return fmt === 'md' || fmt === 'html' || fmt === 'csv' || fmt === 'tsv' || fmt === 'json' || fmt === 'txt' || fmt === 'pptx'
}

export function availableConvertTargets(fileName: string, mediaType?: string | null): ConvertTargetOption[] {
  const fmt = detectProductFormat(fileName, mediaType)
  switch (fmt) {
    case 'md':
      return [
        { format: 'docx', label: 'Word 文档 (.docx)', description: '适合正式审阅与批注' },
        { format: 'pptx', label: '国网风格 PPT (.pptx)', description: '按章节自动分页生成演示文稿' },
        { format: 'html', label: '单页网页 (.html)', description: '可离线打开与分享' },
        { format: 'pdf', label: '矢量 PDF（打印导出）', description: '浏览器矢量排版输出', clientPrintPdf: true },
      ]
    case 'html':
      return [
        { format: 'docx', label: 'Word 文档 (.docx)', description: '提取正文与表格生成 Word' },
        { format: 'pptx', label: '国网风格 PPT (.pptx)', description: '按章节分页生成演示文稿' },
        { format: 'md', label: 'Markdown (.md)', description: '转换为纯文本结构化文档' },
        { format: 'pdf', label: '矢量 PDF（打印导出）', description: '保留版式与矢量文字', clientPrintPdf: true },
      ]
    case 'pptx':
      return [
        { format: 'pdf', label: '16:9 矢量 PDF', description: '逐页 SVG 矢量导出为 PDF', clientPrintPdf: true },
        { format: 'docx', label: 'Word 讲义 (.docx)', description: '提取各页内容与备注生成讲义' },
        { format: 'md', label: 'Markdown 提纲 (.md)', description: '导出每页标题、要点与表格' },
      ]
    case 'csv':
      return [
        { format: 'xlsx', label: 'Excel 工作簿 (.xlsx)', description: '含表头样式、冻结首行与列宽自适应' },
        { format: 'md', label: 'Markdown 表格 (.md)', description: '便于嵌入汇报文档' },
        { format: 'json', label: 'JSON 数组 (.json)', description: '便于程序与接口消费' },
      ]
    case 'tsv':
      return [
        { format: 'xlsx', label: 'Excel 工作簿 (.xlsx)', description: '含表头样式与自动列宽' },
        { format: 'csv', label: 'CSV 表格 (.csv)', description: '通用逗号分隔格式' },
        { format: 'md', label: 'Markdown 表格 (.md)', description: '便于嵌入汇报文档' },
        { format: 'json', label: 'JSON 数组 (.json)', description: '结构化记录数组' },
      ]
    case 'xlsx':
      return [
        { format: 'csv', label: 'CSV 表格 (.csv)', description: 'UTF-8 带 BOM，Excel 直接打开不乱码' },
        { format: 'md', label: 'Markdown 表格 (.md)', description: '便于嵌入汇报文档' },
        { format: 'json', label: 'JSON 数组 (.json)', description: '首行为键名的记录数组' },
      ]
    case 'json':
      return [
        { format: 'xlsx', label: 'Excel 工作簿 (.xlsx)', description: '表格型 JSON 转 Excel' },
        { format: 'csv', label: 'CSV 表格 (.csv)', description: '表格型 JSON 转 CSV' },
        { format: 'md', label: 'Markdown 表格 (.md)', description: '表格型 JSON 转 Markdown' },
      ]
    default:
      return []
  }
}

export function triggerBlobDownload(blob: Blob, fileName: string) {
  const url = URL.createObjectURL(blob)
  const link = document.createElement('a')
  link.href = url
  link.download = fileName
  link.style.display = 'none'
  document.body.appendChild(link)
  link.click()
  document.body.removeChild(link)
  setTimeout(() => URL.revokeObjectURL(url), 10_000)
}

function escapeHtml(text: string): string {
  return text
    .replace(/&/g, '&amp;')
    .replace(/</g, '&lt;')
    .replace(/>/g, '&gt;')
    .replace(/"/g, '&quot;')
}

function printHtmlDocument(htmlDoc: string): void {
  const frame = document.createElement('iframe')
  frame.style.position = 'fixed'
  frame.style.right = '0'
  frame.style.bottom = '0'
  frame.style.width = '0'
  frame.style.height = '0'
  frame.style.border = '0'
  frame.setAttribute('aria-hidden', 'true')
  document.body.appendChild(frame)
  const cleanup = () => {
    setTimeout(() => {
      if (frame.parentNode) frame.parentNode.removeChild(frame)
    }, 1500)
  }
  const win = frame.contentWindow
  const doc = frame.contentDocument
  if (!win || !doc) {
    cleanup()
    throw new Error('当前浏览器阻止了打印预览窗口')
  }
  doc.open()
  doc.write(htmlDoc)
  doc.close()
  setTimeout(() => {
    try {
      win.focus()
      win.print()
    } finally {
      cleanup()
    }
  }, 260)
}

export function exportHtmlToVectorPdf(htmlSource: string, title: string): void {
  const printStyle = `
<style id="capstone-print-pdf-rules">
  @page { size: A4; margin: 16mm 14mm; }
  @media print {
    body { -webkit-print-color-adjust: exact; print-color-adjust: exact; }
    table { page-break-inside: auto; }
    tr, img, pre, blockquote { break-inside: avoid; page-break-inside: avoid; }
    h1, h2, h3 { break-after: avoid; page-break-after: avoid; }
  }
</style>`
  let doc = htmlSource
  if (/<\/head>/i.test(doc)) {
    doc = doc.replace(/<\/head>/i, `${printStyle}\n</head>`)
  } else {
    doc = `<!doctype html><html lang="zh-CN"><head><meta charset="utf-8"><title>${escapeHtml(title)}</title>${printStyle}</head><body>${doc}</body></html>`
  }
  printHtmlDocument(doc)
}

export async function exportPptxBlobToVectorPdf(blobUrl: string, title: string): Promise<void> {
  if (!blobUrl || !blobUrl.startsWith('blob:')) {
    throw new Error('演示文稿尚未加载完成，请稍候重试')
  }
  const [{ loadPresentation, getSlides }, { renderSlideToSvg }, response] = await Promise.all([
    import('@office-kit/pptx'),
    import('@office-kit/pptx-preview'),
    fetch(blobUrl),
  ])
  if (!response.ok) throw new Error('无法读取演示文稿内容')
  const presentation = await loadPresentation(await response.arrayBuffer())
  const slides = getSlides(presentation)
  if (!slides.length) throw new Error('演示文稿为空')
  const svgPages = slides.map(slide => renderSlideToSvg(presentation, slide, { textLayout: 'svg' }))
  const pagesHtml = svgPages
    .map(svg => `<section class="pptx-pdf-page">${svg}</section>`)
    .join('\n')
  const htmlDoc = `<!doctype html>
<html lang="zh-CN">
<head>
<meta charset="utf-8">
<title>${escapeHtml(title)}</title>
<style>
  @page { size: 13.333in 7.5in; margin: 0; }
  * { box-sizing: border-box; }
  html, body { margin: 0; padding: 0; background: #fff; -webkit-print-color-adjust: exact; print-color-adjust: exact; }
  .pptx-pdf-page {
    width: 13.333in;
    height: 7.5in;
    overflow: hidden;
    page-break-after: always;
    break-after: page;
    display: flex;
    align-items: center;
    justify-content: center;
  }
  .pptx-pdf-page:last-child { page-break-after: auto; break-after: auto; }
  .pptx-pdf-page svg { width: 100%; height: 100%; display: block; }
</style>
</head>
<body>${pagesHtml}</body>
</html>`
  printHtmlDocument(htmlDoc)
}
