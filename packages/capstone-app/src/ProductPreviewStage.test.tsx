import { afterEach, expect, it, vi } from 'vitest'
import { cleanup, fireEvent, render, screen } from '@testing-library/react'
import { ProductPreviewHeader, ProductPreviewBody } from './ProductPreviewStage'
import type { ProductEntry } from './threadProducts'

afterEach(() => cleanup())

const entry: ProductEntry = {
  ref: {
    schema: 'capstone-product-ref/1',
    thread_id: 'thr_1',
    product_id: 'p_md',
    origin: 'native_file',
    scope: 'instruction',
    event_seq: 1,
    revision: null,
    digest: 'a'.repeat(64),
    work_id: 'w1',
    attempt_id: 'att1',
    producer_attempt_id: 'att1',
  },
  title: 'report.md',
  media_type: 'text/markdown',
  byte_size: 2048,
  source_status: 'completed',
  created_at: '2026-12-05T10:00:00Z',
  download_url: '/api/v1/threads/thr_1/attempts/att1/artifacts/a1/content',
  source: { file_name: 'report.md' },
  dependencies: [],
  presentation: { kind: 'native_file' },
  capabilities: { read: true, select: true },
  selection_unavailable_reason: null,
  historical_only: true,
}

it('renders unified header with verified blob url and builds TOC for long markdown', () => {
  const onOpenDrawer = vi.fn()
  const md = '# Title\n\n## Section 1\n\nText\n\n## Section 2\n\nText\n\n## Section 3\n\nText'
  render(
    <>
      <ProductPreviewHeader
        entry={entry}
        statusLabel="已完成"
        railOpen
        onToggleRail={vi.fn()}
        inspectorOpen={false}
        onToggleInspector={onOpenDrawer}
        inspectorCount={2}
        url="blob:verified-report"
        onReference={vi.fn()}
        onLocate={vi.fn()}
      />
      <ProductPreviewBody entry={entry} fileName="report.md" previewMedia="text/markdown" text={md} textUnavailable={false} url="blob:verified-report" bytes={new TextEncoder().encode(md)} />
    </>
  )
  const link = screen.getByRole('link', { name: '下载文件' })
  expect(link.getAttribute('href')).toBe('blob:verified-report')
  expect(link.getAttribute('href')).not.toBe(entry.download_url)
  expect(link.getAttribute('download')).toBe('report.md')
  expect(screen.getByText(/文档大纲/)).toBeTruthy()
  fireEvent.click(screen.getByRole('button', { name: /版本与来源/ }))
  expect(onOpenDrawer).toHaveBeenCalledTimes(1)
})

it('does not fall back to raw unheadered download_url when blob url is unavailable', () => {
  render(
    <ProductPreviewHeader
      entry={entry}
      statusLabel="已完成"
      railOpen
      onToggleRail={vi.fn()}
      inspectorOpen={false}
      onToggleInspector={vi.fn()}
    />
  )
  expect(screen.queryByRole('link', { name: '下载文件' })).toBeNull()
})

it('renders image/svg zoom controls and supports zoom in/out/reset', () => {
  const svgEntry: ProductEntry = {
    ...entry,
    ref: { ...entry.ref, product_id: 'p_svg', event_seq: 2 },
    title: 'voltage.svg',
    media_type: 'image/svg+xml',
    source: { file_name: 'voltage.svg' },
  }
  const svgBytes = new TextEncoder().encode('<svg xmlns="http://www.w3.org/2000/svg"></svg>')
  render(
    <ProductPreviewBody
      entry={svgEntry}
      fileName="voltage.svg"
      previewMedia="image/svg+xml"
      text='<svg xmlns="http://www.w3.org/2000/svg"></svg>'
      textUnavailable={false}
      url="blob:svg"
      bytes={svgBytes}
    />
  )
  expect(screen.getByText('100%')).toBeTruthy()
  fireEvent.click(screen.getByRole('button', { name: '放大图表' }))
  expect(screen.getByText('120%')).toBeTruthy()
  fireEvent.click(screen.getByRole('button', { name: '重置缩放' }))
  expect(screen.getByText('100%')).toBeTruthy()
})
