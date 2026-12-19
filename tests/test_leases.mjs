import test from 'node:test'
import assert from 'node:assert/strict'
import { mkdtempSync, readFileSync, readdirSync, rmSync } from 'node:fs'
import { tmpdir } from 'node:os'
import { join } from 'node:path'
import { DatabaseSync } from 'node:sqlite'
import { register } from '../scripts/tab_leases.mjs'

const title = 'Lease Fixture'
const url = 'https://example.invalid/play?temporary=private'
const source = 'tab-demo-A'

function fixture(t) {
  const dir = mkdtempSync(join(tmpdir(),'test-qa-leases-'))
  let now = 1000000
  const handles = []
  t.after(()=>{
    for (const handle of handles) handle.close()
    rmSync(dir,{recursive:true,force:true})
  })
  function bind(id, stop = 2000000) {
    const lease = register({id,run:'test-'+id,title,url,dir,clock:()=>now,stop})
    handles.push(lease)
    return lease
  }
  return {bind,dir,now:()=>now,advance:ms=>{now+=ms}}
}

test('explicit close: only live recipients can take over the same unmodified tab',t=>{
  const {bind,now,advance,dir} = fixture(t)
  const a = bind(source), b = bind('B'), c = bind('C')
  const opened = now()-300
  const from = [source,title,url,opened]
  a.enter(true,10)
  assert.ok(b.enter(true).busy)
  a.close()
  const d = bind('joined-later')
  const first = b.enter(true)
  assert.ok(first.peer(...from))
  assert.equal(first.count,3)
  assert.equal(first.peer(...from.slice(0,3)),false)
  assert.equal(first.peer(source,title,url,now()+1),false)
  assert.equal(first.peer(source,title,url+'/new',opened),false)
  assert.equal(first.peer(source,'Another',url,opened),false)
  assert.equal(first.peer('unknown',title,url,opened),false)
  assert.ok(c.enter(true).busy)
  b.leave()
  assert.equal(first.peer(...from),false)
  assert.equal(d.enter(true).position,2)
  assert.ok(c.enter(true).peer(...from))
  c.leave()
  assert.equal(d.enter(true).peer(...from),false)
  d.leave()
  advance(60000)
  assert.equal(c.enter(true).peer(...from),false)
  for (const file of readdirSync(dir)) {
    const bytes=readFileSync(join(dir,file))
    for (const secret of [source,title,url,'temporary=private','test-B']) {
      assert.equal(bytes.includes(secret),false)
    }
  }
})

test('expiry handoff starts at the expired lease deadline, not at a future cleanup',t=>{
  const {bind,now,advance} = fixture(t)
  const opened=now()
  const a=bind(source,now()+5000), b=bind('B')
  advance(5500)
  assert.ok(b.enter(true).peer(source,title,url,opened))
  b.leave()
  assert.throws(()=>a.enter(true),/deadline/)
  a.close()
  advance(59500)
  assert.equal(b.enter(true).peer(source,title,url,opened),false)
})

test('a timeout and a later rebind cannot transfer the previous recipient permission',t=>{
  const {bind,now,advance} = fixture(t)
  const a = bind(source)
  const opened=now()
  advance(10000)
  const b = bind('B')
  advance(110001)
  const result=b.enter(true)
  assert.ok(result.peer(source,title,url,opened))
  assert.throws(()=>a.enter(true),/expired binding/)
  b.close()
  const next=bind('B')
  assert.equal(next.enter(true).peer(source,title,url,opened),false)
})

test('live games also require matching identity, while old callers keep legacy exclusion', t=>{
  const {bind,dir,now}=fixture(t)
  const a=bind(source)
  const b=bind('B')
  const current=b.enter(true)
  assert.ok(current.peer(source,title,url,now()-1))
  assert.ok(!current.peer(source))
  assert.ok(!current.peer(source,title,'https://example.invalid/unrelated',now()-1))
  assert.ok(!current.peer(source,'Other Game',url,now()-1))
  assert.throws(()=>register({id:'partial',run:'partial',dir,stop:now()+60,clock:now,title}),/incomplete/)
  b.leave()
  const oldA=register({id:'old-A',run:'old-A',dir,stop:now()+1000,clock:now})
  const oldB=register({id:'old-B',run:'old-B',dir,stop:now()+1000,clock:now})
  try {
    const legacy=oldA.enter(true)
    assert.ok(!legacy.peer('old-B'))
    assert.ok(!legacy.peer(source))
    oldB.close()
    assert.ok(!legacy.peer('old-B'))
  } finally {
    oldA.close()
    oldB.close()
    a.close()
  }
})

test('touch keeps registration but neither claims nor extends a foreground turn',t=>{
  const {bind,advance} = fixture(t)
  const a=bind('A'), b=bind('B')
  for (const seconds of [0,-1,1.5,61]) assert.throws(()=>a.enter(true,seconds),/invalid/)
  assert.throws(()=>a.enter(false),/invalid/)
  a.touch()
  assert.throws(()=>a.check(),/expired/)
  const old=a.enter(true)
  a.check()
  assert.equal(b.enter(true).position,1)
  advance(14000)
  a.touch()
  b.touch()
  advance(1001)
  assert.throws(()=>a.check(),/expired/)
  assert.equal(b.enter(true).busy,false)
  b.leave()
  assert.equal(a.enter(true).busy,false)
  assert.equal(old.peer('B',title,url,1000000),false)
  a.leave()
  assert.throws(()=>a.check(),/expired/)
})

test('waiters keep FIFO order across observations, no renewal ahead of peers',t=>{
  const {bind}=fixture(t)
  const a=bind('A'), b=bind('B'), c=bind('C')
  assert.equal(a.enter(true).busy,false)
  assert.equal(b.enter(true).position,1)
  assert.equal(c.enter(true).position,2)
  b.touch()
  assert.equal(a.enter(true).position,3)
  assert.throws(()=>a.check(),/expired/)
  assert.equal(c.enter(true).position,2)
  assert.equal(b.enter(true).busy,false)
  b.leave()
  assert.equal(a.enter(true).position,2)
  assert.equal(c.enter(true).busy,false)
})

test('cancelled, closed and abandoned waiters never keep the front of the queue',t=>{
  const {bind,advance}=fixture(t)
  const a=bind('A'), b=bind('B'), c=bind('C')
  a.enter(true,10)
  assert.equal(b.enter(true).position,1)
  assert.equal(c.enter(true).position,2)
  b.leave()
  assert.equal(c.enter(true).position,1)
  c.close({handoff:false})
  assert.equal(b.enter(true).position,1)
  a.leave()
  advance(41000)
  assert.equal(a.enter(true,5).busy,false)
  advance(5001)
  assert.throws(()=>a.check(true),/expired/)
  assert.equal(b.enter(true).busy,false)
})

test('existing V2.1.0 registries keep live exclusions and cannot grant unsigned handoffs',t=>{
  const {bind,dir,now}=fixture(t)
  const db=new DatabaseSync(join(dir,'leases.sqlite'))
  db.exec(`CREATE TABLE tabs(tab TEXT PRIMARY KEY, job TEXT UNIQUE, owner TEXT UNIQUE,
    expires INTEGER, busy INTEGER DEFAULT 0, exclusive INTEGER DEFAULT 0)`)
  db.prepare('INSERT INTO tabs VALUES (?,?,?,?,?,?)').run('old','job','owner',now()+10000,0,now()+5000)
  db.close()
  const a=bind(source)
  assert.ok(a.enter(true).busy)
  a.close()
  const read=new DatabaseSync(join(dir,'leases.sqlite'),{readOnly:true})
  assert.equal(read.prepare('SELECT count(*) AS n FROM handoffs').get().n,0)
  read.close()
})

test('failed preflight and explicit cancellation issue no handoff, including after timeout', t=>{
  const {bind,now,advance}=fixture(t)
  const b=bind('B')
  const from=[source,title,url,now()-100]
  const failed=bind(source)
  failed.close({handoff:false})
  assert.equal(b.enter(true).peer(...from),false)
  b.leave()
  const active=bind(source)
  active.enter(true,30)
  active.close({handoff:false})
  assert.equal(b.enter(true).peer(...from),false)
  b.leave()
  const late=bind(source,now()+2000)
  advance(3000)
  const ticket=b.enter(true)
  assert.equal(ticket.peer(...from),true)
  late.close({handoff:false})
  assert.equal(ticket.peer(...from),false)
})

test('cancelling a stale binding does not revoke the next owner handoff', t=>{
  const {bind,now,advance}=fixture(t)
  const b=bind('B')
  const stale=bind(source,now()+1000)
  advance(2000)
  const fresh=bind(source)
  fresh.close()
  stale.close({handoff:false})
  assert.ok(b.enter(true).peer(source,title,url,now()-1))
})

test('no default end time across hours of turns, no page data or action interface',t=>{
  const {dir,advance,now}=fixture(t)
  const options={id:'A',title:'Game | Facebook',url,run:'run-a',dir,clock:now}
  for(const key of ['browser','screenshot','frames','action','state'])
    assert.throws(()=>register({...options,[key]:{}}),/only local/)
  const a=register(options)
  const b=register({...options,id:'B',run:'run-b'})
  try {
    assert.deepEqual(Object.keys(a).sort(),['check','close','enter','leave','touch'])
    for(let minute=0;minute<180;minute++){
      a.touch()
      const turn=b.enter(true)
      assert.ok(turn.peer('A','(12) Game | Facebook',url,now()))
      assert.ok(!turn.peer('A',options.title,url))
      assert.ok(!turn.peer('A',options.title,url,now()+1))
      b.check()
      b.leave()
      advance(60000)
    }
    a.enter(true)
    a.check()
  } finally {a.close();b.close()}
})

test('extended observation keeps the foreground past 30s and then yields in order',t=>{
  const {bind,advance,now}=fixture(t)
  const a=bind('A'), b=bind('B'), c=bind('C')
  const turn=a.enter(true,45)
  assert.equal(turn.until,now()+45000)
  assert.equal(b.enter(true).position,1)
  assert.equal(c.enter(true).position,2)
  advance(31000)
  a.check()
  assert.equal(c.enter(true).position,2)
  advance(14000)
  assert.throws(()=>a.check(),/expired/)
  assert.equal(b.enter(true).busy,false)
  assert.equal(a.enter(true).position,2)
  b.leave()
  assert.equal(c.enter(true).busy,false)
})
