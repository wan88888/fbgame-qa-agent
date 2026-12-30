import { mkdtempSync, mkdirSync, writeFileSync, rmSync, copyFileSync } from 'node:fs'
import { pathToFileURL } from 'node:url'
import { tmpdir } from 'node:os'
import { join } from 'node:path'

export async function project(t) {
  const dir=mkdtempSync(join(tmpdir(),'qa-serial-'))
  t.after(()=>rmSync(dir,{recursive:true,force:true}))
  const script=join(dir,'scripts','tab_leases.mjs')
  mkdirSync(join(dir,'scripts'))
  copyFileSync(new URL('../../scripts/tab_leases.mjs',import.meta.url),script)
  const module=pathToFileURL(script).href
  const api=await import(module)
  const runs=['A','B','C'].map(id=>{
    const run=join(dir,'validation','V3.4.0',id,'task')
    mkdirSync(join(run,'Evidence'),{recursive:true})
    writeFileSync(join(run,'TestTask.md'),'fixture')
    return run
  })
  return {dir,module,runs,...api}
}

export const tab = {id:'demo-A',title:'Player | Facebook',url:'https://example.invalid/game?temporary=private'}

export function start(api, index=0, opts={}) {
  const lease=api.queueGame({run:api.runs[index],...opts})
  if (lease.poll().busy) throw Error('expected to own account')
  lease.bind(tab)
  return lease
}
