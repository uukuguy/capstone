import { describe, expect, it } from 'vitest'
import { buildMindMapIndex, computeMindMapLayout, searchMindMapNodes } from './gatewayMindMapModel'

describe('gateway mind map', () => {
  it('folds children and searches hidden nodes', () => {
    const nodes = Array.from({ length: 21 }, (_, i) => ({ id: `s-${i}`, kind: 'object', label: `Station ${i}`, identity: ['src', 'station', String(i)] }))
    const index = buildMindMapIndex({ nodes, edges: [] })
    const group = index.childrenMap.get('hub:objects')![0]
    const layout = computeMindMapLayout(index, { focusedId: group, manualCollapsed: new Set(), manualExpanded: new Set() })
    expect(layout.placedMap.get(group)?.children.at(-1)?.node.overflowCount).toBe(15)
    expect(searchMindMapNodes(index, 'Station 19')[0].id).toBe('s-19')
  })
  it('guards cycles in parent relations', () => {
    const nodes = ['a', 'b'].map(id => ({ id, kind: 'object', label: id, identity: ['src', 'type', id] }))
    const index = buildMindMapIndex({ nodes, edges: [{ id: '1', source: 'a', target: 'b', relation: 'parent' }, { id: '2', source: 'b', target: 'a', relation: 'parent' }] })
    expect(computeMindMapLayout(index, { focusedId: 'a', manualCollapsed: new Set(), manualExpanded: new Set() }).placedMap.has('a')).toBe(true)
  })
})
