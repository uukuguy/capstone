import { afterEach, expect, it, vi } from 'vitest'
import { cleanup, fireEvent, render, screen } from '@testing-library/react'
import { ProductDirectoryControls, ProductDirectoryList, ProductDirectoryBundleBar, formatProductBytes } from './ProductDirectoryRail'
import { productRefKey, type ProductEntry } from './threadProducts'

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
  fireEvent.change(screen.getByRole('searchbox', { name: '搜索制品' }), { target: { value: 'csv' } })
  expect(onSearch).toHaveBeenCalledWith('csv')
  fireEvent.click(screen.getByRole('button', { name: '表格' }))
  expect(onFilter).toHaveBeenCalledWith('table')
  fireEvent.click(screen.getByRole('button', { name: '打包下载 (1)' }))
  expect(onBundle).toHaveBeenCalledTimes(1)
})

it('auto-expands history when only historical items exist or when selectedKey is in history, while preserving manual collapse', () => {
  const histV1: ProductEntry = {
    ...mdEntry,
    ref: { ...baseRef, product_id: 'p_v1', event_seq: 10, digest: '1'.repeat(64) },
    title: 'report_v1.md',
    source: { file_name: 'report_v1.md', presentation_role: 'primary' },
    lineage: { logical_key: 'w1:primary:doc', version_ordinal: 1, supersedes_product_id: null, is_current: false },
  }
  const currV2: ProductEntry = {
    ...mdEntry,
    ref: { ...baseRef, product_id: 'p_v2', event_seq: 20, digest: '2'.repeat(64) },
    title: 'report_v2.md',
    source: { file_name: 'report_v2.md', presentation_role: 'primary' },
    lineage: { logical_key: 'w1:primary:doc', version_ordinal: 2, supersedes_product_id: 'p_v1', is_current: true },
  }
  const baseProps = {
    multiSelect: false,
    checkedKeys: new Set<string>(),
    onToggleCheck: vi.fn(),
    onSelect: vi.fn(),
  }

  // Case 1: current + history with current selected -> collapsed by default
  const view = render(
    <ProductDirectoryList
      {...baseProps}
      items={[histV1, currV2]}
      selectedKey={productRefKey(currV2.ref)}
    />,
  )
  expect(screen.getByRole('button', { name: '查看：report_v2.md' })).toBeTruthy()
  expect(screen.queryByRole('button', { name: '查看：report_v1.md' })).toBeNull()

  // Case 2: selectedKey moves into history -> auto-expands
  view.rerender(
    <ProductDirectoryList
      {...baseProps}
      items={[histV1, currV2]}
      selectedKey={productRefKey(histV1.ref)}
    />,
  )
  expect(screen.getByRole('button', { name: '查看：report_v1.md' })).toBeTruthy()
  // User can still manually collapse it afterwards
  fireEvent.click(screen.getByText('历史版本 (1)'))
  expect(screen.queryByRole('button', { name: '查看：report_v1.md' })).toBeNull()
  view.unmount()

  // Case 3: initial render with only historical items -> initialized open, still collapsible
  render(
    <ProductDirectoryList
      {...baseProps}
      items={[histV1]}
      selectedKey=""
    />,
  )
  expect(screen.getByRole('button', { name: '查看：report_v1.md' })).toBeTruthy()
  fireEvent.click(screen.getByText('历史版本 (1)'))
  expect(screen.queryByRole('button', { name: '查看：report_v1.md' })).toBeNull()
})

it('never renders a current badge for entries placed in the history group', () => {
  const olderClaimingCurrent: ProductEntry = {
    ...mdEntry,
    ref: { ...baseRef, product_id: 'p_old', event_seq: 10, digest: '3'.repeat(64) },
    title: 'older.md',
    source: { file_name: 'older.md', presentation_role: 'primary' },
    lineage: { logical_key: 'w1:primary:dup', version_ordinal: 1, supersedes_product_id: null, is_current: true },
  }
  const newerCurrent: ProductEntry = {
    ...mdEntry,
    ref: { ...baseRef, product_id: 'p_new', event_seq: 20, digest: '4'.repeat(64) },
    title: 'newer.md',
    source: { file_name: 'newer.md', presentation_role: 'primary' },
    lineage: { logical_key: 'w1:primary:dup', version_ordinal: 2, supersedes_product_id: 'p_old', is_current: true },
  }
  render(
    <ProductDirectoryList
      items={[olderClaimingCurrent, newerCurrent]}
      selectedKey={productRefKey(olderClaimingCurrent.ref)}
      multiSelect={false}
      checkedKeys={new Set()}
      onToggleCheck={vi.fn()}
      onSelect={vi.fn()}
    />,
  )
  expect(screen.getByText('v2 · 当前')).toBeTruthy()
  expect(screen.getByText('v1 · 历史')).toBeTruthy()
  expect(screen.queryByText('v1 · 当前')).toBeNull()
})
