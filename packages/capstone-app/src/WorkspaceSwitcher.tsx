import {useCallback, useEffect, useRef, useState} from 'react'
import {Archive, ArchiveRestore, Check, ChevronDown, Plus, Settings2, Star} from 'lucide-react'
import type {WorkspaceRecord} from './threadHttpTransport'
import {switchWorkspaceLocation} from './workspaceName'
import './WorkspaceSwitcher.css'

type WorkspaceTransport = {
  listWorkspaces?: (includeArchived?: boolean, signal?: AbortSignal) => Promise<{
    schema: 'capstone-workspaces/1'
    default_workspace: string
    workspaces: WorkspaceRecord[]
  }>
  createWorkspace?: (input: {name: string; display_name?: string; description?: string}) => Promise<WorkspaceRecord>
  updateWorkspace?: (name: string, patch: {display_name?: string; description?: string; archived?: boolean}) => Promise<WorkspaceRecord>
  setDefaultWorkspace?: (name: string) => Promise<WorkspaceRecord>
}

type Props = {
  transport?: WorkspaceTransport
  currentWorkspace: string
}

export default function WorkspaceSwitcher({transport, currentWorkspace}: Props) {
  const root = useRef<HTMLDetailsElement>(null)
  const [supported, setSupported] = useState(true)
  const [workspaces, setWorkspaces] = useState<WorkspaceRecord[]>([])
  const [defaultWorkspace, setDefaultWorkspace] = useState(currentWorkspace)
  const [showArchived, setShowArchived] = useState(false)
  const [creating, setCreating] = useState(false)
  const [newName, setNewName] = useState('')
  const [newDisplay, setNewDisplay] = useState('')
  const [newDesc, setNewDesc] = useState('')
  const [managing, setManaging] = useState(false)
  const [renameText, setRenameText] = useState('')
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState('')

  const clearForms = useCallback(() => {
    setCreating(false)
    setNewName('')
    setNewDisplay('')
    setNewDesc('')
    setError('')
  }, [])

  const reload = useCallback(async (archivedFlag = showArchived, signal?: AbortSignal) => {
    if (!transport?.listWorkspaces) return
    try {
      const page = await transport.listWorkspaces(archivedFlag, signal)
      if (signal?.aborted) return
      setSupported(true)
      setWorkspaces(page.workspaces)
      setDefaultWorkspace(page.default_workspace || currentWorkspace)
    } catch (cause) {
      if (signal?.aborted) return
      const status = (cause as {status?: number} | null)?.status
      if (status === 404) {
        setSupported(false)
      } else {
        setError(cause instanceof Error && cause.message ? cause.message : '工作空间列表加载失败。')
      }
    }
  }, [transport, showArchived, currentWorkspace])

  useEffect(() => {
    if (!transport?.listWorkspaces) return
    const controller = new AbortController()
    void reload(showArchived, controller.signal)
    return () => controller.abort()
  }, [transport, showArchived, reload])

  useEffect(() => {
    const onPointerDown = (event: PointerEvent) => {
      if (event.target instanceof Node && root.current && !root.current.contains(event.target)) {
        root.current.open = false
        clearForms()
      }
    }
    document.addEventListener('pointerdown', onPointerDown)
    return () => document.removeEventListener('pointerdown', onPointerDown)
  }, [clearForms])

  const active = workspaces.find((item) => item.name === currentWorkspace)
  const activeLabel = active?.display_name || currentWorkspace

  useEffect(() => {
    setRenameText(activeLabel)
  }, [activeLabel, currentWorkspace])

  if (!transport?.listWorkspaces || !supported) {
    return (
      <span className="workspace-identity">
        <small>WORKSPACE</small>
        <strong title={currentWorkspace}>{currentWorkspace}</strong>
      </span>
    )
  }

  const closePanel = () => {
    if (root.current) root.current.open = false
    clearForms()
  }

  const selectWorkspace = (name: string) => {
    closePanel()
    if (name !== currentWorkspace) {
      switchWorkspaceLocation(name)
    }
  }

  const submitCreate = async (event: React.FormEvent) => {
    event.preventDefault()
    if (!transport.createWorkspace || busy) return
    setBusy(true)
    setError('')
    try {
      const created = await transport.createWorkspace({
        name: newName,
        ...(newDisplay.trim() ? {display_name: newDisplay.trim()} : {}),
        ...(newDesc.trim() ? {description: newDesc.trim()} : {}),
      })
      clearForms()
      if (root.current) root.current.open = false
      switchWorkspaceLocation(created.name)
    } catch (cause) {
      setError(cause instanceof Error && cause.message ? cause.message : '创建工作空间失败。')
    } finally {
      setBusy(false)
    }
  }

  const saveRename = async (event: React.FormEvent) => {
    event.preventDefault()
    if (!transport.updateWorkspace || busy || !renameText.trim()) return
    setBusy(true)
    setError('')
    try {
      await transport.updateWorkspace(currentWorkspace, {display_name: renameText.trim()})
      await reload(showArchived)
    } catch (cause) {
      setError(cause instanceof Error && cause.message ? cause.message : '保存名称失败。')
    } finally {
      setBusy(false)
    }
  }

  const makeDefault = async () => {
    if (!transport.setDefaultWorkspace || busy) return
    setBusy(true)
    setError('')
    try {
      await transport.setDefaultWorkspace(currentWorkspace)
      await reload(showArchived)
    } catch (cause) {
      setError(cause instanceof Error && cause.message ? cause.message : '设置默认工作空间失败。')
    } finally {
      setBusy(false)
    }
  }

  const toggleArchive = async (name: string, archived: boolean) => {
    if (!transport.updateWorkspace || busy) return
    setBusy(true)
    setError('')
    try {
      await transport.updateWorkspace(name, {archived})
      if (archived && name === currentWorkspace) {
        const target = defaultWorkspace !== currentWorkspace ? defaultWorkspace : 'enterprise'
        closePanel()
        switchWorkspaceLocation(target)
        return
      }
      await reload(showArchived)
    } catch (cause) {
      setError(cause instanceof Error && cause.message ? cause.message : '更新归档状态失败。')
    } finally {
      setBusy(false)
    }
  }

  return (
    <details
      ref={root}
      className="workspace-switcher"
      onKeyDown={(event) => {
        if (event.key === 'Escape' && root.current?.open) {
          event.preventDefault()
          event.stopPropagation()
          closePanel()
          root.current.querySelector('summary')?.focus()
        }
      }}
      onToggle={() => {
        if (root.current?.open) {
          void reload(showArchived)
        } else {
          clearForms()
        }
      }}
    >
      <summary className="workspace-switcher-trigger" role="button" aria-label={`切换工作空间：${activeLabel}`}>
        <span className="workspace-identity">
          <small>WORKSPACE</small>
          <strong title={`${activeLabel} (${currentWorkspace})`}>{activeLabel}</strong>
        </span>
        <ChevronDown size={13} aria-hidden="true" />
      </summary>
      <div className="workspace-switcher-panel" aria-label="工作空间列表与管理">
        <div className="workspace-switcher-list">
          {workspaces.map((item) => (
            <div key={item.name} className={`workspace-switcher-row${item.archived ? ' is-archived' : ''}`}>
              <button
                type="button"
                className={`workspace-switcher-item${item.name === currentWorkspace ? ' is-active' : ''}`}
                disabled={item.archived}
                onClick={() => selectWorkspace(item.name)}
              >
                <span className="workspace-switcher-copy">
                  <strong>
                    {item.display_name}
                    {item.is_default && <em className="workspace-default-badge">默认</em>}
                    {item.archived && <em className="workspace-archived-badge">已归档</em>}
                  </strong>
                  <small>
                    {item.display_name !== item.name ? `${item.name} · ` : ''}
                    {item.thread_count} 个会话
                  </small>
                </span>
                {item.name === currentWorkspace && <Check size={14} aria-label="当前工作空间" />}
              </button>
              {item.archived && transport.updateWorkspace && (
                <button
                  type="button"
                  className="workspace-restore-button"
                  aria-label={`恢复工作空间 ${item.display_name}`}
                  disabled={busy}
                  onClick={() => void toggleArchive(item.name, false)}
                >
                  <ArchiveRestore size={13} aria-hidden="true" />
                  恢复
                </button>
              )}
            </div>
          ))}
        </div>

        {transport.createWorkspace && !creating && (
          <button
            type="button"
            className="workspace-create-trigger"
            disabled={busy}
            onClick={() => { setCreating(true); setError('') }}
          >
            <Plus size={14} aria-hidden="true" />
            新建工作空间
          </button>
        )}

        {creating && (
          <form className="workspace-create-form" onSubmit={(event) => void submitCreate(event)}>
            <label>
              名称（URL 标识）
              <input
                autoFocus
                required
                maxLength={128}
                placeholder="例如：grid-ops-2026"
                value={newName}
                disabled={busy}
                onChange={(event) => setNewName(event.target.value)}
              />
            </label>
            <label>
              显示名称（可选）
              <input
                maxLength={128}
                placeholder="例如：三区调度分析"
                value={newDisplay}
                disabled={busy}
                onChange={(event) => setNewDisplay(event.target.value)}
              />
            </label>
            <label>
              说明（可选）
              <input
                maxLength={500}
                placeholder="工作空间用途"
                value={newDesc}
                disabled={busy}
                onChange={(event) => setNewDesc(event.target.value)}
              />
            </label>
            <div className="workspace-form-actions">
              <button type="submit" disabled={busy || !newName.trim()}>创建并进入</button>
              <button type="button" disabled={busy} onClick={clearForms}>取消</button>
            </div>
          </form>
        )}

        <div className="workspace-manage-section">
          <div className="workspace-manage-toggles">
            <button
              type="button"
              className="workspace-manage-button"
              aria-expanded={managing}
              onClick={() => setManaging((value) => !value)}
            >
              <Settings2 size={13} aria-hidden="true" />
              管理当前空间
            </button>
            <label className="workspace-archived-toggle">
              <input
                type="checkbox"
                checked={showArchived}
                onChange={(event) => setShowArchived(event.target.checked)}
              />
              显示已归档
            </label>
          </div>
          {managing && (
            <div className="workspace-manage-body">
              {transport.updateWorkspace && (
                <form className="workspace-rename-form" onSubmit={(event) => void saveRename(event)}>
                  <label>
                    显示名称
                    <input
                      required
                      maxLength={128}
                      value={renameText}
                      disabled={busy}
                      onChange={(event) => setRenameText(event.target.value)}
                    />
                  </label>
                  <button type="submit" disabled={busy || !renameText.trim()}>保存名称</button>
                </form>
              )}
              <div className="workspace-manage-actions">
                {transport.setDefaultWorkspace && (
                  <button
                    type="button"
                    disabled={busy || Boolean(active?.is_default)}
                    onClick={() => void makeDefault()}
                  >
                    <Star size={13} aria-hidden="true" />
                    {active?.is_default ? '已是默认空间' : '设为默认空间'}
                  </button>
                )}
                {transport.updateWorkspace && (
                  <button
                    type="button"
                    disabled={busy || Boolean(active?.is_default)}
                    onClick={() => void toggleArchive(currentWorkspace, true)}
                  >
                    <Archive size={13} aria-hidden="true" />
                    归档此空间
                  </button>
                )}
              </div>
            </div>
          )}
        </div>

        {error && <p className="workspace-switcher-error" role="alert">{error}</p>}
      </div>
    </details>
  )
}
