export const defaultWorkspaceName='enterprise'
export const LAST_WORKSPACE_KEY='capstone.workspace.last-selected'
export function normalizeWorkspaceName(value:string){
  if(/[\p{Cc}\p{Cf}\p{Cs}]/u.test(value))throw new Error('工作空间名称无效')
  const name=value.trim().normalize('NFC')
  if(!name||Array.from(name).length>128||new TextEncoder().encode(name).byteLength>512)throw new Error('工作空间名称需为 1—128 个字符')
  return name
}
export function savedWorkspaceName():string|null{
  try{
    const raw=localStorage.getItem(LAST_WORKSPACE_KEY)
    return raw?normalizeWorkspaceName(raw):null
  }catch{return null}
}
export function rememberWorkspaceName(name:string){
  try{localStorage.setItem(LAST_WORKSPACE_KEY,normalizeWorkspaceName(name))}catch{/* Ignore unavailable storage. */}
}
export function ensureWorkspaceLocation(preferred?:string){
  const url=new URL(window.location.href)
  if(!url.searchParams.has('workspace')){
    let target=savedWorkspaceName()
    if(!target&&preferred){try{target=normalizeWorkspaceName(preferred)}catch{target=null}}
    url.searchParams.set('workspace',target||defaultWorkspaceName)
    window.history.replaceState({},'',url)
  }
  return currentWorkspaceName()
}
export function switchWorkspaceLocation(name:string){
  const next=normalizeWorkspaceName(name)
  rememberWorkspaceName(next)
  const url=new URL(window.location.href)
  url.pathname='/'
  url.searchParams.set('workspace',next)
  url.searchParams.delete('thread')
  url.searchParams.delete('thread-fixture')
  window.history.pushState({},'',url.pathname+url.search+url.hash)
  window.dispatchEvent(new PopStateEvent('popstate'))
}
export function currentWorkspaceName(){return normalizeWorkspaceName(new URLSearchParams(window.location.search).get('workspace')??defaultWorkspaceName)}
export function isWorkspaceActive(name:string){try{return currentWorkspaceName()===name}catch{return false}}
export function workspaceThreadUrl(id:string){const url=new URL(window.location.href);url.searchParams.set('workspace',currentWorkspaceName());url.searchParams.set('thread',id);url.searchParams.delete('thread-fixture');return url.pathname+url.search+url.hash}
