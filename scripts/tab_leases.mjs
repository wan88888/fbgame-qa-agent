// A shared, local registry. Only hashes, random tokens and queue metadata persist.
import { DatabaseSync } from 'node:sqlite'
import { createHash, randomUUID } from 'node:crypto'
import { userInfo } from 'node:os'
import { join, relative, sep } from 'node:path'
import { fileURLToPath } from 'node:url'
import { mkdirSync, lstatSync, realpathSync } from 'node:fs'

const digest = value => createHash('sha256').update(value).digest('hex')
// Share the project registry even when desktop workers have different TMPDIRs.
const validation = fileURLToPath(new URL('../validation/', import.meta.url))
const mainDir = join(validation,'.tab-sessions')
export const version = 'V2.3.2'
const SESSION = 120_000
const TURN_SECONDS = 15
const WAIT = 30_000
const HANDOFF = 60_000

function validId(id) {
  if (typeof id === 'string') return id.length > 0 && id === id.trim()
  return Number.isSafeInteger(id) && id > 0
}

function identity(id, title, url) {
  if (!validId(id) || typeof title !== 'string' || !title.trim() ||
      typeof url !== 'string' || !url.trim()) return null
  const name = title.normalize('NFKC').trim().toLowerCase().replace(/\s+/g,' ')
  const key = /[|∣·-]\s*facebook$/.test(name) ? name.replace(/^\(\d+\+?\)\s+/, '') : name
  return digest(JSON.stringify([String(id), key, url]))
}

// Migrate the existing V2.1.0 registry in-place under the same process lock.
// An older binding without a verified identity cannot issue a handoff.
function initialize(db) {
  db.exec(`CREATE TABLE IF NOT EXISTS tabs (
    tab TEXT PRIMARY KEY, job TEXT UNIQUE, owner TEXT UNIQUE, expires INTEGER,
    busy INTEGER DEFAULT 0, exclusive INTEGER DEFAULT 0, identity TEXT
  );
  CREATE TABLE IF NOT EXISTS handoffs (
    tab TEXT, recipient TEXT, issuer TEXT, identity TEXT NOT NULL, ended INTEGER NOT NULL,
    PRIMARY KEY(tab,recipient)
  );
  CREATE TABLE IF NOT EXISTS waiting (
    seq INTEGER PRIMARY KEY, owner TEXT UNIQUE NOT NULL, expires INTEGER NOT NULL
  )`)
  if (!db.prepare('PRAGMA table_info(tabs)').all().some(column => column.name === 'identity')) {
    db.exec('ALTER TABLE tabs ADD COLUMN identity TEXT')
  }
  if (!db.prepare('PRAGMA table_info(handoffs)').all().some(column => column.name === 'issuer')) {
    db.exec('ALTER TABLE handoffs ADD COLUMN issuer TEXT')
  }
}

export function register(options) {
  if (!options || Object.keys(options).some(k=>!['id','run','stop','title','url','dir','clock'].includes(k))) {
    throw Error('only local queue parameters are accepted')
  }
  // stop is optional. Only the expiring ownership records have finite defaults.
  let {id, run, stop = Number.MAX_SAFE_INTEGER, title, url, dir = mainDir, clock = Date.now} = options
  if (!validId(id) || typeof run !== 'string' || !run.trim()) throw Error('invalid tab or run identifier')
  if (dir===mainDir) {
    if (clock !== Date.now) throw Error('invalid project clock')
    run=realpathSync(run)
    const parts=relative(realpathSync(validation),run).split(sep)
    if (parts.length !== 3 || parts[0].startsWith('.') || !identity(id,title,url) ||
        !lstatSync(join(run,'TestTask.md')).isFile() || !lstatSync(join(run,'Evidence')).isDirectory()) {
      throw Error('invalid run or incomplete binding identity')
    }
  }
  mkdirSync(dir, {recursive: true, mode: 0o700})
  const stat = lstatSync(dir)
  if (!stat.isDirectory() || (userInfo().uid >= 0 && (stat.uid !== userInfo().uid || (stat.mode & 0o077)))) {
    throw Error('unsafe lock directory')
  }
  const token = randomUUID()
  const tab = digest(String(id))
  const job = digest(run)
  const fingerprint = identity(id, title, url)
  const db = new DatabaseSync(join(dir, 'leases.sqlite'))
  let closed = false
  let ownerState
  let currentTicket

  function removeOwner(owner) {
    db.prepare('DELETE FROM tabs WHERE owner=?').run(owner)
    db.prepare('DELETE FROM handoffs WHERE recipient=?').run(owner)
    db.prepare('DELETE FROM waiting WHERE owner=?').run(owner)
  }

  function retire(owner, ended) {
    // Only sessions that existed before this owner retired get permission.
    // A handoff allows activating one's own tab, never input on the retired tab.
    db.prepare(`INSERT OR REPLACE INTO handoffs(tab,recipient,issuer,identity,ended)
      SELECT src.tab, dest.owner, src.owner, src.identity, ?
      FROM tabs src JOIN tabs dest ON src.owner <> dest.owner
      WHERE src.owner=? AND src.identity IS NOT NULL AND dest.identity IS NOT NULL
        AND dest.expires > ?`).run(ended, owner, ended)
    removeOwner(owner)
  }

  function transaction(fn, setup = false) {
    if (closed) throw Error('closed')
    db.exec('BEGIN IMMEDIATE')
    try {
      if (setup) initialize(db)
      const now = clock()
      // Count from the actual expiry, not from the next visit to this database.
      for (const row of db.prepare('SELECT owner,expires FROM tabs WHERE expires<=?').all(now)) {
        retire(row.owner, row.expires)
      }
      db.prepare('DELETE FROM handoffs WHERE ended<=?').run(now-HANDOFF)
      db.prepare('DELETE FROM waiting WHERE expires<=? OR owner NOT IN (SELECT owner FROM tabs)').run(now)
      const result = fn(now)
      db.exec('COMMIT')
      return result
    } catch (e) {
      db.exec('ROLLBACK')
      throw e
    }
  }
  try {
    db.exec('PRAGMA busy_timeout=1500')
    transaction(now => {
      if (!Number.isSafeInteger(stop) || stop <= now) throw Error('invalid binding or deadline')
      if ((title!==undefined || url!==undefined) && !fingerprint) throw Error('incomplete binding identity')
      const ok = db.prepare('INSERT OR IGNORE INTO tabs(tab,job,owner,expires,identity) VALUES (?,?,?,?,?)')
        .run(tab, job, token, Math.min(stop, now + SESSION), fingerprint)
      if (!ok.changes) throw Error('tab or run already bound')
      db.prepare('DELETE FROM handoffs WHERE tab=?').run(tab)
    }, true)
    ownerState = db.prepare('SELECT busy,exclusive,expires FROM tabs WHERE owner=?')
  } catch (error) {
    db.close()
    throw error
  }

  function active(now) {
    if (closed) throw Error('closed')
    if (now >= stop) throw Error('deadline')
    const own = ownerState.get(token)
    if (!own || own.expires <= now) throw Error('expired binding')
    return own
  }

  function check() {
    if (!currentTicket) throw Error('expired operation')
    const own = active(clock())
    const now = clock()
    if (own.expires <= now || own.busy <= now || own.exclusive <= now) throw Error('expired operation')
  }

  function peer(selected, selectedTitle, selectedURL, lastOpenedMs) {
    const expected = identity(selected, selectedTitle, selectedURL)
    if (closed || !expected) return false
    const source = digest(String(selected))
    return transaction(now => {
      const own = active(now)
      if (own.busy <= now || own.exclusive <= now) return false
      const live = db.prepare('SELECT identity FROM tabs WHERE tab=? AND owner<>?').get(source,token)
      if (!fingerprint || !Number.isSafeInteger(lastOpenedMs) ||
          lastOpenedMs <= 0 || lastOpenedMs > now) return false
      if (live) return live.identity === expected
      const grant = db.prepare('SELECT ended FROM handoffs WHERE tab=? AND recipient=? AND identity=?')
        .get(source, token, expected)
      // If the user has focused this page again, its old permission is void.
      return !!grant && lastOpenedMs <= grant.ended && grant.ended <= now
    })
  }

  return {
    // Keep a live registration during read-only work. This never acquires
    // or extends the foreground turn, nor does it cancel a waiting request.
    touch() {
      return transaction(now=>{
        active(now)
        const expires=Math.min(stop,now+SESSION)
        db.prepare('UPDATE tabs SET expires=? WHERE owner=?').run(expires,token)
        return expires
      })
    },
    enter(foreground, seconds = TURN_SECONDS) {
      if (foreground!==true || !Number.isInteger(seconds) || seconds < 1 || seconds > 60) throw Error('invalid lease')
      return transaction(now => {
        active(now)
        db.prepare('UPDATE tabs SET expires=? WHERE owner=?').run(Math.min(stop,now+SESSION),token)
        const peers = db.prepare('SELECT busy,exclusive FROM tabs WHERE owner<>?').all(token)
        const blocked = peers.some(other => other.exclusive > now || other.busy > now)
        // A retry keeps its position. An abandoned request cannot stall the
        // queue forever. The holder cannot renew ahead of a waiting peer.
        const expires=Math.min(stop, Math.max(now,...peers.map(row=>row.exclusive))+WAIT)
        db.prepare(`INSERT INTO waiting(owner,expires) VALUES (?,?)
          ON CONFLICT(owner) DO UPDATE SET expires=excluded.expires`).run(token,expires)
        const queue=db.prepare('SELECT owner FROM waiting ORDER BY seq').all()
        const position=queue.findIndex(row=>row.owner===token)+1
        if (blocked || position!==1) {
          // A holder requesting another turn yields immediately to queued peers.
          db.prepare('UPDATE tabs SET busy=0,exclusive=0 WHERE owner=?').run(token)
          currentTicket=undefined
          return {busy:true,position,expires}
        }
        db.prepare('DELETE FROM waiting WHERE owner=?').run(token)
        const until = Math.min(stop, now + seconds*1000)
        db.prepare('UPDATE tabs SET busy=?,exclusive=? WHERE owner=?')
          .run(until, until, token)
        const ticket=Symbol()
        currentTicket=ticket
        return {busy:false, count:peers.length + 1, until,
          peer:(...args)=>currentTicket===ticket && peer(...args)}
      })
    },
    check,
    leave() {
      currentTicket=undefined
      transaction(() => {
        db.prepare('DELETE FROM waiting WHERE owner=?').run(token)
        db.prepare('UPDATE tabs SET busy=0,exclusive=0 WHERE owner=?').run(token)
      })
    },
    close({handoff = true} = {}) {
      if (closed) return
      try {
        transaction(now => {
          if (handoff === true) return retire(token,now)
          // Failed preflight or explicit interruption. Revoke this generation's
          // grant even if a peer already observed its timeout and cleared it.
          db.prepare('DELETE FROM handoffs WHERE issuer=?').run(token)
          removeOwner(token)
        })
      } finally {
        closed = true
        db.close()
      }
    }
  }
}
