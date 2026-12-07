import './workbenchChrome.css'

export type LayoutPresetId = 'three-column' | 'split-half' | 'wide-right' | 'fullscreen'

export type LayoutPreset = {
  id: LayoutPresetId
  label: string
  accessibleLabel: string
  description: string
  share?: number
  shareWhenNavOpen?: number
  navOpen?: boolean
  desktopOnly?: boolean
}

export const LAYOUT_PRESETS: readonly LayoutPreset[] = [
  { id: 'three-column', label: '三栏', accessibleLabel: '完整三栏', description: '完整三栏（左栏+对话+右栏，60/40）', share: 60, navOpen: true, desktopOnly: true },
  { id: 'split-half', label: '对半', accessibleLabel: '对半分栏', description: '对半分栏（左栏展开 46/54，左栏收起 50/50）', share: 50, shareWhenNavOpen: 46, desktopOnly: true },
  { id: 'wide-right', label: '宽右', accessibleLabel: '中宽右栏', description: '中宽右栏（左栏展开 35/65，左栏收起 40/60）', share: 40, shareWhenNavOpen: 35, desktopOnly: true },
  { id: 'fullscreen', label: '全屏', accessibleLabel: '右栏全屏', description: '右栏全屏' },
]

export function resolvePresetShare(
  preset: Pick<LayoutPreset, 'share' | 'shareWhenNavOpen'>,
  navigationOpen?: boolean,
): number | undefined {
  if (navigationOpen === true && preset.shareWhenNavOpen !== undefined) {
    return preset.shareWhenNavOpen
  }
  return preset.share
}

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
    const targetShare = resolvePresetShare(preset, navigationOpen)
    if (targetShare === undefined) continue
    const shareMatch = Math.abs(share - targetShare) <= 2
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
