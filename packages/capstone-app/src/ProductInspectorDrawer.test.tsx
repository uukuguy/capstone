import { afterEach, expect, it, vi } from 'vitest'
import { cleanup, fireEvent, render, screen } from '@testing-library/react'
import ProductInspectorDrawer from './ProductInspectorDrawer'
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
  download_url: null,
  source: { file_name: 'report.md' },
  dependencies: [],
  presentation: { kind: 'native_file' },
  capabilities: { read: true, select: true },
  selection_unavailable_reason: null,
  historical_only: true,
}

it('switches between 版本与采用, 来源与依据, and 局部引用 tabs', async () => {
  const client = {
    supportsProductSeries: true,
    discoverProductSeries: vi.fn().mockResolvedValue(null),
    productSources: vi.fn().mockResolvedValue([]),
    commandProductSeries: vi.fn(),
    compareProducts: vi.fn(),
    seriesMembers: vi.fn(),
  }
  render(
    <ProductInspectorDrawer
      open
      onClose={vi.fn()}
      client={client as never}
      entry={entry}
      bytes={new TextEncoder().encode('# Title\n\nParagraph')}
      fileName="report.md"
      items={[entry]}
      threadId="thr_1"
      revision={1}
      onOpenSource={vi.fn()}
    />
  )
  expect(await screen.findByRole('region', { name: '成果对照与采用' })).toBeTruthy()
  fireEvent.click(screen.getByRole('tab', { name: /来源与依据/ }))
  expect(screen.getByText(/本产物没有上游依赖/)).toBeTruthy()
  fireEvent.click(screen.getByRole('tab', { name: /局部引用/ }))
  expect(screen.getByText(/段落|整份成果/)).toBeTruthy()
})
