import {createHash} from 'node:crypto';
import {readFileSync} from 'node:fs';
import {boundToolResult} from './tool-result-context.mjs';
import {gatewayToolGroup,gatewayToolAccess,gatewayToolUseGuidance,gatewaySelectionSummary,gatewaySearchMetadata,gatewayIntentText,gatewayExplicitCompanions} from './gateway-tool-use.mjs';
import {createToolIdentityResolver} from './tool-identity.mjs';
import {observationPointer,ObservationPointerError} from './observed-action.mjs';

export const discoveryToolNames=['agent_tool_search','agent_tool_load'];
const reply=value=>({content:[{type:'text',text:JSON.stringify(value)}]});
const selectionReminder='Use the current task guidance and provider-declared selection conditions. Omitted fields require tools.describe(name). Candidates do not grant tools or impose a workflow; composition does not require direct-menu activation. Load needed companion_tools together in one agent_tool_load call.';
const defaults=JSON.parse(readFileSync(new URL('./application-capacity.json',import.meta.url),'utf8')).limits;

function stemAscii(word){
  if(word.length>=5&&word.endsWith('ies'))return word.slice(0,-3)+'y';
  if(word.length>=6&&word.endsWith('ing'))return word.slice(0,-3);
  if(word.length>=5&&(word.endsWith('ches')||word.endsWith('shes')||word.endsWith('xes')||word.endsWith('zes')||word.endsWith('ses')))return word.slice(0,-2);
  if(word.length>=4&&word.endsWith('s')&&!word.endsWith('ss')&&!word.endsWith('us')&&!word.endsWith('is'))return word.slice(0,-1);
  return word;
}

function indexTokens(text){
  const lower=String(text??'').toLowerCase(),out=[];
  for(const match of lower.matchAll(/[a-z0-9]+/g)){
    const tok=match[0];
    out.push(tok);
    const stem=stemAscii(tok);
    if(stem!==tok)out.push(stem);
  }
  for(const match of lower.matchAll(/[\p{Script=Han}]+/gu)){
    const run=match[0];
    if(run.length<=2){out.push(run);continue;}
    for(let i=0;i<=run.length-2;i++)out.push(run.slice(i,i+2));
    for(let i=0;i<=run.length-3;i++)out.push(run.slice(i,i+3));
    if(run.length<=6)out.push(run);
  }
  return out;
}

function clauseSubterms(clause){
  if(!/[\p{Script=Han}]/u.test(clause)){
    const stem=stemAscii(clause);
    return stem!==clause?[clause,stem]:[clause];
  }
  const parts=[];
  for(const match of clause.matchAll(/[a-z0-9_.-]{2,}/g)){
    parts.push(match[0]);
    const stem=stemAscii(match[0]);
    if(stem!==match[0])parts.push(stem);
  }
  for(const match of clause.matchAll(/[\p{Script=Han}]+/gu)){
    const run=match[0];
    if(run.length<=2)parts.push(run);
    else for(let i=0;i<=run.length-2;i++)parts.push(run.slice(i,i+2));
  }
  const unique=[...new Set(parts)];
  return unique.length?unique:[clause];
}

const BM25_FIELDS=[
  {key:'id',weight:4.0,b:0.2},
  {key:'intent',weight:3.0,b:0.0},
  {key:'group',weight:2.0,b:0.2},
  {key:'lead',weight:1.8,b:0.5},
  {key:'body',weight:0.7,b:0.75},
];

function buildBm25Index(entries,verifiedViewSummary,viewSearchAliases){
  const docs=new Map(),df=new Map(),sumLen=Object.fromEntries(BM25_FIELDS.map(f=>[f.key,0]));
  for(const [name,entry] of entries){
    const p=entry.publication;
    const desc=String(p.description??'');
    const splitAt=desc.search(/[。.!?\n]/);
    const lead=splitAt===-1?desc:desc.slice(0,splitAt+1);
    const rest=splitAt===-1?'':desc.slice(splitAt+1);
    const rawFields={
      id:[name,p.name].filter(Boolean).join(' '),
      intent:gatewayIntentText(p,verifiedViewSummary,viewSearchAliases),
      group:gatewayToolGroup(p)??'',
      lead,
      body:rest+' '+entry.searchMetadata,
    };
    const docFields={},seen=new Set();
    for(const {key} of BM25_FIELDS){
      const tokens=indexTokens(rawFields[key]);
      const tf=new Map();
      for(const tok of tokens){tf.set(tok,(tf.get(tok)??0)+1);seen.add(tok);}
      docFields[key]={tf,len:tokens.length};
      sumLen[key]+=tokens.length;
    }
    for(const tok of seen)df.set(tok,(df.get(tok)??0)+1);
    docs.set(name,docFields);
  }
  const N=Math.max(1,entries.size);
  const avgdl=Object.fromEntries(BM25_FIELDS.map(f=>[f.key,Math.max(1,sumLen[f.key]/N)]));
  const idf=tok=>Math.log(1+(N-(df.get(tok)??0)+0.5)/((df.get(tok)??0)+0.5));
  return {
    idTokens:name=>docs.get(name)?.id?.tf??new Map(),
    idf,
    score(name,queryTokens){
      const doc=docs.get(name);
      if(!doc||!queryTokens.length)return 0;
      const k1=1.2;
      let total=0;
      for(const tok of queryTokens){
        const wIdf=idf(tok);
        let tokScore=0;
        for(const {key,weight,b} of BM25_FIELDS){
          const tf=doc[key].tf.get(tok)??0;
          if(!tf)continue;
          const denom=tf+k1*(1-b+b*(doc[key].len/avgdl[key]));
          tokScore+=weight*(tf*(k1+1))/denom;
        }
        total+=wIdf*tokScore;
      }
      return total;
    },
  };
}

function buildCompanionIndex(names,entries,identities){
  const families=new Map();
  for(const name of names){
    const p=entries.get(name).publication;
    const published=String(p.name??name).toLowerCase();
    const parts=published.split('_').filter(Boolean);
    if(parts.length<2)continue;
    const stem=parts.slice(1).map(stemAscii).join('_');
    if(!stem||/^\d+$/.test(stem))continue;
    const bucket=(gatewayToolGroup(p)??'__platform__')+':'+stem;
    const list=families.get(bucket)??[];
    list.push(name);
    families.set(bucket,list);
  }
  const map=new Map();
  for(const name of names){
    const p=entries.get(name).publication;
    const explicit=gatewayExplicitCompanions(p);
    const companions=[];
    for(const raw of explicit){
      try{
        const resolved=identities.resolve(raw);
        if(resolved!==name&&!companions.includes(resolved))companions.push(resolved);
      }catch{/* Ignore unadmitted companion hints. */}
    }
    const published=String(p.name??name).toLowerCase();
    const parts=published.split('_').filter(Boolean);
    if(parts.length>=2){
      const bucket=(gatewayToolGroup(p)??'__platform__')+':'+parts.slice(1).map(stemAscii).join('_');
      const members=families.get(bucket)??[];
      if(members.length>=2&&members.length<=8){
        const sorted=[...members].sort((a,b)=>{
          const ra=entries.get(a).publication.annotations?.readOnlyHint===true?1:0;
          const rb=entries.get(b).publication.annotations?.readOnlyHint===true?1:0;
          return rb-ra;
        });
        for(const sibling of sorted)if(sibling!==name&&!companions.includes(sibling))companions.push(sibling);
      }
    }
    if(companions.length)map.set(name,companions);
  }
  return map;
}

function diversifyByGroup(orderedNames,entries,pageSize){
  if(orderedNames.length<=pageSize)return orderedNames;
  const namedGroups=new Set(orderedNames.map(name=>gatewayToolGroup(entries.get(name).publication)).filter(Boolean));
  const buckets=new Set(orderedNames.map(name=>gatewayToolGroup(entries.get(name).publication)??'__ungrouped__'));
  if(namedGroups.size===0||buckets.size<2)return orderedNames;
  const perGroupCap=Math.max(1,Math.floor(pageSize/2));
  const result=[];
  let remaining=orderedNames;
  while(remaining.length){
    const passCounts=new Map(),deferred=[];
    for(const name of remaining){
      const bucket=gatewayToolGroup(entries.get(name).publication)??'__ungrouped__';
      const count=passCounts.get(bucket)??0;
      if(count<perGroupCap){passCounts.set(bucket,count+1);result.push(name);}
      else deferred.push(name);
    }
    remaining=deferred;
  }
  return result;
}

// This is a task-local index of an already admitted publication. Search and
// activation cannot refresh a catalog or extend the host's grant.
export function createToolDiscovery({tools,publications,contractHashes={},admittedNames,cwd,useLedger,initialNames=[],resolveContracts,detailedGuidance=true,appendLoads=false,offerNamesOnFirstSearch=false,
  verifiedViewSummary,viewSearchAliases,
  maxActiveTools=defaults.tool_active_count,maxActiveSchemaChars=defaults.tool_schema_chars,
  pageSize=defaults.tool_search_page_items,maxSummaryChars=defaults.tool_summary_chars}={}) {
  for(const limit of [maxActiveTools,maxActiveSchemaChars,pageSize,maxSummaryChars])
    if(!Number.isSafeInteger(limit)||limit<=0)throw new Error('Invalid tool discovery capacity');
  const grants=new Set(admittedNames),allNames=new Set(tools.map(tool=>tool.name));
  const entries=new Map(tools.filter(tool=>grants.has(tool.name)).map(tool=>{
    const publication=structuredClone(publications[tool.name]);
    if(!publication||tool.name.length>256)throw new Error('Invalid tool discovery publication');
    const metadata=Object.fromEntries(['usage','metadata','_meta']
      .filter(key=>Object.hasOwn(publication,key)).map(key=>[key,publication[key]]));
    return [tool.name,{tool,publication,metadata:JSON.stringify(metadata),searchMetadata:gatewaySearchMetadata(metadata,publication,verifiedViewSummary),hash:contractHashes[tool.name]??
      createHash('sha256').update(JSON.stringify(publication)).digest('hex')}];
  }));
  const identities=createToolIdentityResolver(Object.fromEntries(
    [...entries].map(([name,entry])=>[name,entry.publication])));
  if(!Array.isArray(initialNames)||initialNames.some(name=>typeof name!=='string'))
    throw new Error('Invalid initial tool names');
  const initial=[...new Set(initialNames.filter(name=>entries.has(name)))];
  const capacity={max_tools:maxActiveTools,entry_tools:initial.length,selectable_tools:Math.max(0,maxActiveTools-initial.length)};
  function checkedContracts(selected){
    if(selected.length>maxActiveTools)throw new Error(`Tool activation count capacity exceeded: actual=${selected.length}; limit=${maxActiveTools}; entry_tools=${initial.length}; selectable_tools=${capacity.selectable_tools}. Select a smaller replacement set; no tools were activated.`);
    const contracts=selected.map(name=>({name,contract_sha256:entries.get(name).hash,publication:entries.get(name).publication}));
    // Only input contracts enter the model menu; output schemas stay in the
    // saved load result, without consuming input schema capacity.
    const actual=JSON.stringify(selected.map(name=>{const t=entries.get(name).tool;
      return {name,description:t.description??entries.get(name).publication.description,parameters:t.parameters??entries.get(name).publication.inputSchema};})).length;
    if(actual>maxActiveSchemaChars)throw new Error(`Tool activation schema capacity exceeded: actual=${actual}; limit=${maxActiveSchemaChars}; unit=characters. Select fewer input contracts; no tools were activated.`);
    return contracts;
  }
  checkedContracts(initial);
  const names=[...entries.keys()].sort();
  const bm25=buildBm25Index(entries,verifiedViewSummary,viewSearchAliases);
  const companionIndex=buildCompanionIndex(names,entries,identities);
  const groups=new Map();
  for(const name of names){
    const publication=entries.get(name).publication,id=gatewayToolGroup(publication);
    if(id){const group=groups.get(id)??{id,tool_count:0,access:gatewayToolAccess(publication)};group.tool_count++;groups.set(id,group);}
  }
  let active=new Set(initial),pending,closed=false;
  const learned=new Set(initial);
  let publishActivation,installedSession,restoreStream,extensionApi,wrapLoaded=tool=>tool;
  const dynamicRegistered=new Set();
  const deferredRegistration=new Set(names.filter(name=>{
    const publication=entries.get(name).publication;
    return publication.progressive&&!Object.hasOwn(publication,'inputSchema');
  }));
  async function resolveSelected(names,signal){
    const missing=names.filter(name=>entries.get(name).publication.progressive&&!Object.hasOwn(entries.get(name).publication,'inputSchema'));
    if(!missing.length)return;
    if(!resolveContracts)throw Error('Exact selected contracts are unavailable');
    const resolved=await resolveContracts(missing,{signal});check(signal);
    // Validate the entire batch before publishing any SDK definition.
    const loaded=missing.map(name=>{
      const entry=entries.get(name),publication=resolved?.[name];
      if(!publication||!Object.hasOwn(resolved,name)||!publication.inputSchema||typeof publication.inputSchema!=='object'||
          Array.isArray(publication.inputSchema)||publication.name!==entry.publication.name||
          publication.progressive?.tool_key!==entry.publication.progressive?.tool_key||
          publication.progressive?.tool_contract_revision!==entry.publication.progressive?.tool_contract_revision)
        throw Error('Selected exact contract identity changed');
      return {entry,publication};
    });
    for(const {entry,publication} of loaded){
      entry.publication=publication;entry.tool.parameters=publication.inputSchema;
    }
  }
  const searched=new Set();
  let offeredNames=false;
  function check(signal){signal?.throwIfAborted();if(closed)throw new Error('Tool discovery task is closed');}
  function initialToolNames(existingNames){
    return [...new Set([...existingNames.filter(name=>!allNames.has(name)),...discoveryToolNames,...initial])];
  }
  // This runs before SDK registration, once per task. Preload schemas only,
  // never invoke a candidate. The ordinary dispatcher still checks every grant.
  async function prepareReads(candidates,signal){
    check(signal);
    if(extensionApi||installedSession||pending)throw Error('Directory is already installed');
    const eligible=name=>{
      const publication=entries.get(name)?.publication;
      return publication?.annotations?.readOnlyHint===true&&publication.annotations.destructiveHint!==true;
    };
    const selected=[...new Set(candidates)].filter(name=>!active.has(name)&&eligible(name))
      .slice(0,Math.min(4,maxActiveTools-active.size));
    if(!selected.length)return;
    await resolveSelected(selected,signal);
    check(signal);
    // Keep unusually large or unavailable schemas on demand. Resolve before
    // sizing and register each resolved definition only once.
    let remaining=Math.min(8192,maxActiveSchemaChars);
    for(const name of selected){
      const {publication,tool}=entries.get(name);
      if(!publication.inputSchema)continue;
      deferredRegistration.delete(name);
      const size=JSON.stringify([tool.description,publication.inputSchema]).length;
      if(!eligible(name)||size>remaining)continue;
      try{checkedContracts([...active,name]);}catch{continue;}
      remaining-=size;
      active.add(name);
      learned.add(name);
    }
  }
  const groupIds=[...groups.keys()];
  const search={name:'agent_tool_search',label:'Search admitted tools',
    description:'Search the task-granted published tool index only when the required tool is not already known. Results report activation and published toolset membership; optionally filter by a returned toolset ID. Exact registered or published names, including complete query terms, take priority over description references. Otherwise, if no tool matches all keywords, return the bounded best partial matches, marked partial_terms; these are candidates, not a semantic selection. Already active tools need no load. For composition, select known granted names and inspect tools.describe(name) without loading them into the direct-call menu. Follow current service selection and provider rules.',
    parameters:{type:'object',properties:{query:{type:'string',maxLength:256},toolset:{type:'string',minLength:1,maxLength:128,...(groupIds.length&&groupIds.length<=24?{enum:groupIds}:{})},offset:{type:'integer',minimum:0},
      exact_contract:{type:'boolean',description:'Inspect an exact contract without activating the tool. For a tool you intend to execute, agent_tool_load already obtains its exact schema.'},
      contract_pointers:{type:'array',minItems:1,maxItems:8,uniqueItems:true,description:'With exact_contract:true, return only the exact JSON pointers needed, such as /inputSchema/required or /usage.',
        items:{type:'string',maxLength:256,pattern:'^/'}}},required:['query'],additionalProperties:false},
    async execute(_id,args,signal){
      check(signal);
      if(typeof args.query!=='string'||args.query.length>256||!Number.isSafeInteger(args.offset??0)||(args.offset??0)<0)
        throw new Error('Invalid tool search arguments');
      if(args.toolset!==undefined&&(typeof args.toolset!=='string'||!args.toolset.length||args.toolset.length>128))throw new Error('Invalid toolset filter');
      if(args.toolset!==undefined&&!groups.has(args.toolset))return {...reply({code:'unknown_toolset',executed:false,
        toolsets:groupIds.slice(0,24),recovery:'Omit toolset or copy a published group ID. Group names cannot be loaded as tools.'}),isError:true};
      const pointers=args.contract_pointers;
      if(pointers!==undefined&&(args.exact_contract!==true||!Array.isArray(pointers)||pointers.length<1||
        pointers.length>8||pointers.some(pointer=>typeof pointer!=='string'||pointer.length>256||!pointer.startsWith('/'))))
        throw new Error('Use one to eight slash-prefixed JSON pointers with exact_contract:true');
      if(args.exact_contract===true){
        if(args.toolset!==undefined||args.offset!==undefined)throw new Error('Use only the exact admitted tool name for a contract read');
        const name=identities.resolve(args.query.trim());
        await resolveSelected([name],signal);
        const [contract]=checkedContracts([name]);
        const isActive=active.has(name);
        const activationFields={
          active:isActive,
          ...(!isActive?{activation_hint:`Contract metadata only — tool is not active yet. Call agent_tool_load({names:["${name}"]}) (with companion tools if needed) to activate it before calling, or use agent_tool_search({query:...}) without exact_contract to discover other data/measurement tools.`}:{}),
        };
        const result=pointers?{name,contract_sha256:contract.contract_sha256,...activationFields,fields:Object.fromEntries(pointers.map(pointer=>{
          try{return [pointer,{value:observationPointer(contract.publication,pointer)}];}
          catch(error){
            if(!(error instanceof ObservationPointerError))throw error;
            return [pointer,{present:false}];
          }
        }))}:{tools:[contract],...activationFields};
        return boundToolResult(reply(result),{cwd,toolName:'agent_tool_search',callId:_id,reader:'agent_observation_read'});
      }
      const query=args.query.trim().toLowerCase(),terms=[...new Set(query.split(/\s+/).filter(Boolean))],offset=args.offset??0;
      const clauseSpecs=terms.map(term=>({term,subterms:clauseSubterms(term)}));
      const candidates=names.filter(name=>args.toolset===undefined||gatewayToolGroup(entries.get(name).publication)===args.toolset);
      const matched=new Map(),clauseCounts=new Map(),exactClauseCounts=new Map(),subtermCounts=new Map();
      for(const name of candidates){
        const entry=entries.get(name),p=entry.publication,text=(name+' '+(p.name??'')+' '+(p.description??'')+' '+entry.searchMetadata).toLowerCase();
        let clauses=0,exactClauses=0;
        const reported=[],subHits=[];
        for(const {term,subterms} of clauseSpecs){
          const exactHit=text.includes(term);
          const hits=subterms.filter(sub=>text.includes(sub));
          if(exactHit||hits.length){
            clauses++;
            if(exactHit){exactClauses++;reported.push(term);}
            else reported.push(...hits);
            subHits.push(...hits);
          }
        }
        matched.set(name,[...new Set(reported)]);
        clauseCounts.set(name,clauses);
        exactClauseCounts.set(name,exactClauses);
        subtermCounts.set(name,new Set(subHits).size);
      }
      const exact=query?candidates.filter(name=>[name,entries.get(name).publication.name].some(value=>typeof value==='string'&&value.toLowerCase()===query)):[];
      const identityMatches=terms.length?candidates.filter(name=>[name,entries.get(name).publication.name]
        .some(value=>typeof value==='string'&&terms.includes(value.toLowerCase()))):[];
      let mode=exact.length?'exact_name':identityMatches.length?'identity_terms':'all_terms';
      let matches=exact.length?exact:identityMatches.length?identityMatches:candidates.filter(name=>clauseCounts.get(name)===terms.length);
      if(!matches.length&&terms.length){
        const best=Math.max(0,...candidates.map(name=>clauseCounts.get(name)));
        if(best){
          mode='partial_terms';
          matches=candidates.filter(name=>clauseCounts.get(name)>=(appendLoads?1:best));
        }
      }
      const rankAndDiversify=list=>{
        const ordered=[...list];
        if(terms.length&&ordered.length>1){
          const queryTokens=[...new Set(indexTokens(query))];
          const searchTokens=[...new Set([...terms,...clauseSpecs.flatMap(({subterms})=>subterms)])];
          const idScores=new Map(ordered.map(name=>{
            const idTf=bm25.idTokens(name);
            let s=0;
            for(const tok of searchTokens){
              if(idTf.has(tok))s+=bm25.idf(tok);
            }
            return [name,s];
          }));
          const bm25Scores=new Map(ordered.map(name=>[name,bm25.score(name,queryTokens)]));
          ordered.sort((left,right)=>{
            const idDiff=idScores.get(right)-idScores.get(left);
            if(Math.abs(idDiff)>1e-9)return idDiff;
            const clauseDiff=clauseCounts.get(right)-clauseCounts.get(left);
            if(clauseDiff)return clauseDiff;
            const bmDiff=bm25Scores.get(right)-bm25Scores.get(left);
            if(Math.abs(bmDiff)>1e-9)return bmDiff;
            return exactClauseCounts.get(right)-exactClauseCounts.get(left)||
              subtermCounts.get(right)-subtermCounts.get(left);
          });
        }
        if(args.toolset===undefined&&mode!=='exact_name'&&mode!=='identity_terms')
          return diversifyByGroup(ordered,entries,pageSize);
        return ordered;
      };
      if(mode==='all_terms'&&matches.length>0){
        const fullRanked=rankAndDiversify(matches);
        if(appendLoads&&terms.length>=2&&fullRanked.length<pageSize){
          const fullSet=new Set(fullRanked);
          const partials=candidates.filter(name=>!fullSet.has(name)&&clauseCounts.get(name)>=1);
          matches=[...fullRanked,...rankAndDiversify(partials)];
        }else matches=fullRanked;
      }else matches=rankAndDiversify(matches);
      const selected=matches.slice(offset,offset+pageSize);
      let publishedNames;
      if(!offeredNames&&appendLoads&&args.toolset===undefined&&offset===0&&
        (offerNamesOnFirstSearch||mode==='partial_terms'||matches.length===0)){
        const aliases=names.map(name=>entries.get(name).publication.name??name);
        if(Buffer.byteLength(JSON.stringify(aliases))<=4096){
          publishedNames=aliases;
          offeredNames=true;
        }
      }
      const searchKey=JSON.stringify([terms,offset,args.toolset??null]),repeated=searched.has(searchKey);
      if(searched.size>=64&&!repeated)searched.delete(searched.values().next().value);
      searched.add(searchKey);
      return reply({capacity,match_mode:mode,active_entry_tools:initial,toolsets:[...groups.values()],selection_guidance:selectionReminder,
        ...(publishedNames?{published_names:publishedNames,
          names_guidance:'Use these authorized names to identify a relevant operation when search wording does not match. Load an exact selected name directly.'}:{}),
        tools:selected.map(name=>{
          const companions=(companionIndex.get(name)??[]).filter(item=>!active.has(item)).slice(0,4);
          return {name,active:active.has(name),matched_terms:matched.get(name),toolset:gatewayToolGroup(entries.get(name).publication),access:gatewayToolAccess(entries.get(name).publication),description:String(entries.get(name).publication.description??name).slice(0,maxSummaryChars),
          ...(companions.length?{companion_tools:companions}:{}),
          ...(gatewaySelectionSummary(entries.get(name).publication,maxSummaryChars)?{
            published_selection:gatewaySelectionSummary(entries.get(name).publication,maxSummaryChars)
          }:entries.get(name).metadata!=='{}'?{
            published_metadata_preview:entries.get(name).metadata.slice(0,maxSummaryChars),
            published_metadata_truncated:entries.get(name).metadata.length>maxSummaryChars}:{}),
          contract_sha256:entries.get(name).hash};
        }),total:matches.length,
        next_offset:offset+selected.length<matches.length?offset+selected.length:null,
        ...(repeated?{discovery_feedback:{repeated_query:true,publication_changed:false,
          guidance:'This task publication is unchanged. Reuse these results and load the needed exact contracts. Change search terms or page only to investigate a different capability; a repeated search cannot refresh tools.'}}:{})});
    }};
  const load={name:'agent_tool_load',label:'Load admitted tools',
    description:`Select a bounded replacement set for direct model tool calls. Skip loading tools already active, or tools used only inside a composition program; composition accepts selected granted names and exposes tools.describe(name). Capacity: ${maxActiveTools} total, ${initial.length} retained entry tools, ${capacity.selectable_tools} additional distinct tools. Already active registered entry tools remain available and share capacity. Activation takes effect at the next model turn; do not invoke newly selected tools in this same call batch. Previously loaded contracts may be restored on later calls within the same capacity limits. Published schemas stay exact. Use an empty list to unload on-demand tools.`,
    parameters:{type:'object',properties:{names:{type:'array',items:{type:'string'},uniqueItems:true,maxItems:maxActiveTools},
      ...(appendLoads?{replace:{type:'boolean',description:'Replace the current published tool selection when a different set is needed.'}}:{}),
      include_companions:{type:'boolean',description:'Automatically include declared companion tools when capacity permits.'}},required:['names'],additionalProperties:false},
    async execute(_id,args,signal){
      check(signal);
      let resolved;
      try{resolved=identities.resolveMany(args.names);}
      catch(error){throw new Error(error.message+'. No tools were activated.');}
      const append=appendLoads&&args.replace!==true&&resolved.length>0;
      const base=()=>append?(pending??[...active]):appendLoads?
        [...active].filter(name=>initial.includes(name)||resolved.includes(name)):initial;
      const explicitSelect=[...new Set([...base(),...resolved])];
      if(explicitSelect.length>maxActiveTools)checkedContracts(explicitSelect);
      await resolveSelected(resolved,signal);
      checkedContracts(explicitSelect);
      const autoCompanions=args.include_companions??appendLoads;
      const addedCompanions=[];
      if(autoCompanions&&resolved.length>0&&args.replace!==true){
        const currentSet=new Set(explicitSelect);
        for(const name of resolved){
          for(const companion of companionIndex.get(name)??[]){
            if(currentSet.has(companion)||addedCompanions.length>=6)continue;
            if(currentSet.size+1>maxActiveTools)break;
            currentSet.add(companion);
            addedCompanions.push(companion);
          }
          if(addedCompanions.length>=6||currentSet.size>=maxActiveTools)break;
        }
        if(addedCompanions.length){
          try{
            await resolveSelected(addedCompanions,signal);
            const fitted=[];
            for(const companion of addedCompanions){
              try{
                checkedContracts([...explicitSelect,...fitted,companion]);
                fitted.push(companion);
              }catch{break;}
            }
            addedCompanions.splice(0,addedCompanions.length,...fitted);
          }catch{
            addedCompanions.length=0;
          }
        }
      }
      const selected=[...new Set([...explicitSelect,...addedCompanions])];
      const contracts=checkedContracts(selected);
      if(extensionApi)for(const name of [...resolved,...addedCompanions]){
        if(!deferredRegistration.has(name)||dynamicRegistered.has(name))continue;
        extensionApi.registerTool(wrapLoaded(guarded(name,entries.get(name).tool)));
        dynamicRegistered.add(name);
      }
      if(appendLoads&&selected.length===active.size&&selected.every(name=>active.has(name))&&!pending)
        return reply({activation:'already_active',tools:resolved,active_tools:[...active],
          guidance:'Already active; call directly without reloading.'});
      pending=selected;
      // Input schemas enter the next model menu; full output contracts are
      // available here without injecting the rest of the catalog.
      const bounded=await boundToolResult({...reply({activation:'next_turn',name_resolutions:args.names.map((requested_name,i)=>({requested_name,name:resolved[i]})),
        active_tools:selected,
        ...(addedCompanions.length?{auto_included_companions:addedCompanions}:{}),
        selection_guidance:selectionReminder,tools:contracts.filter(({name})=>!append||resolved.includes(name)||addedCompanions.includes(name)).map(({name,contract_sha256,publication})=>({name,contract_sha256,
        ...('usage' in publication?{usage:publication.usage}:{}),
        ...('outputSchema' in publication?{outputSchema:publication.outputSchema}:{})}))})},
        {cwd,toolName:'agent_tool_load',callId:_id});
      if(bounded?.content?.length===1&&typeof bounded.content[0]?.text==='string'){
        try{
          const parsed=JSON.parse(bounded.content[0].text);
          if(parsed?.preview_truncated===true){
            parsed.activation='next_turn';
            parsed.loaded=resolved;
            parsed.active_tools=selected;
            if(addedCompanions.length)parsed.auto_included_companions=addedCompanions;
            bounded.content[0].text=JSON.stringify(parsed);
          }
        }catch{}
      }
      return bounded;
    }};
  function installSession(session){
    if(installedSession===session)return;
    if(installedSession)throw new Error('Tool discovery belongs to another session');
    check();
    installedSession=session;
    const visible=[...new Set([...initialToolNames(session.getActiveToolNames()),...active])];
    // Keep SDK dispatch definitions for granted tools without sending their
    // schemas to the model. Every definition still has the activation guard.
    session.setActiveToolsByName([...new Set([...visible,...entries.keys()])]);
    publishActivation=()=>{
      session.setActiveToolsByName([...new Set([...initialToolNames(session.getActiveToolNames()),
        ...[...entries].filter(([,entry])=>Object.hasOwn(entry.publication,'inputSchema')).map(([name])=>name)])]);
      const dispatch=session.agent.state.tools.slice();
      session.setActiveToolsByName([...new Set([...initialToolNames(session.getActiveToolNames()),...active])]);
      session.agent.state.tools=dispatch;
    };
    const original=session.agent.streamFunction;
    const projected=(model,context,options)=>original(model,{...context,
      tools:context.tools?.filter(tool=>!allNames.has(tool.name)||active.has(tool.name))},options);
    session.agent.streamFunction=projected;
    restoreStream=()=>{if(session.agent.streamFunction===projected)session.agent.streamFunction=original;};
    publishActivation();
  }
  function close(){closed=true;active.clear();learned.clear();searched.clear();pending=undefined;restoreStream?.();}
  function guarded(name,tool){return {...tool,async execute(...args){
    check(args[2]);
    if(!active.has(name)){
      if(!learned.has(name))throw Error(JSON.stringify({code:'tool_not_active',tool:name,executed:false,
        recovery:{tool:'agent_tool_load',arguments:{names:[name]},activation:'next_turn'}}));
      const restored=[...new Set([...active,name])];checkedContracts(restored);
      active=new Set(restored);publishActivation?.();
    }
    return tool.execute(...args);
  }};}
  return {tools:[search,load],initialToolNames,installSession,close,prepareReads,
    activeToolNames:()=>[...active].sort(),
    ownsTool:name=>{
      if(entries.has(name)||allNames.has(name))return true;
      try{identities.resolveMany([name]);return true;}catch{return false;}
    },
    setLoadedWrapper:fn=>{wrapLoaded=fn;},
    admittedTools:[...entries.values()].map(({tool})=>tool),
    get guardedTools(){return [...entries].filter(([,entry])=>!entry.publication.progressive||Object.hasOwn(entry.publication,'inputSchema')).map(([name,{tool}])=>({...tool,async execute(...args){
      check(args[2]);
      if(!active.has(name)){
        if(!learned.has(name))throw new Error(JSON.stringify({code:'tool_not_active',tool:name,
          message:'Tool is not active; load its exact contract and wait for the next model turn.',
          executed:false,recovery:{tool:'agent_tool_load',arguments:{names:[name]},activation:'next_turn'}}));
        const restored=[...new Set([...active,name])];
        // Restore a previously learned contract only within the same budgets.
        // A failed SDK lookup has not executed a remote call, so this is not a retry.
        try{checkedContracts(restored);}
        catch(error){throw new Error(JSON.stringify({code:'tool_activation_capacity',tool:name,
          message:error.message,executed:false,
          recovery:{tool:'agent_tool_load',arguments:{names:[name]},activation:'next_turn'}}));}
        active=new Set(restored);publishActivation?.();
      }
      return tool.execute(...args);
    }}));},
    configure(pi){
      extensionApi=pi;
      publishActivation=()=>pi.setActiveTools([...new Set([...initialToolNames(pi.getActiveTools()),...active])]);
      pi.on('context',event=>{
        let changed=false;
        const messages=event.messages.map(message=>{
          const name=message.toolName;
          if(message.role!=='toolResult'||message.isError!==true||!entries.has(name)||active.has(name)||
            !message.content?.some(part=>part.type==='text'&&part.text===`Tool ${name} not found`))return message;
          const text=JSON.stringify({code:'tool_not_active',tool:name,publication_changed:false,
            active_tools:[...active],recovery:{tool:'agent_tool_load',arguments:{names:[name]},activation:'next_turn'},
            guidance:'The tool is granted but absent from the current active menu. Loading replaces that menu; select the other tools needed for this work in the same bounded load. Wait for the next turn before calling them. Do not repeat discovery or the inactive call to refresh the publication.'});
          if(message.content.some(part=>part.type==='text'&&part.text===text))return message;
          changed=true;return {...message,content:[...message.content,{type:'text',text}]};
        });
        return changed?{messages}:undefined;
      });
      pi.on('before_agent_start',event=>({systemPrompt:(event.systemPrompt??'')+
        '\nChoose tools and skills for the current instruction from its context, published descriptions and task grants. '+
        (initial.length?'Registered entry tools are already active: '+JSON.stringify(initial)+'. Availability does not require a call. Only after selecting this service as relevant, follow its initialization and discovery contract before its business operations. ':'')+
        'Search only when the needed tool is not known from the current menu or observed publication. Do not search an already known exact name just to confirm it. Load inactive tools only for direct model calls; newly loaded tools become callable on the next model turn. Composition programs select granted names independently of menu activation and inspect their exact contracts with tools.describe(name). Registered entry tools remain available across loads. '+(detailedGuidance?gatewayToolUseGuidance:'')}));
      pi.on('turn_end',()=>{
        if(closed||!pending)return;
        active=new Set(pending);pending=undefined;
        for(const name of active)learned.add(name);
        publishActivation();
      });
      pi.on('session_shutdown',close);
    }};
}
