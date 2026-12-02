import test from 'node:test';
import assert from 'node:assert/strict';
import {mkdtemp,rm,readFile,readdir,symlink} from 'node:fs/promises';
import {tmpdir} from 'node:os';
import {join} from 'node:path';
import {DatabaseSync} from 'node:sqlite';
import {createHash} from 'node:crypto';
import {prepareObservationTable,stageObservationTable,readObservationTableProgress,publishObservationTable} from '../../src/capstone_agent/resources/observation-data.mjs';

const spec={name:'comparison',sources:[{ref:'issued',pointer:'/data/rows'}],columns:[
 {name:'day',pointer:'/day',type:'date'}, {name:'value',pointer:'/reading',type:'number'}],minimum_rows:1};
test('table preparation validates all source rows before publishing a reusable CSV',async()=>{
 const cwd=await mkdtemp(join(tmpdir(),'observation-data-'));
 try{
  const record={ref:'issued',ok:true,value:{status:'ok',data:{rows:[{day:'2025-06-15',reading:3}]}}};
  const result=await prepareObservationTable({cwd,spec,resolveRecord:async ref=>ref==='issued'?record:undefined});
  assert.equal(result.rows,1);assert.equal(result.authority_evidence,false);
  assert.match(await readFile(result.path,'utf8'),/day,value\n2025-06-15,3/);
  record.value.data.rows=[{day:'2025-02-30',reading:null},{day:'NaT',other:5}];
  const before=await readdir(join(cwd,'out'));
  await assert.rejects(prepareObservationTable({cwd,spec,resolveRecord:async()=>record}),e=>{
   const d=JSON.parse(e.message);assert.equal(d.code,'dataset_validation_failed');assert.ok(d.issues.length>=4);assert.equal(d.sources[0].ref,'issued');return true;
  });
  assert.deepEqual(await readdir(join(cwd,'out')),before);
 }finally{await rm(cwd,{recursive:true,force:true});}
});

test('table preparation rejects missing grants, wrong types, duplicate slices and escaped output paths',async()=>{
 const cwd=await mkdtemp(join(tmpdir(),'observation-guard-')),outside=await mkdtemp(join(tmpdir(),'observation-outside-'));
 try{
  const resolveRecord=async()=>({ok:true,value:{status:'ok',data:{rows:[{day:'2025-06-15',reading:'4'}]}}});
  await assert.rejects(prepareObservationTable({cwd,spec,resolveRecord}),/invalid_value/);
  await assert.rejects(prepareObservationTable({cwd,spec,resolveRecord:async()=>undefined}),/successful_source_required/);
  await assert.rejects(prepareObservationTable({cwd,spec:{...spec,sources:[...spec.sources,...spec.sources]},resolveRecord}),/duplicate source slice/);
  const good=async()=>({ok:true,value:{data:{rows:[{day:'2025-06-15',reading:4}]}}});
  await assert.rejects(prepareObservationTable({cwd,spec,resolveRecord:good,maxBytes:1}),/processing_budget_exceeded/);
  await symlink(outside,join(cwd,'out'));
  await assert.rejects(prepareObservationTable({cwd,spec,resolveRecord:good}),/Output directory outside task/);
  assert.deepEqual(await readdir(outside),[]);
 }finally{await rm(cwd,{recursive:true,force:true});await rm(outside,{recursive:true,force:true});}
});

test('paged tables persist, reject overlapping keys, and publish only at the exact row count',async()=>{
 const cwd=await mkdtemp(join(tmpdir(),'paged-table-'));
 try{
  const pages={first:[{id:'001',name:'A'}],overlap:[{id:'001',name:'B'}],second:[{id:'002',name:'C'}]};
  const resolveRecord=async ref=>({ok:true,receipt:{kind:'external_gateway_observation',tool_call_id:ref},
   value:{status:'ok',data:{rows:pages[ref],next:ref==='second'?null:{tool:'read',arguments:{page:'second'}}}}});
  const options={name:'inventory',columns:[
   {name:'ID',pointer:'/id',type:'string'},{name:'Name',pointer:'/name',type:'string'}],
   key:'/id',expected_rows:2};
  const stage=ref=>stageObservationTable({cwd,resolveRecord,spec:{...options,source:{ref,pointer:'/data/rows'},
   partition:'A',next_pointer:'/data/next'}});
  const finish=()=>publishObservationTable({cwd,name:options.name});
  assert.equal((await stage('first')).rows,1);
  assert.equal((await stage('first')).rows,1);
  await assert.rejects(finish(),/expected 2 rows/);
  await assert.rejects(stage('overlap'),/Duplicate table key/);
  const saved=await readObservationTableProgress({cwd,name:options.name});
  assert.deepEqual(saved,{rows:1,expected_rows:2,checkpoints:[{partition:'A',
   cursor:{ref:'first',historicalCallId:'first',pointer:'/data/next'}}]});
  assert.equal((await stage('second')).rows,2);
  const db=new DatabaseSync(join(cwd,'.capstone-table-pages','inventory.sqlite'),{readOnly:true});
  try{
    const receipts=db.prepare('SELECT partition,call_id,rows_pointer,row_count,rows_sha256 FROM page_receipts ORDER BY rowid').all();
    assert.deepEqual(receipts.map(r=>({...r})),['first','second'].map(ref=>({
      partition:'A',call_id:ref,rows_pointer:'/data/rows',row_count:1,
      rows_sha256:createHash('sha256').update(JSON.stringify(pages[ref])).digest('hex'),
    })));
  }finally{db.close();}
  assert.equal((await readObservationTableProgress({cwd,name:options.name})).checkpoints[0].cursor,null);
  const result=await finish();
  assert.equal(result.rows,2);
  assert.equal(await readFile(result.path,'utf8'),'ID,Name\n001,A\n002,C\n');
  assert.deepEqual(await finish(),result);
  assert.equal(JSON.parse(await readFile(join(cwd,'.capstone-products.json'),'utf8')).products.length,1);
  const split=await publishObservationTable({cwd,name:options.name,maxFileBytes:14});
  assert.equal(split.rows,2);
  assert.deepEqual(split.parts.map(part=>part.rows),[1,1]);
  assert.deepEqual(await Promise.all(split.parts.map(part=>readFile(part.path,'utf8'))),
    ['ID,Name\n001,A\n','ID,Name\n002,C\n']);
 }finally{await rm(cwd,{recursive:true,force:true});}
});
