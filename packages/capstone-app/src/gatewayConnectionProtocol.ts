import {parseGatewayConnectionStatus} from './threadInput'
import type {GatewayConnections,GatewayConnectionEntry,GatewayProbe} from './gatewayConnectionTypes'

const record=(value:unknown):Record<string,unknown>=>{if(!value||typeof value!=='object'||Array.isArray(value))throw new Error('网关连接信息无效');return value as Record<string,unknown>}
const text=(value:unknown)=>{if(typeof value!=='string'||!value||value.length>2048||/[\u0000-\u001f\u007f]/.test(value))throw new Error('网关连接信息无效');return value}
function address(value:unknown){
  const raw=text(value),url=new URL(raw)
  if(!['http:','https:'].includes(url.protocol)||url.username||url.password||url.search||url.hash)throw new Error('网关地址无效')
  return raw
}
export function parseGatewayConnections(value:unknown):GatewayConnections{
  const item=record(value)
  if(item.schema!=='capstone-gateway-connections/1'||!Number.isSafeInteger(item.revision)||Number(item.revision)<0||typeof item.checking!=='boolean'||!Array.isArray(item.entries))throw new Error('网关连接信息无效')
  const entries:GatewayConnectionEntry[]=item.entries.map(value=>{
    const row=record(value)
    if(!['unknown','checking','connected','disconnected'].includes(String(row.status)))throw new Error('网关状态无效')
    const contract=row.contract===undefined?undefined:record(row.contract)
    if(contract&&typeof contract.available!=='boolean')throw new Error('网关契约状态无效')
    return {id:text(row.id),label:text(row.label),url:address(row.url),status:row.status as GatewayConnectionEntry['status'],
      ...(contract?{contract:{available:contract.available as boolean,revision:text(contract.revision),checked_at:text(contract.checked_at),
        ...(contract.reason===undefined?{}:{reason:text(contract.reason)})}}:{}),
      ...(row.checked_at===undefined?{}:{checked_at:text(row.checked_at)}),...(row.error===undefined?{}:{error:text(row.error)}),
      ...(typeof row.bound_thread_count==='number'&&Number.isSafeInteger(row.bound_thread_count)&&row.bound_thread_count>=0?{bound_thread_count:row.bound_thread_count}:{}),
      ...(row.identity===undefined?{}:{identity:parseGatewayConnectionStatus(row.identity)})}
  })
  if(new Set(entries.map(entry=>entry.id)).size!==entries.length)throw new Error('网关实例重复')
  const selected=item.selected_id===undefined?undefined:text(item.selected_id)
  if(selected&&!entries.some(entry=>entry.id===selected))throw new Error('所选网关不存在')
  const defaultId=item.default_id===undefined?undefined:text(item.default_id)
  if(defaultId&&!entries.some(entry=>entry.id===defaultId))throw new Error('默认网关不存在')
  if(item.locked!==undefined&&typeof item.locked!=='boolean')throw new Error('会话网关锁定状态无效')
  return {schema:'capstone-gateway-connections/1',revision:Number(item.revision),entries,checking:item.checking,...(selected?{selected_id:selected}:{}),
    ...(defaultId?{default_id:defaultId}:{}),...(item.locked===undefined?{}:{locked:item.locked}),...(item.bound_instance===undefined?{}:{bound_instance:parseGatewayConnectionStatus(item.bound_instance)})}
}
export function parseGatewayProbe(value:unknown):GatewayProbe{
  const item=record(value)
  return {url:address(item.url),identity:parseGatewayConnectionStatus(item.identity)}
}
