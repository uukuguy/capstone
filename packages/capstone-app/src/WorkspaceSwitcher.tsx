import {useCallback,useEffect,useMemo,useRef,useState} from 'react'
import {Archive,ArchiveRestore,Check,ChevronDown,Lock,Plus,Settings2,Star,Trash2,UserPlus,Users} from 'lucide-react'
import {authUpdatePreferences} from './authClient'
import {getAuthSession,isAccountAuthMode,setAuthSession,type AuthUser} from './threadAccess'
import type {WorkspaceMemberCandidate,WorkspaceMemberRecord,WorkspaceMemberRole,WorkspaceRecord,WorkspaceVisibility} from './threadHttpTransport'
import {switchWorkspaceLocation} from './workspaceName'
import './WorkspaceSwitcher.css'

export function isAdminWorkspaceVisit(user: AuthUser | null | undefined, item?: WorkspaceRecord) {
  return Boolean(user?.role === 'admin' && item?.is_personal && item.owner_user_id && item.owner_user_id !== user.user_id)
}

type WorkspaceTransport = {
  listWorkspaces?: (includeArchived?: boolean, signal?: AbortSignal) => Promise<{
    schema: 'capstone-workspaces/1'
    default_workspace: string
    workspaces: WorkspaceRecord[]
  }>
  createWorkspace?: (input: {name: string; display_name?: string; description?: string; visibility?: WorkspaceVisibility}) => Promise<WorkspaceRecord>
  updateWorkspace?: (name: string, patch: {display_name?: string; description?: string; archived?: boolean; visibility?: WorkspaceVisibility}) => Promise<WorkspaceRecord>
  setDefaultWorkspace?: (name: string) => Promise<WorkspaceRecord>
  listWorkspaceMembers?: (name: string, signal?: AbortSignal) => Promise<WorkspaceMemberRecord[]>
  listMemberCandidates?: (name: string, query?: string, signal?: AbortSignal) => Promise<WorkspaceMemberCandidate[]>
  upsertWorkspaceMember?: (name: string, userId: string, role: WorkspaceMemberRole) => Promise<WorkspaceMemberRecord>
  removeWorkspaceMember?: (name: string, userId: string) => Promise<void>
}

const ROLE_LABELS: Record<WorkspaceMemberRole, string> = {
  owner: '所有者',
  editor: '编辑',
  viewer: '只读',
}

type Props = {
  transport?: WorkspaceTransport
  currentWorkspace: string
  authUser?: AuthUser | null
  apiOrigin?: string
  onActiveWorkspaceChange?: (workspace: WorkspaceRecord | undefined) => void
}

export default function WorkspaceSwitcher({transport, currentWorkspace, authUser = null, apiOrigin = '', onActiveWorkspaceChange}: Props) {
  const root = useRef<HTMLDetailsElement>(null)
  const [supported, setSupported] = useState(true)
  const [workspaces, setWorkspaces] = useState<WorkspaceRecord[]>([])
  const [workspacesLoaded, setWorkspacesLoaded] = useState(false)
  const [defaultWorkspace, setDefaultWorkspace] = useState(currentWorkspace)
  const [showArchived, setShowArchived] = useState(false)
  const [creating, setCreating] = useState(false)
  const [newName, setNewName] = useState('')
  const [newDisplay, setNewDisplay] = useState('')
  const [newDesc, setNewDesc] = useState('')
  const [newVisibility, setNewVisibility] = useState<WorkspaceVisibility>('shared')
  const [managing, setManaging] = useState(false)
  const [renameText, setRenameText] = useState('')
  const [members, setMembers] = useState<WorkspaceMemberRecord[]>([])
  const [membersLoading, setMembersLoading] = useState(false)
  const [candidates, setCandidates] = useState<WorkspaceMemberCandidate[]>([])
  const [candidateQuery, setCandidateQuery] = useState('')
  const [selectedCandidate, setSelectedCandidate] = useState('')
  const [addRole, setAddRole] = useState<WorkspaceMemberRole>('editor')
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState('')
  const accountMode = isAccountAuthMode() || Boolean(authUser)

  const clearForms = useCallback(() => {
    setCreating(false)
    setNewName('')
    setNewDisplay('')
    setNewDesc('')
    setNewVisibility('shared')
    setError('')
  }, [])

  const reload = useCallback(async (archivedFlag = showArchived, signal?: AbortSignal) => {
    if (!transport?.listWorkspaces) return
    try {
      const page = await transport.listWorkspaces(archivedFlag, signal)
      if (signal?.aborted) return
      setSupported(true)
      setWorkspaces(page.workspaces)
      setWorkspacesLoaded(true)
      setDefaultWorkspace(page.default_workspace || currentWorkspace)
    } catch (cause) {
      if (signal?.aborted) return
      const status = (cause as {status?: number} | null)?.status
      if (status === 404) {
        setSupported(false)
        setWorkspacesLoaded(true)
      } else {
        setError(cause instanceof Error && cause.message ? cause.message : '工作空间列表加载失败。')
      }
    }
  }, [transport, showArchived, currentWorkspace])

  const loadMembers = useCallback(async (signal?: AbortSignal) => {
    if (!transport?.listWorkspaceMembers) return
    setMembersLoading(true)
    try {
      const rows = await transport.listWorkspaceMembers(currentWorkspace, signal)
      if (!signal?.aborted) setMembers(rows)
    } catch (cause) {
      if (!signal?.aborted) {
        setError(cause instanceof Error && cause.message ? cause.message : '成员列表加载失败。')
      }
    } finally {
      if (!signal?.aborted) setMembersLoading(false)
    }
  }, [transport, currentWorkspace])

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
  const isAdminVisit = (item?: WorkspaceRecord) => isAdminWorkspaceVisit(authUser, item)
  const visiting = isAdminVisit(active)
  const canManage = !visiting && (!active?.my_role || active.my_role === 'owner' || authUser?.role === 'admin')
  const canSetGlobalDefault = !visiting && (!accountMode || authUser?.role === 'admin')
  const canArchive = canManage && !active?.is_default && !active?.is_personal
  const canManageMembers = accountMode && Boolean(active && !active.is_personal && canManage && transport?.listWorkspaceMembers)

  useEffect(() => {
    setRenameText(activeLabel)
  }, [activeLabel, currentWorkspace])

  useEffect(() => {
    if (workspacesLoaded) {
      onActiveWorkspaceChange?.(active)
    }
  }, [workspacesLoaded, active, onActiveWorkspaceChange])

  useEffect(() => {
    if (!managing || !canManageMembers) return
    const controller = new AbortController()
    void loadMembers(controller.signal)
    return () => controller.abort()
  }, [managing, canManageMembers, loadMembers])

  useEffect(() => {
    if (!managing || !canManageMembers || !transport?.listMemberCandidates) return
    const controller = new AbortController()
    void transport.listMemberCandidates(currentWorkspace, candidateQuery, controller.signal).then((rows) => {
      if (controller.signal.aborted) return
      setCandidates(rows)
    }).catch(() => {
      if (!controller.signal.aborted) setCandidates([])
    })
    return () => controller.abort()
  }, [managing, canManageMembers, transport, currentWorkspace, candidateQuery, members])

  const availableCandidates = useMemo(() => {
    const memberIds = new Set(members.map((m) => m.user_id))
    return candidates.filter((c) => !memberIds.has(c.user_id))
  }, [candidates, members])

  useEffect(() => {
    if (availableCandidates.length === 0) {
      setSelectedCandidate('')
    } else if (!availableCandidates.some((c) => c.user_id === selectedCandidate)) {
      setSelectedCandidate(availableCandidates[0].user_id)
    }
  }, [availableCandidates, selectedCandidate])

  const persistDefaultWorkspace = useCallback((name: string) => {
    if (!authUser) return
    const resolvedOrigin = apiOrigin || import.meta.env.VITE_API_ORIGIN || ''
    void authUpdatePreferences(resolvedOrigin, {default_workspace: name}).then((updatedUser) => {
      const session = getAuthSession()
      if (session.user?.user_id === updatedUser.user_id) {
        setAuthSession({...session, user: updatedUser})
      }
    }).catch(() => {
      // Keep workspace navigation responsive even if preference sync fails.
    })
  }, [authUser, apiOrigin])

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
      const targetItem = workspaces.find((item) => item.name === name)
      if (!targetItem?.archived && !isAdminVisit(targetItem)) {
        persistDefaultWorkspace(name)
      }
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
        ...(accountMode ? {visibility: newVisibility} : {}),
      })
      clearForms()
      if (root.current) root.current.open = false
      persistDefaultWorkspace(created.name)
      switchWorkspaceLocation(created.name)
    } catch (cause) {
      setError(cause instanceof Error && cause.message ? cause.message : '创建工作空间失败。')
    } finally {
      setBusy(false)
    }
  }

  const saveRename = async (event: React.FormEvent) => {
    event.preventDefault()
    if (!transport.updateWorkspace || !canManage || busy || !renameText.trim()) return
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
    if (!transport.setDefaultWorkspace || !canSetGlobalDefault || busy) return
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

  const makePersonalDefault = async () => {
    if (!authUser || busy) return
    setBusy(true)
    setError('')
    try {
      const resolvedOrigin = apiOrigin || import.meta.env.VITE_API_ORIGIN || ''
      const updatedUser = await authUpdatePreferences(resolvedOrigin, {default_workspace: currentWorkspace})
      const session = getAuthSession()
      setAuthSession({...session, user: updatedUser})
    } catch (cause) {
      setError(cause instanceof Error && cause.message ? cause.message : '设置个人默认空间失败。')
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
        const target = authUser?.personal_workspace || (defaultWorkspace !== currentWorkspace ? defaultWorkspace : 'enterprise')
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

  const handleAddMember = async () => {
    if (!transport.upsertWorkspaceMember || !selectedCandidate || busy) return
    setBusy(true)
    setError('')
    try {
      await transport.upsertWorkspaceMember(currentWorkspace, selectedCandidate, addRole)
      setCandidateQuery('')
      await loadMembers()
      await reload(showArchived)
    } catch (cause) {
      setError(cause instanceof Error && cause.message ? cause.message : '添加成员失败。')
    } finally {
      setBusy(false)
    }
  }

  const handleChangeMemberRole = async (userId: string, role: WorkspaceMemberRole) => {
    if (!transport.upsertWorkspaceMember || busy) return
    setBusy(true)
    setError('')
    try {
      await transport.upsertWorkspaceMember(currentWorkspace, userId, role)
      await loadMembers()
    } catch (cause) {
      setError(cause instanceof Error && cause.message ? cause.message : '修改成员角色失败。')
    } finally {
      setBusy(false)
    }
  }

  const handleRemoveMember = async (userId: string) => {
    if (!transport.removeWorkspaceMember || busy) return
    setBusy(true)
    setError('')
    try {
      await transport.removeWorkspaceMember(currentWorkspace, userId)
      await loadMembers()
      await reload(showArchived)
    } catch (cause) {
      setError(cause instanceof Error && cause.message ? cause.message : '移除成员失败。')
    } finally {
      setBusy(false)
    }
  }

  const personalWorkspaces = workspaces.filter((item) => !isAdminVisit(item) && (item.is_personal || item.visibility === 'private'))
  const otherPersonalWorkspaces = workspaces.filter(isAdminVisit)
  const sharedWorkspaces = workspaces.filter((item) => !(item.is_personal || item.visibility === 'private'))
  const showGroups = accountMode || personalWorkspaces.length > 0

  const renderWorkspaceRow = (item: WorkspaceRecord) => {
    const isPrivate = Boolean(item.is_personal || item.visibility === 'private')
    const canRestore = Boolean(!isAdminVisit(item) && item.archived && transport.updateWorkspace && (!item.my_role || item.my_role === 'owner' || authUser?.role === 'admin'))
    return (
      <div key={item.name} className={`workspace-switcher-row${item.archived ? ' is-archived' : ''}`}>
        <button
          type="button"
          className={`workspace-switcher-item${item.name === currentWorkspace ? ' is-active' : ''}`}
          disabled={item.archived}
          onClick={() => selectWorkspace(item.name)}
        >
          <span className="workspace-switcher-copy">
            <strong>
              {showGroups && (
                <span className="workspace-visibility-icon" aria-hidden="true">
                  {isPrivate ? <Lock size={11} /> : <Users size={11} />}
                </span>
              )}
              {item.display_name}
              {item.is_personal && <em className="workspace-personal-badge">个人</em>}
              {!item.is_personal && item.visibility === 'private' && <em className="workspace-personal-badge">私有</em>}
              {item.is_default && <em className="workspace-default-badge">默认</em>}
              {item.my_role && !item.is_personal && (
                <em className="workspace-role-badge" data-role={item.my_role}>{ROLE_LABELS[item.my_role]}</em>
              )}
              {item.archived && <em className="workspace-archived-badge">已归档</em>}
            </strong>
            <small>
              {item.display_name !== item.name ? `${item.name} · ` : ''}
              {item.thread_count} 个会话
            </small>
          </span>
          {item.name === currentWorkspace && <Check size={14} aria-label="当前工作空间" />}
        </button>
        {canRestore && (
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
    )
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
          <small>{visiting ? '管理员访问' : 'WORKSPACE'}</small>
          <strong title={`${activeLabel} (${currentWorkspace})`}>{activeLabel}</strong>
          {active?.my_role === 'viewer' && <em className="workspace-readonly-pill">只读</em>}
        </span>
        <ChevronDown size={13} aria-hidden="true" />
      </summary>
      <div className="workspace-switcher-panel" aria-label="工作空间列表与管理">
        {showGroups ? (
          <div className="workspace-switcher-groups">
            {personalWorkspaces.length > 0 && (
              <div className="workspace-switcher-group">
                <div className="workspace-group-label">个人空间</div>
                <div className="workspace-switcher-list">{personalWorkspaces.map(renderWorkspaceRow)}</div>
              </div>
            )}
            {otherPersonalWorkspaces.length > 0 && (
              <div className="workspace-switcher-group">
                <div className="workspace-group-label">其他用户的个人空间</div>
                <div className="workspace-switcher-list">{otherPersonalWorkspaces.map(renderWorkspaceRow)}</div>
              </div>
            )}
            {sharedWorkspaces.length > 0 && (
              <div className="workspace-switcher-group">
                <div className="workspace-group-label">共享空间</div>
                <div className="workspace-switcher-list">{sharedWorkspaces.map(renderWorkspaceRow)}</div>
              </div>
            )}
          </div>
        ) : (
          <div className="workspace-switcher-list">
            {workspaces.map(renderWorkspaceRow)}
          </div>
        )}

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
            {accountMode && (
              <label>
                可见性
                <select
                  aria-label="空间可见性"
                  value={newVisibility}
                  disabled={busy}
                  onChange={(event) => setNewVisibility(event.target.value as WorkspaceVisibility)}
                >
                  <option value="shared">共享空间（团队协作）</option>
                  <option value="private">个人私有</option>
                </select>
              </label>
            )}
            <div className="workspace-form-actions">
              <button type="submit" disabled={busy || !newName.trim()}>创建并进入</button>
              <button type="button" disabled={busy} onClick={clearForms}>取消</button>
            </div>
          </form>
        )}

        <div className="workspace-manage-section">
          <div className="workspace-manage-toggles">
            {!visiting && <button
              type="button"
              className="workspace-manage-button"
              aria-expanded={managing}
              onClick={() => setManaging((value) => !value)}
            >
              <Settings2 size={13} aria-hidden="true" />
              管理当前空间
            </button>}
            <label className="workspace-archived-toggle">
              <input
                type="checkbox"
                checked={showArchived}
                onChange={(event) => setShowArchived(event.target.checked)}
              />
              显示已归档
            </label>
          </div>
          {managing && !visiting && (
            <div className="workspace-manage-body">
              {!canManage && active?.my_role && (
                <p className="workspace-manage-role-note">
                  当前权限为「{ROLE_LABELS[active.my_role]}」，仅空间所有者或管理员可修改空间设置。
                </p>
              )}
              {transport.updateWorkspace && canManage && (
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
                {accountMode && authUser && (
                  <button
                    type="button"
                    disabled={busy || authUser.default_workspace === currentWorkspace}
                    onClick={() => void makePersonalDefault()}
                  >
                    <Star size={13} aria-hidden="true" />
                    {authUser.default_workspace === currentWorkspace ? '已是我的默认' : '设为我的默认'}
                  </button>
                )}
                {transport.setDefaultWorkspace && canSetGlobalDefault && (
                  <button
                    type="button"
                    disabled={busy || Boolean(active?.is_default)}
                    onClick={() => void makeDefault()}
                  >
                    <Star size={13} aria-hidden="true" />
                    {active?.is_default ? '已是默认空间' : '设为默认空间'}
                  </button>
                )}
                {transport.updateWorkspace && canManage && (
                  <button
                    type="button"
                    disabled={busy || !canArchive}
                    title={active?.is_personal ? '个人主空间不可归档' : active?.is_default ? '默认空间不可归档' : undefined}
                    onClick={() => void toggleArchive(currentWorkspace, true)}
                  >
                    <Archive size={13} aria-hidden="true" />
                    归档此空间
                  </button>
                )}
              </div>

              {canManageMembers && (
                <section className="workspace-members-panel" aria-label="成员管理">
                  <div className="workspace-members-header">
                    <strong>成员管理</strong>
                    {membersLoading && <small>加载中…</small>}
                  </div>
                  <div className="workspace-members-list">
                    {members.map((member) => {
                      const label = member.username || member.user_id
                      return (
                        <div key={member.user_id} className="workspace-member-row">
                          <span className="workspace-member-info">
                            <strong>{member.display_name || label}</strong>
                            <small>@{label}</small>
                          </span>
                          <div className="workspace-member-controls">
                            <select
                              aria-label={`成员角色 ${label}`}
                              value={member.role}
                              disabled={busy}
                              onChange={(event) => void handleChangeMemberRole(member.user_id, event.target.value as WorkspaceMemberRole)}
                            >
                              <option value="owner">所有者</option>
                              <option value="editor">编辑</option>
                              <option value="viewer">只读</option>
                            </select>
                            <button
                              type="button"
                              className="workspace-member-remove"
                              aria-label={`移除成员 ${label}`}
                              disabled={busy}
                              onClick={() => void handleRemoveMember(member.user_id)}
                            >
                              <Trash2 size={12} aria-hidden="true" />
                            </button>
                          </div>
                        </div>
                      )
                    })}
                    {!membersLoading && members.length === 0 && (
                      <p className="workspace-members-empty">暂无显式成员记录。</p>
                    )}
                  </div>
                  {transport.upsertWorkspaceMember && (
                    <div className="workspace-member-add">
                      <input
                        type="search"
                        aria-label="搜索候选成员"
                        placeholder="搜索用户名或姓名…"
                        value={candidateQuery}
                        disabled={busy}
                        onChange={(event) => setCandidateQuery(event.target.value)}
                      />
                      <div className="workspace-member-add-controls">
                        <select
                          aria-label="选择成员"
                          value={selectedCandidate}
                          disabled={busy || availableCandidates.length === 0}
                          onChange={(event) => setSelectedCandidate(event.target.value)}
                        >
                          {availableCandidates.length === 0
                            ? <option value="">无可选成员</option>
                            : availableCandidates.map((c) => (
                                <option key={c.user_id} value={c.user_id}>{c.display_name} (@{c.username})</option>
                              ))}
                        </select>
                        <select
                          aria-label="新增成员角色"
                          value={addRole}
                          disabled={busy}
                          onChange={(event) => setAddRole(event.target.value as WorkspaceMemberRole)}
                        >
                          <option value="editor">编辑</option>
                          <option value="viewer">只读</option>
                          <option value="owner">所有者</option>
                        </select>
                        <button
                          type="button"
                          disabled={busy || !selectedCandidate}
                          onClick={() => void handleAddMember()}
                        >
                          <UserPlus size={12} aria-hidden="true" />
                          添加
                        </button>
                      </div>
                    </div>
                  )}
                </section>
              )}
            </div>
          )}
        </div>

        {error && <p className="workspace-switcher-error" role="alert">{error}</p>}
      </div>
    </details>
  )
}
