import { Compass } from 'lucide-react'
import './AlignmentCheckpointCard.css'

export default function AlignmentModeToggle({
  enabled,
  active,
  disabled,
  onToggle,
}: {
  enabled?: boolean
  active: boolean
  disabled?: boolean
  onToggle: (next: boolean) => void
}) {
  if (!enabled) return null
  return (
    <button
      type="button"
      className={active ? 'alignment-mode-toggle is-active' : 'alignment-mode-toggle'}
      aria-pressed={active}
      disabled={disabled}
      title={active ? '本会话已开启协作对齐。点击关闭。' : '开启后会自动核对不同写法，遇到影响结果的分歧时请你确认。'}
      onClick={() => onToggle(!active)}
    >
      <span className="alignment-mode-toggle-icon-wrap" aria-hidden="true">
        <Compass className="alignment-mode-toggle-icon" strokeWidth={active ? 2.2 : 1.8} aria-hidden="true" />
      </span>
      <span>协作对齐</span>
      {active && <span className="alignment-mode-toggle-dot" aria-hidden="true" />}
    </button>
  )
}
