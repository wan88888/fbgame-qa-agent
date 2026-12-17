// A shared, local registry. No URLs, game titles, inputs or screenshots.
import { DatabaseSync } from 'node:sqlite'
import { createHash, randomUUID } from 'node:crypto'
import { tmpdir, homedir, userInfo } from 'node:os'
import { join } from 'node:path'
import { mkdirSync, lstatSync } from 'node:fs'

const digest = value => createHash('sha256').update(value).digest('hex')
const mainDir = join(tmpdir(), 'fbgame-qa-' + digest(homedir()).slice(0,16))
const SESSION = 120_000
const OPERATION = 25_000
const WAIT = 30_000
const HANDOFF = 60_000

function identity(id, title, url) {
  if (!id || !title || !url || typeof title !== 'string' || typeof url !== 'string') return null
  return digest(JSON.stringify([String(id), title, url]))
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

export function register({id, run, stop, title, url, dir = mainDir, clock = Date.now}) {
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
  let observingUntil = 0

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
      if (!id || !run || !Number.isFinite(stop) || stop <= now) throw Error('invalid binding or deadline')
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

  function check(foreground = false) {
    const own = active(clock())
    const now = clock()
    if (own.expires <= now || (own.busy <= now && observingUntil <= now) ||
        (foreground && (own.busy <= now || own.exclusive <= now))) throw Error('expired operation')
  }

  function peer(selected, selectedTitle, selectedURL, lastOpenedMs) {
    if (!selected || closed) return false
    const source = digest(String(selected))
    const expected = identity(selected, selectedTitle, selectedURL)
    return transaction(now => {
      const own = active(now)
      if (own.busy <= now || own.exclusive <= now) return false
      const live = db.prepare('SELECT identity FROM tabs WHERE tab=? AND owner<>?').get(source,token)
      if (live) {
        // Only unlabelled legacy callers retain ID-only checks against each other.
        if (!fingerprint) return !live.identity && selectedTitle===undefined && selectedURL===undefined
        return !!expected && live.identity === expected
      }
      if (!expected || !Number.isSafeInteger(lastOpenedMs) || lastOpenedMs <= 0) return false
      const grant = db.prepare('SELECT ended FROM handoffs WHERE tab=? AND recipient=? AND identity=?')
        .get(source, token, expected)
      // If the user has focused this page again, its old permission is void.
      return !!grant && lastOpenedMs <= grant.ended && grant.ended <= now
    })
  }

  return {
    // Read-only capture cannot change focus or send input. Its guard checks
    // remain local, so passive sampling never blocks a different tab's input.
    enter(foreground, seconds = 0, {observe = false} = {}) {
      if (typeof observe !== 'boolean' || (observe && (foreground || seconds)) ||
          !Number.isFinite(seconds) || seconds < 0 || seconds > 60) throw Error('invalid lease')
      return transaction(now => {
        const own = active(now)
        db.prepare('UPDATE tabs SET expires=? WHERE owner=?').run(Math.min(stop,now+SESSION),token)
        const peers = db.prepare('SELECT busy,exclusive FROM tabs WHERE owner<>?').all(token)
        const blocked = peers.some(other => other.exclusive > now || (foreground && other.busy > now))
        if (foreground) {
          // A retry keeps its position. An abandoned request cannot stall the
          // queue forever. The holder cannot renew ahead of a waiting peer.
          const expires=Math.min(stop, Math.max(now,...peers.map(row=>row.exclusive))+WAIT)
          db.prepare(`INSERT INTO waiting(owner,expires) VALUES (?,?)
            ON CONFLICT(owner) DO UPDATE SET expires=excluded.expires`).run(token,expires)
          const queue=db.prepare('SELECT owner FROM waiting ORDER BY seq').all()
          const position=queue.findIndex(row=>row.owner===token)+1
          if (blocked || position!==1) return {busy:true,position,expires}
          db.prepare('DELETE FROM waiting WHERE owner=?').run(token)
        } else if (observe ? own.busy > now : blocked || db.prepare('SELECT 1 FROM waiting').get()) {
          return {busy:true}
        }
        const until = Math.min(stop, now + (seconds ? seconds*1000 : OPERATION))
        const exclusive = foreground ? Math.max(until, own.exclusive) : own.exclusive
        db.prepare('UPDATE tabs SET busy=?,exclusive=? WHERE owner=?')
          .run(observe ? 0 : until, exclusive, token)
        observingUntil = observe ? until : 0
        return {busy:false, count:peers.length + 1, until, peer}
      })
    },
    // A single read is sufficient between frames. The session outlives every
    // operation and only the next enter() renews it, never a stale guard.
    check,
    leave(holdUntil = 0) {
      const passive = observingUntil > 0
      observingUntil = 0
      transaction(now => {
        if (!passive) db.prepare('DELETE FROM waiting WHERE owner=?').run(token)
        db.prepare('UPDATE tabs SET busy=0,exclusive=min(exclusive,?) WHERE owner=?')
          .run(holdUntil > now ? holdUntil : 0, token)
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
