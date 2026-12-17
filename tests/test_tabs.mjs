import test from 'node:test'
import assert from 'node:assert/strict'
import { spawn } from 'node:child_process'
import { once } from 'node:events'
import { randomUUID } from 'node:crypto'
import { deflateSync } from 'node:zlib'
import { mkdtempSync, mkdirSync, writeFileSync, readFileSync, rmSync, copyFileSync } from 'node:fs'
import { pathToFileURL } from 'node:url'
import { tmpdir } from 'node:os'
import { join } from 'node:path'
// Isolate the CLI and worker tests from any live QA sessions.
const runtime=mkdtempSync(join(tmpdir(),'qa-runtime-'))
process.env.TMPDIR=process.env.TEMP=process.env.TMP=runtime
test.after(()=>rmSync(runtime,{recursive:true,force:true}))
const { register }=await import('../scripts/tab_leases.mjs')
const { bindSession }=await import('../scripts/tab_session.mjs')
import { profile, assess } from '../scripts/tab_frames.mjs'

function folder(t) {
  const dir=mkdtempSync(join(tmpdir(),'qa-tests-'))
  t.after(()=>rmSync(dir,{recursive:true,force:true}))
  return dir
}

test('three separate processes compete, one foreground lease, FIFO handoff to both peers',async t=>{
  const dir=folder(t)
  const module=new URL('../scripts/tab_leases.mjs',import.meta.url).href
  const program=`
    import {register} from '${module}'
    const id=process.argv[1]
    const lease=register({id,run:id,title:id,url:'demo-'+id,stop:Date.now()+60000,dir:process.argv[2]})
    process.on('message',cmd=>{
      if(cmd==='stop'){ lease.close(); process.exit(0) }
      if(cmd==='release'){lease.leave(); process.send('released'); return}
      if(cmd==='retire'){lease.close();process.send('retired');return}
      if(cmd?.from){
        const result=lease.enter(true)
        process.send(result.busy?'busy':result.peer(cmd.from,cmd.from,'demo-'+cmd.from,cmd.opened))
        return
      }
      const result=lease.enter(cmd==='foreground',0,{observe:cmd==='observe'})
      process.send(result.busy?{position:result.position}:result.count)
    })
    process.send('ready')`
  const jobs=['A','B','C'].map(id=>spawn(process.execPath,['--input-type=module','-e',program,id,dir],
    {stdio:['ignore','ignore','inherit','ipc']}))
  t.after(()=>jobs.forEach(p=>{ if(p.exitCode===null)p.kill() }))
  const receive=p=>Promise.race([once(p,'message').then(([msg])=>msg),
    once(p,'exit').then(()=>{throw Error('worker exited early')})])
  const command=(p,cmd)=>{const reply=receive(p); p.send(cmd); return reply}
  const all=cmd=>Promise.all(jobs.map(p=>command(p,cmd)))
  assert.deepEqual(await Promise.all(jobs.map(receive)),['ready','ready','ready'])
  assert.deepEqual(await all('observe'),[3,3,3])
  await all('release')
  const race=await all('foreground')
  assert.equal(race.filter(x=>x===3).length,1)
  assert.deepEqual(race.filter(x=>x.position).map(x=>x.position).sort(),[1,2])
  const winner=race.indexOf(3)
  const opened=Date.now()
  assert.equal(await command(jobs[winner],'retire'),'retired')
  const remaining=jobs.filter((_,i)=>i!==winner)
  const takeover=await Promise.all(remaining.map(p=>command(p,{from:'ABC'[winner],opened})))
  const first=jobs[race.findIndex(x=>x.position===1)]
  const second=jobs[race.findIndex(x=>x.position===2)]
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
  assert.ok(b.enter(false).busy)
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

// Synthetic scanlines for the comparison decoder, not archived as evidence.
function png(v,filter=0) {
  function chunk(kind,bytes) {
    const data=Buffer.alloc(12+bytes.length)
    data.writeUInt32BE(bytes.length)
    data.write(kind,4)
    bytes.copy(data,8)
    return data
  }
  const header=Buffer.alloc(13)
  header.writeUInt32BE(64)
  header.writeUInt32BE(48,4)
  header[8]=8
  header[9]=2
  const raw=Buffer.alloc(48*193)
  for(let y=0;y<48;y++){
    raw[193*y]=filter
    for(let x=0;x<192;x++){
      const a=x>=3?v:0,b=y?v:0
      raw[193*y+1+x]=v-[0,a,b,(a+b)>>1,a||b][filter]
    }
  }
  return Buffer.concat([Buffer.from('89504e470d0a1a0a','hex'),chunk('IHDR',header),
    chunk('IDAT',deflateSync(raw)),chunk('IEND',Buffer.alloc(0))])
}

test('PNG filtering, transient black/white, key frames, background suppression',()=>{
  for(let f=0;f<=4;f++)assert.ok(profile(png(90,f)).pixels.every(x=>x===90))
  assert.throws(()=>profile(Buffer.alloc(20)))
  const frames=[90,0,90,255,90].map((v,i)=>({at:i*500,view:profile(png(v))}))
  const result=assess(frames,true)
  assert.deepEqual(result.keys,[0,1,2,3,4])
  for(const h of ['near-black','near-white','scene-return']) assert.ok(result.hints.includes(h))
  assert.deepEqual(assess(frames,false).hints,['background-unverified'])
  const still=assess([frames[0],frames[4]],true)
  assert.deepEqual(still.hints,['sampling-gap','static-sample'])
})

// Only scalar facts and already captured bytes cross the module boundary.
// Change fixture state explicitly to model an independent desktop action.
function fixture(t) {
  const sessions=[]
  t.after(()=>sessions.forEach(s=>s.close()))
  const root=folder(t)
  const state={index:0,time:Date.now()-10000,x:0,values:[50,90,140]}
  const tabs=['A','B','C'].map(name=>({id:randomUUID(),providerTabId:randomUUID(),
    title:'Demo '+name+' | Facebook',url:'https://example.invalid/'+name+'?secret=omitted'}))
  const runs=tabs.map((info,i)=>{
    const run=join(root,'validation','V2.2.0',String(i),'task')
    mkdirSync(join(run,'Evidence'),{recursive:true})
    writeFileSync(join(run,'TestTask.md'),'| 游戏名、运行编号 | Demo '+'ABC'[i]+' / 1 |\n| 测试计时 | 停止实测 '+new Date(Date.now()+90000).toISOString()+' |')
    return run
  })
  function snapshot(i=0,points=[]) {
    const active=tabs[state.index]
    return {...tabs[i],at:Date.now(),front:state.unknown?null:
      {id:active.providerTabId,title:active.title,url:active.url,opened:state.time},
      nextOpened:state.tied?state.time:null,
      geo:{width:64,height:48,x:state.x,y:0,dpr:1,sx:0,sy:0,vw:120,vh:100,
        hidden:state.index!==i || !!state.hidden,hit:!state.overlay,focused:!state.unfocused,points}}
  }
  function frame(i=0,points=[]) {
    return {sourceId:tabs[i].id,before:snapshot(i),bytes:png(state.values[i]),after:snapshot(i,points)}
  }
  async function bind(i=0,binder=bindSession,initial=frame(i)) {
    const s=await binder({run:runs[i],initial})
    sessions.push(s)
    return s
  }
  return {state,bind,tabs,runs,snapshot,frame}
}

const points=[[12,14]]
test('data-only API rejects legacy browser handles and never dispatches anything',async t=>{
  const {bind,frame,snapshot,runs}=fixture(t)
  let touched=false
  const browser=new Proxy({},{get(){touched=true;throw Error('browser accessed')}})
  await assert.rejects(bindSession({browser,tab:browser,run:runs[0],initial:frame()}),/only run/)
  const a=await bind()
  for (const old of ['step','reserve','remember','activate','click','drag','pressKey','reload']) {
    assert.equal(a[old],undefined)
  }
  assert.equal(a.health.mode,'enhanced')
  a.claim(snapshot())
  assert.throws(()=>a.verify(frame(0,points),{points,callback:()=>{touched=true}}),/unsupported/)
  assert.equal(touched,false)
})

test('production session modules have no browser or synthetic input interface',()=>{
  for (const module of ['tab_session.mjs','tab_leases.mjs','tab_frames.mjs']) {
    const source=readFileSync(new URL('../scripts/'+module,import.meta.url),'utf8')
    assert.doesNotMatch(source,/\.(click|drag|pressKey|reload|navigate|send|evaluate|dispatchEvent|bringToFront|goto|screenshot|executeScript|focus)\s*\(|\b(?:Input\.dispatch|Page\.|WebSocket|fetch\(|child_process|playwright|puppeteer|selenium|eval\()/)
    for (const [,path] of source.matchAll(/(?:from\s+|import\()['"]([^'"]+)['"]/g)) {
      assert.match(path,/^(?:node:(?:buffer|crypto|fs|os|path|sqlite|zlib)|\.\/tab_(?:leases|frames)\.mjs)$/)
    }
  }
})

test('scoped evidence and private logs are separate, duplicate binding cannot pollute a run',async t=>{
  const {bind,frame,runs}=fixture(t)
  const [a,b,c]=await Promise.all([bind(),bind(1),bind(2)])
  const events=()=>readFileSync(join(runs[0],'tab-events.jsonl'),'utf8')
  const before=events()
  await assert.rejects(bind(),/already bound/)
  assert.equal(events(),before)
  assert.equal(a.observe(frame()).active,true)
  assert.equal(b.observe(frame(1)).active,false)
  assert.ok(c.observe(frame(2)).parallel)
  const n=b.observe(frame(1)).keys[0]
  const name=b.save(n)
  assert.equal(profile(readFileSync(join(runs[1],name))).pixels[0],90)
  assert.throws(()=>b.save(n))
  assert.throws(()=>a.observe(frame(1)),/identity/)
  assert.throws(()=>a.save(1))
  assert.doesNotMatch(events(),/secret|https:|Demo A|temporary|proof|\/Users\//)
})

test('foreground handoff is advisory, requires new active frame, no background verification',async t=>{
  const {bind,state,snapshot,frame,tabs}=fixture(t)
  const a=await bind(),b=await bind(1),c=await bind(2)
  a.claim(snapshot())
  assert.equal(b.claim(snapshot(1)).position,1)
  assert.equal(c.claim(snapshot(2)).position,2)
  assert.equal(b.observe(frame(1)).active,false)
  tabs[0].title='(9) Demo A | Facebook'
  a.close()
  assert.equal(c.claim(snapshot(2)).position,2)
  assert.equal(b.claim(snapshot(1)).requiresFocus,true)
  assert.equal(state.index,0)
  assert.throws(()=>b.verify(frame(1,points),{points}),/confirm foreground/)
  assert.equal(c.claim(snapshot(2)).requiresFocus,true)
  state.index=2
  state.time++
  c.observe(frame(2))
  const result=c.verify(frame(2,points),{points})
  assert.ok(result.validUntil<=result.holdUntil)
  state.values[2]=200
  const after=c.finish(frame(2))
  assert.equal(after.frames.length,2)
  assert.equal(profile(c.frame(after.keys.at(-1))).pixels[0],200)
  b.observe(frame(1))
  assert.equal(b.claim(snapshot(1)).requiresFocus,true)
})

test('current ordinary page, cancelled peer and reopened retired page are not eligible',async t=>{
  const {bind,state,snapshot,frame}=fixture(t)
  const b=await bind(1)
  assert.throws(()=>b.claim(snapshot(1)),/unavailable/)
  const a=await bind()
  a.close({handoff:false})
  b.observe(frame(1))
  assert.throws(()=>b.claim(snapshot(1)),/unavailable/)
  const fresh=await bind()
  fresh.close()
  await new Promise(resolve=>setTimeout(resolve,5))
  state.time=Date.now()
  b.observe(frame(1))
  assert.throws(()=>b.claim(snapshot(1)),/unavailable/)
})

test('notification change keeps original identity, changed game or URL fails closed',async t=>{
  const {tabs,bind,snapshot,frame}=fixture(t)
  tabs[0].title='(1) Demo A | Facebook'
  const a=await bind()
  tabs[0].title='(99+) Demo A | Facebook'
  assert.equal(a.claim(snapshot()).requiresFocus,false)
  a.verify(frame(0,points),{points})
  tabs[0].title='Demo B | Facebook'
  assert.throws(()=>a.finish(frame()),/identity/)
  tabs[0].title='Demo A | Facebook'
  tabs[0].url+='changed'
  assert.throws(()=>a.observe(frame()),/identity/)
})

test('missing, hidden or tied focus can only be observed; invalid binding cannot be reused',async t=>{
  const {bind,state,snapshot,frame}=fixture(t)
  const a=await bind()
  for (const flag of ['hidden','unknown','tied']) {
    state[flag]=true
    a.observe(frame())
    assert.equal(a.health.mode,'observe-only')
    assert.throws(()=>a.claim(snapshot()),/observe again/)
    state[flag]=false
  }
  a.observe(frame())
  a.claim(snapshot())
  state.time++
  assert.throws(()=>a.verify(frame(0,points),{points}),/observe again/)
})

test('obscured or stale targets, lost keyboard focus, blank or changed scenes fail closed',async t=>{
  const {bind,state,snapshot,frame}=fixture(t)
  const a=await bind()
  const attempt=(change,options,reason)=>{
    a.observe(frame())
    a.claim(snapshot())
    change()
    assert.throws(()=>a.verify(frame(0,points),options),reason)
  }
  attempt(()=>state.x=10,{points},/observe again/)
  attempt(()=>state.values[0]=0,{points,live:true},/blank/)
  state.values[0]=55
  attempt(()=>state.values[0]=140,{points},/scene changed/)
  attempt(()=>state.overlay=true,{points},/obscured/)
  state.overlay=false
  attempt(()=>state.unfocused=true,{keyboard:true},/keyboard/)
  attempt(()=>{}, {points:[[12,14],[30,20]]},/obscured/)
  attempt(()=>{}, {points:[[64,0]]},/outside/)
  attempt(()=>{}, {points,background:true},/unsupported/)
  attempt(()=>{}, {},/invalid verification/)
})

test('before and after must belong to the same exclusive operation without replay',async t=>{
  const {bind,snapshot,state,frame}=fixture(t)
  const a=await bind(), b=await bind(1)
  assert.throws(()=>a.verify(frame(0,points),{points}),/reservation required/)
  a.observe(frame())
  a.claim(snapshot())
  a.verify(frame(0,points),{points})
  assert.throws(()=>a.verify(frame(0,points),{points}),/pending check/)
  a.observe(frame())
  a.claim(snapshot())
  a.verify(frame(0,points),{points})
  state.time++
  assert.throws(()=>a.finish(frame()),/focus or layout/)
  assert.throws(()=>a.frame(1))
  assert.equal(b.claim(snapshot(1)).requiresFocus,true)
})

test('mistaken frame source or scope, stale timestamps and interrupted captures are rejected',async t=>{
  const {bind,frame,snapshot}=fixture(t)
  const bad=frame()
  bad.bytes.writeUInt32BE(650,16)
  await assert.rejects(bind(0,bindSession,bad),/clip size/)
  const a=await bind()
  assert.throws(()=>a.observe({...frame(),sourceId:'another'}),/frame identity/)
  const old=frame()
  old.before.at=old.after.at=Date.now()-5100
  assert.throws(()=>a.observe(old),/stale observation/)
  const moved=frame()
  moved.after.geo.x++
  assert.throws(()=>a.observe(moved),/layout changed/)
  a.observe(frame())
  const stale=snapshot()
  stale.at-=3000
  assert.throws(()=>a.claim(stale),/stale/)
})

test('verified stable observations flag no progress without storing action details',async t=>{
  const {bind,snapshot,frame,runs}=fixture(t)
  const a=await bind()
  for (let i=0;i<3;i++) {
    a.claim(snapshot())
    a.verify(frame(0,points),{points})
    const after=a.finish(frame())
    assert.equal(after.hints.includes('no-progress-check-gesture'),i===2)
  }
  assert.doesNotMatch(readFileSync(join(runs[0],'tab-events.jsonl'),'utf8'),/12,14|Demo A|secret/)
})

test('adaptive sampling shortens slow bursts, restores after a fast read',async t=>{
  const {bind,frame}=fixture(t)
  const a=await bind()
  assert.equal(a.plan(10).frames,10)
  await bind(1)
  const slow=frame()
  slow.before.at-=1050
  assert.ok(a.observe(slow).hints.includes('slow-capture'))
  assert.equal(a.plan(6).frames,2)
  a.observe(frame())
  assert.equal(a.plan(10).frames,6)
  const first=frame(),black=frame()
  black.bytes=png(0)
  const series=a.observe([first,black,frame()])
  assert.ok(series.hints.includes('near-black'))
})

test('missing optional modules select strict single-frame or read-only mode',async t=>{
  const {bind,frame,snapshot,state}=fixture(t)
  for (const [i,module] of ['tab_leases.mjs','tab_frames.mjs'].entries()) {
    const dir=folder(t)
    for (const name of ['tab_session.mjs',module]) {
      copyFileSync(new URL('../scripts/'+name,import.meta.url),join(dir,name))
    }
    const local=await import(pathToFileURL(join(dir,'tab_session.mjs')))
    const a=await bind(i,local.bindSession)
    if (i===0) {
      assert.equal(a.health.mode,'single')
      assert.equal(a.plan(6).frames,1)
      a.claim(snapshot())
      a.verify(frame(0,points),{points})
      a.finish(frame())
      a.claim(snapshot())
      state.values[0]=100
      assert.throws(()=>a.verify(frame(0,points),{points}),/single frame changed/)
    } else {
      assert.equal(a.health.mode,'observe-only')
      assert.throws(()=>a.claim(snapshot(i)),/coordination unavailable/)
    }
  }
})

test('releasing an unfinished check forces fresh observation and frees the next peer',async t=>{
  const {bind,frame,snapshot}=fixture(t)
  const a=await bind(), b=await bind(1)
  a.claim(snapshot())
  a.verify(frame(0,points),{points})
  a.release()
  assert.throws(()=>a.claim(snapshot()),/observe again/)
  assert.equal(b.claim(snapshot(1)).requiresFocus,true)
})

test('three isolated desktop workers share one project across different temp directories',async t=>{
  const {runs,snapshot,frame,state}=fixture(t)
  const module=new URL('../scripts/tab_session.mjs',import.meta.url).href
  const program=`
    import {bindSession} from '${module}'
    let qa
    process.on('message',async ({method,data})=>{
      if (method==='close') {qa.close(); process.exit(0)}
      if (method==='bind') {
        qa=await bindSession({run:process.argv[1],initial:data})
        process.send(qa.save(qa.initial.keys[0]))
      } else if (method==='claim') process.send(qa.claim(data))
      else if (method==='release') {qa.release(); process.send('released')}
      else if (method==='observe') process.send(qa.observe(data).active)
      else if (method==='verify') process.send(qa.verify(data,{points:[[12,14]]}))
      else if (method==='finish') process.send(qa.finish(data).active)
    })`
  const jobs=runs.map(run=>spawn(process.execPath,['--input-type=module','-e',program,run],
    {stdio:['ignore','ignore','inherit','ipc'],serialization:'advanced',
      env:{...process.env,TMPDIR:run,TEMP:run,TMP:run}}))
  t.after(()=>jobs.forEach(job=>{if (job.exitCode===null) job.kill()}))
  function request(i,method,data) {
    const job=jobs[i]
    return new Promise((resolve,reject)=>{
      const done=value=>{job.off('exit',fail);resolve(value)}
      const fail=code=>{job.off('message',done);reject(Error('worker exit '+code))}
      job.once('message',done)
      job.once('exit',fail)
      job.send({method,data})
    })
  }
  const files=await Promise.all(jobs.map((_,i)=>request(i,'bind',frame(i))))
  assert.equal(new Set(files).size,3)
  files.forEach((file,i)=>assert.equal(profile(readFileSync(join(runs[i],file))).pixels[0],state.values[i]))
  const claims=await Promise.all(jobs.map((_,i)=>request(i,'claim',snapshot(i))))
  assert.equal(claims.filter(r=>!r.busy).length,1)
  const order=claims.map((r,i)=>({i,rank:r.position || 0})).sort((a,b)=>a.rank-b.rank)
  assert.deepEqual(order.map(r=>r.rank),[0,1,2])
  for (const {i,rank} of order) {
    const turn=rank===0?claims[i]:await request(i,'claim',snapshot(i))
    assert.equal(turn.busy,false)
    if (turn.requiresFocus) {
      state.index=i
      state.time++
      assert.equal(await request(i,'observe',frame(i)),true)
    }
    const check=await request(i,'verify',frame(i,points))
    assert.ok(check.validUntil<=check.holdUntil)
    state.values[i]+=30
    assert.equal(await request(i,'finish',frame(i)),true)
  }
  await Promise.all(jobs.map(async job=>{
    const exited=once(job,'exit')
    job.send({method:'close'})
    assert.equal((await exited)[0],0)
  }))
  runs.forEach(run=>{
    const log=readFileSync(join(run,'tab-events.jsonl'),'utf8')
    assert.equal(log.match(/"event":"verified"/g).length,1)
    assert.doesNotMatch(log,/secret|Demo|https:|12,14/)
  })
})

test('retained foreground is bounded, and keyboard, drag and refresh checks stay separate',async t=>{
  const {bind,frame,snapshot}=fixture(t)
  const a=await bind(), b=await bind(1)
  const turn=a.claim(snapshot())
  const drag=[[1,3],[55,41]]
  const verified=a.verify(frame(0,drag),{points:drag})
  assert.equal(verified.holdUntil,turn.holdUntil)
  a.finish(frame(),{keep:true})
  assert.equal(b.claim(snapshot(1)).busy,true)
  assert.equal(a.verify(frame(),{keyboard:true}).holdUntil,turn.holdUntil)
  a.finish(frame(),{keep:true})
  assert.equal(a.verify(frame(),{refresh:true}).holdUntil,turn.holdUntil)
  a.finish(frame())
  assert.equal(a.claim(snapshot()).position,2)
  assert.equal(b.claim(snapshot(1)).requiresFocus,true)
})

test('session-local ID alone never grants foreground, even on a matching page',async t=>{
  const {bind,frame,snapshot,tabs}=fixture(t)
  const local=frame()
  for (const record of [local.before,local.after]) {
    delete record.providerTabId
    record.front.id=tabs[0].id
  }
  const qa=await bind(0,bindSession,local)
  assert.equal(qa.health.mode,'observe-only')
  assert.throws(()=>qa.claim(snapshot()),/coordination unavailable/)
})
