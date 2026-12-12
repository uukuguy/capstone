import {sha256} from 'js-sha256'
import type {CopilotReference,CopilotScene} from './scenes'

/** Bind each proposal to an exact action, host view and granted target. */
export function actionOffers(items: {scene:CopilotScene;reference?:CopilotReference}[]) {
  return items.flatMap(({scene,reference})=>{
    if(!reference||reference.key!==scene.current.key||!scene.authorize('read'))return []
    return scene.actions.filter(item=>!item.input&&scene.authorize(item.permission)).map(action=>({
      scene,action,
      token:sha256(JSON.stringify([scene.id,scene.revision,action.id,action.candidate])).slice(0,20),
    }))
  })
}

export function parseActionOffer(content:string,offered?:readonly string[]) {
  const match=/\n?\[\[capstone:([a-f0-9]{20})\]\]\s*$/.exec(content)
  if(!match||!offered?.includes(match[1]))return null
  return {text:content.slice(0,match.index).trimEnd(),token:match[1]}
}
