import test from 'node:test'
import assert from 'node:assert/strict'
import { spawn } from 'node:child_process'
import { once } from 'node:events'
import { mkdtempSync, mkdirSync, writeFileSync, rmSync, copyFileSync, symlinkSync } from 'node:fs'
import { pathToFileURL } from 'node:url'
import { tmpdir } from 'node:os'
import { join } from 'node:path'
import { register } from '../scripts/tab_leases.mjs'

function folder(t) {
  const dir=mkdtempSync(join(tmpdir(),'qa-tests-'))
  t.after(()=>rmSync(dir,{recursive:true,force:true}))
  return dir
}

function project(t) {
  const dir=folder(t)
  const script=join(dir,'scripts','tab_leases.mjs')
  mkdirSync(join(dir,'scripts'))
  copyFileSync(new URL('../scripts/tab_leases.mjs',import.meta.url),script)
  const module=pathToFileURL(script).href
  const ids=['A','B','C']
  for (const id of ids) {
    const run=join(dir,'validation','V2.3.0',id,'task')
    mkdirSync(join(run,'Evidence'),{recursive:true})
    writeFileSync(join(run,'TestTask.md'),'fixture')
    mkdirSync(join(dir,id))
  }
  return {dir,module,ids}
}

test('the project registry rejects aliases, ambiguous identities and incomplete runs',async t=>{
  const {dir,module}=project(t)
  const {register,version}=await import(module)
  assert.equal(version,'V2.3.0')
  const run=join(dir,'validation',version,'A','task')
  const alias=join(dir,'alias')
  symlinkSync(run,alias,process.platform==='win32' ? 'junction' : 'dir')
  const options={id:'tab1',run,title:'A',url:'demo-A'}
  const held=register(options)
  try {
    assert.throws(()=>register({...options,id:'tab2',run:alias}),/already bound/)
    assert.throws(()=>register({...options,run:join(dir,'validation',version,'B','task')}),/already bound/)
    assert.throws(()=>register({...options,run:dir}),/invalid run/)
    assert.throws(()=>register({...options,title:''}),/incomplete/)
    assert.throws(()=>register({...options,id:'  '}),/invalid tab/)
    assert.throws(()=>register({...options,clock:()=>1}),/invalid project clock/)
    held.enter(true)
    held.check()
  } finally {held.close({handoff:false})}
})

test('three separate processes compete, one foreground lease, FIFO handoff to both peers',async t=>{
  const {dir,module,ids}=project(t)
  const program=`
    import {register} from '${module}'
    const id=process.argv[1]
    const lease=register({id,run:process.argv[2],title:id,url:'demo-'+id})
    process.on('message',cmd=>{
      if(cmd==='stop'){ lease.close(); process.exit(0) }
      if(cmd==='release'){lease.leave(); process.send('released'); return}
      if(cmd==='retire'){lease.close();process.send('retired');return}
      if(cmd?.from){
        const result=lease.enter(true)
        process.send(result.busy?'busy':result.peer(cmd.from,cmd.from,'demo-'+cmd.from,cmd.opened))
        return
      }
      if(cmd==='check'){
        try { lease.check(); process.send(true) }
        catch(e) { if(e.message!=='expired operation') throw e; process.send(false) }
        return
      }
      if(cmd==='observe'){lease.touch();process.send('alive');return}
      const result=lease.enter(true)
      process.send(result.busy?{position:result.position}:result.count)
    })
    process.send('ready')`
  const jobs=ids.map(id=>spawn(process.execPath,['--input-type=module','-e',program,id,
    join(dir,'validation','V2.3.0',id,'task')],
    {env:{...process.env,TMPDIR:join(dir,id)},stdio:['ignore','ignore','inherit','ipc']}))
  t.after(()=>jobs.forEach(p=>{ if(p.exitCode===null)p.kill() }))
  const receive=p=>new Promise((resolve,reject)=>{
    function exit() { p.off('message',message); reject(Error('worker exited early')) }
    function message(value) { p.off('exit',exit); resolve(value) }
    p.once('exit',exit)
    p.once('message',message)
  })
  const command=(p,cmd)=>{const reply=receive(p); p.send(cmd); return reply}
  const all=cmd=>Promise.all(jobs.map(p=>command(p,cmd)))
  assert.deepEqual(await Promise.all(jobs.map(receive)),['ready','ready','ready'])
  assert.deepEqual(await all('observe'),['alive','alive','alive'])
  const race=await all('foreground')
  assert.equal(race.filter(x=>x===3).length,1)
  assert.deepEqual(race.filter(x=>x.position).map(x=>x.position).sort(),[1,2])
  // The holder returns to the tail while all three workers compete again.
  const order=[race.indexOf(3),race.findIndex(x=>x.position===1),race.findIndex(x=>x.position===2)]
  const wins=[0,0,0]
  for(let round=0;round<6;round++){
    const holder=order[0]
    wins[holder]++
    assert.deepEqual(await all('check'),jobs.map((_,i)=>i===holder))
    assert.deepEqual(await all('observe'),['alive','alive','alive'])
    await command(jobs[holder],'release')
    order.push(order.shift())
    const next=await all('foreground')
    // Each reply is a snapshot before or after the head has left the queue.
    // The winner is deterministic even though the other positions can shift by one.
    assert.equal(next[order[0]],3)
    for(const rank of [1,2]) assert.ok([rank,rank+1].includes(next[order[rank]].position))
  }
  assert.deepEqual(wins,[2,2,2])
  const [winner,firstIndex,secondIndex]=order

  const opened=Date.now()
  assert.equal(await command(jobs[winner],'retire'),'retired')
  const remaining=jobs.filter((_,i)=>i!==winner)
  const takeover=await Promise.all(remaining.map(p=>command(p,{from:'ABC'[winner],opened})))
  const first=jobs[firstIndex]
  const second=jobs[secondIndex]
  assert.equal(takeover[remaining.indexOf(first)],true)
  assert.equal(takeover[remaining.indexOf(second)],'busy')
  await command(first,'release')
  assert.equal(await command(second,{from:'ABC'[winner],opened}),true)
  await Promise.all(jobs.map(p=>{const exit=once(p,'exit');p.send('stop');return exit}))
})

test('same tab/run collision, timeout, crash cleanup and stale release',t=>{
  const dir=folder(t)
  let now=1000
  const bind=(id,run,stop=500000)=>register({id,run,stop,dir,clock:()=>now})
  const a=bind('A','first')
  assert.throws(()=>bind('A','second'),/bound/)
  assert.throws(()=>bind('B','first'),/bound/)
  const b=bind('B','second')
  a.enter(true)
  assert.ok(b.enter(true).busy)
  now+=26000
  assert.ok(!b.enter(true).busy)
  assert.throws(()=>a.check(true),/expired/)
  now+=121000
  const fresh=bind('A','first',now+800)
  fresh.enter(true)
  a.close()
  assert.throws(()=>bind('A','stale'),/bound/)
  now+=801
  assert.throws(()=>fresh.enter(true),/deadline/)
  b.close()
  fresh.close()
})
