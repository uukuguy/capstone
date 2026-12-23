import {applicationCapacity} from './applicationCapacity'
import {afterEach,expect,it,vi} from 'vitest'
import {act,cleanup,fireEvent,render,screen,waitFor} from '@testing-library/react'
import ThreadProductsWorkspace from './ThreadProductsWorkspace'
import {ResourceFullscreenContext} from './resourceFullscreen'
import {parseProductRef,type ProductEntry} from './threadProducts'

afterEach(()=>{cleanup();vi.unstubAllGlobals()})
it('keeps resource and product metadata inside the inspector drawer until requested',async()=>{
 vi.stubGlobal('URL',class extends URL{static createObjectURL(){return 'blob:report'}static revokeObjectURL(){}})
 const file:ProductEntry={...entry,ref:{...ref,origin:'native_file',producer_attempt_id:'attempt_producer'},title:'report.md',media_type:'text/markdown',source:{file_name:'report.md'}}
 const reads=[0,1,2].map(index=>({read_id:`read_${index}`,resource:{file_name:'large.txt',version:1,size_bytes:100,sha256:'b'.repeat(64)},offset:index*4,length:4,sha256:'c'.repeat(64)}))
 const client={supportsProductSeries:true,productIndex:vi.fn().mockResolvedValue({products:[file],hasMore:false,nextCursor:null}),resolveProduct:vi.fn().mockResolvedValue({entry:file,bytes:new TextEncoder().encode('# Range report\n\nLimited sample.'),projection:null,record:null}),discoverProductSeries:vi.fn().mockResolvedValue(null),productSources:vi.fn().mockResolvedValue([]),commandProductSeries:vi.fn(),compareProducts:vi.fn(),seriesMembers:vi.fn(),listResourceReads:vi.fn().mockResolvedValue({schema:'capstone-resource-read-page/1',items:reads,next_cursor:null})}
 render(<ThreadProductsWorkspace client={client} threadId="thr_one" revision={1}/> )
 await screen.findByRole('heading',{name:'Range report'})
 expect(screen.queryByRole('complementary',{name:'制品检视与治理'})).toBeNull()
 fireEvent.click(screen.getByRole('button',{name:/版本与来源/}))
 expect(await screen.findByText('制品引用来源 · 0')).toBeTruthy()
 fireEvent.click(screen.getByRole('tab',{name:/来源与依据/}))
 const resources=await screen.findByText('资源读取来源 · 3')
 expect(resources.closest('details')?.open).toBe(false)
 expect(screen.queryByText(/实际输入来源/)).toBeNull()
 await waitFor(()=>expect(client.listResourceReads).toHaveBeenCalledWith('thr_one','attempt_producer',undefined,expect.any(AbortSignal)))
})
it('keeps one comparison and paragraph picker when switching real Markdown previews',async()=>{
 vi.stubGlobal('URL',class extends URL{static createObjectURL(){return 'blob:preview'}static revokeObjectURL(){}})
 const error=vi.spyOn(console,'error').mockImplementation(()=>{})
 try{
 const first:ProductEntry={...entry,ref:{...ref,origin:'native_file',product_id:'first'},title:'first.md',media_type:'text/markdown',source_status:'completed',source:{file_name:'first.md'},capabilities:{read:true,select:true}}
 const second:ProductEntry={...first,ref:{...first.ref,product_id:'second',digest:'b'.repeat(64)},title:'second.md',source:{file_name:'second.md'}}
 const client={supportsProductSeries:true,supportsProductBlocks:true,readProductBlocks:vi.fn(),productIndex:vi.fn().mockResolvedValue({products:[first,second],hasMore:false,nextCursor:null}),resolveProduct:vi.fn(async ref=>({entry:ref.product_id==='first'?first:second,bytes:new TextEncoder().encode(`# ${ref.product_id}\n\n正文。`),projection:null,record:null})),discoverProductSeries:vi.fn().mockResolvedValue(null),productSources:vi.fn().mockResolvedValue([]),commandProductSeries:vi.fn(),compareProducts:vi.fn(),seriesMembers:vi.fn()}
 const props={client,threadId:'thr_one',revision:1,onReference:vi.fn()}
 const view=render(<ThreadProductsWorkspace {...props} requested={{ref:first.ref,nonce:1}}/>)
 await screen.findByRole('heading',{name:'first'})
 for(let i=2;i<6;i++){
  const current=i%2?first:second
  view.rerender(<ThreadProductsWorkspace {...props} requested={{ref:current.ref,nonce:i}}/>)
  await screen.findByRole('heading',{name:current.ref.product_id})
  fireEvent.click(screen.getByRole('button',{name:/版本与来源/}))
  expect(screen.getAllByRole('region',{name:'制品对照与采用'})).toHaveLength(1)
  fireEvent.click(screen.getByRole('tab',{name:/局部引用/}))
  expect(screen.getAllByText('选择段落引用')).toHaveLength(1)
 }
 expect(error.mock.calls.filter(call=>String(call[0]).includes('same key'))).toHaveLength(0)
 }finally{error.mockRestore()}
})
it('opens comparison in the existing preview and keeps explicit references available',async()=>{
 const file:ProductEntry={...entry,ref:{...ref,origin:'native_file'},title:'draft.md',media_type:'text/markdown',source_status:'completed',source:{file_name:'draft.md'},capabilities:{read:true,select:true}}
 const reference=vi.fn(),client={supportsProductSeries:true,productIndex:vi.fn().mockResolvedValue({products:[file],hasMore:false,nextCursor:null}),resolveProduct:vi.fn().mockResolvedValue({entry:file,bytes:null,projection:null,record:null}),discoverProductSeries:vi.fn().mockResolvedValue(null),productSources:vi.fn().mockResolvedValue([]),commandProductSeries:vi.fn(),compareProducts:vi.fn(),seriesMembers:vi.fn()}
 const view=render(<ThreadProductsWorkspace client={client} threadId="thr_one" revision={1} onReference={reference}/>)
 fireEvent.click(await screen.findByRole('button',{name:/版本与来源/}))
 expect(screen.getByRole('region',{name:'制品对照与采用'})).toBeTruthy()
 view.rerender(<ThreadProductsWorkspace client={client} threadId="thr_one" revision={2} onReference={reference}/>)
 await waitFor(()=>expect(client.productIndex).toHaveBeenCalledTimes(2))
 expect(screen.getAllByRole('region',{name:'制品对照与采用'})).toHaveLength(1)
 expect(screen.getByRole('button',{name:'以当前稿建立系列'}).parentElement?.className).toBe('product-comparison-actions')
 fireEvent.click(screen.getByRole('button',{name:'引用到下一轮'}))
 expect(reference).toHaveBeenCalledWith(file)
 expect(client.commandProductSeries).not.toHaveBeenCalled()
})
it('collapses the directory rail while keeping the unified document header in fullscreen',async()=>{
 const htmlFile:ProductEntry={...entry,ref:{...ref,origin:'native_file'},title:'report.html',media_type:'text/html',source:{file_name:'report.html'}}
 const client={productIndex:vi.fn().mockResolvedValue({products:[htmlFile],hasMore:false,nextCursor:null}),resolveProduct:vi.fn().mockResolvedValue({entry:htmlFile,bytes:new TextEncoder().encode('<p>ok</p>'),projection:null,record:null})}
 render(<ResourceFullscreenContext.Provider value={true}><ThreadProductsWorkspace client={client} threadId="thr_one" revision={1}/></ResourceFullscreenContext.Provider>)
 await waitFor(()=>expect(document.querySelector('.wb-rail')).toBeNull())
 expect(await screen.findByRole('button',{name:/版本与来源/})).toBeTruthy()
})
it('opens a running primary once and retains its version through incremental updates',async()=>{
 const first:ProductEntry={...entry,ref:{...ref,origin:'native_file',product_id:'report'},title:'草稿.md',media_type:'text/markdown',source_status:'running',source:{file_name:'草稿.md',presentation_role:'primary'}}
 const next={...first,source_status:'completed',ref:{...first.ref,digest:'b'.repeat(64)}}
 const ready=vi.fn(),client={productIndex:vi.fn().mockResolvedValue({products:[first],hasMore:false,nextCursor:null}),resolveProduct:vi.fn(async(ref)=>({entry:ref.digest===first.ref.digest?first:next,bytes:null,projection:null,record:null}))}
 const props={client,threadId:'thr_one',workId:'work_current',primaryAttemptId:'attempt_one',onPrimaryReady:ready}
 const rendered=render(<ThreadProductsWorkspace {...props} revision={1}/>)
 await waitFor(()=>expect(ready).toHaveBeenCalledTimes(1))
 expect((await screen.findAllByText('交付候选')).length).toBeGreaterThan(0)
 client.productIndex.mockResolvedValue({products:[next],hasMore:false,nextCursor:null})
 rendered.rerender(<ThreadProductsWorkspace {...props} revision={2}/>)
 await waitFor(()=>expect(client.productIndex).toHaveBeenCalledTimes(2))
 expect(ready).toHaveBeenCalledTimes(1)
 expect(client.resolveProduct.mock.calls.some(([ref])=>ref.digest===next.ref.digest)).toBe(false)
 expect(screen.queryByText(/生成中/)).toBeNull()
})
const ref=parseProductRef({schema:'capstone-product-ref/1',thread_id:'thr_one',product_id:'record_one',origin:'process_record',scope:'instruction',event_seq:8,revision:null,digest:'a'.repeat(64),work_id:'work_current',attempt_id:'attempt_one',producer_attempt_id:null})
const entry:ProductEntry={ref,title:'原分析未完成',media_type:null,byte_size:null,source_status:'failed',created_at:'2026-10-17T00:00:00Z',download_url:null,source:{instruction:'原分析未完成',attempt_id:'attempt_one',status:'failed',failure_code:'data_missing'},dependencies:[],presentation:{kind:'process_record'},capabilities:{read:true,select:false},selection_unavailable_reason:'record_only',historical_only:true}
it('follows new usable running files without a manifest and ignores same-byte terminal recapture',async()=>{
 const file:ProductEntry={...entry,ref:{...ref,origin:'native_file',product_id:'table'},title:'table.csv',media_type:'text/csv',byte_size:12,source_status:'running',source:{file_name:'table.csv'}}
 const report:ProductEntry={...file,ref:{...file.ref,product_id:'report',digest:'b'.repeat(64)},title:'report.pptx',media_type:'application/vnd.openxmlformats-officedocument.presentationml.presentation',source_status:'running',source:{file_name:'report.pptx',host_artifact_id:`file-${'1'.repeat(16)}-${'b'.repeat(64)}`}}
 const ready=vi.fn(),client={productIndex:vi.fn().mockResolvedValue({products:[file],hasMore:false,nextCursor:null}),resolveProduct:vi.fn(async(ref)=>({entry:ref.product_id==='table'?file:report,bytes:null,projection:null,record:null}))}
 const props={client,threadId:'thr_one',workId:'work_current',primaryAttemptId:'attempt_one',onPrimaryReady:ready}
 const rendered=render(<ThreadProductsWorkspace {...props} runningAttemptId="attempt_one" revision={1}/>)
 await waitFor(()=>expect(ready).toHaveBeenCalledWith(file))
 expect(await screen.findByRole('heading',{name:'table.csv'})).toBeTruthy()
 expect(ready.mock.calls[0][0].source.presentation_role).toBeUndefined()
 client.productIndex.mockResolvedValue({products:[report,file],hasMore:false,nextCursor:null})
 rendered.rerender(<ThreadProductsWorkspace {...props} runningAttemptId="attempt_one" revision={2}/>)
 await waitFor(()=>expect(client.productIndex).toHaveBeenCalledTimes(2))
 await waitFor(()=>expect(ready).toHaveBeenCalledTimes(2));expect(await screen.findByRole('heading',{name:'report.pptx'})).toBeTruthy()
 const terminal={...report,ref:{...report.ref,product_id:'terminal-public-id'},source_status:'completed',source:{...report.source,presentation_role:'primary'}}
 client.productIndex.mockResolvedValue({products:[terminal,file],hasMore:false,nextCursor:null})
 rendered.rerender(<ThreadProductsWorkspace {...props} revision={3}/>)
 await waitFor(()=>expect(client.productIndex).toHaveBeenCalledTimes(3));expect(ready).toHaveBeenCalledTimes(2)
 expect(client.resolveProduct.mock.calls.some(([ref])=>ref.product_id==='terminal-public-id')).toBe(false)
 fireEvent.click(screen.getByRole('button',{name:'查看：table.csv'}))
 expect(await screen.findByRole('heading',{name:'table.csv'})).toBeTruthy()
})
it.each(['data.json','analysis.py','settings.yaml','run.log','notes.txt','book.xlsx','report.docx'])('does not automatically promote unsupported or non-reader file %s',async name=>{
 const file:ProductEntry={...entry,ref:{...ref,origin:'native_file'},title:name,media_type:'text/plain',byte_size:12,source_status:'running',source:{file_name:name}}
 const ready=vi.fn(),client={productIndex:vi.fn().mockResolvedValue({products:[file],hasMore:false,nextCursor:null}),resolveProduct:vi.fn().mockResolvedValue({entry:file,bytes:null,projection:null,record:null})}
 render(<ThreadProductsWorkspace client={client} threadId="thr_one" workId="work_current" revision={1} primaryAttemptId="attempt_one" runningAttemptId="attempt_one" onPrimaryReady={ready}/>)
 await waitFor(()=>expect(client.productIndex).toHaveBeenCalledTimes(1));expect(ready).not.toHaveBeenCalled()
})
it('preserves an explicit history selection until the next running instruction resets follow scope',async()=>{
 const file:ProductEntry={...entry,ref:{...ref,origin:'native_file',product_id:'table'},title:'table.csv',media_type:'text/csv',byte_size:12,source_status:'running',source:{file_name:'table.csv'}}
 const report:ProductEntry={...file,ref:{...file.ref,product_id:'report'},title:'report.html',media_type:'text/html',source:{file_name:'report.html'}}
 const next:ProductEntry={...report,ref:{...report.ref,attempt_id:'attempt_two',product_id:'next'},title:'next.html',source:{file_name:'next.html'}}
 const history={...file,ref:{...file.ref,attempt_id:'attempt_old',product_id:'history'},title:'history.csv',source:{file_name:'history.csv'}}
 const ready=vi.fn(),client={productIndex:vi.fn().mockResolvedValue({products:[file,history],hasMore:false,nextCursor:null}),resolveProduct:vi.fn(async(ref)=>({entry:ref.product_id==='history'?history:ref.product_id==='table'?file:ref.product_id==='next'?next:report,bytes:null,projection:null,record:null}))}
 const props={client,threadId:'thr_one',workId:'work_current',onPrimaryReady:ready}
 const rendered=render(<ThreadProductsWorkspace {...props} primaryAttemptId="attempt_one" runningAttemptId="attempt_one" revision={1}/>)
 await screen.findByRole('heading',{name:'table.csv'})
 fireEvent.click(screen.getByRole('button',{name:'查看：history.csv'}))
 await screen.findByRole('heading',{name:'history.csv'})
 client.productIndex.mockResolvedValue({products:[report,file],hasMore:false,nextCursor:null})
 rendered.rerender(<ThreadProductsWorkspace {...props} primaryAttemptId="attempt_one" runningAttemptId="attempt_one" revision={2}/>)
 await waitFor(()=>expect(client.productIndex).toHaveBeenCalledTimes(2));expect(ready).toHaveBeenCalledTimes(1)
 expect(screen.getByRole('heading',{name:'history.csv'})).toBeTruthy()
 client.productIndex.mockResolvedValue({products:[next,report,file],hasMore:false,nextCursor:null})
 rendered.rerender(<ThreadProductsWorkspace {...props} primaryAttemptId="attempt_two" runningAttemptId="attempt_two" revision={3}/>)
 await screen.findByRole('heading',{name:'next.html'});expect(ready).toHaveBeenCalledTimes(2)
})
it('keeps following current-instruction clicks and consumed current requests through a PPT and new digest',async()=>{
 const file:ProductEntry={...entry,ref:{...ref,origin:'native_file',product_id:'table'},title:'table.csv',media_type:'text/csv',byte_size:12,source_status:'running',source:{file_name:'table.csv'}}
 const report:ProductEntry={...file,ref:{...file.ref,product_id:'report',digest:'b'.repeat(64)},title:'report.pptx',media_type:'application/vnd.openxmlformats-officedocument.presentationml.presentation',source:{file_name:'report.pptx'}}
 const next={...report,ref:{...report.ref,digest:'c'.repeat(64)}}
 const ready=vi.fn(),client={productIndex:vi.fn().mockResolvedValue({products:[file],hasMore:false,nextCursor:null}),resolveProduct:vi.fn(async(ref)=>({entry:ref.digest===next.ref.digest?next:ref.product_id==='table'?file:report,bytes:null,projection:null,record:null}))}
 const props={client,threadId:'thr_one',workId:'work_current',primaryAttemptId:'attempt_one',runningAttemptId:'attempt_one',onPrimaryReady:ready}
 const rendered=render(<ThreadProductsWorkspace {...props} revision={1}/>)
 await screen.findByRole('heading',{name:'table.csv'});fireEvent.click(screen.getByRole('button',{name:'查看：table.csv'}))
 rendered.rerender(<ThreadProductsWorkspace {...props} requested={{ref:file.ref,nonce:1}} revision={2}/>)
 await waitFor(()=>expect(client.productIndex).toHaveBeenCalledTimes(2))
 client.productIndex.mockResolvedValue({products:[report,file],hasMore:false,nextCursor:null})
 rendered.rerender(<ThreadProductsWorkspace {...props} requested={{ref:file.ref,nonce:1}} revision={3}/>)
 await screen.findByRole('heading',{name:'report.pptx'})
 client.productIndex.mockResolvedValue({products:[next,file],hasMore:false,nextCursor:null})
 rendered.rerender(<ThreadProductsWorkspace {...props} requested={{ref:file.ref,nonce:1}} revision={4}/>)
 await waitFor(()=>expect(client.resolveProduct.mock.calls.some(([ref])=>ref.digest===next.ref.digest)).toBe(true))
 expect(ready).toHaveBeenCalledTimes(3)
})
it('does not take over an explicit manual graph view when a new current report arrives',async()=>{
 const file:ProductEntry={...entry,ref:{...ref,origin:'native_file',product_id:'table'},title:'table.csv',media_type:'text/csv',byte_size:12,source_status:'running',source:{file_name:'table.csv'}}
 const report={...file,ref:{...file.ref,product_id:'report'},title:'report.html',media_type:'text/html',source:{file_name:'report.html'}}
 const ready=vi.fn(),client={productIndex:vi.fn().mockResolvedValue({products:[file],hasMore:false,nextCursor:null}),resolveProduct:vi.fn().mockResolvedValue({entry:file,bytes:null,projection:null,record:null})}
 const props={client,threadId:'thr_one',workId:'work_current',primaryAttemptId:'attempt_one',runningAttemptId:'attempt_one',onPrimaryReady:ready}
 const rendered=render(<ThreadProductsWorkspace {...props} revision={1}/>)
 await screen.findByRole('heading',{name:'table.csv'})
 client.productIndex.mockResolvedValue({products:[report,file],hasMore:false,nextCursor:null})
 rendered.rerender(<ThreadProductsWorkspace {...props} followAvailable={false} revision={2}/>)
 await waitFor(()=>expect(client.productIndex).toHaveBeenCalledTimes(2));expect(ready).toHaveBeenCalledTimes(1)
 expect(screen.getByRole('heading',{name:'table.csv'})).toBeTruthy()
})
it.each(['past-attempt','past-work','not-running','unknown-size','over-limit'])('requires exact active identity and bounded size for fallback: %s',async kind=>{
 const file:ProductEntry={...entry,ref:{...ref,origin:'native_file',...(kind==='past-attempt'?{attempt_id:'past'}:{}),...(kind==='past-work'?{work_id:'past'}:{})},title:'table.csv',media_type:'text/csv',byte_size:kind==='unknown-size'?null:kind==='over-limit'?applicationCapacity('preview_bytes')+1:12,source_status:'running',source:{file_name:'table.csv'}}
 const ready=vi.fn(),client={productIndex:vi.fn().mockResolvedValue({products:[file],hasMore:false,nextCursor:null}),resolveProduct:vi.fn().mockResolvedValue({entry:file,bytes:null,projection:null,record:null})}
 render(<ThreadProductsWorkspace client={client} threadId="thr_one" workId="work_current" revision={1} primaryAttemptId="attempt_one" runningAttemptId={kind==='not-running'?undefined:'attempt_one'} onPrimaryReady={ready}/>)
 await waitFor(()=>expect(client.productIndex).toHaveBeenCalledTimes(1));expect(ready).not.toHaveBeenCalled()
})
it('finds the current completed primary report beyond process pages and exposes its real files',async()=>{
  const report={...entry,ref:{...ref,origin:'native_file' as const,attempt_id:'attempt_current',product_id:'report'},title:'报告.html',media_type:'text/html',byte_size:10,source_status:'completed',source:{file_name:'报告.html',presentation_role:'primary'}}
  const metrics={...report,ref:{...report.ref,product_id:'metrics'},title:'指标.csv',media_type:'text/csv',source:{file_name:'指标.csv',presentation_role:'primary'}}
  const old={...report,ref:{...report.ref,attempt_id:'attempt_old',product_id:'old'},title:'旧报告.html'}
  const ready=vi.fn(),client={productIndex:vi.fn().mockResolvedValueOnce({products:[old,entry],hasMore:true,nextCursor:'next'}).mockResolvedValue({products:[metrics,report],hasMore:false,nextCursor:null}),resolveProduct:vi.fn().mockResolvedValue({entry:report,bytes:null,projection:null,record:null})}
  render(<ThreadProductsWorkspace client={client} threadId="thr_one" workId="work_current" revision={99} primaryAttemptId="attempt_current" onPrimaryReady={ready}/>)
  await waitFor(()=>expect(ready).toHaveBeenCalledWith(report))
  expect(client.productIndex).toHaveBeenCalledWith('thr_one',{cursor:'next'},expect.any(AbortSignal))
  expect(await screen.findByRole('heading',{name:'报告.html'})).toBeTruthy()
  expect(screen.getByRole('button',{name:'查看：指标.csv'})).toBeTruthy()
})
it('keeps the manually opened directory visible while selecting successive products',async()=>{
  const first={...entry,ref:{...ref,origin:'native_file' as const},title:'报告一',source:{...entry.source,presentation_role:'primary'}}
  const second={...first,title:'报告二',ref:{...first.ref,product_id:'second'}}
  const client={productIndex:vi.fn().mockResolvedValue({products:[first,second],hasMore:false,nextCursor:null}),resolveProduct:vi.fn(async(ref)=>({entry:ref.product_id===second.ref.product_id?second:first,bytes:null,projection:null,record:{}}))}
  render(<ThreadProductsWorkspace client={client} threadId="thr_one" workId="work_current" revision={1}/>)
  await screen.findByRole('heading',{name:'报告一'})
  expect(document.querySelector('.wb-rail')).toBeTruthy()
  fireEvent.click(screen.getByRole('button',{name:'查看：报告二'}))
  await screen.findByRole('heading',{name:'报告二'})
  expect(document.querySelector('.wb-rail')).toBeTruthy()
  fireEvent.click(screen.getByRole('button',{name:'查看：报告一'}))
  await screen.findByRole('heading',{name:'报告一'})
  expect(document.querySelector('.wb-rail')).toBeTruthy()
})
it('does not replace a user-selected artifact when another primary completes',async()=>{
  const report={...entry,ref:{...ref,origin:'native_file' as const,attempt_id:'attempt_current',product_id:'report'},title:'报告.html',media_type:'text/html',byte_size:10,source_status:'completed',source:{file_name:'报告.html',presentation_role:'primary'}}
  const ready=vi.fn(),client={productIndex:vi.fn().mockResolvedValue({products:[entry],hasMore:false,nextCursor:null}),resolveProduct:vi.fn().mockResolvedValue({entry,bytes:null,projection:null,record:entry.source})}
  const view=render(<ThreadProductsWorkspace client={client} threadId="thr_one" workId="work_current" revision={1} onPrimaryReady={ready}/>)
  fireEvent.click(await screen.findByRole('button',{name:'查看：原分析未完成'}))
  await screen.findByRole('heading',{name:'原分析未完成'})
  client.productIndex.mockResolvedValue({products:[report,entry],hasMore:false,nextCursor:null})
  view.rerender(<ThreadProductsWorkspace client={client} threadId="thr_one" workId="work_current" revision={2} primaryAttemptId="attempt_current" onPrimaryReady={ready}/>)
  await waitFor(()=>expect(client.productIndex).toHaveBeenCalledTimes(2))
  expect(ready).not.toHaveBeenCalled()
  expect(screen.getByRole('heading',{name:'原分析未完成'})).toBeTruthy()
})
it('removes the previous download immediately while locating a newly requested version',async()=>{
  let serial=0
  vi.stubGlobal('URL',class extends URL{static createObjectURL=()=>`blob:version-${++serial}`;static revokeObjectURL=vi.fn()})
  const old={...entry,ref:{...ref,origin:'native_file' as const},title:'report.html',media_type:'text/html',download_url:'/api/v1/threads/thr_one/attempts/attempt_one/artifacts/old',source:{artifact_id:'old',file_name:'report.html',presentation_role:'primary'}}
  const next={...old,ref:{...old.ref,product_id:'file_two',attempt_id:'attempt_two',event_seq:9,digest:'b'.repeat(64)},download_url:'/api/v1/threads/thr_one/attempts/attempt_two/artifacts/new',source:{...old.source,artifact_id:'new'}}
  const client={productIndex:vi.fn().mockResolvedValue({products:[old],hasMore:false,nextCursor:null}),resolveProduct:vi.fn(async(ref)=>({entry:ref.product_id===next.ref.product_id?next:old,bytes:new TextEncoder().encode(ref.product_id),projection:null,record:null}))}
  const props={client,threadId:'thr_one',workId:'work_current',revision:8}
  const view=render(<ThreadProductsWorkspace {...props}/>)
  expect((await screen.findByRole('link',{name:'下载文件'})).getAttribute('href')).toBe('blob:version-1')
  let finish!:(value:unknown)=>void
  client.productIndex.mockImplementationOnce(()=>new Promise(resolve=>{finish=resolve}) as never)
  view.rerender(<ThreadProductsWorkspace {...props} requested={{origin:'native_file',attemptId:'attempt_two',artifactId:'new'}}/>)
  expect(screen.queryByRole('link',{name:'下载文件'})).toBeNull()
  await act(async()=>finish({products:[next,old],hasMore:false,nextCursor:null}))
  expect((await screen.findByRole('link',{name:'下载文件'})).getAttribute('href')).toBe('blob:version-2')
})
it.each([['report.html','text/html'],['chart.svg','image/svg+xml']])('uses the real source filename to preview generic-media product %s',async(fileName,media)=>{
  const create=vi.fn((_blob:Blob)=>`blob:product`),revoke=vi.fn()
  vi.stubGlobal('URL',class extends URL{static createObjectURL=create;static revokeObjectURL=revoke})
  const file={...entry,ref:{...ref,origin:'task_delivery' as const,scope:'task' as const,revision:1},title:'正式报告',media_type:'application/octet-stream',source:{file_name:fileName},source_status:'completed'}
  const client={productIndex:vi.fn().mockResolvedValue({products:[file],hasMore:false,nextCursor:null}),resolveProduct:vi.fn().mockResolvedValue({entry:file,bytes:new TextEncoder().encode('<h1>报告</h1>'),projection:null,record:null})}
  const view=render(<ThreadProductsWorkspace client={client} threadId="thr_one" workId="work_current" revision={8}/>)
  fireEvent.click(await screen.findByRole('button',{name:'查看：正式报告'}))
  await screen.findByRole('link',{name:'下载文件'})
  expect(screen.queryByText('当前执行链尚不能读取此文件格式。')).toBeNull()
  if(media==='text/html')expect(screen.getByTitle(`HTML 预览：${fileName}`).getAttribute('sandbox')).toBe('')
  else expect(screen.getByRole('img',{name:fileName}).getAttribute('src')).toBe('blob:product')
  expect(create.mock.calls[0][0].type).toBe(media)
  view.unmount()
  expect(revoke).toHaveBeenCalledWith('blob:product')
})
it('browses the conversation without a work-scope selector and keeps failed records visible',async()=>{
  const client={productIndex:vi.fn().mockResolvedValue({products:[entry],hasMore:false,nextCursor:null}),resolveProduct:vi.fn().mockResolvedValue({entry,bytes:null,projection:null,record:entry.source})}
  render(<ThreadProductsWorkspace client={client} threadId="thr_one" workId="work_current" revision={8} onReference={vi.fn()}/>)
  fireEvent.click(await screen.findByRole('button',{name:'查看：原分析未完成'}))
  await screen.findByText('此项是执行记录，没有文件内容。')
  expect(client.productIndex.mock.calls[0][1]).toEqual({})
  expect(screen.queryByRole('link',{name:'下载文件'})).toBeNull()
  expect(screen.queryByRole('button',{name:'引用到下一轮'})).toBeNull()
  expect(screen.queryByRole('combobox',{name:'产物范围'})).toBeNull()
})
it('references the exact version and does not replace the selected reading view on a directory refresh',async()=>{
  const file={...entry,ref:{...ref,product_id:'result_one',origin:'domain_result' as const},title:'电网校核',media_type:'application/json',byte_size:20,source_status:'partial',capabilities:{read:true as const,select:true},selection_unavailable_reason:null,presentation:{kind:'domain_result' as const}}
  const referenced=vi.fn(),client={productIndex:vi.fn().mockResolvedValue({products:[file],hasMore:false,nextCursor:null}),resolveProduct:vi.fn().mockResolvedValue({entry:file,bytes:null,projection:null,record:null})}
  const view=render(<ThreadProductsWorkspace client={client} threadId="thr_one" workId="work_current" revision={8} onReference={referenced}/>)
  fireEvent.click(await screen.findByRole('button',{name:'查看：电网校核'}))
  fireEvent.click(await screen.findByRole('button',{name:'引用到下一轮'}))
  expect(referenced).toHaveBeenCalledWith(file)
  view.rerender(<ThreadProductsWorkspace client={client} threadId="thr_one" workId="work_current" revision={9} onReference={referenced}/>)
  expect(screen.getByRole('heading',{name:'电网校核'})).toBeTruthy()
  expect(client.resolveProduct).toHaveBeenCalledTimes(1)
})
it('offers an excerpt only when the host permits it and makes the chosen bound explicit',async()=>{
  const large={...entry,title:'大文件.csv',capabilities:{read:true as const,select:false,select_excerpt:true},selection_unavailable_reason:'input_capacity'}
  const reference=vi.fn(),client={productIndex:vi.fn().mockResolvedValue({products:[large],hasMore:false,nextCursor:null}),resolveProduct:vi.fn().mockResolvedValue({entry:large,bytes:null,projection:null,record:null})}
  render(<ThreadProductsWorkspace client={client} threadId="thr_one" workId="work_current" revision={8} onReference={reference}/>)
  fireEvent.click(await screen.findByRole('button',{name:'查看：大文件.csv'}))
  fireEvent.click(await screen.findByRole('button',{name:`引用开头摘录（最多${Math.ceil(applicationCapacity('product_excerpt_bytes')/1024)}KiB）`}))
  expect(reference).toHaveBeenCalledWith(large,{max_bytes:applicationCapacity('product_excerpt_bytes')})
})
it('ignores an old Thread resolution that finishes after navigation',async()=>{
  let finish!:(value:unknown)=>void
  const read=vi.fn().mockImplementation(()=>new Promise(resolve=>{finish=resolve}))
  const client={productIndex:vi.fn().mockResolvedValue({products:[entry],hasMore:false,nextCursor:null}),resolveProduct:read}
  const view=render(<ThreadProductsWorkspace client={client as never} threadId="thr_one" workId="work_current" revision={8}/>)
  fireEvent.click(await screen.findByRole('button',{name:'查看：原分析未完成'}))
  await waitFor(()=>expect(finish).toBeDefined())
  view.rerender(<ThreadProductsWorkspace client={client as never} threadId="thr_two" workId="work_new" revision={0}/>)
  await act(async()=>finish({entry,bytes:null,projection:null,record:entry.source}))
  expect(screen.queryByRole('heading',{name:'原分析未完成'})).toBeNull()
})
it('filters by instruction ownership and clears an unrelated preview when the scope changes',async()=>{
 const own={...entry,ref:{...ref,origin:'native_file' as const},source:{...entry.source,presentation_role:'primary'}}
 const other={...own,ref:{...own.ref,product_id:'other',attempt_id:'attempt_two'},title:'另一指令记录'}
 const client={productIndex:vi.fn().mockResolvedValue({products:[own,other],hasMore:false,nextCursor:null}),resolveProduct:vi.fn(async(r)=>({entry:r.attempt_id==='attempt_one'?own:other,bytes:null,projection:null,record:null}))}
 const clear=vi.fn(),props={client,threadId:'thr_one',revision:1,onClearInstructionScope:clear}
 const view=render(<ThreadProductsWorkspace {...props} instructionScope={{attemptId:'attempt_one',number:8,text:'生成报告'}}/>)
 await waitFor(()=>expect(client.productIndex).toHaveBeenCalled())
 await screen.findByText('指令 08')
 expect(view.container.querySelector('.wb-rail')?.textContent).toContain('原分析未完成')
 expect(view.container.querySelector('.wb-rail')?.textContent).not.toContain('另一指令记录')
 fireEvent.click(screen.getByRole('button',{name:'全部制品'}));expect(clear).toHaveBeenCalledOnce()
 view.rerender(<ThreadProductsWorkspace {...props} instructionScope={{attemptId:'empty',number:9,text:'无输出'}}/>)
 await screen.findByText('指令 09暂无生成制品。')
 expect(screen.queryByRole('article',{name:'制品预览'})).toBeNull()
 view.rerender(<ThreadProductsWorkspace {...props}/>)
 await waitFor(()=>expect(view.container.querySelector('.wb-rail')?.textContent).toContain('另一指令记录'))
})
it('keeps an active empty instruction visibly scoped without showing other products',async()=>{
 const client={productIndex:vi.fn().mockResolvedValue({products:[entry],hasMore:false,nextCursor:null}),resolveProduct:vi.fn()}
 render(<ThreadProductsWorkspace client={client} threadId="thr_one" revision={1} runningAttemptId="active" instructionScope={{attemptId:'active',number:10,text:'正在生成报告'}}/>)
 await screen.findByText('正在执行，制品生成后将在这里显示。')
 expect(client.resolveProduct).not.toHaveBeenCalled()
})
it('opens the newest primary on scope changes, independent of directory order, and keeps manual choices',async()=>{
 const file=(id:string,role:string,time:string,attempt='attempt_one'):ProductEntry=>({...entry,ref:{...ref,origin:'native_file',product_id:id,attempt_id:attempt},title:id,created_at:time,source:{presentation_role:role}})
 const old=file('旧报告','primary','2026-11-01T09:00:00Z'),latest=file('最新报告','primary','2026-11-01T10:00:00Z')
 const script=file('更新的脚本','supporting','2026-11-01T12:00:00Z'),other=file('另一指令最新报告','primary','2026-11-01T11:00:00Z','attempt_two')
 const items=[script,old,other,latest]
 const client={productIndex:vi.fn().mockResolvedValue({products:items,hasMore:false,nextCursor:null}),resolveProduct:vi.fn(async(r)=>({entry:items.find(item=>item.ref.product_id===r.product_id)!,bytes:null,projection:null,record:null}))}
 const props={client,threadId:'thr_one',instructionScope:{attemptId:'attempt_one',number:1,text:'生成报告'}}
 const view=render(<ThreadProductsWorkspace {...props} revision={1}/>)
 await screen.findByRole('heading',{name:'最新报告'})
 fireEvent.click(screen.getByRole('button',{name:'查看：旧报告'}))
 await screen.findByRole('heading',{name:'旧报告'})
 view.rerender(<ThreadProductsWorkspace {...props} revision={2}/>)
 await waitFor(()=>expect(client.productIndex).toHaveBeenCalledTimes(2))
 expect(screen.getByRole('heading',{name:'旧报告'})).toBeTruthy()
 view.rerender(<ThreadProductsWorkspace {...props} instructionScope={undefined} revision={2}/>)
 await screen.findByRole('heading',{name:'另一指令最新报告'})
 view.rerender(<ThreadProductsWorkspace {...props} revision={2}/>)
 await screen.findByRole('heading',{name:'最新报告'})
})

it('adds selected result rows through the existing product workspace reference callback',async()=>{
 const domain={...entry,ref:{...ref,origin:'domain_result' as const},presentation:{kind:'domain_result' as const},source:{result_id:'result_one'}}
 const table={tableId:'lines',title:'线路',columns:[{columnId:'mw',label:'功率',unit:'MW'}],rows:[{rowId:'line_1',cells:{mw:0}}]}
 const projection={resultId:'result_one',status:'completed',source:{capabilityId:'test'},summary:[],tables:[table]}
 const selected={schema:'capstone-result-row-selection/1' as const,parent_ref:domain.ref,table_id:'lines',table_version:'b'.repeat(64),row_ids:['line_1'],column_ids:['mw'],digest:'c'.repeat(64)}
 const reference=vi.fn(),client={supportsResultRows:true,productIndex:vi.fn().mockResolvedValue({products:[domain],hasMore:false,nextCursor:null}),resolveProduct:vi.fn().mockResolvedValue({entry:domain,bytes:null,projection,record:null}),readResultRows:vi.fn().mockResolvedValue({table,tableVersion:selected.table_version,totalRows:1,offset:0,nextOffset:null}),prepareResultRows:vi.fn().mockResolvedValue(selected)}
 render(<ThreadProductsWorkspace client={client} threadId="thr_one" revision={1} onReference={reference}/>)
 await screen.findByLabelText('选择行 line_1')
 await waitFor(()=>expect((screen.getByLabelText('选择行 line_1') as HTMLInputElement).disabled).toBe(false))
 fireEvent.click(screen.getByLabelText('选择行 line_1'))
 fireEvent.click(screen.getByRole('button',{name:'引用所选行到下一轮'}))
 await waitFor(()=>expect(reference).toHaveBeenCalledWith(domain,undefined,undefined,selected))
})

it('opens an exact prior instruction row source after clearing the report presentation scope',async()=>{
 const source={...entry,ref:{...ref,origin:'domain_result' as const,product_id:'result_source',attempt_id:'attempt_old'},title:'原始线路结果',presentation:{kind:'domain_result' as const},source:{result_id:'result_old'}}
 const report:ProductEntry={...entry,ref:{...ref,origin:'native_file',product_id:'report_new',attempt_id:'attempt_new'},title:'局部分析报告',presentation:{kind:'native_file'},media_type:'text/markdown',source:{file_name:'report.md'}}
 const table={tableId:'lines',title:'线路',columns:[{columnId:'mw',label:'功率',unit:'MW'}],rows:[{rowId:'line_old',cells:{mw:0}}]}
 const projection={resultId:'result_old',status:'completed',source:{capabilityId:'test'},summary:[],tables:[table]} as unknown as import('./threadProtocol').ResultProjection
 const row={schema:'capstone-result-row-selection/1' as const,parent_ref:source.ref,table_id:'lines',table_version:'b'.repeat(64),row_ids:['line_old'],column_ids:['mw'],digest:'c'.repeat(64)}
 const client={supportsProductSeries:true,supportsResultRows:true,productIndex:vi.fn().mockResolvedValue({products:[report,source],hasMore:false,nextCursor:null}),resolveProduct:vi.fn(async ref=>({entry:ref.product_id==='result_source'?source:report,bytes:null,projection:ref.product_id==='result_source'?projection:null,record:null})),readResultRows:vi.fn().mockResolvedValue({table,tableVersion:row.table_version,totalRows:1,offset:0,nextOffset:null}),prepareResultRows:vi.fn(),discoverProductSeries:vi.fn().mockResolvedValue(null),productSources:vi.fn(async ref=>ref.product_id==='report_new'?[{ref:source.ref,purpose:'historical-context' as const,row_selection:row}]:[]),commandProductSeries:vi.fn(),compareProducts:vi.fn(),seriesMembers:vi.fn()}
 const clear=vi.fn(),primary=vi.fn(),base={client,threadId:'thr_one',revision:1,onReference:vi.fn(),primaryAttemptId:'attempt_new',onPrimaryReady:primary,onClearInstructionScope:clear}
 const scope={attemptId:'attempt_new',text:'局部分析',number:1}
 const view=render(<ThreadProductsWorkspace {...base} instructionScope={scope}/>)
 await screen.findByRole('heading',{name:'局部分析报告'})
 primary.mockClear()
 fireEvent.click(screen.getByRole('button',{name:/版本与来源/}))
 fireEvent.click(await screen.findByRole('button',{name:/查看来源 1/}))
 expect(clear).toHaveBeenCalledTimes(1)
 view.rerender(<ThreadProductsWorkspace {...base}/>)
 await screen.findByRole('heading',{name:'原始线路结果'})
 await waitFor(()=>expect((screen.getByLabelText('选择行 line_old') as HTMLInputElement).disabled).toBe(false))
 expect(screen.getByText(/版本 bbbbbbbb/)).toBeTruthy()
 expect(screen.queryByText('正在读取所选制品…')).toBeNull()
 expect(primary).not.toHaveBeenCalled()
 view.rerender(<ThreadProductsWorkspace {...base} revision={2}/>)
 await waitFor(()=>expect(client.productIndex.mock.calls.length).toBeGreaterThan(2))
 expect(screen.getByRole('heading',{name:'原始线路结果'})).toBeTruthy()
})
it('loads read sources for the host producer Attempt and refreshes with revision',async()=>{
 const file:ProductEntry={...entry,ref:{...ref,origin:'native_file',producer_attempt_id:'attempt_producer'}}
 const client={productIndex:vi.fn().mockResolvedValue({products:[file],hasMore:false,nextCursor:null}),resolveProduct:vi.fn().mockResolvedValue({entry:file,bytes:null,projection:null,record:null}),listResourceReads:vi.fn().mockResolvedValue({schema:'capstone-resource-read-page/1',items:[],next_cursor:null})}
 const view=render(<ThreadProductsWorkspace client={client} threadId="thr_one" revision={1}/> )
 await screen.findByRole('heading',{name:'原分析未完成'})
 fireEvent.click(screen.getByRole('button',{name:/版本与来源/}))
 fireEvent.click(screen.getByRole('tab',{name:/来源与依据/}))
 await waitFor(()=>expect(client.listResourceReads).toHaveBeenCalledWith('thr_one','attempt_producer',undefined,expect.any(AbortSignal)))
 view.rerender(<ThreadProductsWorkspace client={client} threadId="thr_one" revision={2}/> )
 await waitFor(()=>expect(client.listResourceReads).toHaveBeenCalledTimes(2))
})

it('filters products by search and category without resetting the active preview',async()=>{
 const doc:ProductEntry={...entry,ref:{...ref,origin:'native_file',product_id:'doc_1'},title:'summary.md',media_type:'text/markdown',source:{file_name:'summary.md',presentation_role:'primary'}}
 const tbl:ProductEntry={...doc,ref:{...doc.ref,product_id:'tbl_1',digest:'b'.repeat(64)},title:'flows.csv',media_type:'text/csv',source:{file_name:'flows.csv',presentation_role:'support'}}
 const client={productIndex:vi.fn().mockResolvedValue({products:[doc,tbl],hasMore:false,nextCursor:null}),resolveProduct:vi.fn().mockResolvedValue({entry:doc,bytes:new TextEncoder().encode('# Summary'),projection:null,record:null})}
 render(<ThreadProductsWorkspace client={client} threadId="thr_one" revision={1}/>)
 await screen.findByRole('heading',{name:'Summary'})
 fireEvent.change(screen.getByRole('searchbox',{name:'搜索制品'}),{target:{value:'flows'}})
 expect(document.querySelector('.wb-rail')?.textContent).not.toContain('summary.md')
 expect(document.querySelector('.wb-rail')?.textContent).toContain('flows.csv')
 expect(screen.getByRole('heading',{name:'Summary'})).toBeTruthy()
 fireEvent.change(screen.getByRole('searchbox',{name:'搜索制品'}),{target:{value:''}})
 fireEvent.click(screen.getByRole('button',{name:'表格'}))
 expect(document.querySelector('.wb-rail')?.textContent).toContain('flows.csv')
 expect(document.querySelector('.wb-rail')?.textContent).not.toContain('summary.md')
})

it('bundles multi-selected file products into a bounded ZIP download',async()=>{
 vi.stubGlobal('URL',class extends URL{static createObjectURL=()=>'blob:zip';static revokeObjectURL=vi.fn()})
 const doc:ProductEntry={...entry,ref:{...ref,origin:'native_file',product_id:'doc_zip'},title:'report.md',media_type:'text/markdown',byte_size:120,source_status:'completed',source:{file_name:'report.md',presentation_role:'primary'}}
 const bundleMock=vi.fn().mockResolvedValue({blob:new Blob([new Uint8Array([80,75,3,4])]),fileName:'products.zip'})
 const client={supportsProductBundle:true,downloadProductsBundle:bundleMock,productIndex:vi.fn().mockResolvedValue({products:[doc],hasMore:false,nextCursor:null}),resolveProduct:vi.fn().mockResolvedValue({entry:doc,bytes:new TextEncoder().encode('# Doc'),projection:null,record:null})}
 render(<ThreadProductsWorkspace client={client} threadId="thr_one" revision={1}/>)
 await screen.findByRole('heading',{name:'Doc'})
 fireEvent.click(screen.getByRole('button',{name:'多选打包'}))
 fireEvent.click(screen.getByLabelText('选择 report.md'))
 fireEvent.click(screen.getByRole('button',{name:'打包下载 (1)'}))
 await waitFor(()=>expect(bundleMock).toHaveBeenCalledWith('thr_one',[doc.ref],expect.any(String),expect.any(AbortSignal)))
})

it('closes the narrow picker popover automatically when a product is selected',async()=>{
 const first:ProductEntry={...entry,ref:{...ref,origin:'native_file',product_id:'p1'},title:'first.md',media_type:'text/markdown',source:{file_name:'first.md',presentation_role:'primary'}}
 const second:ProductEntry={...first,ref:{...first.ref,product_id:'p2',digest:'b'.repeat(64)},title:'second.md',source:{file_name:'second.md'}}
 const client={productIndex:vi.fn().mockResolvedValue({products:[first,second],hasMore:false,nextCursor:null}),resolveProduct:vi.fn(async r=>({entry:r.product_id==='p2'?second:first,bytes:null,projection:null,record:null}))}
 render(<ThreadProductsWorkspace client={client} threadId="thr_one" revision={1}/>)
 await screen.findByRole('heading',{name:'first.md'})
 const trigger=screen.getByRole('button',{name:/浏览制品/})
 fireEvent.click(trigger)
 expect(trigger.getAttribute('aria-expanded')).toBe('true')
 const candidates=screen.getAllByRole('button',{name:'查看：second.md'})
 fireEvent.click(candidates[0])
 expect(trigger.getAttribute('aria-expanded')).toBe('false')
})

it('opens inspector drawer and returns focus to toggle button on Escape',async()=>{
 const doc:ProductEntry={...entry,ref:{...ref,origin:'native_file',product_id:'doc_esc'},title:'esc.md',media_type:'text/markdown',source:{file_name:'esc.md',presentation_role:'primary'}}
 const client={supportsProductSeries:true,productIndex:vi.fn().mockResolvedValue({products:[doc],hasMore:false,nextCursor:null}),resolveProduct:vi.fn().mockResolvedValue({entry:doc,bytes:null,projection:null,record:null}),discoverProductSeries:vi.fn().mockResolvedValue(null),productSources:vi.fn().mockResolvedValue([]),commandProductSeries:vi.fn(),compareProducts:vi.fn(),seriesMembers:vi.fn()}
 render(<ThreadProductsWorkspace client={client} threadId="thr_one" revision={1}/>)
 const toggle=await screen.findByRole('button',{name:/版本与来源/})
 fireEvent.click(toggle)
 expect(screen.getByRole('complementary',{name:'制品检视与治理'})).toBeTruthy()
 fireEvent.keyDown(document,{key:'Escape'})
 expect(screen.queryByRole('complementary',{name:'制品检视与治理'})).toBeNull()
 expect(document.activeElement).toBe(toggle)
})

it('renders current primary lineage badge first and tucks historical versions into a collapsible section',async()=>{
 const v1:ProductEntry={
  ...entry,
  ref:{...ref,origin:'native_file',product_id:'rank_v1',event_seq:10,digest:'1'.repeat(64)},
  title:'station_ranking_v1.csv',
  media_type:'text/csv',
  byte_size:2048,
  source_status:'completed',
  created_at:'2026-12-23T10:00:00Z',
  source:{file_name:'station_ranking_v1.csv',artifact_id:'art_rank_v1',presentation_role:'primary'},
  lineage:{logical_key:'work_current:primary:table',version_ordinal:1,supersedes_product_id:null,is_current:false},
 }
 const v2:ProductEntry={
  ...entry,
  ref:{...ref,origin:'native_file',product_id:'rank_v2',attempt_id:'attempt_two',event_seq:20,digest:'2'.repeat(64)},
  title:'station_ranking_v2.csv',
  media_type:'text/csv',
  byte_size:2560,
  source_status:'completed',
  created_at:'2026-12-23T10:05:00Z',
  source:{file_name:'station_ranking_v2.csv',artifact_id:'art_rank_v2',presentation_role:'primary'},
  lineage:{logical_key:'work_current:primary:table',version_ordinal:2,supersedes_product_id:'rank_v1',is_current:true},
 }
 const client={
  productIndex:vi.fn().mockResolvedValue({products:[v1,v2],hasMore:false,nextCursor:null}),
  resolveProduct:vi.fn(async r=>({entry:r.product_id==='rank_v1'?v1:v2,bytes:new TextEncoder().encode('rank,station\n1,S1\n'),projection:null,record:null})),
 }
 render(<ThreadProductsWorkspace client={client} threadId="thr_one" workId="work_current" revision={1}/>)
 await screen.findByRole('heading',{name:'station_ranking_v2.csv'})
 const primarySection=screen.getByRole('region',{name:'主要制品'})
 expect(primarySection.textContent).toContain('station_ranking_v2.csv')
 expect(primarySection.textContent).toContain('v2 · 当前')
 expect(primarySection.textContent).not.toContain('v1 · 历史')
 expect(screen.queryByText('v1 · 历史')).toBeNull()
 const historyToggle=screen.getByText('历史版本 (1)')
 fireEvent.click(historyToggle)
 expect(await screen.findByText('v1 · 历史')).toBeTruthy()
 expect(screen.getByRole('button',{name:'查看：station_ranking_v1.csv'})).toBeTruthy()
})

it('auto-expands historical versions when search or scope yields only historical entries',async()=>{
 const v1:ProductEntry={
  ...entry,
  ref:{...ref,origin:'native_file',product_id:'rank_v1',attempt_id:'attempt_one',event_seq:10,digest:'1'.repeat(64)},
  title:'legacy_ranking_v1.csv',
  media_type:'text/csv',
  byte_size:2048,
  source_status:'completed',
  created_at:'2026-12-23T10:00:00Z',
  source:{file_name:'legacy_ranking_v1.csv',artifact_id:'art_rank_v1',presentation_role:'primary'},
  lineage:{logical_key:'work_current:primary:table',version_ordinal:1,supersedes_product_id:null,is_current:false},
 }
 const v2:ProductEntry={
  ...entry,
  ref:{...ref,origin:'native_file',product_id:'rank_v2',attempt_id:'attempt_two',event_seq:20,digest:'2'.repeat(64)},
  title:'final_ranking_v2.csv',
  media_type:'text/csv',
  byte_size:2560,
  source_status:'completed',
  created_at:'2026-12-23T10:05:00Z',
  source:{file_name:'final_ranking_v2.csv',artifact_id:'art_rank_v2',presentation_role:'primary'},
  lineage:{logical_key:'work_current:primary:table',version_ordinal:2,supersedes_product_id:'rank_v1',is_current:true},
 }
 const client={
  productIndex:vi.fn().mockResolvedValue({products:[v1,v2],hasMore:false,nextCursor:null}),
  resolveProduct:vi.fn(async r=>({entry:r.product_id==='rank_v1'?v1:v2,bytes:new TextEncoder().encode('rank,station\n1,S1\n'),projection:null,record:null})),
 }
 const view=render(<ThreadProductsWorkspace client={client} threadId="thr_one" workId="work_current" revision={1}/>)
 await screen.findByRole('heading',{name:'final_ranking_v2.csv'})
 expect(screen.queryByRole('button',{name:'查看：legacy_ranking_v1.csv'})).toBeNull()
 fireEvent.change(screen.getByRole('searchbox',{name:'搜索制品'}),{target:{value:'legacy'}})
 expect(await screen.findByRole('button',{name:'查看：legacy_ranking_v1.csv'})).toBeTruthy()
 fireEvent.click(screen.getByText('历史版本 (1)'))
 expect(screen.queryByRole('button',{name:'查看：legacy_ranking_v1.csv'})).toBeNull()
 fireEvent.change(screen.getByRole('searchbox',{name:'搜索制品'}),{target:{value:''}})
 view.rerender(<ThreadProductsWorkspace client={client} threadId="thr_one" workId="work_current" revision={1} instructionScope={{attemptId:'attempt_one',number:1,text:'首轮排序'}}/>)
 expect(await screen.findByRole('button',{name:'查看：legacy_ranking_v1.csv'})).toBeTruthy()
})

it.each(['running-first','completed-first'] as const)('collapses superseded running entries sharing attempt_id and artifact_id with a completed entry (%s)',async order=>{
 const runningEntry:ProductEntry={
  ...entry,
  ref:{...ref,origin:'native_file',product_id:'run_prod',event_seq:11,digest:'3'.repeat(64)},
  title:'ranking.csv',
  media_type:'text/csv',
  byte_size:1024,
  source_status:'running',
  created_at:'2026-12-23T10:00:00Z',
  source:{file_name:'ranking.csv',artifact_id:'art_shared_1'},
 }
 const completedEntry:ProductEntry={
  ...entry,
  ref:{...ref,origin:'native_file',product_id:'done_prod',event_seq:12,digest:'4'.repeat(64)},
  title:'ranking.csv',
  media_type:'text/csv',
  byte_size:2048,
  source_status:'completed',
  created_at:'2026-12-23T10:01:00Z',
  source:{file_name:'ranking.csv',artifact_id:'art_shared_1',presentation_role:'primary'},
  lineage:{logical_key:'work_current:primary:table',version_ordinal:1,supersedes_product_id:null,is_current:true},
 }
 const products=order==='running-first'?[runningEntry,completedEntry]:[completedEntry,runningEntry]
 const client={
  productIndex:vi.fn().mockResolvedValue({products,hasMore:false,nextCursor:null}),
  resolveProduct:vi.fn().mockResolvedValue({entry:completedEntry,bytes:new TextEncoder().encode('rank,station\n1,S1\n'),projection:null,record:null}),
 }
 render(<ThreadProductsWorkspace client={client} threadId="thr_one" workId="work_current" revision={1}/>)
 await screen.findByRole('heading',{name:'ranking.csv'})
 expect(screen.getAllByRole('button',{name:'查看：ranking.csv'})).toHaveLength(1)
 expect(screen.getByText('v1 · 当前')).toBeTruthy()
 expect(screen.queryByText('可用版本')).toBeNull()
})
