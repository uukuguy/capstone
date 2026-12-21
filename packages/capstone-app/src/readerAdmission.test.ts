import {expect, it} from 'vitest'
import examples from '../../../tools/harness_verification/reader_cases.json'
import {readerMessage} from './readerAdmission'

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
