import {applicationCapacity,exceedsCapacity,observeCapacity,rethrowDebugCapacity,CapacityError} from './applicationCapacity'
import {lazy,Suspense,useEffect,useRef,useState} from 'react'
import ReactMarkdown from 'react-markdown'
import remarkGfm from 'remark-gfm'
import {csvMarkdown} from './csvMarkdown'
import type {NativeArtifact,NativeArtifactPage} from './nativeArtifacts'
import {nativeArtifactSavedTime} from './nativeArtifacts'
import {instructionProductLabel,type InstructionProductScope} from './instructionProducts'
import './nativeArtifacts.css'
import PptxPreview from './PptxPreview'
import {docxMedia,officeDocumentMedia,openDocumentMedia} from './officeDocumentMedia'
import {codeLanguage} from './codeLanguage'
const CodePreview=lazy(()=>import('./CodePreview'))
const OfficeDocumentPreview=lazy(()=>import('./OfficeDocumentPreview'))
const XlsxPreview=lazy(()=>import('./XlsxPreview'))
import {useSessionViewState,useSessionObjectUrls,sessionObjectUrl} from './workspaceSessionCache'

type FileClient={
  nativeArtifacts:(threadId:string,attemptId:string,after?:number,signal?:AbortSignal)=>Promise<NativeArtifactPage>
  nativeArtifact:(artifact:NativeArtifact,signal?:AbortSignal)=>Promise<Uint8Array>
}
type Selection={threadId:string;attemptId:string;artifactId:string;requestKey:string}
type Preview={key:string;status:'loading'|'ready'|'error';url?:string;text?:string;textUnavailable?:boolean}
const fileKey=(file:NativeArtifact)=>`${file.thread_id}:${file.attempt_id}:${file.artifact_id}`
const statusNames:Record<string,string>={running:'可用版本',completed:'已完成',failed:'未完成',incomplete:'结束时未完成',cancelled:'已取消',interrupted:'已中断',blocked:'未执行'}
const tableMedia=(media:string)=>media==='text/csv'||media==='text/tab-separated-values'
export function nativeTextPreview(bytes:Uint8Array,media:string){
  const limit=applicationCapacity('preview_bytes')
  const partial=bytes.byteLength>limit
  if(!(media.startsWith('text/')||media==='application/json')||partial&&!tableMedia(media))return {}
  try{return {text:new TextDecoder('utf-8',{fatal:true}).decode(partial?bytes.subarray(0,Math.min(limit,256*1024)):bytes,{stream:partial})}}
  catch{return {textUnavailable:true}}
}
const xlsxMedia='application/vnd.openxmlformats-officedocument.spreadsheetml.sheet'

/** A filename fallback affects only the isolated preview, never the stored descriptor. */
export function nativePreviewMedia(name:string,media:string|null|undefined){
  const normalized=media?.split(';')[0].trim().toLowerCase()
  const extension=name.split('.').at(-1)?.toLowerCase()
  if(!normalized||['application/octet-stream','application/zip','application/x-zip-compressed'].includes(normalized)){
    if(extension==='docx')return docxMedia
    if(extension==='odt'||extension==='ods'||extension==='odp')return openDocumentMedia[extension]
    if(extension==='tsv')return 'text/tab-separated-values'
  }
  if(codeLanguage(name,normalized))return normalized?.startsWith('text/')||normalized==='application/json'?normalized:'text/plain'
  if(normalized&&normalized!=='application/octet-stream')return normalized
  if(/\.html?$/i.test(name))return 'text/html'
  if(/\.svg$/i.test(name))return 'image/svg+xml'
  if(/\.pptx$/i.test(name))return 'application/vnd.openxmlformats-officedocument.presentationml.presentation'
  if(/\.xlsx$/i.test(name))return xlsxMedia
  if(/\.pdf$/i.test(name))return 'application/pdf'
  if(/\.csv$/i.test(name))return 'text/csv'
  if(/\.(md|markdown)$/i.test(name))return 'text/markdown'
  if(/\.txt$/i.test(name))return 'text/plain'
  if(/\.(png|jpe?g|gif|webp|avif|bmp)$/i.test(name))return `image/${name.split('.').at(-1)!.toLowerCase().replace('jpg','jpeg')}`
  return normalized||'application/octet-stream'
}
const htmlPreviewPolicy='<meta http-equiv="Content-Security-Policy" content="default-src \'none\'; style-src \'unsafe-inline\'; img-src data: blob:; font-src data:; base-uri \'none\'; form-action \'none\'">'

export function htmlPreviewDocument(text:string) {
  const document=new DOMParser().parseFromString(text,'text/html')
  // srcDoc inherits the App base URL. Bind local links to the preview document
  // without giving the sandbox script or same-origin access.
  for(const link of document.querySelectorAll('a[href]')){
    const href=link.getAttribute('href')?.trim()
    if(href?.startsWith('#')){link.setAttribute('href',`about:srcdoc${href}`);link.removeAttribute('target')}
  }
  document.head.insertAdjacentHTML('afterbegin',htmlPreviewPolicy+'<style>html{scroll-behavior:smooth}@media(prefers-reduced-motion:reduce){html{scroll-behavior:auto}}</style>')
  // A narrow preview must not crush every column into one character. Size the
  // table to its text and scroll the extra width inside the document.
  for(const table of [...document.querySelectorAll('table')]){
    if(table.parentElement?.classList.contains('capstone-html-table-scroll'))continue
    const wrap=document.createElement('div')
    wrap.className='capstone-html-table-scroll'
    table.before(wrap)
    wrap.append(table)
  }
  document.head.insertAdjacentHTML('beforeend','<style>.capstone-html-table-scroll{max-width:100%;overflow-x:auto}.capstone-html-table-scroll table{width:max-content !important;min-width:100% !important;max-width:none !important;table-layout:auto !important}.capstone-html-table-scroll :is(th,td){white-space:nowrap !important;word-break:normal !important;overflow-wrap:normal !important}.capstone-html-table-scroll :is(th,td):is(:has(p),:has(br),:has(ul),:has(ol),:has(div)){white-space:normal !important;overflow-wrap:break-word !important;min-width:12em}</style>')
  return '<!doctype html>'+document.documentElement.outerHTML
}

export type ResolvedMarkdownImage =
  | { kind: 'allowed'; src: string }
  | { kind: 'blocked-external' }
  | { kind: 'unresolved' }

export function resolveMarkdownImageSrc(
  src: string | undefined,
  localImages?: Readonly<Record<string, string>>,
): ResolvedMarkdownImage {
  const trimmed = src?.trim()
  if (!trimmed) return { kind: 'unresolved' }
  if (/^(?:https?:|\/\/|javascript:|vbscript:|file:)/i.test(trimmed)) {
    return { kind: 'blocked-external' }
  }
  if (/^data:image\//i.test(trimmed)) {
    return { kind: 'allowed', src: trimmed }
  }
  if (!localImages) return { kind: 'unresolved' }
  const normalized = trimmed.replace(/^\.\//, '').replace(/^\/+/, '')
  const baseName = normalized.split('/').pop() || normalized
  const direct = localImages[trimmed] ?? localImages[normalized] ?? localImages[`./${normalized}`] ?? localImages[baseName]
  return direct ? { kind: 'allowed', src: direct } : { kind: 'unresolved' }
}

/** Shared rendering for authenticated, verified persisted file bytes. */
export function NativeFileContent({name,media,url,text,textUnavailable,previewSize,localImageUrls}:{name:string;media:string;url?:string;text?:string;textUnavailable?:boolean;previewSize?:number;localImageUrls?:Readonly<Record<string,string>>}) {
  if(previewSize!==undefined)observeCapacity(previewSize,'preview_bytes','artifact.preview')
  const oversized=previewSize!==undefined&&previewSize>applicationCapacity('preview_bytes')
  const csv=tableMedia(media)&&text!==undefined&&!textUnavailable?csvMarkdown(text,media==='text/tab-separated-values'?'\t':',',oversized):undefined;
  return <div className="native-artifact-preview">{oversized&&!csv?<p>此文件超过内置预览容量（{applicationCapacity('preview_bytes')} 字节），可下载完整文件。</p>:textUnavailable?<p>此文件无法按 UTF-8 文本预览，可下载后查看。</p>
    :media==='text/html'?<iframe title={`HTML 预览：${name}`} sandbox="" referrerPolicy="no-referrer" srcDoc={htmlPreviewDocument(text||'')}/>
    :media==='text/markdown'?<div className="capstone-chat-markdown"><ReactMarkdown remarkPlugins={[remarkGfm]} components={{img:({src,alt})=>{
      const resolved=resolveMarkdownImageSrc(src,localImageUrls)
      if(resolved.kind==='allowed')return <img src={resolved.src} alt={alt||''} loading="lazy"/>
      if(resolved.kind==='blocked-external')return <span data-blocked-external-image="true">{alt?`已拦截外部图片：${alt}`:'已拦截外部图片'}</span>
      return <span>{alt?`图片引用：${alt}`:'外部图片引用'}</span>
    },a:({href,children})=><a href={href} target="_blank" rel="noopener noreferrer">{children}</a>}}>{text||''}</ReactMarkdown></div>
    :csv?<><p>预览 {csv.records} 条记录 · {csv.columns} 列{csv.truncated?' · 下载可查看完整表格':''}</p>{csv.markdown&&<div className="capstone-chat-markdown capstone-chat-table-scroll native-csv-preview"><ReactMarkdown remarkPlugins={[remarkGfm]}>{csv.markdown}</ReactMarkdown></div>}</>
    :text!==undefined&&codeLanguage(name,media)?<Suspense fallback={<p>正在渲染代码…</p>}><CodePreview key={name} name={name} text={text}/></Suspense>
    :text!==undefined?<pre>{text}</pre>
    :media.startsWith('image/')?<img src={url} alt={name}/>
    // The browser PDF viewer is blocked by an iframe sandbox. Its source must
    // remain a local Blob built from authenticated, integrity-checked bytes.
    :media==='application/pdf'?(url?.startsWith('blob:')?<iframe src={url} title={`PDF 预览：${name}`} referrerPolicy="no-referrer"/>:<p>PDF 预览暂不可用，可下载后查看。</p>)
    :media==='application/vnd.openxmlformats-officedocument.presentationml.presentation'?<PptxPreview key={url} name={name} url={url}/>
    :officeDocumentMedia.has(media)?<Suspense fallback={<p role="status">正在读取文档…</p>}><OfficeDocumentPreview key={url} name={name} media={media} url={url}/></Suspense>
    :media===xlsxMedia?<Suspense fallback={<p role="status">正在读取工作簿…</p>}><XlsxPreview key={url} name={name} url={url}/></Suspense>
    :<p>此文件格式没有内置预览，可下载后查看。</p>}</div>
}

/** An authenticated reader supplies verified bytes. This view never executes or promotes files. */
export default function NativeArtifactsWorkspace({client,threadId,attemptIds,revision,requestedArtifact,attemptLabels,onAdopt,instructionScope,onClearInstructionScope}: {
  client:FileClient;threadId:string;attemptIds:readonly string[];revision:number
  requestedArtifact?:{attemptId:string;artifactId:string;nonce?:number}
  attemptLabels?:Readonly<Record<string,string>>
  onAdopt?:(artifact:NativeArtifact)=>void
  instructionScope?:InstructionProductScope;onClearInstructionScope?:()=>void
}) {
  const [directory,setDirectory]=useState<{thread:string;files:NativeArtifact[]}>({thread:threadId,files:[]})
  const [selection,setSelection]=useSessionViewState<Selection|undefined>('files.selection',undefined)
  const [preview,setPreview]=useState<Preview>()
  const [fatalError,setFatalError]=useState<CapacityError>()
  const [loading,setLoading]=useState(false)
  const [directoryError,setDirectoryError]=useState(false)
  const [reload,setReload]=useState(0)
  const [contentReload,setContentReload]=useState(0)
  const sessionUrls=useSessionObjectUrls()
  const [more,setMore]=useState<Record<string,number>>({})
  const requests=useRef<AbortController|undefined>(undefined)
  const generation=useRef(0)
  const cursor=useRef<Record<string,number>>({})
  const clientRef=useRef(client)
  clientRef.current=client
  const requestKey=JSON.stringify(requestedArtifact||null)
  const attemptsKey=JSON.stringify([...new Set([...attemptIds,...(requestedArtifact?[requestedArtifact.attemptId]:[])])])
  const files=directory.thread===threadId?directory.files.filter(file=>!instructionScope||file.attempt_id===instructionScope.attemptId):[]
  const target=selection?.threadId===threadId&&selection.requestKey===requestKey&&(!instructionScope||selection.attemptId===instructionScope.attemptId)?selection:requestedArtifact
  const chosen=target?files.find(file=>target.attemptId===file.attempt_id&&target.artifactId===file.artifact_id):files[0]
  const chosenKey=chosen?fileKey(chosen):undefined

  async function load(older=false) {
    if(fatalError)return
    requests.current?.abort()
    const controller=new AbortController()
    requests.current=controller
    const current=++generation.current
    const attempts=JSON.parse(attemptsKey) as string[]
    setLoading(true);setDirectoryError(false)
    const loaded:NativeArtifact[]=[]
    const remaining:Record<string,number>={}
    let failed=false
    // Keep host pressure bounded. Empty Attempt-record pages still advance the same cursor.
    for(const attempt of attempts){
      if(controller.signal.aborted)return
      if(older&&cursor.current[attempt]===undefined)continue
      let after=older?cursor.current[attempt]:0
      try{
        for(let pageNumber=0;pageNumber<applicationCapacity('artifact_initial_pages');pageNumber++){
          const page=await clientRef.current.nativeArtifacts(threadId,attempt,after,controller.signal)
          if(controller.signal.aborted||current!==generation.current)return
          loaded.push(...page.artifacts.filter(file=>file.thread_id===threadId&&file.attempt_id===attempt))
          if(page.hasMore)remaining[attempt]=page.nextAfter
          else delete remaining[attempt]
          const sought=requestedArtifact?.attemptId===attempt?requestedArtifact.artifactId:undefined
          if(!page.hasMore||(sought?page.artifacts.some(file=>file.artifact_id===sought):page.artifacts.length>0))break
          if(pageNumber+1===applicationCapacity('artifact_initial_pages'))observeCapacity(pageNumber+2,'artifact_initial_pages','artifact.initial-scan')
          after=page.nextAfter
        }
      }catch(error){if(error instanceof CapacityError&&error.fatal){setFatalError(error);return}rethrowDebugCapacity(error);if(controller.signal.aborted)return;failed=true;if(older&&cursor.current[attempt]!==undefined)remaining[attempt]=cursor.current[attempt]}
    }
    if(controller.signal.aborted||current!==generation.current)return
    setDirectory(previous=>({thread:threadId,files:[...new Map([...(previous.thread===threadId?previous.files:[]),...loaded].map(file=>[fileKey(file),file])).values()]}))
    cursor.current=remaining;setMore(remaining);setDirectoryError(failed);setLoading(false)
  }
  useEffect(()=>{
    cursor.current={};setMore({})
    void load()
    return()=>{generation.current++;requests.current?.abort()}
    // Directory updates do not reset the selected file or its reading position.
  },[threadId,attemptsKey,revision,reload,requestKey])
  useEffect(()=>{
    if(!chosen||!chosenKey)return
    if(sessionUrls&&preview?.key===chosenKey&&preview.status==='ready'&&sessionUrls.has(`native:${chosenKey}`)&&contentReload===0)return
    const controller=new AbortController()
    let live=true,objectUrl:string|undefined
    setPreview({key:chosenKey,status:'loading'})
    void clientRef.current.nativeArtifact(chosen,controller.signal).then(bytes=>{
      if(!live||controller.signal.aborted)return
      if(bytes.byteLength!==chosen.size_bytes||exceedsCapacity(bytes.byteLength,'artifact_file_bytes'))throw new Error('文件内容大小不一致')
      const media=nativePreviewMedia(chosen.file_name,chosen.media_type)
      observeCapacity(bytes.byteLength,'preview_bytes','artifact.preview')
      const {text,textUnavailable}=nativeTextPreview(bytes,media)
      objectUrl=sessionObjectUrl(sessionUrls,'native',chosenKey,bytes,media)
      setPreview({key:chosenKey,status:'ready',url:objectUrl,text,textUnavailable})
    }).catch(error=>{if(error instanceof CapacityError&&error.fatal){setFatalError(error);return}rethrowDebugCapacity(error);if(live&&!controller.signal.aborted)setPreview({key:chosenKey,status:'error'})})
    return()=>{live=false;controller.abort();if(objectUrl&&!sessionUrls)URL.revokeObjectURL(objectUrl)}
  },[chosenKey,chosen?.sha256,contentReload])
  const currentPreview=preview?.key===chosenKey?preview:undefined
  if(fatalError)return <p role="alert">{fatalError.message}</p>
  return <section className="native-artifacts-workspace" aria-label="指令文件">
    <header><h3>{instructionScope?`${instructionProductLabel(instructionScope)} · ${instructionScope.text}`:'指令文件'}</h3>{instructionScope&&<button type="button" onClick={onClearInstructionScope}>全部制品</button>}<p>执行中实际生成并保存的文件，保留各次执行的归属。</p></header>
    {files.length>0&&<ul className="native-artifact-list" aria-label="已保存文件">{files.map(file=><li key={fileKey(file)}><button type="button" aria-label={file.file_name} aria-pressed={fileKey(file)===chosenKey} title={attemptLabels?.[file.attempt_id]||file.file_name}
      onClick={()=>setSelection({threadId,attemptId:file.attempt_id,artifactId:file.artifact_id,requestKey})}><span>{file.file_name}</span><small><time dateTime={file.saved_at}>{nativeArtifactSavedTime(file)}</time></small><small>{statusNames[file.source_status]||'执行记录'} · {Math.ceil(file.size_bytes/1024)} KB</small>{attemptLabels?.[file.attempt_id]&&<small className="native-artifact-origin">{attemptLabels[file.attempt_id]}</small>}</button></li>)}</ul>}
    {!loading&&!files.length&&!directoryError&&<p>尚无已保存的指令文件。</p>}
    {directoryError&&<p role="alert">部分文件目录暂时无法读取，已加载文件仍可查看。</p>}
    {loading&&<p role="status">正在读取指令文件…</p>}
    {!loading&&target&&!chosen&&!directoryError&&<p role="status">所选文件尚未加载，可继续读取更多文件。</p>}
    {(Object.keys(more).length>0||directoryError)&&<button type="button" className="thread-control-button" disabled={loading} onClick={()=>directoryError?setReload(value=>value+1):void load(true)}>{directoryError?'重新读取目录':'更多文件'}</button>}
    {chosen&&<article className="native-artifact-view" aria-label={`文件预览：${chosen.file_name}`}>
      <header><div><h4>{chosen.file_name}</h4>{attemptLabels?.[chosen.attempt_id]&&<p>{attemptLabels[chosen.attempt_id]}</p>}</div>{currentPreview?.status==='ready'&&<div className="native-artifact-actions"><a href={currentPreview.url} download={chosen.file_name}>下载文件</a>{onAdopt&&<button type="button" className="thread-control-button" onClick={()=>onAdopt(chosen)}>作为任务交付</button>}</div>}</header>
      {(!currentPreview||currentPreview.status==='loading')&&<p role="status">正在读取已保存内容…</p>}
      {currentPreview?.status==='error'&&<div role="alert"><p>文件内容暂时无法读取。生成记录已保留，可重新读取。</p><button type="button" onClick={()=>setContentReload(value=>value+1)}>重新读取文件</button></div>}
      {currentPreview?.status==='ready'&&<NativeFileContent previewSize={chosen.size_bytes} name={chosen.file_name} media={nativePreviewMedia(chosen.file_name,chosen.media_type)} url={currentPreview.url} text={currentPreview.text} textUnavailable={currentPreview.textUnavailable}/>}
      <details><summary>文件信息</summary><dl><dt>所属执行</dt><dd>{chosen.attempt_id}</dd><dt>内容校验</dt><dd>{chosen.sha256}</dd><dt>文件大小</dt><dd>{chosen.size_bytes} bytes</dd></dl></details>
    </article>}
  </section>
}
