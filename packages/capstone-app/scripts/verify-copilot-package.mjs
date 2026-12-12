import {execFileSync} from 'node:child_process'
import {createHash} from 'node:crypto'
import {cpSync, mkdtempSync, readFileSync, readdirSync, rmSync, symlinkSync, writeFileSync} from 'node:fs'
import {tmpdir} from 'node:os'
import {join, resolve} from 'node:path'

const app = process.cwd()
const temp = mkdtempSync(join(tmpdir(), 'capstone-copilot-host-'))
const env = {...process.env}
// npm run injects the parent project's script policy into child npm commands.
delete env.npm_config_allow_scripts
const run = (command, args, cwd = temp) => execFileSync(command, args, {cwd, env, stdio:'inherit'})
const historicalRevision = '772e0c65615c99dc9085c19e56200d4fedc64915'
const repository = resolve(app,'../..')
function archiveHistory() {
  let gitArgs = []
  try {
    if (env.CAPSTONE_COPILOT_TEST_FORCE_FETCH === '1') throw new Error('Exercise the shallow clone fallback')
    execFileSync('git',['cat-file','-e',`${historicalRevision}^{commit}`],{cwd:repository,stdio:'ignore'})
  } catch {
    // A fork or shallow clone may omit the sample. Fetch the public commit
    // into an isolated temporary object database without credentials.
    const history = join(temp,'history.git')
    run('git',['init','--bare',history])
    const publicEnv = {...env}
    for (const key of Object.keys(publicEnv))
      if (key.startsWith('GIT_CONFIG_') || ['GIT_ASKPASS','SSH_ASKPASS','GH_TOKEN','GITHUB_TOKEN'].includes(key))
        delete publicEnv[key]
    Object.assign(publicEnv,{GIT_CONFIG_NOSYSTEM:'1',GIT_CONFIG_GLOBAL:'/dev/null',GIT_TERMINAL_PROMPT:'0'})
    execFileSync('git',['--git-dir',history,'-c','credential.helper=','-c','http.extraHeader=',
      'fetch','--no-tags','--depth=1','https://github.com/uukuguy/capstone.git',historicalRevision],
      {cwd:temp,env:publicEnv,stdio:'inherit'})
    gitArgs = ['--git-dir',history]
  }
  return execFileSync('git',[...gitArgs,'archive',historicalRevision,
    'packages/capstone-app/src','packages/capstone-app/tsconfig.json','configs/runtime/application-capacity.json'],
    {cwd:repository,maxBuffer:64*1024*1024})
}
try {
  run('npm', ['run','build:copilot'], app)
  // Rebuild a historical source snapshot with the same packaging contract.
  // The sample is not a previously published release.
  const archive = archiveHistory()
  execFileSync('tar',['-x','-C',temp],{input:archive})
  const historic = join(temp,'packages/capstone-app')
  symlinkSync(join(app,'node_modules'),join(historic,'node_modules'),'dir')
  for (const file of ['package.json','vite.copilot.config.ts','tsconfig.copilot.json','copilot-package.json','copilot-style.d.ts'])
    cpSync(join(app,file),join(historic,file))
  run('npm',['run','build:copilot'],historic)
  const digest = path => createHash('sha256').update(readFileSync(path)).digest('hex')
  const historicDigest=digest(join(historic,'dist-copilot/index.js'))
  const currentDigest=digest(join(app,'dist-copilot/index.js'))
  if (historicDigest===currentDigest)
    throw new Error('Historical and current package code unexpectedly match')
  console.log(`Historical ${historicalRevision} JS SHA-256 ${historicDigest}`)
  console.log(`Current JS SHA-256 ${currentDigest}`)
  const archives = []
  for (const [version,source] of [
    ['0.0.0-test-old',join(historic,'dist-copilot')],
    ['0.0.0-test-new',join(app,'dist-copilot')],
  ]) {
    const packageDir = join(temp,version)
    cpSync(source,packageDir,{recursive:true})
    const manifest = JSON.parse(readFileSync(join(packageDir,'package.json'),'utf8'))
    manifest.version = version
    writeFileSync(join(packageDir,'package.json'),JSON.stringify(manifest))
    run('npm', ['pack', packageDir, '--pack-destination', temp, '--ignore-scripts'])
    const artifact = join(temp,`capstone-copilot-${version}.tgz`)
    console.log(`Artifact ${version} SHA-256 ${digest(artifact)}`)
    archives.push(artifact)
  }
  writeFileSync(join(temp,'package.json'), JSON.stringify({name:'copilot-fixture-host',private:true,type:'module'}))
  run('npm',['install','--prefer-offline','--ignore-scripts','--no-audit','--no-fund',
    archives[0],'react@19.2.8','react-dom@19.2.8','@types/react@19.3.0','@types/react-dom@19.3.0'])
  writeFileSync(join(temp,'host.ts'), `
    import {createElement} from 'react'
    import {createRoot} from 'react-dom/client'
    import {CapstoneCopilotClient, CapstoneCopilotPanel, type CapstoneCopilotPanelProps}
      from '@capstone/copilot'
    import '@capstone/copilot/style.css'
    export const panel: CapstoneCopilotPanelProps = {
      threadId: null
    }
    const root = document.getElementById('root')
    if (!root) throw new Error('Host root missing')
    createRoot(root).render(createElement(CapstoneCopilotPanel,panel))
    export {CapstoneCopilotClient}
  `)
  writeFileSync(join(temp,'tsconfig.json'),JSON.stringify({compilerOptions:{
    strict:true, noEmit:true, target:'ES2022', module:'ESNext', moduleResolution:'Bundler',
    lib:['ES2022','DOM','DOM.Iterable'], skipLibCheck:false,
  },include:['host.ts']}))
  writeFileSync(join(temp,'index.html'),'<div id="root"></div><script type="module" src="/host.ts"></script>')
  writeFileSync(join(temp,'runtime.mjs'), `
    import assert from 'node:assert/strict'
    import {readFileSync,writeFileSync} from 'node:fs'
    import {createElement} from 'react'
    import {renderToStaticMarkup} from 'react-dom/server'
    import {CapstoneCopilotClient,CapstoneCopilotPanel} from '@capstone/copilot'
    assert.match(renderToStaticMarkup(createElement(CapstoneCopilotPanel,{threadId:null})),/capstone-copilot/)
    globalThis.window={location:{search:''}}
    const seen=[]
    const fetchImpl=async (_url,init)=>{
      const h=new Headers(init.headers)
      seen.push([h.get('Capstone-Workspace'),h.get('X-Capstone-CSRF'),init.credentials])
      return Response.json({items:[],has_more:false})
    }
    const client=new CapstoneCopilotClient({fetchImpl})
    assert.deepEqual(await client.fetchProposals('thr_fixture'),{items:[]})
    assert.deepEqual(seen,[[null,null,'omit']])
    let writes=0, reads=0, deniedReads=0
    const proposal={schema:'capstone-action-proposal/1',proposal_id:'prop_fixture',
      action_type:'review',title:'Review',payload:{},provenance_refs:[],
      requires_confirmation:true,status:'applied'}
    if(process.argv[2]==='0')writeFileSync('saved-receipt.json',JSON.stringify(proposal))
    else assert.deepEqual(JSON.parse(readFileSync('saved-receipt.json','utf8')),proposal)
    const recovered=new CapstoneCopilotClient({fetchImpl:async()=>
      Response.json({items:[JSON.parse(readFileSync('saved-receipt.json','utf8'))],has_more:false})})
    assert.equal((await recovered.fetchProposals('thr_fixture')).items[0].status,'applied')
    const accepted=new CapstoneCopilotClient({fetchImpl:async(url)=>{
      if(String(url).endsWith('/resolve')){writes++;throw new TypeError('response lost')}
      reads++
      return Response.json({items:[proposal],has_more:false})
    }})
    const denied=new CapstoneCopilotClient({fetchImpl:async(url)=>{
      if(String(url).endsWith('/resolve'))return Response.json({error:'denied'},{status:403})
      deniedReads++
      return Response.json({items:[proposal],has_more:false})
    }})
    assert.equal((await accepted.resolveProposal('thr_fixture','prop_fixture','applied')).status,'applied')
    assert.deepEqual([writes,reads],[1,1])
    await assert.rejects(denied.resolveProposal('thr_fixture','prop_fixture','applied'))
    assert.equal(deniedReads,0)
  `)
  const sequence = [[0,'0.0.0-test-old'],[1,'0.0.0-test-new'],[0,'0.0.0-test-old']]
  for (const [step,[index,version]] of sequence.entries()) {
    if (step > 0) run('npm',['install','--prefer-offline','--ignore-scripts','--no-audit','--no-fund',archives[index]])
    const manifest=JSON.parse(readFileSync(join(temp,'node_modules/@capstone/copilot/package.json'),'utf8'))
    if (manifest.version !== version) throw new Error('Unexpected installed fixture version')
    run(join(app,'node_modules/.bin/tsc'),['-p','tsconfig.json'])
    run(join(app,'node_modules/.bin/vite'),['build'])
    const output = readdirSync(join(temp,'dist/assets'))
    if (!output.some(file=>file.endsWith('.css'))) throw new Error('Host build omitted Copilot CSS')
    run(process.execPath,['runtime.mjs',String(step)])
  }
  console.log('Copilot package host validation passed')
} finally {
  rmSync(temp,{recursive:true,force:true})
}
