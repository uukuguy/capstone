import {expect, it} from 'vitest'
import examples from '../../../tools/harness_verification/reader_cases.json'
import {progressLine, readableField, readerLabels, readerMessage} from './readerAdmission'

it('applies one label rule to cards, lists and tables while preserving literal text', () => {
  const line = ' ** 【接入层】 **说明。 **【闭环验证】** `**代码**` $**公式**$ x ** 2 + y ** 2'
  for (const mode of ['field','markdown'] as const) {
    expect([...readerLabels(line, mode)].map(item => item.label)).toEqual(['【接入层】', '【闭环验证】'])
  }
  expect([...readerLabels('**Result**', 'field')][0].label).toBe('Result')
  expect(readableField('**【接入层】** 说明。')).toBe(true)
  for (const value of ['{"answer":"hidden"}', '{"x":', '["data"]', '<capstone-work>draft', '\u0000']) {
    expect(readableField(value)).toBe(false)
  }
})

it('admits short progress text without payloads, remote images or control cards', () => {
  expect(progressLine('  **计算已保存**  ')).toBe('**计算已保存**')
  for (const value of [null, {text: 'no'}, 'a'.repeat(161), 'a\nb', '![file](https://example.invalid/a)',
    '摘要 {"v":1}', '{"draft":"hidden"}', '[1,2]', '<capstone-work>', '```json']) {
    expect(progressLine(value)).toBe('')
  }
})

it.each(examples.visible)('keeps public data and prose %s', body => {
  expect(readerMessage(body)).toBe(body)
})

it.each([...examples.invalid, 'invalid\ud800'])('withholds unparseable structured data %s', body => {
  expect(readerMessage(body)).toBe('')
})

it.each(examples.internal)('isolates internal fields and wrapped fragments %s', original => {
  let value = original
  for (let i = 0; i < 4; i++) {
    for (const body of [value, '说明\n' + value, '\ufeff ' + value, '图表\n```json\n' + value + '\n```']) {
      expect(readerMessage(body)).toBe('')
      expect(readerMessage(body, true)).toBe('')
    }
    value = JSON.stringify(value)
  }
})

it('holds even valid structured data until final delivery', () => {
  for (const text of ['{"x":1}', '[{"n":0}]', '[1,2,3]', '["a","b"]', '<capstone-answer>', '说明\n{"an']) {
    for (let end = 1; end <= text.length; end++) {
      const prefix = text.slice(0, end)
      if (prefix.startsWith('说') && !prefix.includes('{')) continue
      expect(readerMessage(prefix, true)).toBe('')
    }
  }
  expect(readerMessage('准备就绪。', true)).toBe('准备就绪。')
})

it('accepts engineering intervals with units and date ranges as prose', () => {
  for (const text of ['[0.1, 2.5] Hz', '[0.95, 1.05] p.u.', '[2026-01-01, 2026-01-02]']) {
    expect(readableField(text)).toBe(true)
    expect(readerMessage(text)).toBe(text)
  }
})
