import { afterEach, expect, it, vi } from 'vitest'
import { cleanup, fireEvent, render, screen } from '@testing-library/react'
import { ProductDirectoryControls, ProductDirectoryList, ProductDirectoryBundleBar, formatProductBytes } from './ProductDirectoryRail'
import type { ProductEntry } from './threadProducts'

afterEach(() => cleanup())

const baseRef = {
  schema: 'capstone-product-ref/1' as const,
  thread_id: 'thr_1',
  product_id: 'p1',
  origin: 'native_file' as const,
  scope: 'instruction' as const,
  event_seq: 1,
  revision: null,
  digest: 'a'.repeat(64),
  work_id: 'w1',
  attempt_id: 'att1',
  producer_attempt_id: 'att1',
}

const mdEntry: ProductEntry = {
  ref: baseRef,
  title: 'analysis.md',
  media_type: 'text/markdown',
  byte_size: 4096,
  source_status: 'completed',
  created_at: '2026-12-05T10:00:00Z',
  download_url: '/api/v1/threads/thr_1/a/content',
  source: { file_name: 'analysis.md', presentation_role: 'primary' },
  dependencies: [],
  presentation: { kind: 'native_file' },
  capabilities: { read: true, select: true },
  selection_unavailable_reason: null,
  historical_only: true,
}

const csvEntry: ProductEntry = {
  ...mdEntry,
  ref: { ...baseRef, product_id: 'p2', event_seq: 2 },
  title: 'metrics.csv',
  media_type: 'text/csv',
  byte_size: 128000,
  source: { file_name: 'metrics.csv', presentation_role: 'support' },
}

it('formats byte sizes and filters items by search query and category pill', () => {
  expect(formatProductBytes(4096)).toBe('4 KB')
  const onSearch = vi.fn()
  const onFilter = vi.fn()
  const onSelect = vi.fn()
  const onBundle = vi.fn()
  render(
    <>
      <ProductDirectoryControls
        totalCount={2}
        search=""
        onSearchChange={onSearch}
        filter="all"
        onFilterChange={onFilter}
        multiSelect={false}
        onMultiSelectChange={vi.fn()}
        bundleSupported
      />
      <ProductDirectoryList
        items={[mdEntry, csvEntry]}
        selectedKey=""
        multiSelect={false}
        checkedKeys={new Set()}
        onToggleCheck={vi.fn()}
        onSelect={onSelect}
      />
      <ProductDirectoryBundleBar count={1} totalBytes={8192} busy={false} onBundle={onBundle} />
    </>
  )
  expect(screen.getByText('4 KB')).toBeTruthy()
  expect(screen.getByText('125 KB')).toBeTruthy()
  expect(screen.getByText('8 KB')).toBeTruthy()
  fireEvent.change(screen.getByRole('searchbox', { name: '搜索产物' }), { target: { value: 'csv' } })
  expect(onSearch).toHaveBeenCalledWith('csv')
  fireEvent.click(screen.getByRole('button', { name: '表格' }))
  expect(onFilter).toHaveBeenCalledWith('table')
  fireEvent.click(screen.getByRole('button', { name: '打包下载 (1)' }))
  expect(onBundle).toHaveBeenCalledTimes(1)
})
