interface WorkspaceEventDetails {
  'capstone-session-catalog-changed': string
  'capstone-session-released': string
  'capstone-session-cache-limit': number
  'capstone-work-selected': {threadId: string; workId: string}
}

type WorkspaceSignal =
  | 'capstone-session-created'
  | 'capstone-session-renamed'
  | 'capstone-session-pins'
  | 'capstone-thread-access-changed'
  | 'capstone-gateway-changed'

type WorkspaceEvents = {
  [K in keyof WorkspaceEventDetails]: CustomEvent<WorkspaceEventDetails[K]>
} & Record<WorkspaceSignal, Event>

declare global {
  interface WindowEventMap extends WorkspaceEvents {}
}

export function notifyWorkspace(name: WorkspaceSignal): void {
  window.dispatchEvent(new Event(name))
}

export function publishWorkspaceDetail<K extends keyof WorkspaceEventDetails>(
  name: K, detail: WorkspaceEventDetails[K],
): void {
  window.dispatchEvent(new CustomEvent(name, {detail}))
}
