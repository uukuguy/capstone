import {createContext, useContext, useLayoutEffect, useSyncExternalStore, type ReactNode} from 'react'
import {commandKey} from '../commandKey'
import type {CopilotQuickAction} from './types'

/** References include their owner and revision. Only host-admitted projections belong here. */
export interface CopilotReference {
  key: string
  label: string
  data: Record<string, unknown>
}

export interface CopilotAction {
  id: string
  label: string
  permission: string
  /** Candidate choices appear on demand in the answer, outside the toolbar. */
  candidate?: string
  /** All inputs come from the current host. Never dispatch model-supplied code. */
  input?: 'confirmed-draft'
  run: (requestId: string, draft?: string) => Promise<string> | string
}

export interface CopilotScene {
  id: string
  /** Change when the active view, grant or action target changes. */
  revision: string
  current: CopilotReference
  resolve: (key: string) => CopilotReference | undefined
  suggestions: CopilotQuickAction[]
  tools: readonly string[]
  authorize: (permission: string) => boolean
  actions: CopilotAction[]
  render?: (reference: CopilotReference) => ReactNode
  /** Optional host-owned object picker. Selection alone does not execute an action. */
  picker?: ReactNode
}

export interface CopilotReceipt {
  schema: 'capstone-copilot-receipt/1'
  requestId: string
  scene: string
  action: string
  status: 'applied' | 'unavailable' | 'failed'
  message: string
}

/** Create one registry per authenticated workspace and principal task. */
export class CopilotScenes {
  private scenes: readonly CopilotScene[] = []
  private listeners = new Set<() => void>()
  snapshot = () => this.scenes
  subscribe = (listener: () => void) => {
    this.listeners.add(listener)
    return () => { this.listeners.delete(listener) }
  }
  register(scene: CopilotScene) {
    if (this.scenes.some(item => item.id === scene.id)) throw new Error('Duplicate copilot scene')
    if (new Set(scene.actions.map(action => action.id)).size !== scene.actions.length)
      throw new Error('Duplicate copilot action')
    this.scenes = [...this.scenes, scene]
    this.listeners.forEach(listener => listener())
    return () => {
      this.scenes = this.scenes.filter(item => item !== scene)
      this.listeners.forEach(listener => listener())
    }
  }
  async invoke(source: CopilotScene, id: string, draft?: string): Promise<CopilotReceipt> {
    const requestId = commandKey()
    const base = {schema: 'capstone-copilot-receipt/1' as const, requestId, scene: source.id, action: id}
    const current = () => this.scenes.find(item => item.id === source.id && item.revision === source.revision)
    const unavailable: CopilotReceipt = {...base, status:'unavailable', message:'目标或权限已变化，请重新选择。'}
    try {
      const scene = current()
      const action = scene?.actions.find(item => item.id === id)
      const original = source.actions.find(item=>item.id===id)
      if (!scene || !action || !original || original.candidate!==action.candidate ||
        original.permission!==action.permission || original.input!==action.input ||
        !scene.authorize('read') || !scene.authorize(action.permission)) return unavailable
      if (action.input && !draft?.trim()) return unavailable
      const message = await (action.input ? action.run(requestId,draft!.trim()) : action.run(requestId))
      if (!current()?.authorize('read') || !current()?.authorize(action.permission)) return unavailable
      return {...base, status:'applied', message}
    } catch {
      return {...base, status:'failed', message:'未能确认操作结果，请检查当前视图。'}
    }
  }
}

export const CopilotSceneContext = createContext<CopilotScenes | null>(null)

export function usePublishCopilotScene(scene: CopilotScene | null) {
  const registry = useContext(CopilotSceneContext)
  useLayoutEffect(() => {
    if (scene && registry) return registry.register(scene)
  }, [scene, registry])
}

export function useCopilotScenes(registry: CopilotScenes) {
  return useSyncExternalStore(registry.subscribe, registry.snapshot, registry.snapshot)
}

/** A removed reference stays excluded when the user returns to the same object. */
export type SceneChoice = {pin?: string; excluded: readonly string[]}
export function resolveScene(scene: CopilotScene, choice?: SceneChoice) {
  const key = choice?.pin ?? scene.current.key
  if (choice?.excluded.includes(key) || !scene.authorize('read')) return undefined
  const ref = scene.resolve(key)
  return ref?.key === key ? ref : undefined
}
