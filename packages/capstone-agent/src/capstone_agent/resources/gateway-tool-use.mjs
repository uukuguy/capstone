// Gateway publications own selection policy. Hints never grant tools.
import {readFileSync} from 'node:fs';
const summaryChars=JSON.parse(readFileSync(new URL('./application-capacity.json',import.meta.url),'utf8')).limits.tool_summary_chars;
const ledgers=new WeakMap();
export function createGatewayUseLedger(){
  const observations=new Map();
  return {record(tool,ref,observation){
      if(typeof tool!=='string'||typeof ref!=='string'||!ref)return;
      const old=observations.get(ref);
      if(old&&(old.tool!==tool||observation&&old.observation&&
          old.observation.reference.sha256!==observation.reference.sha256))throw Error('Observation reference identity changed');
      observations.set(ref,{tool,observation:old?.observation??(observation?structuredClone(observation):undefined)});
    },
    has(tool,ref){return observations.get(ref)?.tool===tool;},
    issued(ref){return Boolean(observations.get(ref)?.observation);},
    resolve(ref){return structuredClone(observations.get(ref)?.observation);}};
}
export function gatewayUseLedger(config){
  if(!ledgers.has(config))ledgers.set(config,createGatewayUseLedger());
  return ledgers.get(config);
}

export function compositionSelection(config,action){
  if(!config.workRuntime)return;
  if(!action)return ()=>({revision:config.workRevision,receipts:config.workReceipts});
  // A graph child has a fresh config, ledger and working directory for each
  // execution. Its direct reads never appear in the parent's Work selection.
  const ledger=gatewayUseLedger(config),revision=action.execution_revision;
  return ()=>({revision,receipts:{has:ref=>ledger.issued(ref)}});
}
export function gatewayToolGroup(publication){
  const group=publication?._meta?.['data-gateway/toolset'];
  return typeof group==='string'&&group.length>0&&group.length<=128?group:undefined;
}
// Compatibility projection: names do not imply an access class.
export function gatewayToolAccess(){return 'published_operation';}

const SLICE_VIEW_INDEX_OPERATION='list_slice_views';
function capabilitySemantics(publication){
  return publication?._meta?.['data-gateway/capability']?.semantics??publication?.progressive?.capability?.semantics;
}
function verifiedCoverageEntries(publication,verifiedViewSummary){
  if(publication?.name!==SLICE_VIEW_INDEX_OPERATION)return;
  if(!verifiedViewSummary||typeof verifiedViewSummary!=='object')return;
  if(!Number.isInteger(verifiedViewSummary.total_verified)||verifiedViewSummary.total_verified<=0)return;
  const coverage=verifiedViewSummary.coverage_by_entity;
  return Array.isArray(coverage)&&coverage.length>0?coverage:undefined;
}
export function gatewayIntentText(publication,verifiedViewSummary,viewSearchAliases){
  const sem=capabilitySemantics(publication)??{};
  const parts=['applicable_questions','search_aliases','synonyms','exploration']
    .map(k=>sem[k]).filter(Boolean).map(v=>typeof v==='string'?v:JSON.stringify(v));
  const coverage=verifiedCoverageEntries(publication,verifiedViewSummary);
  if(coverage)parts.push(JSON.stringify(coverage));
  if(publication?.name===SLICE_VIEW_INDEX_OPERATION&&Array.isArray(viewSearchAliases)&&viewSearchAliases.length){
    parts.push(JSON.stringify(viewSearchAliases));
  }
  return parts.join(' ');
}
export function gatewayExplicitCompanions(publication){
  const explicit=capabilitySemantics(publication)?.companion_tools;
  return Array.isArray(explicit)?explicit.filter(item=>typeof item==='string'):[];
}

export function gatewaySearchMetadata(metadata,publication,verifiedViewSummary){
  const capability=metadata._meta?.['data-gateway/capability'];
  let result=metadata;
  if(capability?.summary_version==='capability-summary/1'&&Array.isArray(capability.semantics?.out_of_scope)){
    const semantics={...capability.semantics};
    delete semantics.out_of_scope;
    result={...result,_meta:{...result._meta,'data-gateway/capability':{...capability,semantics}}};
  }
  const coverage=verifiedCoverageEntries(publication,verifiedViewSummary);
  if(coverage)result={...result,verified_view_coverage:coverage};
  return JSON.stringify(result);
}

// This versioned gateway declaration is adapted here, not in the neutral Kernel.
// Preserve whole values: cutting a condition mid-sentence can reverse its meaning.
export function gatewaySelectionSummary(publication,maxChars=summaryChars){
  const capability=publication?._meta?.['data-gateway/capability']??publication?.progressive?.capability;
  if(capability?.summary_version!=='capability-summary/1'||capability.declaration_basis!=='provider_declared')return;
  const semantics=capability.semantics;
  if(!semantics||typeof semantics!=='object'||Array.isArray(semantics))return;
  const keys=['out_of_scope','execution_choice','prerequisites','applicable_questions','exploration',
    'input_reference_kinds','output_reference_kinds','composition_constraints','budgets','pagination']
    .filter(key=>Object.hasOwn(semantics,key)&&semantics[key]!==null);
  if(!keys.length)return;
  let result={basis:'provider_declared',fields:{},omitted_fields:keys};
  if(JSON.stringify(result).length>maxChars){
    const omitted={partial:true};
    return JSON.stringify(omitted).length<=maxChars?omitted:undefined;
  }
  for(const key of keys){
    const candidate={...result,fields:{...result.fields,[key]:semantics[key]},
      omitted_fields:result.omitted_fields.filter(name=>name!==key)};
    if(JSON.stringify(candidate).length<=maxChars)result=candidate;
  }
  return structuredClone(result);
}
export function gatewayToolDescription(publication,maxChars=summaryChars){
  const description=publication.description??publication.name;
  const selection=gatewaySelectionSummary(publication,maxChars);
  return selection?description+'\nProvider-declared selection conditions (omitted fields require tools.describe): '+JSON.stringify(selection):description;
}
export const gatewayToolUseGuidance=[
 'Before searching or calling a service, match the requested subject, data scope and source requirements to its published purpose. A shared term, place or metric does not establish coverage. Select a source whose published scope fits the request, such as public information or business records and operational evidence. If no authorized source matches, state the limitation without probing unrelated services.',
 'Use the current admitted capability index and published provider, selection, preference and fallback rules. Read a discovery response only for information missing from that index or accepted context. Reuse exact contracts without repeated discovery. Do not infer policy from names.',
 'Compose ordinary synchronous operations from exact published contracts. When multiple independent requests have complete known arguments, submit agent_tools_execute with calls:[{id,tool,arguments},...] together; no program or tools fields are needed. This applies to any independent parameter set, not a particular business topic. Process returned refs and construct dependent requests in a later stage or program. In program mode use tools.batch for independent requests and tools.call for genuine dependencies. Follow returned guidance and preserve actual observation references.',
 'Before expanding a retrieval, relate each selected object, time window and resolution to a requested comparison or output. A discovered catalog is not a requirement to retrieve every entry. Use published overview or aggregate capabilities when they can establish coverage; then retrieve detail for the selected scope. Keep any needed baseline or event windows explicit. If selected objects or windows each need sequential pagination, use tools.map over the independent chains and await each chain\'s actual returned cursor inside its mapper. Do not run the entire cross-object retrieval as an outer serial await loop. Read tools.help() in the program for exact helper signatures; do not invent helper names or source fields.',
 'Reuse saved observations for inspection, calculations and product construction. Saving or inspecting an existing result does not require repeating its source query. Read bounded fields or array pages by their issued references instead of copying whole results into model context. A bounded display request does not automatically require full-dataset profiling, extra statistics or file export. Deliver the requested projection and its provenance; expand only when the instruction or unresolved evidence requires it. If a product is needed, derive it from issued observations rather than reconstructing arrays from answer text.',
 'Within this instruction, composition reuses an exact successful status=ok request only when the published tool declares both readOnlyHint and idempotentHint. The result carries reused=true, its original ref and observed_at; it is not a new source observation. tools.call(name,args,{refresh_reason:reason}) or tools.batch(calls,{refresh_reason:reason}) explicitly rereads when newer data is required. tools.follow always executes the returned action, including polling. Failures and partial results are not reused. Unknown tool semantics do not imply reuse eligibility.',
 'Every completed composition exposes completed_calls, including successful and reused references. When local transformation or export is wrong, repair it from these observations rather than rebuilding the retrieval. Large manifests remain readable through the issued full_result object. A composition observation contains result and completed_calls; it is not the underlying business response.',
 'Use only the source-processing helpers needed by the requested output. Use tools.call results directly when the admitted response contract provides the needed fields. When structure is unknown, tools.inspect(ref,pointer) establishes actual field pointers and tools.read selects bounded values; inspect, select and repair a local pointer in the same program when no new semantic decision is needed. These helpers do not require separate model turns. Do not guess file-envelope paths or continue to another source call after a failed result. For a requested CSV, tools.table({name,sources:[{ref,pointer}],columns:[{name,pointer,type,nullable?}],minimum_rows?}) takes pointers to source arrays and row-relative column pointers. Types are string, number, integer, boolean, date (YYYY-MM-DD), datetime (ISO timestamp with timezone). No implicit coercion, missing fields, invalid dates or silent row drops. It returns path, manifest_path, rows and source hashes only after all rows pass; failures preserve source refs and publish no table. A reader-facing answer alone does not require a table export.',
 'A selected returned action can be executed with tools.follow using its exact issued observation ref and pointer. The host copies its arguments unchanged and checks current grants and schema. Preserve source result references inside those arguments; they are not interchangeable with observation refs. Continue deterministic dependent actions in the same program when actual returned results supply all arguments; return to the model for unresolved selection or interpretation, not merely to copy known parameters. tools.help publishes exact helper signatures; python and tools.python are the same JSON-stdin private-workspace helper.',
 'For a new retrieval scope, tools.plan(calls,{purpose,output,basis_refs}) checks the exact call list and available successful observations without executing or reserving calls. Put the same optional plan on tools.batch. It reports distinct requests, duplicates and existing refs. Explain how the chosen scope supports the requested output; inspect availability evidence before expanding a new measurement. The host checks references and contracts, not the truth of a business selection. Do not infer that every catalog object must be retrieved.',
 'Direct calls return observation_ref. Composition read, inspect and saveContext use that task-issued call/source reference with the structured result at the root, as tools.call and full_result reads do. Original evidence files keep their bytes but the access helpers normalize the transport envelope. Reuse returned identifiers unchanged. References not issued by this task are unavailable, even if their text looks valid.',
 'For unfamiliar business semantics, validate one bounded call and its returned status before expanding retrieval; reuse an existing successful observation when it establishes the same shape and scope. Do not execute a probe merely to check input schema: composition tools.describe reads the frozen contract and batch preflight validates all arguments before invocation. Correct invalid arguments before retrying. Stop a batch on a shared contract error. If no supported correction is available, retain the gap and continue other useful work.',
 'Discovery guidance is not authorization. Use only task-granted tools within current bounds. Do not invent tool defects or infer that other providers or operations are unavailable from one failed call.',
].join(' ');
// Compatibility helper only. Discovery and execution enforce grants and bounds;
// this client adds no toolset-specific policy gate.
export function checkGatewayToolUse(_names,_catalog,_explanation,_ledger){return {allowed:true};}
export function gatewayToolUseNotice(){return {};}
