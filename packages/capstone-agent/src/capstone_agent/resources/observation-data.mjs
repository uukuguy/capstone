// Source-backed table preparation. Column meanings and units remain caller-owned.
import {mkdir,lstat,realpath,writeFile,rename,unlink,link} from 'node:fs/promises';
import {createWriteStream} from 'node:fs';
import {pipeline} from 'node:stream/promises';
import {join,relative} from 'node:path';
import {createHash,randomUUID} from 'node:crypto';
import {observationRecordPointer,observationPointer,ObservationPointerError} from './observed-action.mjs';
import {appendProduct} from './semantic-data-context.mjs';

const hash=value=>createHash('sha256').update(value).digest('hex');
const types=new Set(['string','number','integer','boolean','date','datetime']);
const object=x=>x!==null&&typeof x==='object'&&!Array.isArray(x);
const exact=(x,keys)=>object(x)&&Object.keys(x).every(k=>keys.includes(k));
const pointer=x=>typeof x==='string'&&(x===''||x.startsWith('/'));
function validDate(value){
  if(typeof value!=='string'||!/^\d{4}-\d{2}-\d{2}$/.test(value))return false;
  const time=Date.parse(value+'T00:00:00Z');
  return Number.isFinite(time)&&new Date(time).toISOString().slice(0,10)===value;
}
function valid(value,type,nullable){
  if(value===null)return nullable===true;
  if(type==='number')return typeof value==='number'&&Number.isFinite(value);
  if(type==='integer')return Number.isSafeInteger(value);
  if(type==='date')return validDate(value);
  if(type==='datetime')return typeof value==='string'&&validDate(value.slice(0,10))&&
    /^\d{4}-\d{2}-\d{2}T(?:[01]\d|2[0-3]):[0-5]\d:[0-5]\d(?:\.\d+)?(?:Z|[+-]\d{2}:\d{2})$/.test(value)&&Number.isFinite(Date.parse(value));
  return typeof value===type;
}
const csv=value=>{const text=value===null?'':String(value);return /[",\r\n]/.test(text)?'"'+text.replaceAll('"','""')+'"':text;};

export async function prepareObservationTable({cwd,spec,resolveRecord,maxBytes=16*1024*1024}){
  if(!exact(spec,['name','sources','columns','minimum_rows','register_product','role'])||!/^[a-zA-Z0-9_-]{1,80}$/.test(spec.name??'')||
      !Array.isArray(spec.sources)||!spec.sources.length||!Array.isArray(spec.columns)||!spec.columns.length||
      spec.minimum_rows!==undefined&&(!Number.isSafeInteger(spec.minimum_rows)||spec.minimum_rows<0)||
      spec.register_product!==undefined&&typeof spec.register_product!=='boolean'||
      spec.role!==undefined&&!['primary','support'].includes(spec.role))
    throw Error('/table: expected {name,sources:[{ref,pointer}],columns:[{name,pointer,type,nullable?}],minimum_rows?,register_product?,role?}');
  for(const [i,c] of spec.columns.entries())if(!exact(c,['name','pointer','type','nullable'])||typeof c.name!=='string'||
      !c.name.trim()||c.name.length>128||!pointer(c.pointer)||!types.has(c.type)||c.nullable!==undefined&&typeof c.nullable!=='boolean')
    throw Error(`/columns/${i}: exact column name, row-relative pointer and supported type are required`);
  if(new Set(spec.columns.map(c=>c.name)).size!==spec.columns.length)throw Error('/columns: duplicate output column names');
  if(!Number.isSafeInteger(maxBytes)||maxBytes<1)throw Error('Invalid table processing budget');
  const issues=[],sources=[],seen=new Set(),lines=[spec.columns.map(c=>csv(c.name)).join(',')];
  const nullCounts=Object.fromEntries(spec.columns.map(c=>[c.name,0])),sampleRows=[];
  let totalIssues=0,rows=0,processed=0,bytes=Buffer.byteLength(lines[0])+1;
  const issue=item=>{totalIssues++;if(issues.length<32)issues.push(item);};
  const fail=()=>{throw Error(JSON.stringify({code:'dataset_validation_failed',stage:'prepare_table',published:false,
    issues,total_issues:totalIssues,issues_truncated:totalIssues>issues.length,sources,
    recovery:'Inspect the same source references and correct the mapping or validity rules. No source call is needed. No output table was published.'}));};
  if(bytes>maxBytes){issue({reason:'processing_budget_exceeded',maximum_bytes:maxBytes});fail();}
  for(const [index,source] of spec.sources.entries()){
    if(!exact(source,['ref','pointer'])||typeof source.ref!=='string'||!source.ref||!pointer(source.pointer))throw Error(`/sources/${index}: expected an issued ref and exact array pointer`);
    const key=JSON.stringify([source.ref,source.pointer]);
    if(seen.has(key))throw Error(`/sources/${index}: duplicate source slice; reuse one reference without duplicating rows`);
    seen.add(key);
    const record=await resolveRecord(source.ref);
    sources.push({ref:source.ref,pointer:source.pointer});
    if(!record||record.ok!==true){issue({source:index,ref:source.ref,reason:'successful_source_required'});continue;}
    let selected;
    try{selected=observationRecordPointer(record,source.pointer);}catch(error){issue({source:index,ref:source.ref,reason:'source_field_missing',message:error.message});continue;}
    if(!Array.isArray(selected)){issue({source:index,ref:source.ref,pointer:source.pointer,reason:'array_required',actual_type:selected===null?'null':typeof selected});continue;}
    Object.assign(sources.at(-1),{observed_at:record.observedAt?new Date(record.observedAt).toISOString():null,
      source_sha256:hash(JSON.stringify(record.value)),status:record.value?.status,gaps:record.value?.gaps??[]});
    for(const [row,item] of selected.entries()){
      processed+=Buffer.byteLength(JSON.stringify(item)??'null');
      if(processed>maxBytes){issue({reason:'processing_budget_exceeded',maximum_bytes:maxBytes});fail();}
      const values=[];let rowValid=true;
      for(const [column,c] of spec.columns.entries()){
        let value;
        try{value=observationPointer(item,c.pointer);}catch(error){rowValid=false;issue({source:index,row,column,pointer:c.pointer,reason:'source_field_missing',message:error.message});continue;}
        if(!valid(value,c.type,c.nullable)){rowValid=false;issue({source:index,row,column,pointer:c.pointer,reason:'invalid_value',expected:c.type,
          actual_type:value===null?'null':Array.isArray(value)?'array':typeof value});continue;}
        values.push(value);
      }
      rows++;
      if(rowValid){
        for(let colIdx=0;colIdx<spec.columns.length;colIdx++){
          if(values[colIdx]===null)nullCounts[spec.columns[colIdx].name]++;
        }
        if(sampleRows.length<3){
          sampleRows.push(Object.fromEntries(spec.columns.map((c,colIdx)=>[c.name,values[colIdx]])));
        }
        const line=values.map(csv).join(',');bytes+=Buffer.byteLength(line)+1;
        if(bytes>maxBytes){issue({reason:'processing_budget_exceeded',maximum_bytes:maxBytes});fail();}lines.push(line);}
    }
  }
  if(rows<(spec.minimum_rows??1))issue({reason:'insufficient_rows',actual:rows,minimum:spec.minimum_rows??1});
  if(totalIssues)fail();
  const root=await realpath(cwd),out=join(root,'out');
  try{await mkdir(out);}catch(e){if(e.code!=='EEXIST')throw e;}
  if(!(await lstat(out)).isDirectory()||(await lstat(out)).isSymbolicLink()||await realpath(out)!==out)throw Error('Output directory outside task');
  const directory=join(out,spec.name+'-'+randomUUID());await mkdir(directory);
  const path=join(directory,'data.csv'),body=lines.join('\n')+'\n';
  const manifest={schema:'capstone-observation-table/1',authority_evidence:false,rows,columns:spec.columns,sources,
    path:relative(root,path),sha256:hash(body),size_bytes:Buffer.byteLength(body)};
  const manifestPath=join(directory,'table.json');
  await writeFile(path,body,{flag:'wx'});await writeFile(manifestPath,JSON.stringify(manifest),{flag:'wx'});
  const productRole=spec.role??(spec.register_product?'primary':'support');
  await appendProduct(root,{path:relative(root,path),role:productRole},{idempotent:true});
  await appendProduct(root,{path:relative(root,manifestPath),role:'support'},{idempotent:true});
  return {...manifest,path,manifest_path:manifestPath,
    ...(spec.register_product?{products_manifest_path:join(root,'.capstone-products.json'),
      role:productRole,null_counts:nullCounts,sample_rows:sampleRows}:{})};
}

async function tableDirectory(root,name){
  const path=join(root,name);
  await mkdir(path,{recursive:true});
  const info=await lstat(path);
  if(!info.isDirectory()||info.isSymbolicLink()||await realpath(path)!==path)
    throw Error('Table directory outside task');
  return path;
}

async function openPagedTable(cwd,name){
  if(!/^[a-zA-Z0-9_-]{1,80}$/.test(name??''))throw Error('Invalid paged table name');
  const root=await realpath(cwd);
  const directory=await tableDirectory(root,'.capstone-table-pages');
  const path=join(directory,name+'.sqlite');
  try{
    const info=await lstat(path);
    if(!info.isFile()||info.isSymbolicLink())throw Error('Invalid paged table path');
  }catch(error){if(error.code!=='ENOENT')throw error;}
  const {DatabaseSync}=await import('node:sqlite');
  const db=new DatabaseSync(path);
  try{
    db.exec(`
      CREATE TABLE IF NOT EXISTS metadata (id INTEGER PRIMARY KEY CHECK (id=1), spec TEXT NOT NULL, rows INTEGER NOT NULL);
      CREATE TABLE IF NOT EXISTS pages (digest TEXT PRIMARY KEY);
      CREATE TABLE IF NOT EXISTS rows (id TEXT PRIMARY KEY, line TEXT NOT NULL);
      CREATE TABLE IF NOT EXISTS checkpoints (partition TEXT PRIMARY KEY, cursor TEXT NOT NULL);
      CREATE TABLE IF NOT EXISTS page_receipts (
        digest TEXT PRIMARY KEY, partition TEXT NOT NULL, call_id TEXT NOT NULL,
        rows_pointer TEXT NOT NULL, row_count INTEGER NOT NULL, rows_sha256 TEXT NOT NULL
      );
    `);
    return {root,db};
  }catch(error){db.close();throw error;}
}

export async function stageObservationTable({cwd,spec,resolveRecord,maxPageBytes=16*1024*1024}){
  if(!exact(spec,['name','source','columns','key','expected_rows','partition','next_pointer'])||
      !exact(spec.source,['ref','pointer'])||typeof spec.source.ref!=='string'||!pointer(spec.source.pointer)||
      !pointer(spec.key)||!Array.isArray(spec.columns)||!spec.columns.length||
      !Number.isSafeInteger(spec.expected_rows)||spec.expected_rows<0)
    throw Error('Expected a source page, key, columns and exact row count');
  for(const c of spec.columns)if(!exact(c,['name','pointer','type','nullable'])||
      typeof c.name!=='string'||!c.name.trim()||c.name.length>128||!pointer(c.pointer)||!types.has(c.type)&&c.type!=='source_scalar'||
      c.nullable!==undefined&&typeof c.nullable!=='boolean')
    throw Error('Invalid paged table column');
  if(new Set(spec.columns.map(c=>c.name)).size!==spec.columns.length)throw Error('Duplicate table column names');
  const record=await resolveRecord(spec.source.ref);
  if(!record?.ok||!['ok','success'].includes(record.value?.status))throw Error('Complete source page required');
  let checkpoint;
  if(spec.partition!==undefined||spec.next_pointer!==undefined){
    if(typeof spec.partition!=='string'||!spec.partition||spec.partition.length>128||
        typeof spec.next_pointer!=='string'||!spec.next_pointer.startsWith('/')||
        record.receipt?.kind!=='external_gateway_observation'||typeof record.receipt.tool_call_id!=='string')
      throw Error('Expected a gateway receipt, partition and next-action pointer');
    let action;
    try{action=observationRecordPointer(record,spec.next_pointer);}
    catch(error){if(!(error instanceof ObservationPointerError))throw error;}
    if(action!=null&&(!object(action)||typeof action.tool!=='string'||!object(action.arguments)))
      throw Error('Checkpoint pointer must select a returned action');
    checkpoint=action==null?null:{ref:spec.source.ref,historicalCallId:record.receipt.tool_call_id,pointer:spec.next_pointer};
  }
  const rows=observationRecordPointer(record,spec.source.pointer);
  if(!Array.isArray(rows))throw Error('Expected source rows');
  const body=JSON.stringify(rows);
  if(Buffer.byteLength(body)>maxPageBytes)throw Error('Source page processing budget exceeded');
  const digest=rows.length?hash(body):hash(JSON.stringify(['empty',spec.partition??null,record.receipt?.tool_call_id??spec.source.ref]));
  const schema=JSON.stringify({columns:spec.columns,key:spec.key,expected_rows:spec.expected_rows});
  const {db}=await openPagedTable(cwd,spec.name);
  try{
    db.exec('BEGIN IMMEDIATE');
    db.prepare('INSERT OR IGNORE INTO metadata VALUES (1,?,0)').run(schema);
    const meta=db.prepare('SELECT spec,rows FROM metadata WHERE id=1').get();
    if(meta.spec!==schema)throw Error('Paged table schema changed');
    if(db.prepare('SELECT 1 FROM pages WHERE digest=?').get(digest)){
      db.exec('COMMIT');return {rows:meta.rows,duplicate_page:true};
    }
    if(meta.rows+rows.length>spec.expected_rows)throw Error('Paged table exceeds expected rows');
    for(const row of rows){
      const key=observationPointer(row,spec.key);
      if(!((typeof key==='string'&&key.length)||Number.isSafeInteger(key)))throw Error('Invalid table key');
      const line=spec.columns.map(c=>{
        const value=observationPointer(row,c.pointer);
        const scalar=c.type==='source_scalar'&&(value===null||['string','boolean'].includes(typeof value)||Number.isFinite(value));
        if(!scalar&&!valid(value,c.type,c.nullable))throw Error('Invalid table value in '+c.name);
        return csv(value);
      }).join(',');
      if(db.prepare('INSERT OR IGNORE INTO rows VALUES (?,?)').run(String(key),line).changes!==1)
        throw Error('Duplicate table key');
    }
    db.prepare('INSERT INTO pages VALUES (?)').run(digest);
    db.prepare('UPDATE metadata SET rows=rows+? WHERE id=1').run(rows.length);
    if(checkpoint!==undefined){
      db.prepare('INSERT OR REPLACE INTO checkpoints VALUES (?,?)').run(spec.partition,JSON.stringify(checkpoint));
      db.prepare('INSERT INTO page_receipts VALUES (?,?,?,?,?,?)').run(digest,spec.partition,
        record.receipt.tool_call_id,spec.source.pointer,rows.length,rows.length?digest:hash(body));
    }
    db.exec('COMMIT');
    return {rows:meta.rows+rows.length,duplicate_page:false,checkpoint};
  }catch(error){db.exec('ROLLBACK');throw error;}
  finally{db.close();}
}

export async function readObservationTableProgress({cwd,name}){
  const {db}=await openPagedTable(cwd,name);
  try{
    const meta=db.prepare('SELECT spec,rows FROM metadata WHERE id=1').get();
    if(!meta)throw Error('Paged table is unavailable');
    const checkpoints=db.prepare('SELECT partition,cursor FROM checkpoints ORDER BY partition').all()
      .map(row=>({partition:row.partition,cursor:JSON.parse(row.cursor)}));
    return {rows:meta.rows,expected_rows:JSON.parse(meta.spec).expected_rows,checkpoints};
  }finally{db.close();}
}

export async function publishPageReceiptIndex({cwd,name,exportSha256,tool,catalogRevision,maxFileBytes=Infinity}){
  const {root,db}=await openPagedTable(cwd,name);
  let temporary;
  try{
    db.exec('BEGIN');
    const counts=db.prepare('SELECT (SELECT count(*) FROM pages) AS pages,count(*) AS receipts FROM page_receipts').get();
    if(!counts.pages||counts.pages!==counts.receipts)return;
    const directory=await tableDirectory(await tableDirectory(root,'out'),'paged-'+name);
    temporary=join(directory,randomUUID()+'.tmp');
    const digest=createHash('sha256');
    const receipts=db.prepare('SELECT partition,call_id,rows_pointer,row_count,rows_sha256 FROM page_receipts ORDER BY rowid');
    function* entries(){
      yield {schema:'capstone-page-receipt-index/1',export_sha256:exportSha256,tool,
        catalog_revision:catalogRevision,page_count:counts.pages};
      yield* receipts.iterate();
    }
    function* lines(){
      let bytes=2;
      let separator='[';
      for(const receipt of entries()){
        const line=separator+JSON.stringify(receipt);
        separator=',\n';
        bytes+=Buffer.byteLength(line);
        if(bytes>maxFileBytes)throw Error('Page receipt index exceeds the file delivery size');
        digest.update(line);
        yield line;
      }
      digest.update(']\n');
      yield ']\n';
    }
    await pipeline(lines(),createWriteStream(temporary,{flags:'wx'}));
    const path=join(directory,'page-receipts-'+digest.digest('hex')+'.json');
    await rename(temporary,path);
    temporary=undefined;
    await appendProduct(root,{path:relative(root,path),role:'support'},{idempotent:true});
    return relative(root,path);
  }finally{
    db.close();
    if(temporary)await unlink(temporary).catch(()=>{});
  }
}

export async function publishObservationTablePreview({cwd,name}){
  const {root,db}=await openPagedTable(cwd,name);
  try{
    const meta=db.prepare('SELECT spec,rows FROM metadata WHERE id=1').get();
    if(!meta?.rows)return;
    const {columns}=JSON.parse(meta.spec);
    const directory=await tableDirectory(await tableDirectory(root,'out'),'paged-'+name);
    const path=join(directory,'preview.csv');
    const lines=db.prepare('SELECT line FROM rows ORDER BY id LIMIT 100').all();
    const header=columns.map(column=>csv(column.name)).join(',');
    const temporary=join(directory,randomUUID()+'.tmp');
    try{
      await writeFile(temporary,[header,...lines.map(row=>row.line)].join('\n')+'\n',{flag:'wx'});
      await link(temporary,path);
    }catch(error){
      if(error.code!=='EEXIST'||!(await lstat(path)).isFile())throw error;
    }finally{
      await unlink(temporary).catch(error=>{if(error.code!=='ENOENT')throw error;});
    }
    await appendProduct(root,{path:relative(root,path),role:'support'},{idempotent:true});
    return path;
  }finally{db.close();}
}

export async function publishObservationTable({cwd,name,maxFileBytes=Infinity,role='support'}){
  const {root,db}=await openPagedTable(cwd,name);
  let temporary;
  try{
    const meta=db.prepare('SELECT spec,rows FROM metadata WHERE id=1').get();
    if(!meta)throw Error('Paged table is unavailable');
    const {columns,expected_rows}=JSON.parse(meta.spec);
    if(meta.rows!==expected_rows)throw Error(`Paged table expected ${expected_rows} rows, saved ${meta.rows}`);
    const directory=await tableDirectory(await tableDirectory(root,'out'),'paged-'+name);
    const header=columns.map(column=>csv(column.name)).join(',')+'\n';
    const headerBytes=Buffer.byteLength(header);
    const parts=[];
    const rows=db.prepare('SELECT line FROM rows ORDER BY id').iterate();
    let next=rows.next();
    if(headerBytes>maxFileBytes)throw Error('CSV header exceeds the file delivery size');
    do{
      const path=join(directory,parts.length===0?'data.csv':`data-${parts.length+1}.csv`);
      temporary=join(directory,randomUUID()+'.tmp');
      const digest=createHash('sha256').update(header);
      let bytes=headerBytes,count=0;
      function* output(){
        yield header;
        while(!next.done){
          const line=next.value.line+'\n';
          const length=Buffer.byteLength(line);
          if(bytes+length>maxFileBytes){
            if(count===0)throw Error('A single CSV record exceeds the file delivery size');
            break;
          }
          digest.update(line);
          bytes+=length;
          count++;
          next=rows.next();
          yield line;
        }
      }
      await pipeline(output(),createWriteStream(temporary,{flags:'wx'}));
      await rename(temporary,path);
      temporary=undefined;
      parts.push({path,rows:count,size_bytes:bytes,sha256:digest.digest('hex')});
    }while(!next.done);
    for(const {path} of parts)await appendProduct(root,{path:relative(root,path),role},{idempotent:true});
    return parts.length===1?parts[0]:{rows:meta.rows,parts};
  }finally{
    db.close();
    if(temporary)await unlink(temporary).catch(()=>{});
  }
}
