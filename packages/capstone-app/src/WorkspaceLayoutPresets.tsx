import './workbenchChrome.css'

export type LayoutPresetId = 'three-column' | 'split-half' | 'wide-right' | 'fullscreen'

export const LAYOUT_PRESETS: readonly {
  id: LayoutPresetId
  label: string
  accessibleLabel: string
  description: string
  share?: number
  navOpen?: boolean
  desktopOnly?: boolean
}[] = [
  { id: 'three-column', label: '三栏', accessibleLabel: '完整三栏', description: '完整三栏（左栏+对话+右栏）', share: 60, navOpen: true, desktopOnly: true },
  { id: 'split-half', label: '对半', accessibleLabel: '对半两栏', description: '对半两栏（50/50 平分）', share: 50, navOpen: false, desktopOnly: true },
  { id: 'wide-right', label: '宽右', accessibleLabel: '中宽右栏', description: '中宽右栏（40/60 宽表与图谱）', share: 40, navOpen: false, desktopOnly: true },
  { id: 'fullscreen', label: '全屏', accessibleLabel: '右栏全屏', description: '右栏全屏' },
]

/** Detect whether the current split and sidebar state match a named layout preset. */
export function detectActiveLayoutPreset({
  expanded,
  share,
  navigationOpen,
}: {
  expanded: boolean
  share: number
  navigationOpen?: boolean
}): LayoutPresetId | null {
  if (expanded) return 'fullscreen'
  for (const preset of LAYOUT_PRESETS) {
    if (preset.share === undefined) continue
    const shareMatch = Math.abs(share - preset.share) <= 2
    const navMatch = navigationOpen === undefined || preset.navOpen === undefined || navigationOpen === preset.navOpen
    if (shareMatch && navMatch) return preset.id
  }
  return null
}

/** One-click layout preset switcher rendered in the right-panel tabbar. */
export default function WorkspaceLayoutPresets({
  activePreset,
  onSelectPreset,
}: {
  activePreset: LayoutPresetId | null
  onSelectPreset: (preset: LayoutPresetId) => void
}) {
  return (
    <div className="workspace-layout-presets" role="group" aria-label="一键布局预设">
      {LAYOUT_PRESETS.map(preset => (
        <button
          key={preset.id}
          type="button"
          className={`workspace-layout-preset${preset.desktopOnly ? ' is-desktop-split' : ''}`}
          aria-label={preset.accessibleLabel}
          aria-pressed={activePreset === preset.id}
          title={preset.description}
          onClick={() => onSelectPreset(preset.id)}
        >
          {preset.label}
        </button>
      ))}
    </div>
  )
}
