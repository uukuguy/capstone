import { memo, type ReactNode } from 'react'
import ReactMarkdown from 'react-markdown'
import remarkGfm from 'remark-gfm'
import { parseCheckpointFence } from './alignmentCheckpoint'
import AlignmentCheckpointCard from './AlignmentCheckpointCard'

function tableCells(line: string) {
  if (!/^ {0,3}\|.*\|\s*$/.test(line)) return []
  return line.trim().slice(1, -1).split(/(?<!\\)\|/).map(cell => cell.trim())
}

function recoverTableRows(markdown: string) {
  if (!markdown.includes('|n|')) return markdown
  let fence = ''
  let columns = 0
  let previous = ''
  return markdown.split('\n').map(line => {
    const marker = /^ {0,3}(`{3,}|~{3,})(.*)$/.exec(line)
    if (marker && (!fence || (marker[1][0] === fence[0] &&
        marker[1].length >= fence.length && !marker[2].trim()))) {
      fence = fence ? '' : marker[1]
      previous = ''
      columns = 0
      return line
    }
    if (fence) return line
    const cells = tableCells(line)
    const header = tableCells(previous)
    previous = line
    if (cells.length && cells.length === header.length && cells.every(cell => /^:?-+:?$/.test(cell))) {
      columns = cells.length
      return line
    }
    if (columns && cells.length > columns && line.includes('|n|')) {
      const rows = line.replace(/(?<!\\)\|n\|/g, '|\n|').split('\n')
      if (rows.length > 1 && rows.every(row => tableCells(row).length === columns)) return rows.join('\n')
    }
    if (!cells.length) columns = 0
    return line
  }).join('\n')
}

const markdownComponents = {
  table: ({ children }: { children?: ReactNode }) => <div className="capstone-chat-table-scroll"><table>{children}</table></div>,
}

// CommonMark leaves some bold delimiters as literal text when CJK
// punctuation touches the next word. Work on the remaining text nodes only.
type MarkdownNode = {
  type: string
  value?: string
  children?: MarkdownNode[]
  position?: {start: {offset?: number}, end: {offset?: number}}
}

function readerEmphasis(source: string) {
  return () => (tree: MarkdownNode) => {
    function visit(parent: MarkdownNode) {
      if (!parent.children || ['strong', 'code', 'inlineCode', 'math', 'inlineMath', 'html'].includes(parent.type)) return
      parent.children = parent.children.flatMap((node): MarkdownNode[] => {
        if (node.type !== 'text') {
          visit(node)
          return [node]
        }
        const value = node.value ?? ''
        if (!value.includes('**')) return [node]
        const start = node.position?.start.offset
        const end = node.position?.end.offset
        // Escapes and entities have already been decoded. Never grant their
        // resulting asterisks formatting semantics.
        if (start === undefined || end === undefined || source.slice(start, end) !== value) return [node]
        const out: MarkdownNode[] = []
        let cursor = 0
        for (const match of value.matchAll(/\$[^$\r\n]*\$|(?<![\\*])\*\*(?!\*)([^*\r\n`]+?)(?<!\\)\*\*(?!\*)/gu)) {
          if (!match[1]) continue
          const label = match[1].trim()
          if (!/[\p{Script=Han}【】（）]/u.test(label)) continue
          // Interior padding is ambiguous for ordinary expressions. Only
          // remove it for an explicitly bracketed label.
          if (label !== match[1] && !/^【[^【】]+】$/u.test(label)) continue
          if (match.index > cursor) out.push({type: 'text', value: value.slice(cursor, match.index)})
          out.push({type: 'strong', children: [{type: 'text', value: label}]})
          cursor = match.index + match[0].length
        }
        if (!cursor) return [node]
        if (cursor < value.length) out.push({type: 'text', value: value.slice(cursor)})
        return out
      })
    }
    visit(tree)
  }
}

function ReaderMarkdown({ source }: {source: string}) {
  return <ReactMarkdown remarkPlugins={[remarkGfm, readerEmphasis(source)]} components={markdownComponents}>{source}</ReactMarkdown>
}

export default memo(function MarkdownContent({ children }: { children?: ReactNode }) {
  const markdown = recoverTableRows(typeof children === 'string' ? children : String(children ?? ''))
  const parsed = parseCheckpointFence(markdown)
  if (!parsed) {
    return <div className="capstone-chat-markdown"><ReaderMarkdown source={markdown} /></div>
  }
  return (
    <div className="capstone-chat-markdown">
      {parsed.before && <ReaderMarkdown source={parsed.before} />}
      <AlignmentCheckpointCard payload={parsed.payload} />
      {parsed.after && <ReaderMarkdown source={parsed.after} />}
    </div>
  )
})
