import { afterEach, describe, expect, it, vi } from 'vitest'
import { cleanup, fireEvent, render, screen } from '@testing-library/react'
import ProductInlineEditor from './ProductInlineEditor'
import PptxInlineEditor from './PptxInlineEditor'
import { availableConvertTargets, detectProductFormat, isEditableFormat } from './ProductPrintExport'
import type { PptxOutline } from './threadProducts'

afterEach(() => cleanup())

describe('ProductPrintExport format detection and conversion matrix', () => {
  it('maps supported formats to editable and convertible targets', () => {
    expect(detectProductFormat('分析报告.md')).toBe('md')
    expect(detectProductFormat('专题汇报.pptx')).toBe('pptx')
    expect(detectProductFormat('指标明细.csv')).toBe('csv')
    expect(isEditableFormat('md')).toBe(true)
    expect(isEditableFormat('pptx')).toBe(true)
    expect(isEditableFormat('xlsx')).toBe(false)

    expect(availableConvertTargets('分析报告.md').map(t => t.format)).toEqual(['docx', 'pptx', 'html', 'pdf'])
    expect(availableConvertTargets('专题汇报.pptx').map(t => t.format)).toEqual(['pdf', 'docx', 'md'])
    expect(availableConvertTargets('指标明细.csv').map(t => t.format)).toEqual(['xlsx', 'md', 'json'])
  })
})

describe('ProductInlineEditor', () => {
  it('edits markdown with live preview and saves revised content with summary', () => {
    const onSave = vi.fn()
    const onCancel = vi.fn()
    const onAgentRevise = vi.fn()
    render(
      <ProductInlineEditor
        fileName="安徽分析.md"
        format="md"
        initialText="# 初始标题\n\n初始内容"
        saving={false}
        onSave={onSave}
        onCancel={onCancel}
        onAgentRevise={onAgentRevise}
      />,
    )

    const editor = screen.getByLabelText('Markdown 编辑器') as HTMLTextAreaElement
    fireEvent.change(editor, { target: { value: '# 修订后标题\n\n最新结论' } })
    expect(screen.getByLabelText('Markdown 实时预览').textContent).toContain('修订后标题')

    fireEvent.change(screen.getByLabelText('修订说明'), { target: { value: '修订结论措辞' } })
    fireEvent.click(screen.getByRole('button', { name: '保存为新版本' }))
    expect(onSave).toHaveBeenCalledWith('# 修订后标题\n\n最新结论', '修订结论措辞')

    fireEvent.click(screen.getByRole('button', { name: '让智能体修订' }))
    expect(onAgentRevise).toHaveBeenCalledTimes(1)
  })

  it('edits CSV rows inline and serializes back cleanly', () => {
    const onSave = vi.fn()
    render(
      <ProductInlineEditor
        fileName="metrics.csv"
        format="csv"
        initialText={'区域,渗透率\n安徽,64.79\n'}
        saving={false}
        onSave={onSave}
        onCancel={vi.fn()}
      />,
    )

    const cell = screen.getByLabelText('第 1 行第 2 列') as HTMLInputElement
    fireEvent.change(cell, { target: { value: '65.10' } })
    fireEvent.click(screen.getByRole('button', { name: '保存为新版本' }))
    expect(onSave).toHaveBeenCalledWith('区域,渗透率\n安徽,65.10\n', '就地编辑 metrics.csv')
  })

  it('validates JSON syntax and blocks saving invalid JSON', () => {
    const onSave = vi.fn()
    render(
      <ProductInlineEditor
        fileName="data.json"
        format="json"
        initialText='{"ok": true}'
        saving={false}
        onSave={onSave}
        onCancel={vi.fn()}
      />,
    )
    const editor = screen.getByLabelText('JSON 编辑器')
    fireEvent.change(editor, { target: { value: '{"broken": ' } })
    const saveBtn = screen.getByRole('button', { name: '保存为新版本' }) as HTMLButtonElement
    expect(saveBtn.disabled).toBe(true)
    expect(onSave).not.toHaveBeenCalled()
  })
})

describe('PptxInlineEditor', () => {
  const sampleOutline: PptxOutline = {
    schema: 'capstone-pptx-outline/1',
    file_name: '专题汇报.pptx',
    slide_count: 2,
    slides: [
      {
        index: 0,
        title_shape_idx: 0,
        title: '封面标题',
        texts: [{ shape_idx: 1, name: '副标题', paragraphs: ['第一点', '第二点'] }],
        tables: [],
        notes: '原备注',
      },
      {
        index: 1,
        title_shape_idx: 0,
        title: '核心数据',
        texts: [],
        tables: [{ shape_idx: 2, name: '指标表', rows: [['指标', '值'], ['渗透率', '64.79%']] }],
        notes: '',
      },
    ],
  }

  it('edits slide title, notes, reorders slides, and emits lossless patch + agent revise hint', () => {
    const onSave = vi.fn()
    const onAgentRevise = vi.fn()
    render(
      <PptxInlineEditor
        fileName="专题汇报.pptx"
        outline={sampleOutline}
        saving={false}
        onSave={onSave}
        onCancel={vi.fn()}
        onAgentRevise={onAgentRevise}
      />,
    )

    fireEvent.change(screen.getByLabelText('页面标题'), { target: { value: '修订封面标题' } })
    fireEvent.change(screen.getByLabelText('演讲者备注'), { target: { value: '强调午间光伏峰值' } })

    fireEvent.click(screen.getByRole('button', { name: '让智能体修订此页' }))
    expect(onAgentRevise).toHaveBeenCalledWith('第 1 页「修订封面标题」')

    // Move slide 1 down -> slide_order becomes [1, 0]
    fireEvent.click(screen.getByRole('button', { name: '下移第 1 页' }))
    fireEvent.click(screen.getByRole('button', { name: '保存为新版本' }))

    expect(onSave).toHaveBeenCalledTimes(1)
    const [patch] = onSave.mock.calls[0]
    expect(patch.slide_order).toEqual([1, 0])
    const editedFirst = patch.slides.find((s: { index: number }) => s.index === 0)
    expect(editedFirst.title).toBe('修订封面标题')
    expect(editedFirst.notes).toBe('强调午间光伏峰值')
  })
})
