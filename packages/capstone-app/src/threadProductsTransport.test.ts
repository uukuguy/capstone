import {afterEach,expect,it,vi} from 'vitest'
import {webcrypto} from 'node:crypto'
import {HttpThreadTransport} from './threadHttpTransport'
import {parseProductRef} from './threadProducts'
import {initializeApplicationCapacity} from './applicationCapacity'

afterEach(()=>{vi.unstubAllGlobals();initializeApplicationCapacity({})})
it('respects the configured paragraph page budget',async()=>{
  initializeApplicationCapacity({product_page_items:2})
  const ref=parseProductRef({schema:'capstone-product-ref/1',thread_id:'thr_one',product_id:'file_one',origin:'native_file',scope:'instruction',event_seq:1,revision:null,digest:'a'.repeat(64),work_id:null,attempt_id:null,producer_attempt_id:null})
  const fetcher=vi.fn<typeof fetch>()
    .mockResolvedValueOnce(Response.json({schema:'capstone-product-index-job/1',job_id:'job_one',state:'ready',parent_ref:ref}))
    .mockResolvedValueOnce(Response.json({schema:'capstone-product-block-page/1',job_id:'job_one',parent_ref:ref,index_ref:'b'.repeat(64),blocks:[],next_offset:null}))
  const transport=new HttpThreadTransport('https://host.example','private-token',fetcher)
  await transport.readProductBlocks(ref)
  expect(new URL(String(fetcher.mock.calls[1][0])).searchParams.get('limit')).toBe('2')
  expect(JSON.parse(String(fetcher.mock.calls[0][1]?.body))).toEqual({ref})
})
it('reads a scoped index and resolves an exact ref through authenticated transport with verified bytes',async()=>{
  vi.stubGlobal('crypto',webcrypto)
  const ref=parseProductRef({schema:'capstone-product-ref/1',thread_id:'thr_one',product_id:'file_one',origin:'native_file',scope:'instruction',event_seq:12,revision:null,digest:'2cf24dba5fb0a30e26e83b2ac5b9e29e1b161e5c1fa7425e73043362938b9824',work_id:null,attempt_id:'attempt_one',producer_attempt_id:'child_one'})
  const entry={ref,title:'analysis.txt',media_type:'text/plain',byte_size:5,source_status:'completed',created_at:'2026-10-17T00:00:00Z',download_url:null,source:{},dependencies:[],presentation:{kind:'native_file'},capabilities:{read:true,select:true},selection_unavailable_reason:null,historical_only:true}
  const metadata=()=>Response.json({schema:'capstone-product-metadata/1',entry})
  const fetcher=vi.fn<typeof fetch>().mockResolvedValueOnce(Response.json({schema:'capstone-product-index/1',thread_id:'thr_one',products:[entry],has_more:false,next_cursor:null})).mockResolvedValueOnce(metadata()).mockResolvedValueOnce(new Response('hello'))
  const transport=new HttpThreadTransport('https://host.example','private-token',fetcher)
  expect((await transport.readProductIndex('thr_one',{workId:null})).products[0].ref).toEqual(ref)
  expect(new URL(String(fetcher.mock.calls[0][0])).searchParams.get('work_id')).toBe('legacy')
  expect(new TextDecoder().decode((await transport.resolveProduct(ref)).bytes!)).toBe('hello')
  expect(JSON.parse(String(fetcher.mock.calls[1][1]?.body))).toEqual({ref})
  expect(new Headers(fetcher.mock.calls[1][1]?.headers).get('Authorization')).toBe('Bearer private-token')
  expect(String(fetcher.mock.calls[1][0])).not.toContain('private-token')
  expect(new Headers(fetcher.mock.calls[2][1]?.headers).get('Accept')).toBe('application/octet-stream')
  fetcher.mockResolvedValueOnce(metadata()).mockResolvedValueOnce(new Response('wrong'))
  await expect(transport.resolveProduct(ref)).rejects.toThrow(/校验/)
  fetcher.mockResolvedValueOnce(Response.json({schema:'capstone-product-metadata/1',entry}))
  expect((await transport.readProductMetadata(ref)).entry.title).toBe('analysis.txt')
  expect(new URL(String(fetcher.mock.calls.at(-1)?.[0])).searchParams.get('metadata_only')).toBe('true')
  fetcher.mockResolvedValueOnce(Response.json({schema:'capstone-product-metadata/1',entry:{...entry,ref:{...ref,event_seq:13}}}))
  await expect(transport.readProductMetadata(ref)).rejects.toThrow(/版本/)
})

it('binds prepared rows to requested parent table and row ids',async()=>{
 const parent=parseProductRef({schema:'capstone-product-ref/1',thread_id:'thr_one',product_id:'result_one',origin:'domain_result',scope:'instruction',event_seq:1,revision:null,digest:'a'.repeat(64),work_id:null,attempt_id:'att_one',producer_attempt_id:null})
 const selected={schema:'capstone-result-row-selection/1',parent_ref:parent,table_id:'lines',table_version:'b'.repeat(64),row_ids:['r1'],column_ids:['mw'],digest:'c'.repeat(64)}
 const fetcher=vi.fn<typeof fetch>().mockResolvedValueOnce(Response.json(selected)).mockResolvedValueOnce(Response.json({...selected,row_ids:['forged']}))
 const transport=new HttpThreadTransport('https://host.example','private-token',fetcher)
 expect((await transport.prepareResultRows(parent,'lines',['r1'],['mw'])).row_ids).toEqual(['r1'])
 expect(JSON.parse(String(fetcher.mock.calls[0][1]?.body))).toEqual({ref:parent,table_id:'lines',row_ids:['r1'],column_ids:['mw']})
 await expect(transport.prepareResultRows(parent,'lines',['r1'],['mw'])).rejects.toThrow()
})
it('checks prepared Unicode row identities in host code point order',async()=>{
 const parent=parseProductRef({schema:'capstone-product-ref/1',thread_id:'thr_one',product_id:'result_one',origin:'domain_result',scope:'instruction',event_seq:1,revision:null,digest:'a'.repeat(64),work_id:null,attempt_id:'att_one',producer_attempt_id:null})
 const row_ids=['\uE000','\u{10000}']
 const fetcher=vi.fn<typeof fetch>().mockResolvedValue(Response.json({schema:'capstone-result-row-selection/1',parent_ref:parent,table_id:'lines',table_version:'b'.repeat(64),row_ids,column_ids:['mw'],digest:'c'.repeat(64)}))
 const transport=new HttpThreadTransport('https://host.example','private-token',fetcher)
 expect((await transport.prepareResultRows(parent,'lines',[...row_ids].reverse(),['mw'])).row_ids).toEqual(row_ids)
})

it('posts bounded bundle request, extracts filename, and propagates HTTP errors', async () => {
 const sampleRef = parseProductRef({schema:'capstone-product-ref/1',thread_id:'thr_one',product_id:'file_one',origin:'native_file',scope:'instruction',event_seq:1,revision:null,digest:'a'.repeat(64),work_id:null,attempt_id:'att_one',producer_attempt_id:null})
 const fetcher = vi.fn<typeof fetch>()
   .mockResolvedValueOnce(new Response(new Uint8Array([80, 75, 3, 4]), {
     status: 200,
     headers: {
       'content-type': 'application/zip',
       'content-disposition': 'attachment; filename="report-bundle.zip"',
     },
   }))
   .mockResolvedValueOnce(Response.json({ detail: { code: 'bundle_size_exceeded' } }, { status: 422 }))
 const transport = new HttpThreadTransport('https://host.example', 'private-token', fetcher)
 const res = await transport.downloadProductsBundle('thr_one', [sampleRef], 'report-bundle')
 expect(fetcher).toHaveBeenCalledWith(
   'https://host.example/api/v1/threads/thr_one/products/bundle',
   expect.objectContaining({
     method: 'POST',
     body: JSON.stringify({ schema: 'capstone-product-bundle-request/1', refs: [sampleRef], bundle_name: 'report-bundle' }),
   }),
 )
 expect(res.fileName).toBe('report-bundle.zip')
 expect(res.blob.size).toBe(4)
 await expect(transport.downloadProductsBundle('thr_one', [sampleRef])).rejects.toThrow(/422/)
})
