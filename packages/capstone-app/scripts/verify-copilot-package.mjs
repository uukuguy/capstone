import {execFileSync} from 'node:child_process'
import {cpSync, mkdtempSync, readFileSync, readdirSync, rmSync, writeFileSync} from 'node:fs'
import {tmpdir} from 'node:os'
import {join, resolve} from 'node:path'

const app = process.cwd()
const temp = mkdtempSync(join(tmpdir(), 'capstone-copilot-host-'))
const env = {...process.env}
// npm run injects the parent project's script policy into child npm commands.
delete env.npm_config_allow_scripts
const run = (command, args, cwd = temp) => execFileSync(command, args, {cwd, env, stdio:'inherit'})
try {
  run('npm', ['run','build:copilot'], app)
  // Two local fixture versions exercise installation and rollback mechanics.
  // They contain the same code and make no claim about previous releases.
  const archives = []
  for (const version of ['0.0.0-test-old','0.0.0-test-new']) {
    const packageDir = join(temp,version)
    cpSync(join(app,'dist-copilot'),packageDir,{recursive:true})
    const manifest = JSON.parse(readFileSync(join(packageDir,'package.json'),'utf8'))
    manifest.version = version
    writeFileSync(join(packageDir,'package.json'),JSON.stringify(manifest))
    run('npm', ['pack', packageDir, '--pack-destination', temp, '--ignore-scripts'])
    archives.push(join(temp,`capstone-copilot-${version}.tgz`))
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
      threadId: null, clientConfig: {workspace:'team-a', authMode:'account'}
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
  run(join(app,'node_modules/.bin/tsc'),['-p','tsconfig.json'])
  writeFileSync(join(temp,'index.html'),'<div id="root"></div><script type="module" src="/host.ts"></script>')
  run(join(app,'node_modules/.bin/vite'),['build'])
  const output = readdirSync(join(temp,'dist/assets'))
  if (!output.some(file=>file.endsWith('.css'))) throw new Error('Host build omitted Copilot CSS')
  writeFileSync(join(temp,'runtime.mjs'), `
    import assert from 'node:assert/strict'
    import {createElement} from 'react'
    import {renderToStaticMarkup} from 'react-dom/server'
    import {CapstoneCopilotClient,CapstoneCopilotPanel} from '@capstone/copilot'
    assert.match(renderToStaticMarkup(createElement(CapstoneCopilotPanel,{threadId:null})),/capstone-copilot/)
    const seen=[]
    const fetchImpl=async (_url,init)=>{
      const h=new Headers(init.headers)
      seen.push([h.get('Capstone-Workspace'),h.get('X-Capstone-CSRF'),init.credentials])
      return Response.json({items:[],has_more:false},{headers:{'Capstone-Workspace':'team-a'}})
    }
    const client=new CapstoneCopilotClient({workspace:'team-a',authMode:'account',fetchImpl})
    assert.deepEqual(await client.fetchProposals('thr_fixture'),{items:[]})
    assert.deepEqual(seen,[['team-a','1','include']])
  `)
  const sequence = [[0,'0.0.0-test-old'],[1,'0.0.0-test-new'],[0,'0.0.0-test-old']]
  for (const [step,[index,version]] of sequence.entries()) {
    if (step > 0) run('npm',['install','--prefer-offline','--ignore-scripts','--no-audit','--no-fund',archives[index]])
    const manifest=JSON.parse(readFileSync(join(temp,'node_modules/@capstone/copilot/package.json'),'utf8'))
    if (manifest.version !== version) throw new Error('Unexpected installed fixture version')
    run(process.execPath,['runtime.mjs'])
  }
  console.log('Copilot package host validation passed')
} finally {
  rmSync(temp,{recursive:true,force:true})
}
