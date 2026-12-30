import test from 'node:test'
import assert from 'node:assert/strict'
import { spawn } from 'node:child_process'
import { once } from 'node:events'
import { mkdirSync, symlinkSync } from 'node:fs'
import { join } from 'node:path'
import { DatabaseSync } from 'node:sqlite'
import {project,start,tab} from './fixtures/lease_fixture.mjs'

test('canonical run binding, no per-tab account or clock overrides',async t=>{
  const {dir,version,queueGame,runs:[run]}=await project(t)
  assert.equal(version,'V3.4.0')
  const alias=join(dir,'alias')
  symlinkSync(run,alias,process.platform==='win32' ? 'junction' : 'dir')
  const a=queueGame({run})
  assert.throws(()=>queueGame({run:alias,resume:true}),/already bound/)
  assert.throws(()=>queueGame({run:dir}),/invalid run/)
  for(const k of ['dir','clock','account','browser','screenshot','frames','action','state'])
    assert.throws(()=>queueGame({run,[k]:{}}),/only local/)
  assert.throws(()=>a.bind(tab),/waiting/)
  assert.equal(a.poll().busy,false)
  assert.throws(()=>a.enter(true),/bind player/)
  for(const bad of [{id:'  '},{title:''},{url:''},{browser:{}}])
    assert.throws(()=>a.bind({...tab,...bad}),/binding/)
  a.bind(tab)
  a.bind({...tab,title:'(12) Player | Facebook'})
  for (const bad of [{id:'tab-2'},{url:'wrong'},{title:'wrong'}])
    assert.throws(()=>a.bind({...tab,...bad}),/different/)
  a.close({gameExited:true})
})

test('three processes queue before opening a page and hand over only after verified exit',async t=>{
  const {dir,module,runs}=await project(t)
  const program=`
    import {queueGame} from '${module}'
    const lease=queueGame({run:process.argv[1]})
    process.on('message',cmd=>{
      if(cmd==='stop'){lease.close({gameExited:true});process.exit(0)}
      if(cmd==='bind'){
        try {lease.bind({id:'demo',title:'game',url:'test'});lease.enter(true);lease.check();lease.leave();process.send(true)}
        catch(e){if(!e.message.includes('waiting')) throw e;process.send(false)}
        return
      }
      process.send(lease.poll())
    })
    process.send('ready')`
  const workers=runs.map((run,i)=>spawn(process.execPath,['--input-type=module','-e',program,run],
    {env:{...process.env,TMPDIR:join(dir,String(i))},stdio:['ignore','ignore','inherit','ipc']}))
  t.after(()=>workers.forEach(p=>{if(p.exitCode===null)p.kill()}))
  function receive(p) {
    return new Promise((resolve,reject)=>{
      function exit(){p.off('message',message);reject(Error('worker exited early'))}
      function message(value){p.off('exit',exit);resolve(value)}
      p.once('exit',exit)
      p.once('message',message)
    })
  }
  const command=(p,cmd)=>{const reply=receive(p);p.send(cmd);return reply}
  const stop=p=>{const exit=once(p,'exit');p.send('stop');return exit}
  await Promise.all(workers.map(receive))
  const poll=()=>Promise.all(workers.map(p=>command(p,'poll')))
  await poll()
  const stable=await poll()
  const owner=stable.findIndex(x=>!x.busy)
  const next=stable.findIndex(x=>x.position===1)
  const last=stable.findIndex(x=>x.position===2)
  assert.deepEqual([owner,next,last].sort(),[0,1,2])
  assert.deepEqual(await Promise.all(workers.map(p=>command(p,'bind'))),workers.map((_,i)=>i===owner))
  assert.equal((await command(workers[next],'poll')).busy,true)
  await stop(workers[owner])
  assert.equal((await command(workers[last],'poll')).busy,true)
  assert.equal((await command(workers[next],'poll')).busy,false)
  await stop(workers[next])
  assert.equal((await command(workers[last],'poll')).busy,false)
  await stop(workers[last])
})

test('cancelled and abandoned waiters expire, active owners never release by timeout',async t=>{
  const api=await project(t)
  t.mock.timers.enable({apis:['Date'],now:1000000})
  const a=start(api)
  const wait=()=>api.queueGame({run:api.runs[1]})
  wait().close()
  const b=wait()
  const c=api.queueGame({run:api.runs[2]})
  assert.equal(c.poll().position,2)
  t.mock.timers.tick(90000)
  c.poll()
  t.mock.timers.tick(31000)
  assert.throws(()=>b.poll(),/expired/)
  assert.deepEqual(c.poll(),{busy:true,position:1,verifyExit:true})
  assert.throws(()=>a.touch(),/expired/)
  const stale=api.status().exitTicket
  const resumed=start(api,0,{resume:true})
  a.close({gameExited:true})
  assert.throws(()=>api.confirmExit({exitTicket:stale,gameExited:true}),/stale/)
  assert.ok(c.poll().busy)
  resumed.close()
  assert.ok(c.poll().verifyExit)
  const {exitTicket}=api.status()
  assert.throws(()=>api.confirmExit({exitTicket}),/verify/)
  api.confirmExit({exitTicket,gameExited:true})
  assert.equal(c.poll().busy,false)
  assert.throws(()=>api.confirmExit({exitTicket,gameExited:true}),/stale/)
})

test('original tab required on interruption and target deadline cannot authorize late handover',async t=>{
  const api=await project(t)
  t.mock.timers.enable({apis:['Date'],now:1000000})
  const a=start(api,0,{stop:Date.now()+1000})
  assert.equal(a.enter(true).until,Date.now()+1000)
  t.mock.timers.tick(1001)
  assert.throws(()=>a.check(),/deadline/)
  a.close({gameExited:true})
  assert.equal(api.status().game,'verify-exit')
  const resumed=api.queueGame({run:api.runs[0],resume:true})
  assert.throws(()=>resumed.bind({...tab,id:'other'}),/different/)
  resumed.bind(tab)
  resumed.close({gameExited:true})
  assert.equal(api.status().game,'idle')
})

test('live pre-upgrade owner blocks admission without deleting its record',async t=>{
  const api=await project(t)
  const dir=join(api.dir,'validation','.tab-sessions')
  mkdirSync(dir,{mode:0o700})
  const db=new DatabaseSync(join(dir,'leases.sqlite'))
  db.exec('CREATE TABLE tabs(tab TEXT PRIMARY KEY, expires INTEGER)')
  db.prepare('INSERT INTO tabs VALUES (?,?)').run('old',Date.now()+100000)
  assert.throws(()=>start(api),/legacy/)
  assert.equal(db.prepare('SELECT count(*) AS n FROM tabs').get().n,1)
  db.exec('UPDATE tabs SET expires=1')
  db.close()
  start(api).close({gameExited:true})
})

test('bounded one-gesture turns support long observations but not unlimited extensions',async t=>{
  const api=await project(t)
  t.mock.timers.enable({apis:['Date'],now:1000000})
  const a=start(api)
  for(const seconds of [0,-1,1.5,61]) assert.throws(()=>a.enter(true,seconds),/invalid/)
  assert.throws(()=>a.enter(false),/invalid/)
  assert.throws(()=>a.check(),/expired/)
  const turn=a.enter(true,45)
  assert.equal(turn.until,Date.now()+45000)
  assert.throws(()=>a.enter(true),/leave/)
  t.mock.timers.tick(31000)
  a.check()
  assert.throws(()=>a.check(),/expired/)
  a.leave()
  a.enter(true)
  t.mock.timers.tick(14000)
  a.touch()
  t.mock.timers.tick(1001)
  assert.throws(()=>a.check(),/expired/)
  for(let minute=0;minute<180;minute++) {
    a.enter(true)
    a.check()
    a.leave()
    t.mock.timers.tick(60000)
  }
  a.close({gameExited:true})
  assert.throws(()=>a.poll(),/closed/)
})
