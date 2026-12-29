// V3.0.0: one local project is one shared Facebook account. No browser access.
import { DatabaseSync } from 'node:sqlite'
import { createHash, randomUUID } from 'node:crypto'
import { userInfo } from 'node:os'
import { join, relative, sep } from 'node:path'
import { fileURLToPath } from 'node:url'
import { mkdirSync, lstatSync, realpathSync } from 'node:fs'

export const version = 'V3.0.0'
const validation = fileURLToPath(new URL('../validation/', import.meta.url))
const dir = join(validation, '.tab-sessions')
const digest = value => createHash('sha256').update(value).digest('hex')
const SESSION = 120_000
const HOUR = 3600_000
// Internal conservative test budgets, not platform limits.
const budgets = {ad: [6, HOUR], quote: [6, HOUR], purchase: [1, 24 * HOUR]}
const outcomes = ['ok', 'cancelled', 'expected-failure', 'failed', 'no-fill', 'unknown', 'restricted']

function requireValue(ok, message) {
  if (!ok) throw Error(message)
}

function jobKey(run) {
  requireValue(typeof run === 'string' && !!run.trim(), 'invalid run')
  const path = realpathSync(run)
  const parts = relative(realpathSync(validation), path).split(sep)
  requireValue(parts.length === 3 && !parts[0].startsWith('.') &&
    lstatSync(join(path,'TestTask.md')).isFile() && lstatSync(join(path,'Evidence')).isDirectory(),
    'invalid run or incomplete records')
  return digest(path)
}

function identity({id, title, url}) {
  requireValue((typeof id === 'string' ? !!id && id === id.trim() : Number.isSafeInteger(id) && id > 0)
    && typeof title === 'string' && !!title.trim() && typeof url === 'string' && !!url.trim(),
    'incomplete binding identity')
  const name = title.normalize('NFKC').trim().toLowerCase().replace(/\s+/g,' ')
  const key = /[|∣·-]\s*facebook$/.test(name) ? name.replace(/^\(\d+\+?\)\s+/, '') : name
  return digest(JSON.stringify([String(id), key, url]))
}

function transaction(fn) {
  requireValue(lstatSync(validation).isDirectory(), 'unsafe validation directory')
  mkdirSync(dir, {recursive:true, mode:0o700})
  const stat = lstatSync(dir)
  requireValue(stat.isDirectory() && (userInfo().uid < 0 ||
    (stat.uid === userInfo().uid && !(stat.mode & 0o077))), 'unsafe lock directory')
  const path = join(dir,'leases.sqlite')
  const file = lstatSync(path,{throwIfNoEntry:false})
  requireValue(!file || (file.isFile() && file.nlink === 1), 'unsafe registry')
  const db = new DatabaseSync(path)
  try {
    db.exec('PRAGMA busy_timeout=3000; BEGIN IMMEDIATE')
    const now = Date.now()
    db.exec(`CREATE TABLE IF NOT EXISTS games(
      seq INTEGER PRIMARY KEY AUTOINCREMENT, job TEXT UNIQUE, owner TEXT UNIQUE,
      expires INTEGER NOT NULL, active INTEGER DEFAULT 0, identity TEXT
    );
    CREATE UNIQUE INDEX IF NOT EXISTS one_game ON games(active) WHERE active=1;
    CREATE TABLE IF NOT EXISTS events(
      seq INTEGER PRIMARY KEY AUTOINCREMENT, job TEXT, kind TEXT, result TEXT, at INTEGER
    );
    CREATE INDEX IF NOT EXISTS recent ON events(kind,at);
    CREATE INDEX IF NOT EXISTS per_round ON events(job,kind);
    CREATE UNIQUE INDEX IF NOT EXISTS one_pending ON events(result) WHERE result='pending';
    CREATE TABLE IF NOT EXISTS protection(
      id INTEGER PRIMARY KEY CHECK(id=1), streak INTEGER DEFAULT 0, reason TEXT, review TEXT
    );
    INSERT OR IGNORE INTO protection(id) VALUES(1)`)
    // Old versions didn't own an account. Never overlap a still-live legacy session.
    if (db.prepare("SELECT 1 FROM sqlite_master WHERE type='table' AND name='tabs'").get())
      requireValue(!db.prepare('SELECT 1 FROM tabs WHERE expires>?').get(now), 'live legacy session')
    db.prepare('DELETE FROM games WHERE active=0 AND expires<=?').run(now)
    const result = fn(db, now)
    db.exec('COMMIT')
    return result
  } finally {
    // Closing without COMMIT rolls back the entire operation.
    db.close()
  }
}

function pause(db, reason) {
  db.prepare("UPDATE protection SET reason=?,review=? WHERE reason IS NOT 'restricted'")
    .run(reason, randomUUID())
}

function record(db, job, kind, result, now) {
  return db.prepare('INSERT INTO events(job,kind,result,at) VALUES(?,?,?,?)')
    .run(job,kind,result,now).lastInsertRowid
}

function classify(db, result) {
  if (result === 'restricted' || result === 'unknown') pause(db, result)
  else if (result === 'ok') db.exec('UPDATE protection SET streak=0')
  else if (result === 'failed' || result === 'no-fill') {
    db.exec('UPDATE protection SET streak=streak+1')
    if (db.prepare('SELECT streak FROM protection').get().streak >= 2) pause(db,'consecutive')
  }
}

function pending(db) {
  return db.prepare("SELECT seq,job,kind FROM events WHERE result='pending'").get()
}

// A crashed worker may have clicked before losing contact. Never refund a reservation.
function interrupt(db, job) {
  const changed=db.prepare("UPDATE events SET result='unknown' WHERE job=? AND result='pending'").run(job)
  if (changed.changes) pause(db,'unknown')
}

function snapshot(db, now, job) {
  const {reason, review, streak} = db.prepare('SELECT * FROM protection').get()
  const current = db.prepare('SELECT * FROM games WHERE active=1').get()
  const stale = current && current.expires <= now
  const limits = {}
  for (const [kind,[limit,window]] of Object.entries(budgets)) {
    const {used} = db.prepare('SELECT count(*) AS used FROM events WHERE kind=? AND at>?').get(kind,now-window)
    const round = job ? db.prepare('SELECT count(*) AS n FROM events WHERE job=? AND kind=?').get(job,kind).n : null
    limits[kind] = {used, limit, hours:window/HOUR, round}
  }
  const unresolved = pending(db)?.kind ?? null
  return {version, game: !current ? 'idle' : stale ? 'verify-exit' : 'occupied',
    sameRun: job ? current?.job === job : undefined, exitTicket: stale ? current.owner : null,
    waiting:db.prepare('SELECT count(*) AS n FROM games WHERE active=0').get().n,
    reason, review, streak, pending:unresolved, limits}
}

export function status(run) {
  const job = run === undefined ? null : jobKey(run)
  return transaction((db,now)=>snapshot(db,now,job))
}

// Explicit operator recovery. Expiry alone never proves the player page has exited.
export function confirmExit({exitTicket, gameExited}) {
  requireValue(gameExited === true && typeof exitTicket === 'string','verify game exit first')
  return transaction((db,now)=>{
    const row = db.prepare('SELECT * FROM games WHERE owner=? AND active=1 AND expires<=?').get(exitTicket,now)
    requireValue(row,'stale or live exit ticket')
    interrupt(db,row.job)
    db.prepare('DELETE FROM games WHERE owner=?').run(exitTicket)
  })
}

export function reviewHold({review, verified}) {
  requireValue(verified === true && typeof review === 'string','manual verification required')
  return transaction((db,now)=>{
    requireValue(!pending(db) && !db.prepare('SELECT 1 FROM games WHERE active=1').get(),
      'verify exit and reconcile pending actions first')
    const change = db.prepare('UPDATE protection SET reason=NULL,review=NULL,streak=0 WHERE review=?').run(review)
    requireValue(change.changes === 1,'stale or missing review')
    record(db,null,'review','verified',now)
  })
}

export function queueGame(options) {
  requireValue(options && Object.keys(options).every(k=>['run','stop','resume'].includes(k)),
    'only local queue parameters are accepted')
  const {run,stop=Number.MAX_SAFE_INTEGER,resume=false} = options
  const job = jobKey(run)
  const owner = randomUUID()
  const expiry = now => Math.min(now + SESSION, stop)
  let bound, until = 0, checked = false, closed = false

  transaction((db,now)=>{
    requireValue(Number.isSafeInteger(stop) && stop>now, 'invalid deadline')
    const old = db.prepare('SELECT * FROM games WHERE job=?').get(job)
    if (old) {
      requireValue(resume === true && old.active && old.expires <= now,'run already bound')
      interrupt(db,job)
      db.prepare('UPDATE games SET owner=?,expires=? WHERE job=?').run(owner,expiry(now),job)
    } else {
      db.prepare('INSERT INTO games(job,owner,expires) VALUES(?,?,?)').run(job,owner,expiry(now))
    }
  })

  function live(fn, {waiting=false, cleanup=false}={}) {
    requireValue(!closed,'closed')
    return transaction((db,now)=>{
      requireValue(now<stop,'deadline')
      const row = db.prepare('SELECT * FROM games WHERE owner=?').get(owner)
      requireValue(row && row.expires>now,'expired binding')
      requireValue(waiting || row.active,'game is waiting')
      if (!cleanup) {
        const {reason} = db.prepare('SELECT reason FROM protection').get()
        requireValue(reason !== 'restricted','account restricted: stop all play')
      }
      db.prepare('UPDATE games SET expires=? WHERE owner=?').run(expiry(now),owner)
      return fn(db,now,row)
    })
  }

  return {
    poll() {
      return live((db,now,row)=>{
        if (!row.active) {
          const current = db.prepare('SELECT expires FROM games WHERE active=1').get()
          const position = db.prepare('SELECT count(*) AS n FROM games WHERE active=0 AND seq<=?').get(row.seq).n
          if (current || position!==1) return {busy:true, position, verifyExit:!!current && current.expires<=now}
          db.prepare('UPDATE games SET active=1 WHERE owner=?').run(owner)
        }
        return {busy:false, ...snapshot(db,now,job)}
      },{waiting:true})
    },
    bind(tab) {
      // Failed identity checks invalidate any earlier foreground grant.
      bound=undefined
      until=0
      requireValue(tab && Object.keys(tab).every(k=>['id','title','url'].includes(k)),'only binding identity')
      const key = identity(tab)
      live((db,now,row)=>{
        requireValue(!row.identity || row.identity===key,'different player tab')
        db.prepare('UPDATE games SET identity=? WHERE owner=?').run(key,owner)
      })
      bound=key
    },
    touch() { return live((db,now)=>expiry(now)) },
    enter(foreground,seconds=15) {
      requireValue(foreground===true && Number.isInteger(seconds) && seconds>=1 && seconds<=60,'invalid lease')
      until=live((db,now,row)=>{
        requireValue(bound && row.identity===bound,'bind player first')
        requireValue(until<=now,'leave current turn first')
        requireValue(!pending(db),'pending action: reconcile before any input')
        return Math.min(stop,now+seconds*1000)
      })
      checked=false
      return {busy:false,until}
    },
    // Call immediately before one foreground gesture. A sensitive action is charged
    // atomically before the gesture, even if the worker dies before receipt.
    check(kind='play',proof={}) {
      const used=checked
      checked=true
      return live((db,now)=>{
        requireValue(!used && until>now,'expired operation')
        requireValue(!pending(db),'pending action')
        if (kind==='play') return
        requireValue(Object.hasOwn(budgets,kind),'unknown action')
        const {reason,limits}=snapshot(db,now,job)
        requireValue(!reason,'ads and payments paused')
        requireValue(limits[kind].used<limits[kind].limit,'account budget exhausted')
        if (kind==='purchase') {
          requireValue(!limits.purchase.round,'already reserved this round')
          requireValue(proof.authorized===true && proof.testOnly===true && proof.consumable===true &&
            proof.repeatable===true && proof.adNeutral===true,'unsafe test purchase')
        }
        if (kind==='quote') requireValue(proof.cancellable===true,'unsafe checkout')
        return record(db,job,kind,'pending',now)
      })
    },
    finish(id,result) {
      return live((db,now)=>{
        const item=pending(db)
        requireValue(item && item.job===job && item.seq===id,'unknown or completed action')
        requireValue(outcomes.includes(result) && (result!=='no-fill' || item.kind==='ad'),'invalid result')
        db.prepare('UPDATE events SET result=? WHERE seq=?').run(result,id)
        classify(db,result)
        return snapshot(db,now,job)
      },{cleanup:true})
    },
    // Passive, unplanned ad impressions still consume the shared ad budget.
    observeAd(result) {
      requireValue(outcomes.includes(result),'invalid result')
      return live((db,now)=>{
        requireValue(pending(db)?.kind!=='ad','finish the recorded ad instead')
        record(db,job,'ad',result,now)
        classify(db,result)
        return snapshot(db,now,job)
      },{cleanup:true})
    },
    alert(reason) {
      requireValue(['restricted','unknown','reported'].includes(reason),'invalid alert')
      return live((db,now)=>{
        record(db,job,'alert',reason,now)
        pause(db,reason)
        return snapshot(db,now,job)
      },{cleanup:true})
    },
    leave() { until=0 },
    close({gameExited=false}={}) {
      if (closed) return
      transaction((db,now)=>{
        const row=db.prepare('SELECT * FROM games WHERE owner=?').get(owner)
        if (!row) return
        if (row.active) interrupt(db,job)
        if (!row.active || (gameExited===true && row.expires>now))
          db.prepare('DELETE FROM games WHERE owner=?').run(owner)
        else db.prepare('UPDATE games SET expires=0 WHERE owner=?').run(owner)
      })
      closed=true
      until=0
    }
  }
}

if (process.argv[1] && lstatSync(process.argv[1],{throwIfNoEntry:false}) &&
    realpathSync(process.argv[1])===fileURLToPath(import.meta.url)) {
  requireValue(process.argv[2]==='status' && process.argv.length<=4,'usage: node scripts/tab_leases.mjs status [run]')
  const {exitTicket,review,...summary}=status(process.argv[3])
  console.log(JSON.stringify(summary,null,2))
}
