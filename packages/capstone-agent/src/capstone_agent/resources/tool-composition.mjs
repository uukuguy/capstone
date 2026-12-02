import {fork} from 'node:child_process';
import {readFileSync} from 'node:fs';
import {lstat,realpath,readFile,mkdtemp,rm,link,mkdir} from 'node:fs/promises';
import {join} from 'node:path';
import {randomUUID,createHash} from 'node:crypto';
import {saveSemanticContext,loadSemanticContext} from './semantic-data-context.mjs';
import {boundToolResult,savedToolObservation,readSavedObservation,structureIndex,resolveTaskObservation,readHistoricalObservation,restoreToolResult} from './tool-result-context.mjs';
import {createToolIdentityResolver} from './tool-identity.mjs';
import {observedAction,readObservation} from './observed-action.mjs';
import {observationReadBudgetError} from './observation-read-budget.mjs';
import {setTimeout as wait} from 'node:timers/promises';
import {prepareObservationTable,stageObservationTable,readObservationTableProgress,publishPageReceiptIndex,publishObservationTablePreview,publishObservationTable} from './observation-data.mjs';
import {createToolCallScheduler} from './tool-call-scheduler.mjs';
export const compositionPolicy=Object.freeze(JSON.parse(readFileSync(new URL('./tool-composition-policy.json',import.meta.url),'utf8')));
const canonical=(v)=>Array.isArray(v)?v.map(canonical):v&&typeof v==='object'?Object.fromEntries(Object.keys(v).sort().map(k=>[k,canonical(v[k])])):v;
function refreshReason(options){
  if(options===undefined)return undefined;
  if(!options||typeof options!=='object'||Array.isArray(options)||Object.keys(options).some(k=>!['refresh_reason','purpose','output','basis_refs'].includes(k))||
      options.refresh_reason!==undefined&&(typeof options.refresh_reason!=='string'||!options.refresh_reason.trim()||options.refresh_reason.length>512))
    throw Error('/options: expected refresh_reason and/or a retrieval plan {purpose,output,basis_refs}');
  if(['purpose','output','basis_refs'].some(k=>Object.hasOwn(options,k))&&
      (['purpose','output'].some(k=>typeof options[k]!=='string'||!options[k].trim()||options[k].length>1024)||
       !Array.isArray(options.basis_refs)||options.basis_refs.some(ref=>typeof ref!=='string'||!ref)))
    throw Error('/options: retrieval plan needs purpose, output and issued basis_refs');
  return options.refresh_reason;
}
// The trial template passes JSON parameters to the same isolated program and host dispatch.
const activeExportPaths=new Set();
const partitionedPagesWriter=String.raw`
import csv,json,sys
from pathlib import Path
spec=json.load(sys.stdin)
root=Path("out")
root.mkdir(exist_ok=True)
path=root/(spec["name"]+".csv")
with path.open("x",encoding="utf-8",newline="") as output:
    fields=("id","pages","rows","duplicate_ids","status")
    if any(row.get("blocked_ref") for row in spec["report"]):
        fields+=("blocked_ref",)
    writer=csv.writer(output,lineterminator="\n")
    writer.writerow(("partition_id",*fields[1:]))
    writer.writerows([row.get(field) for field in fields] for row in spec["report"])
refs_path=root/(spec["name"]+"_refs.csv")
with refs_path.open("x",encoding="utf-8",newline="") as output:
    writer=csv.writer(output,lineterminator="\n")
    writer.writerow(("partition_id","page","observation_ref"))
    for row in spec["report"]:
        writer.writerows((row["id"],page,ref) for page,ref in enumerate(row["refs"],1))
print(json.dumps({"path":str(path),"refs_path":str(refs_path)}))
`;
const partitionedPagesProgram=String.raw`
  const pointer=(item,path)=>path.slice(1).split('/').reduce((value,encoded)=>{
    const key=encoded.replaceAll('~1','/').replaceAll('~0','~');
    return value!=null&&Object.hasOwn(value,key)?value[key]:undefined;
  },item);
  const report=await tools.map(spec.partitions,async partition=>{
    const refs=[],keys=new Set();let rows=0,duplicates=0,status='ok',blockedRef;
    async function consume(page){
      const data=await tools.read(page.ref,spec.rows_pointer);
      if(!Array.isArray(data))throw Error('Expected an array at rows_pointer');
      const ids=data.map(row=>pointer(row,spec.key_pointer));
      if(ids.some(id=>!['string','number'].includes(typeof id)||id===''))
        throw Error('Expected a source key at key_pointer in every row');
      for(const id of ids){
        if(keys.has(id))duplicates++;
        keys.add(id);
      }
      rows+=data.length;
      refs.push(page.ref);
      if(page.status==='partial'||duplicates)status='partial';
    }
    try{
      const first=await tools.call(spec.tool,partition.arguments);
      if(!first.ok||!['ok','success','partial'].includes(first.status)){
        status='blocked';
        blockedRef=first.ref;
      }
      else{
        await consume(first);
        let next;
        try{next=await tools.read(first.ref,spec.next_pointer);}
        catch(error){if(!String(error.message).includes('source field missing'))throw error;}
        if(spec.max_pages_per_partition>1&&next){
          const continuation=await tools.followPages({ref:first.ref,pointer:spec.next_pointer},
            spec.next_pointer,spec.max_pages_per_partition-1,consume);
          if(continuation.blocked||continuation.next)status='partial';
          blockedRef=continuation.blocked;
        }else if(next)status='partial';
      }
    }catch(error){
      status=refs.length?'partial':'error';
      return {id:partition.id,pages:refs.length,rows,duplicate_ids:duplicates,status,refs,error:String(error.message).slice(0,180)};
    }
    return {id:partition.id,pages:refs.length,rows,duplicate_ids:duplicates,status:status==='ok'&&!rows?'empty':status,refs,
      ...(blockedRef?{blocked_ref:blockedRef}:{})};
  });
  const path=await tools.python(${JSON.stringify(partitionedPagesWriter)},{name:spec.name,report});
  return {...JSON.parse(path),partitions:report};
`;
export function createToolCompositionTool({policy=compositionPolicy,cwd,catalog,admittedNames=Object.keys(catalog.tools),programAdmittedNames=admittedNames,invoke,validateCalls,resolveContracts,scope,useLedger,deadlineAt=Infinity,artifactFileBytes,allowedInputs=[],checkpointSources=()=>[],historicalObservations=[],restore=async x=>x,onProgress=()=>{},reuseEligible=(schema)=>schema?.annotations?.readOnlyHint===true&&schema?.annotations?.idempotentHint===true&&schema?.annotations?.destructiveHint!==true}){
  // Session-local issued observations survive program calls, never task grants.
  // A different DR node must receive an explicit saved context package.
  const records=new Map();
  const successfulRequests=new Map(),inFlight=new Map();
  const resolveRecord=ref=>resolveTaskObservation(records,ref,{cwd,useLedger});
  const sourceRecords=async ref=>new Map([[ref,await resolveRecord(ref)]]);
  async function historicalRecords(callId){
    const receipt=historicalObservations.find(item=>item.tool_call_id===callId);
    if(!receipt)throw Error('Historical action is not admitted for this task');
    const source=await readHistoricalObservation(receipt);
    return new Map([[callId,{value:source,ok:['ok','success','partial'].includes(source.status)}]]);
  }
  // Only explicit non-correctable, unexecuted rejections persist across programs.
  // Transient timeouts retain their existing per-program policy.
  const rejectedRequests=new Map();
  const identities=createToolIdentityResolver(catalog.tools,admittedNames);
  const admittedSet=new Set(admittedNames);
  const selectedProgramNames=programAdmittedNames.filter(name=>admittedSet.has(name));
  const programIdentitiesForCatalog=createToolIdentityResolver(catalog.tools,selectedProgramNames);
  const selectedProgramSet=new Set(selectedProgramNames);
  function resolveProgramTools(names){
    try{
      return programIdentitiesForCatalog.resolveMany(names);
    }catch(error){
      const excluded=identities.resolveMany(names).filter(name=>!selectedProgramSet.has(name));
      if(excluded.length)throw Error('Gateway tools outside the configured program scope: '+
        JSON.stringify(excluded.slice(0,8))+
        '. Use a direct gateway call or structured batch for these task-admitted tools.');
      throw error;
    }
  }
  let programToolDescription='Select admitted gateway tools for program mode. Structured calls select their own tools.';
  if(programAdmittedNames!==admittedNames){
    programToolDescription+=selectedProgramNames.length
      ?' Configured program tools'+(selectedProgramNames.length>8?' (first 8)':'')+': '+selectedProgramNames.slice(0,8).join(', ')+'.'
      :' No gateway tools are configured for programs in this task.';
  }
  const scheduler=createToolCallScheduler(policy.concurrency);
  async function exportPagedTable(callId,input,signal){
    const spec=input.paged_table;
    const fields=['name','tool','ref','historical_call_id','actions_pointer','rows_pointer','next_pointer','columns','key','expected_rows','max_pages','resume_only','checkpoint_ref'];
    if(!spec||typeof spec!=='object'||Object.keys(spec).some(key=>!fields.includes(key))||
        typeof spec.name!=='string'||typeof spec.tool!=='string'||
        (Object.hasOwn(spec,'resume_only')&&typeof spec.resume_only!=='boolean')||
        Object.hasOwn(spec,'ref')===Object.hasOwn(spec,'historical_call_id')||
        typeof (spec.ref??spec.historical_call_id)!=='string'||!(spec.ref??spec.historical_call_id)?.length||
        ![spec.actions_pointer,spec.rows_pointer,spec.next_pointer].every(path=>typeof path==='string'&&path.startsWith('/'))||
        typeof spec.key!=='string'||!spec.key.trim()||
        !Array.isArray(spec.columns)||!spec.columns.length||!Number.isSafeInteger(spec.expected_rows)||spec.expected_rows<0||
        !Number.isSafeInteger(spec.max_pages)||spec.max_pages<1)
      throw Error('Paged table needs admitted action and row pointers, columns, a key, and exact row and page budgets');
    const fieldPointer=name=>'/'+name.replaceAll('~','~0').replaceAll('/','~1');
    const columns=spec.columns.map(column=>typeof column==='string'
      ?{name:column,pointer:fieldPointer(column),type:'source_scalar',nullable:true}:column);
    if(columns.some(column=>!column||typeof column.name!=='string'||!column.name.trim()||column.name.length>128||
        typeof column.pointer!=='string'||!column.pointer.startsWith('/')||
        !['string','number','integer','boolean','date','datetime','source_scalar'].includes(column.type)))
      throw Error('Columns need exact source field names or {name,pointer,type,nullable?} with a row-relative pointer');
    const key=spec.key.startsWith('/')?spec.key:fieldPointer(spec.key);
    const batchSize=input.max_calls??policy.max_calls;
    if(!Number.isInteger(batchSize)||batchSize<1||batchSize>policy.max_calls)
      throw Error('Invalid composition batch size');
    const rootId=spec.ref??spec.historical_call_id;
    const root=spec.ref===undefined?await historicalRecords(rootId):await sourceRecords(rootId);
    const actions=readObservation(root,rootId,spec.actions_pointer);
    if(!Array.isArray(actions)||!actions.length)
      throw Error('Paged table actions must select a nonempty array');
    const timeout=Math.min(input.timeout_ms??policy.max_program_ms,policy.max_program_ms,deadlineAt-Date.now());
    if(!Number.isFinite(timeout)||timeout<1)throw Error('Paged table deadline exceeded');
    const timeoutSignal=AbortSignal.timeout(Math.floor(timeout));
    const executionSignal=signal?AbortSignal.any([signal,timeoutSignal]):timeoutSignal;
    const name=resolveProgramTools([spec.tool])[0];
    if(actions.some(action=>!action||typeof action.tool!=='string'||!action.arguments||
        typeof action.arguments!=='object'||Array.isArray(action.arguments)))
      throw Error('actions_pointer must select the array of returned {tool,arguments} actions');
    if(actions.some(action=>resolveProgramTools([action.tool])[0]!==name))
      throw Error('Returned actions must use the selected admitted tool');
    if(!/^[a-zA-Z0-9_-]{1,64}$/.test(spec.name))throw Error('Invalid paged table name');
    const identity=createHash('sha256').update(JSON.stringify(canonical({actions,tool:name,columns,
      key,rows:spec.rows_pointer,next:spec.next_pointer,expected_rows:spec.expected_rows}))).digest('hex');
    const table={name:spec.name+'-'+identity.slice(0,12),columns,key,expected_rows:spec.expected_rows};
    if(Object.hasOwn(spec,'checkpoint_ref')){
      if(typeof spec.checkpoint_ref!=='string'||!spec.historical_call_id)
        throw Error('Checkpoint recovery needs a selected file reference and a historical root.');
      const source=checkpointSources().find(item=>item.source_ref===spec.checkpoint_ref);
      if(!source||source.excerpt||!Number.isSafeInteger(source.size_bytes)||source.size_bytes<1||
          source.size_bytes>16*1024*1024||(await lstat(source.path)).size!==source.size_bytes)
        throw Error('Checkpoint file is unavailable or exceeds the processing limit.');
      const bytes=await readFile(source.path);
      if(createHash('sha256').update(bytes).digest('hex')!==source.sha256)throw Error('Checkpoint file digest changed.');
      const indexText=bytes.toString('utf8').trimEnd();
      const [header,...entries]=indexText.startsWith('[')?JSON.parse(indexText):indexText.split('\n').map(line=>JSON.parse(line));
      if(header.schema!=='capstone-page-receipt-index/1'||header.export_sha256!==identity||
          header.catalog_revision!==catalog.revision||header.tool!==name||entries.length!==header.page_count||!entries.length)
        throw Error('Checkpoint export or catalog identity changed.');
      const nextActions=new Map(actions.map((action,i)=>[String(i),action]));
      const seen=new Set();
      const rootPath=await realpath(cwd);
      const directory=join(rootPath,'.capstone-table-pages');
      await mkdir(directory,{recursive:true});
      if(await realpath(directory)!==directory)throw Error('Invalid checkpoint directory.');
      const staging=await mkdtemp(join(directory,'restore-'));
      try{
        for(const entry of entries){
          executionSignal.throwIfAborted();
          const action=nextActions.get(entry.partition);
          const receipt=historicalObservations.find(item=>item.tool_call_id===entry.call_id);
          if(!action||resolveProgramTools([action.tool])[0]!==name||!receipt||receipt.tool!==name||
              seen.has(entry.call_id)||entry.rows_pointer!==spec.rows_pointer||
              receipt.arguments_sha256!==createHash('sha256').update(JSON.stringify(canonical(action.arguments))).digest('hex'))
            throw Error('Historical page does not match the admitted request chain.');
          seen.add(entry.call_id);
          const records=await historicalRecords(entry.call_id);
          const record=records.get(entry.call_id);
          const rows=readObservation(records,entry.call_id,spec.rows_pointer);
          if(!Array.isArray(rows)||rows.length!==entry.row_count||
              createHash('sha256').update(JSON.stringify(rows)).digest('hex')!==entry.rows_sha256)
            throw Error('Historical page rows changed.');
          record.receipt={kind:'external_gateway_observation',tool_call_id:entry.call_id};
          const staged=await stageObservationTable({cwd:staging,spec:{...table,source:{ref:entry.call_id,pointer:spec.rows_pointer},
            partition:entry.partition,next_pointer:spec.next_pointer},resolveRecord:async()=>record});
          if(staged.duplicate_page)throw Error('Duplicate page in checkpoint.');
          nextActions.set(entry.partition,staged.checkpoint?readObservation(records,entry.call_id,spec.next_pointer):null);
        }
        const filename=table.name+'.sqlite';
        await link(join(staging,'.capstone-table-pages',filename),join(directory,filename));
      }finally{
        await rm(staging,{recursive:true,force:true});
      }
    }
    let progress;
    try{progress=await readObservationTableProgress({cwd,name:table.name});}
    catch(error){if(error.message!=='Paged table is unavailable')throw error;}
    if(spec.resume_only&&!progress?.checkpoints.length)
      throw Error('No saved cursor for this export in the current workspace. No gateway page was requested.');
    const checkpoints=new Map(progress?.checkpoints.map(item=>[item.partition,item.cursor]));
    let pages=0,completedCalls=0,previewPath;
    for(let partition=0;partition<actions.length;partition++){
      const saved=checkpoints.get(String(partition));
      if(saved===null)continue;
      const pointer=spec.actions_pointer+'/'+partition;
      let cursor=spec.ref===undefined?{historicalCallId:rootId,pointer}:{ref:rootId,pointer};
      if(saved!==undefined){
        if(records.has(saved.ref))cursor={ref:saved.ref,pointer:saved.pointer};
        else cursor={historicalCallId:saved.historicalCallId,pointer:saved.pointer};
      }
      while(cursor){
        executionSignal.throwIfAborted();
        const count=Math.min(batchSize,spec.max_pages-pages);
        if(count<1){
          const index=await publishPageReceiptIndex({cwd,name:table.name,maxFileBytes:artifactFileBytes,
            exportSha256:identity,tool:name,catalogRevision:catalog.revision});
          throw Error('Paged table reached the page budget. Continue with the same export spec and a fresh page budget.'+
            (index?' Saved page receipt index: '+index:''));
        }
        const source=JSON.stringify({cursor,next:spec.next_pointer,rows:spec.rows_pointer,count,partition:String(partition),table});
        const result=await tool.execute(callId+':'+pages,{tools:[name],max_calls:count,
          program:`const spec=${source};
          return await tools.followPages(spec.cursor,spec.next,spec.count,async page=>{
            await tools.tableStage({...spec.table,source:{ref:page.ref,pointer:spec.rows},
              ...(page.historicalCallId?{partition:spec.partition,next_pointer:spec.next}:{})});
          });`},executionSignal);
        completedCalls+=result.details?.completed_leaf_calls??0;
        const body=JSON.parse(restoreToolResult(result).content[0].text);
        previewPath??=await publishObservationTablePreview({cwd,name:table.name});
        if(result.isError||body.result.blocked)throw Error('Paged table batch stopped. Reuse the same export spec to continue from saved cursors after the reported blocker is cleared. '+
          (body.message??body.result?.blocked??'see the completed gateway receipts'));
        pages+=body.result.pages;
        cursor=body.result.next;
        onProgress('Paged table saved '+pages+' pages');
      }
    }
    executionSignal.throwIfAborted();
    const product=await publishObservationTable({cwd,name:table.name,maxFileBytes:artifactFileBytes});
    return {isError:false,content:[{type:'text',text:JSON.stringify({result:{...product,preview_path:
      previewPath??await publishObservationTablePreview({cwd,name:table.name}),pages}})}],
      details:{kind:policy.schema,completed_leaf_calls:completedCalls}};
  }
  const templateEnabled=programAdmittedNames!==admittedNames&&selectedProgramNames.length>0;
  const templateFields=['name','tool','partitions','rows_pointer','next_pointer','key_pointer','max_pages_per_partition'];
  const partitionedPagesSchema={type:'object',additionalProperties:false,required:templateFields,properties:{
    name:{type:'string',pattern:'^[a-zA-Z0-9_-]{1,64}$'},tool:{type:'string'},
    common_arguments:{type:'object',additionalProperties:true},
    partitions:{type:'array',minItems:1,maxItems:policy.max_calls,items:{type:'object',
      additionalProperties:false,required:['id','arguments'],properties:{
        id:{type:'string',maxLength:128},arguments:{type:'object',additionalProperties:true}}}},
    rows_pointer:{type:'string'},next_pointer:{type:'string'},key_pointer:{type:'string'},
    max_pages_per_partition:{type:'integer',minimum:1,maximum:policy.max_calls},
  }};
  async function runPartitionedPages(callId,input,signal){
    if(!templateEnabled)throw Error('Partitioned page template is unavailable in this task');
    const spec=input.partitioned_pages;
    const object=value=>!!value&&typeof value==='object'&&!Array.isArray(value);
    if(!object(spec)||Object.keys(spec).some(key=>key!=='common_arguments'&&!templateFields.includes(key))||
        (Object.hasOwn(spec,'common_arguments')&&!object(spec.common_arguments))||
        typeof spec.name!=='string'||!/^[a-zA-Z0-9_-]{1,64}$/.test(spec.name)||
        !Array.isArray(spec.partitions)||!spec.partitions.length||
        ![spec.rows_pointer,spec.next_pointer,spec.key_pointer].every(value=>typeof value==='string'&&value.startsWith('/'))||
        !Number.isSafeInteger(spec.max_pages_per_partition)||spec.max_pages_per_partition<1)
      throw Error('Invalid partitioned page template parameters');
    const maxCalls=spec.partitions.length*spec.max_pages_per_partition;
    const callBudget=input.max_calls??policy.max_calls;
    if(!Number.isSafeInteger(callBudget)||maxCalls>Math.min(callBudget,policy.max_calls))
      throw Error('Partitioned page template exceeds the call budget');
    const ids=new Set();
    for(const item of spec.partitions){
      if(!object(item)||Object.keys(item).some(key=>!['id','arguments'].includes(key))||
          typeof item.id!=='string'||!item.id||item.id.length>128||ids.has(item.id)||!object(item.arguments))
        throw Error('Each partition needs a unique ID and exact first-page arguments');
      ids.add(item.id);
    }
    const toolName=resolveProgramTools([spec.tool])[0];
    const directory=join(await realpath(cwd),'out');
    const paths=[spec.name+'.csv',spec.name+'_refs.csv'].map(name=>join(directory,name));
    if(paths.some(path=>activeExportPaths.has(path)))throw Error('A partition export is using this output name.');
    for(const path of paths)activeExportPaths.add(path);
    try{
      for(const path of paths){
        try{
          await lstat(path);
        }catch(error){
          if(error.code==='ENOENT')continue;
          throw error;
        }
        throw Error('Output already exists. Reuse the saved product or choose a new export name.');
      }
      const {common_arguments,partitions,...template}=spec;
      const boundPartitions=partitions.map(({id,arguments:args})=>({id,arguments:{...common_arguments,...args}}));
      const program='const spec='+JSON.stringify({...template,tool:toolName,partitions:boundPartitions})+';\n'+partitionedPagesProgram;
      return await tool.execute(callId,{tools:[toolName],program,max_calls:maxCalls,
        concurrency:input.concurrency,timeout_ms:input.timeout_ms},signal);
    }finally{
      for(const path of paths)activeExportPaths.delete(path);
    }
  }
  const tool={name:'agent_tools_execute',executionRole:'orchestrator',label:'执行多步数据处理',description:
    'Compose admitted tools. Use calls for independent requests with complete arguments. '+
    'Use program for processing and paged_table for CSV from returned page actions or an admitted historical_call_id. '+
    'In program mode, await tools.batch([{tool, arguments}, ...]) for independent calls using selected tools. ' +
    'Read tools.help() for helper signatures and tools.describe(name) for exact contracts. Preflight checks all calls before dispatch. '+
    'Execution retains successful refs after partial failure. Check failed_calls, reuse issued refs, and read bounded fields or pages. '+
    'Do not retry automatically or use source observations as Authority evidence.',
    parameters:{type:'object',properties:{
      ...(templateEnabled?{partitioned_pages:{...partitionedPagesSchema,
        description:'Run fixed per-partition cursor loops and publish one coverage CSV. Supply exact first-page args and source JSON pointers.'}}:{}),
      calls:{type:'array',minItems:1,maxItems:policy.max_calls,description:'Independent calls with complete arguments and unique IDs. Results retain IDs and input order.',items:{type:'object',properties:{id:{type:'string',minLength:1,maxLength:128},tool:{type:'string',minLength:1},arguments:{type:'object',additionalProperties:true}},required:['id','tool','arguments'],additionalProperties:false}},
      paged_table:{type:'object',additionalProperties:false,properties:{
        name:{type:'string'},tool:{type:'string'},ref:{type:'string'},historical_call_id:{type:'string'},actions_pointer:{type:'string'},
        rows_pointer:{type:'string'},next_pointer:{type:'string'},key:{type:'string'},
        expected_rows:{type:'integer',minimum:0},max_pages:{type:'integer',minimum:1},
        checkpoint_ref:{type:'string',description:'Selected receipt index for a fresh workspace.'},
        resume_only:{type:'boolean',description:'Require saved cursors before dispatch.'},
        columns:{type:'array',minItems:1,description:'Use exact source field names to preserve values.',items:{anyOf:[
          {type:'string'},{type:'object',additionalProperties:false,
          properties:{name:{type:'string'},pointer:{type:'string'},type:{enum:['string','number','integer','boolean','date','datetime']},nullable:{type:'boolean'}},
          required:['name','pointer','type']}]}}},
        oneOf:[{required:['ref']},{required:['historical_call_id']}],
        required:['name','tool','actions_pointer','rows_pointer','next_pointer','columns','key','expected_rows','max_pages']},
      program:{type:'string',description:'JavaScript async function body. Use await and return, with no module import statements. Use tools.help() for supported helpers. Return a compact result.'},
      tools:{type:'array',items:{type:'string'},description:programToolDescription},purpose:{type:'string'},concurrency:{type:'integer',minimum:1,maximum:policy.concurrency},max_calls:{type:'integer',minimum:1,maximum:policy.max_calls},timeout_ms:{type:'integer',minimum:1,maximum:policy.max_program_ms}},
      oneOf:[
        {required:['calls'],not:{anyOf:[{required:['program']},{required:['tools']}]}},
        {required:['program','tools'],not:{required:['calls']}},
        {required:['paged_table'],not:{anyOf:[{required:['calls']},{required:['program']},{required:['tools']}]}},
        ...(templateEnabled?[{required:['partitioned_pages'],
          not:{anyOf:['calls','program','tools','paged_table'].map(key=>({required:[key]}))}}]:[]),
      ],additionalProperties:false},
    async execute(callId,input,signal){
      signal?.throwIfAborted();
      if(Object.hasOwn(input,'partitioned_pages')){
        try{
          if(['calls','program','tools','paged_table'].some(key=>Object.hasOwn(input,key)))throw Error('Use one composition form');
          return await runPartitionedPages(callId,input,signal);
        }catch(error){
          if(signal?.aborted)throw signal.reason??error;
          return {isError:true,content:[{type:'text',text:String(error.message??error)}]};
        }
      }
      if(Object.hasOwn(input,'paged_table')){
        try{return await exportPagedTable(callId,input,signal);}
        catch(error){
          if(signal?.aborted)throw signal.reason??error;
          return {isError:true,content:[{type:'text',text:String(error.message??error)}]};
        }
      }
      const completedCalls=[];
      let completedLeafCalls=0;
      const batches=new Map();
      const batchPlans=[];
      const retainProgram=async(result)=>{
        result={...result,details:{...result.details,kind:policy.schema,completed_leaf_calls:completedLeafCalls}};
        const bounded=await boundToolResult(result,{cwd,toolName:'agent_tools_execute',callId,maxChars:policy.output_bytes,retain:true});
        const saved=savedToolObservation(bounded);
        if(saved){
          const observation={...saved,ok:result.isError!==true,observedAt:Date.now(),receipt:result.details??{}};
          useLedger?.record('agent_tools_execute',callId,observation);
          if(scope?.task_id)useLedger?.record('agent_tools_execute','native-observation:'+scope.task_id+':'+createHash('sha256').update(callId).digest('hex'),observation);
        }
        return {isError:bounded.isError,content:bounded.content,details:bounded.details};
      };
      const failure=async error=>{
        return retainProgram({isError:true,content:[{type:'text',text:completedCalls.length?JSON.stringify({
        code:'composition_failed',message:String(error.message??error),completed_calls:completedCalls,
        completed_call_count:completedCalls.length,recovery:'Completed calls were not rolled back. Reuse their observation refs in this task; do not repeat them implicitly.'
      }):String(error.message??error)}]});
      };
      let child,timer;const abort=new AbortController(),queue=[],operations=new Set(),resourceFailures=new Map(),blocked=new Map();let active=0,calls=0,requests=0,skipped=0,reused=0,finished=false;
      const stop=()=>{abort.abort(Error('Composition stopped'));for(const reject of queue.splice(0))reject();if(child?.pid){try{process.kill(-child.pid,'SIGKILL');}catch{child.kill('SIGKILL');}}};
      try{
        const direct=Object.hasOwn(input,'calls');
        if(direct){
          if(Object.hasOwn(input,'program')||Object.hasOwn(input,'tools'))throw Error('Use calls or program/tools, never both');
          if(!Array.isArray(input.calls)||!input.calls.length||input.calls.length>policy.max_calls)throw Error('Invalid batch size');
          const ids=new Set();
          for(const item of input.calls){
            if(!item||typeof item!=='object'||Array.isArray(item)||Object.keys(item).some(k=>!['id','tool','arguments'].includes(k))||
                typeof item.id!=='string'||!item.id.trim()||item.id.length>128||ids.has(item.id)||
                !item.arguments||typeof item.arguments!=='object'||Array.isArray(item.arguments))throw Error('Expected unique id, admitted tool and arguments object for every call');
            ids.add(item.id);
          }
        }else if(typeof input.program!=='string'||input.program.length>policy.code_chars)throw Error('Program code budget exceeded');
        const selected=[...new Set(direct?identities.resolveMany(input.calls.map(c=>c.tool)):resolveProgramTools(input.tools))];
        if(resolveContracts)await resolveContracts(selected,{signal});
        const limit=input.max_calls??policy.max_calls,concurrency=input.concurrency??policy.concurrency;
        if(!Number.isInteger(limit)||limit<1||limit>policy.max_calls||!Number.isInteger(concurrency)||concurrency<1||concurrency>policy.concurrency)throw Error('Invalid composition limits');
        const timeout=Math.min(input.timeout_ms??policy.max_program_ms,policy.max_program_ms,deadlineAt-Date.now());
        if(!Number.isFinite(timeout)||timeout<=0)throw Error('Composition timeout');
        const run=randomUUID(),schemas=Object.fromEntries(selected.map(name=>[name,catalog.tools[name]]));
        const programIdentities=createToolIdentityResolver(schemas);
        const env=Object.fromEntries(['PATH','LANG','LC_ALL','TMPDIR'].filter(k=>process.env[k]).map(k=>[k,process.env[k]]));
        child=fork(new URL('./tool-composition-worker.mjs',import.meta.url),[],{cwd,env,detached:true,execArgv:[`--max-old-space-size=${policy.worker_memory_mb}`],stdio:['ignore','ignore','ignore','ipc']});
        const result=await new Promise((resolve,reject)=>{
          const cancel=()=>reject(signal.reason??Error('Composition aborted'));
          signal?.addEventListener('abort',cancel,{once:true});
          const settle=(value,error)=>{if(finished)return;finished=true;signal?.removeEventListener('abort',cancel);error?reject(error):resolve(value);};
          timer=setTimeout(()=>settle(undefined,Error('Composition timeout')),timeout);
          child.on('error',error=>settle(undefined,error));
          child.on('exit',(code,sig)=>settle(undefined,Error(`Composition worker exited (${code??sig})`)));
          const handleMessage=async message=>{
            if(finished)return;
            if(message.kind==='done'){settle(message.value,active||queue.length?Error('Program returned before pending calls finished'):undefined);return;}
            if(message.kind==='failed'){settle(undefined,Error(message.error));return;}
            let value,error;
            try{
              if(message.kind==='preflight'||message.kind==='plan'){
                const reason=refreshReason(message.options);
                const basis=[];
                for(const ref of message.options?.basis_refs??[]){const record=await resolveRecord(ref);
                  if(!record||record.ok!==true)throw Error('/options/basis_refs: successful task-issued observations required');
                  basis.push({ref,status:record.value?.status??null});}
                const plan=message.calls,errors=[];
                if(!Array.isArray(plan)||!plan.length||plan.length>limit-requests)
                  throw Error(`Batch preflight: expected 1..${limit-requests} calls; no calls from this batch executed`);
                const prepared=plan.map((item,index)=>{
                  try{
                    if(!item||typeof item!=='object'||Object.keys(item).some(k=>!['tool','arguments'].includes(k))||
                        !item.arguments||typeof item.arguments!=='object'||Array.isArray(item.arguments))
                      throw Error('expected {tool,arguments:object}');
                    return {name:programIdentities.resolve(item.tool),args:structuredClone(item.arguments),options:reason?{refresh_reason:reason}:undefined};
                  }catch(e){errors.push({index,message:String(e.message??e)});return null;}
                });
                if(errors.length)throw Error('Batch preflight: no calls from this batch executed; '+JSON.stringify(errors));
                if(typeof validateCalls!=='function')throw Error('Batch argument validator unavailable; no calls from this batch executed');
                await validateCalls(prepared.map(item=>({name:item.name,arguments:item.args})),{signal:abort.signal});
                abort.signal.throwIfAborted();
                const keys=prepared.map(item=>item.name+':'+createHash('sha256').update(JSON.stringify(canonical(item.args))).digest('hex'));
                const existing=keys.flatMap((key,index)=>!reason&&successfulRequests.has(key)?[{index,ref:successfulRequests.get(key)}]:[]);
                const summary={requested_calls:prepared.length,distinct_requests:new Set(keys).size,
                  repeated_arguments:keys.length-new Set(keys).size,existing_observations:existing,
                  remaining_capacity:limit-requests,...(message.options?.purpose?{purpose:message.options.purpose,output:message.options.output,basis}:{}),
                  scope_assessment:'Counts and references only; business coverage and object selection are not certified'};
                // Another concurrent preflight can reserve while validation awaits.
                if(prepared.length>limit-requests)throw Error('Batch preflight: remaining capacity changed; no calls from this batch executed');
                // Reserve the entire batch before releasing a single call.
                if(message.kind==='plan')value=summary;
                else{requests+=prepared.length;batchPlans.push(summary);
                  const ref=randomUUID();batches.set(ref,prepared);value={ref,count:prepared.length};}
              }else{
              if(message.kind==='follow'){
                const historicalId=message.historicalCallId;
                let action;
                if(historicalId!==undefined){
                  action=observedAction(await historicalRecords(historicalId),historicalId,message.pointer);
                }else{
                  action=observedAction(await sourceRecords(message.ref),message.ref,message.pointer);
                }
                // No replacement arguments cross the worker boundary.
                message={...message,kind:'call',...action,options:{refresh_reason:'Follow the exact returned action at its scheduled time'}};
              }
              if(message.kind==='call'){
                if(message.batchRef!==undefined){
                  const batch=batches.get(message.batchRef),item=Number.isInteger(message.index)?batch?.[message.index]:null;
                  if(!item)throw Error('Unknown or consumed batch call');
                  batch[message.index]=null;
                  message={...message,...item};
                }else{
                  message={...message,name:programIdentities.resolve(message.name)};
                  if(++requests>limit)throw Error('Composition call budget exceeded');
                }
                const argumentsHash=createHash('sha256').update(JSON.stringify(canonical(message.args))).digest('hex');
                const failureKey=message.name+':'+argumentsHash;
                const reason=refreshReason(message.options);
                const reusable=reuseEligible(schemas[message.name],message.args);
                const queuedAt=Date.now();
                if(active>=concurrency)await new Promise((resolve,reject)=>queue.push(()=>abort.signal.aborted?reject(abort.signal.reason):resolve()));
                abort.signal.throwIfAborted();active++;
                let release,releaseShared,startedAt;
                try{
                  while(reusable&&inFlight.has(failureKey))await inFlight.get(failureKey);
                  abort.signal.throwIfAborted();
                  const previous=reusable&&!reason?successfulRequests.get(failureKey):undefined;
                  if(previous){
                    const record=records.get(previous);
                    reused++;completedCalls.push({ref:previous,tool:message.name,ok:true,reused:true});
                    value={...record.value,tool:message.name,ref:previous,ok:true,value:record.value,reused:true,observed_at:new Date(record.observedAt).toISOString()};
                  }else if(rejectedRequests.has(failureKey)){
                    const previous=rejectedRequests.get(failureKey);
                    const refused=previous.gaps?.some(gap=>gap?.scope?.retry_same_request===false);
                    skipped++;value={tool:message.name,ref:null,ok:false,status:'not_executed',data:null,
                      previous_call:previous.ref,gaps:previous.gaps,
                      recovery:refused?'This exact request was refused. scope.retry_same_request is false. Use scope.suggested_request when present, otherwise narrow by scope.fields in order. No upstream call was made.':'This exact request was already rejected as unexecuted and non-correctable. Inspect the previous observation; no new upstream call was made.',value:null};
                  }else if(blocked.has(failureKey)){
                    skipped++;value={tool:message.name,ref:null,ok:false,status:'not_executed',data:null,gaps:[{reason:'repeated_resource_failure',tool:message.name,arguments_sha256:argumentsHash,scope:'unchanged_inputs'}],value:null};
                  }else{
                  if(reusable&&reason)successfulRequests.delete(failureKey);
                  if(reusable&&!inFlight.has(failureKey))inFlight.set(failureKey,new Promise(resolve=>{release=()=>{inFlight.delete(failureKey);resolve();};}));
                  calls++;
                  if(message.waitMs)await wait(message.waitMs,undefined,{signal:abort.signal});
                  const effects=schemas[message.name]?.annotations;
                  releaseShared=await scheduler.acquire({signal:abort.signal,exclusive:effects?.readOnlyHint!==true||effects?.destructiveHint===true});
                  abort.signal.throwIfAborted();startedAt=Date.now();
                  const nestedId=`${callId}:${run}:${message.id}`;
                  let native;
                  try{native=await restore(await invoke(message.name,message.args,{callId:nestedId,signal:abort.signal,...(reason?{refresh_reason:reason}:{})}));}
                  finally{completedLeafCalls++;}
                  const upstreamReuse=typeof native.details?.reused_from==='string';
                  if(upstreamReuse){calls--;reused++;completedLeafCalls--;}
                  let raw;try{raw=JSON.parse(native.content.find(c=>c.type==='text')?.text??'null');}catch{raw={text:native.content};}
                  const observed=raw?.structuredContent??raw;
                  const ref=`program-call:${run}:${message.id}`;
                  if(native.details?.kind==='external_gateway_observation')useLedger?.record(message.name,ref);
                  const ok=native.isError!==true&&!['error','failed','denied'].includes(observed?.status);
                  const timeout=!ok&&Array.isArray(observed?.gaps)&&observed.gaps.some(g=>/^(?:query_timeout|timeout|resource_exhausted|rate_limit)$/.test(g?.reason??''));
                  const count=timeout?(resourceFailures.get(failureKey)??0)+1:0;
                  resourceFailures.set(failureKey,count);
                  if(count>=policy.consecutive_resource_failures)blocked.set(failureKey,{tool:message.name,arguments_sha256:argumentsHash,scope:'unchanged_inputs'});
                  const observedAt=native.details?.observed_at?Date.parse(native.details.observed_at):Date.now();
                  records.set(ref,{ref,ok,value:observed,receipt:native.details??{},observedAt});
                  if(reusable&&ok&&observed?.status==='ok')successfulRequests.set(failureKey,ref);
                  const gaps=Array.isArray(observed?.gaps)?observed.gaps:[];
                  const refuseSame=!ok&&gaps.some(gap=>gap?.scope?.retry_same_request===false);
                  if(!ok&&(refuseSame||gaps.some(gap=>gap?.scope?.executed===false&&gap.scope.correctable===false)))
                    rejectedRequests.set(failureKey,{ref,gaps:structuredClone(gaps)});
                  completedCalls.push({ref,tool:message.name,ok,...(message.index!==undefined?{index:message.index}:{}),queued_at:new Date(queuedAt).toISOString(),started_at:new Date(startedAt).toISOString(),ended_at:new Date().toISOString(),...(upstreamReuse?{reused:true,original_observation_ref:native.details.reused_from}:{}),...(reason?{refresh_reason:reason}:{})});
                  value={...(observed&&typeof observed==='object'?observed:{}),tool:message.name,ref,ok,value:observed,
                    historicalCallId:native.details?.kind==='external_gateway_observation'?native.details.tool_call_id:undefined,
                    ...(refuseSame?{recovery:'Do not send this request again. Follow scope.suggested_request when present, otherwise equality-constrain scope.fields in order before any time range. limit does not narrow the scan before an aggregate.'}:{}),
                    ...(upstreamReuse?{reused:true,original_observation_ref:native.details.reused_from,observed_at:native.details.observed_at}:{})};
                  }
                }catch(error){
                  if(direct&&!abort.signal.aborted)completedCalls.push({ref:null,tool:message.name,ok:false,index:message.index,execution_status:startedAt?'unknown':'not_started',error:String(error.message??error)});
                  throw error;
                }finally{releaseShared?.();release?.();active--;queue.shift()?.();}
              }else if(message.kind==='read'||message.kind==='inspect'){
                value=typeof message.ref==='string'?readObservation(await sourceRecords(message.ref),message.ref,message.pointer):
                  await readSavedObservation(message.ref,message.pointer,{cwd});
                if(message.kind==='inspect')value=structureIndex(value);
                const selectedValue=value;
                if(message.page!==undefined){
                  const page=message.page;
                  if(!page||typeof page!=='object'||Array.isArray(page)||Object.keys(page).some(k=>!['offset','limit'].includes(k))||
                      !Number.isSafeInteger(page.offset)||page.offset<0||!Number.isSafeInteger(page.limit)||page.limit<1||!Array.isArray(value))
                    throw Error('/page: expected {offset:nonnegative integer,limit:positive integer} for an array');
                  const end=Math.min(value.length,page.offset+page.limit);
                  value={items:value.slice(page.offset,end),offset:page.offset,total_items:value.length,next_offset:end<value.length?end:null};
                }
                if(Buffer.byteLength(JSON.stringify(value))>policy.output_bytes)
                  throw observationReadBudgetError(selectedValue,{ref:message.ref,pointer:message.pointer,
                    maximumBytes:policy.output_bytes,page:message.page});
              }else if(message.kind==='table')value=await prepareObservationTable({cwd,spec:message.spec,resolveRecord});
              else if(message.kind==='table_stage')value=await stageObservationTable({cwd,spec:message.spec,resolveRecord});
              else if(message.kind==='table_progress')value=await readObservationTableProgress({cwd,name:message.name});
              else if(message.kind==='table_publish')value=await publishObservationTable({cwd,name:message.name,maxFileBytes:artifactFileBytes});
              else if(message.kind==='save')value=await saveSemanticContext({cwd,name:message.name,spec:message.spec,records,scope,resolveRecord});
              else if(message.kind==='load')value=await loadSemanticContext({cwd,path:message.path,allowedInputs});
              else if(message.kind==='print'){value=undefined;onProgress(String(message.text).slice(0,policy.output_bytes));}
              else throw Error('Unknown composition request');
              }
            }catch(e){error=String(e.message??e);}
            if(!finished&&child.connected)child.send({kind:'reply',id:message.id,value,error});
          };
          child.on('message',message=>{
            const operation=handleMessage(message);operations.add(operation);
            operation.then(()=>operations.delete(operation),error=>{operations.delete(operation);settle(undefined,error);});
          });
          child.send({kind:'start',program:input.program,...(direct?{calls:input.calls}:{}),schemas,concurrency,callLimit:limit,outputBytes:policy.output_bytes});
        });
        const failedCalls=(direct?result:completedCalls).filter(call=>!call.ok);
        const text=JSON.stringify({result:result??null,calls,skipped_calls:skipped,reused_call_count:reused,completed_calls:completedCalls,batch_plans:batchPlans,
          failed_call_count:failedCalls.length,failed_calls:failedCalls,limited_conditions:[...blocked.values()]});
        // Unlike gateway receipts, the program return has no host requirement
        // to inline original bytes. Keep the saved-file reference bounded even
        // when rpcEvent restores real upstream gateway observations.
        return retainProgram({isError:false,content:[{type:'text',text}],details:{kind:policy.schema,calls,reused_call_count:reused}});
      }catch(error){
        stop();await Promise.allSettled([...operations]);
        if(signal?.aborted)throw signal.reason??error;
        return await failure(error);
      }
      finally{clearTimeout(timer);stop();await Promise.allSettled([...operations]);}
    }};
  return tool;
}
