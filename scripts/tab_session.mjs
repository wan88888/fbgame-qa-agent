// Data only. The desktop session retains every browser handle and decides
// whether to make one native tool call. This module never invokes a driver.
import { Buffer } from 'node:buffer'
import { readFileSync, appendFileSync, writeFileSync, realpathSync, lstatSync } from 'node:fs'
import { basename, join, resolve } from 'node:path'
import { randomUUID } from 'node:crypto'

export const version = 'V2.2.0'
const requireState = (condition, reason) => { if (!condition) throw Error(reason) }
const stable = row => row?.providerTabId || row?.id
const normalized = text => text.normalize('NFKC').trim().toLowerCase().replace(/\s+/g,' ')

// Remove only a leading Facebook notification counter. Retain the site
// suffix for subsequent checks so a change of site is not treated as a badge.
function titleKey(title) {
  if (!title) return ''
  const value = normalized(title)
  return /[|∣·-]\s*facebook$/.test(value) ? value.replace(/^\(\d+\+?\)\s+/, '') : value
}

function task(run) {
  const text = readFileSync(join(run,'TestTask.md'),'utf8')
  const game = text.match(/^\| 游戏名、运行编号 \| (.+?) \/ [^|]+ \|$/m)?.[1]
  const stop = Date.parse(text.match(/^\| 测试计时 \| .*停止实测 (\S+)/m)?.[1])
  requireState(game && Number.isFinite(stop) && stop > Date.now(), 'check task and deadline')
  requireState(lstatSync(join(run,'Evidence')).isDirectory(), 'expected local Evidence directory')
  return {game,stop}
}

// Single-frame mode accepts only the requested clip, never an unchecked
// viewport image. Chrome may return JPEG rather than PNG.
function dimensions(bytes,ext) {
  if (ext==='png' && bytes.length>=24) return [bytes.readUInt32BE(16),bytes.readUInt32BE(20)]
  if (ext==='jpg') {
    for (let p=2; p+9<bytes.length && bytes[p]===255;) {
      const marker=bytes[p+1]
      if (marker===0xda || marker===0xd9) break
      if ([0xc0,0xc1,0xc2].includes(marker)) return [bytes.readUInt16BE(p+7),bytes.readUInt16BE(p+5)]
      const size=bytes.readUInt16BE(p+2)
      if (size<2) break
      p+=2+size
    }
  }
  throw Error('invalid single frame')
}

const pointOK = p => Array.isArray(p) && p.length===2 && p.every(Number.isFinite)
const contains = (g,p) => pointOK(p) && p[0]>=0 && p[1]>=0 && p[0]<g.width && p[1]<g.height

const optional = error => {
  if (!['ERR_UNKNOWN_BUILTIN_MODULE','ERR_MODULE_NOT_FOUND'].includes(error.code)) throw error
  return null
}

// Metadata is copied into an immutable comparison key. Never retain a tab
// object, a command, user-entered text, or an executable callback.
function identity(row) {
  const id=stable(row)
  requireState((typeof id==='string' || Number.isSafeInteger(id)) && id &&
    typeof row?.title==='string' && row.title.trim() && typeof row.url==='string' && row.url,
    'missing tab identity')
  return JSON.stringify([String(id),titleKey(row.title),row.url])
}

function focus(state) {
  const {front,nextOpened}=state
  if (!front || !Number.isSafeInteger(front.opened) || front.opened<=0 || front.opened>state.at ||
      !(nextOpened===null || (Number.isSafeInteger(nextOpened) && nextOpened>0 &&
        nextOpened<front.opened))) return null
  return {key:identity(front), time:front.opened}
}

function same(a,b) {
  return a.signature===b.signature && a.epoch?.key===b.epoch?.key && a.epoch?.time===b.epoch?.time
}

function picture(bytes,geo,vision) {
  requireState(bytes instanceof Uint8Array,'missing scoped image')
  const data=Buffer.from(bytes)
  const ext=data.toString('hex',0,8)==='89504e470d0a1a0a' ? 'png' :
    data.toString('hex',0,3)==='ffd8ff' ? 'jpg' : null
  requireState(ext,'unsupported single frame')
  const [width,height]=dimensions(data,ext)
  requireState(Math.abs(width-geo.width)<=2 && Math.abs(height-geo.height)<=2,
    'unexpected clip size')
  let view
  if (vision && ext==='png') {
    try { view=vision.profile(data) } catch (error) {
      if (error.message!=='unsupported PNG') throw error
    }
  }
  return {bytes:data,ext,view}
}

export async function bindSession(options) {
  requireState(options && Object.keys(options).every(k=>['run','initial'].includes(k)),
    'pass only run and initial frame data')
  const run=realpathSync(options.run)
  const {game,stop}=task(run)
  const root=resolve(run,'../../..')
  requireState(basename(root)==='validation' && basename(resolve(run,'../..'))===version,
    'use current validation run')
  const first=options.initial?.before
  const key=identity(first)
  const id=first.id, provider=first.providerTabId, title=titleKey(first.title)
  requireState(id && title.replace(/\s*[|∣·-]\s*facebook$/,'')===normalized(game),'game and tab title differ')
  const [locks,vision]=await Promise.all([
    import('./tab_leases.mjs').catch(optional),import('./tab_frames.mjs').catch(optional)
  ])
  // Every session in this checkout shares the same registry, even if their
  // desktop workers have different process-local temporary directories.
  const lease=locks?.register({id:stable(first),run,stop,title,url:first.url,
    dir:join(root,'.tab-sessions')})
  const session=randomUUID().slice(0,8)
  const log=data=>appendFileSync(join(run,'tab-events.jsonl'),
    JSON.stringify({at:Date.now(),session,...data})+'\n',{mode:0o600})
  let health, closed=false, serial=0, recent=[], previous, hold, checked
  let parallel=false, slow=false, lastTarget, streak=0

  function report(mode,reason) {
    if (health?.mode!==mode || health?.reason!==reason) {
      health=Object.freeze({mode,reason})
      log({event:'preflight',mode,reason})
    }
  }

  function inspect(state) {
    requireState(state?.id===id && state.providerTabId===provider && identity(state)===key,
      'tab identity changed')
    const {geo:g,at}=state
    requireState(Number.isSafeInteger(at) && at>0 && at<=Date.now() && at<stop,'invalid time')
    const coords=['x','y','width','height','vw','vh','sx','sy','dpr'].map(k=>g?.[k])
    requireState(coords.every(Number.isFinite) && g.width>0 && g.height>0 && g.x>=0 && g.y>=0 &&
      g.x+g.width<=g.vw && g.y+g.height<=g.vh && g.dpr>0 && typeof g.hidden==='boolean',
      'region outside viewport')
    let epoch=focus(state)
    if (epoch && String(stable(state.front))===String(stable(state))) {
      requireState(epoch.key===key,'foreground identity changed')
      if (g.hidden) epoch=null
    } else if (!g.hidden) epoch=null
    return {at,epoch,active:epoch?.key===key && !g.hidden,signature:JSON.stringify([...coords,g.hidden])}
  }

  function read(sample) {
    const a=inspect(sample?.before), b=inspect(sample?.after)
    requireState(sample.sourceId===id && a.at<=b.at && same(a,b),'frame identity, focus or layout changed')
    const image=picture(sample.bytes,sample.after.geo,vision)
    return {...b,...image,request:a.at,number:++serial}
  }

  function plan(requested=1) {
    requireState(Number.isInteger(requested) && requested>0 && requested<=10,'invalid sample count')
    const cap=health?.mode!=='enhanced' ? 1 : slow ? 2 : parallel ? 6 : 10
    return {frames:Math.min(requested,cap),intervalMs:slow ? 1000 : parallel ? 450 : 220}
  }

  function clear() {
    hold=checked=previous=lastTarget=undefined
    recent=[]
    streak=0
  }

  function release() {
    if (closed) return
    const pending=!!checked, interrupted=pending || !!hold?.switchFrom
    if (interrupted) clear()
    hold=undefined
    lease?.leave()
    if (interrupted) {
      report('blocked','interrupted')
      log({event:'interrupted',pending})
    }
  }

  function guarded(work) {
    requireState(!closed && Date.now()<stop,'session closed or deadline')
    try {return work()} catch (error) {
      const pending=!!checked
      clear()
      lease?.leave()
      report('blocked','recheck')
      log({event:'interrupted',pending})
      throw error
    }
  }

  function requireHold() {
    requireState(hold && hold.until>Date.now(),'foreground reservation required')
    lease.check(true)
  }

  function publish(series) {
    const last=series.at(-1)
    requireState(Date.now()-last.at<5000,'stale observation')
    const enhanced=series.every(f=>!!f.view)
    if (!lease || !provider) report('observe-only','no-shared-binding')
    else if (!last.epoch) report('observe-only','unknown-focus')
    else report(enhanced?'enhanced':'single',enhanced?'scoped-png':'single-frame')
    const result=enhanced ? vision.assess(series,last.active) :
      {keys:series.map((_,i)=>i),hints:last.active?[]:['background-unverified'],still:false}
    slow=series.some(f=>f.at-f.request>1000)
    if (slow) result.hints.push('slow-capture')
    if (checked && checked.target && result.still && !result.hints.includes('sampling-gap')) {
      streak=checked.target===lastTarget ? streak+1 : 1
      lastTarget=checked.target
      if (streak>=3) result.hints.push('no-progress-check-gesture')
    } else if (checked || !previous || !same(previous,last) || !result.still ||
      vision.difference(previous.view,last.view)>=.002) {
      lastTarget=undefined
      streak=0
    }
    recent=series
    previous=last
    const summary={event:'sample',mode:health.mode,active:last.active,parallel,
      hints:result.hints,keys:result.keys.map(i=>series[i].number),
      frames:series.map(({number,request,at})=>({number,request,at}))}
    log(summary)
    return summary
  }

  function collect(samples,limit) {
    const batch=Array.isArray(samples)?samples:[samples]
    requireState(batch.length>0 && batch.length<=limit,'check sampling budget')
    const series=batch.map(read)
    requireState(series.every((frame,i)=>!i ||
      (same(frame,series[0]) && frame.request>=series[i-1].at)),'discontinuous observation')
    requireState(series.length===1 || series.every(f=>!!f.view),'single frame only')
    return series
  }

  function observe(samples) {
    return guarded(()=>{
      requireState(!checked,'finish or interrupt pending check')
      if (hold) requireHold()
      else if (lease) {
        const ticket=lease.enter(false,0,{observe:true})
        requireState(!ticket.busy,'binding busy')
        parallel=ticket.count>1
      }
      try {
        const series=collect(samples,plan(10).frames)
        const first=series[0]
        if (hold) {
          requireState(first.active && first.request>=hold.start,'foreground unavailable')
          if (hold.switchFrom) {
            requireState(first.epoch.time>hold.switchFrom,'new focus not confirmed')
            hold.switchFrom=null
          } else {
            requireState(same(first,hold.state),'focus or layout changed during reservation')
          }
          hold.state=first
        }
        lease?.check(!!hold)
        return publish(series)
      } finally {
        if (!hold) lease?.leave()
      }
    })
  }

  function claim(state,seconds=15) {
    return guarded(()=>{
      requireState(!hold && lease && provider && previous &&
        ['single','enhanced'].includes(health.mode),'observe again or coordination unavailable')
      requireState(Number.isInteger(seconds) && seconds>0 && seconds<=60,'invalid reservation')
      const current=inspect(state)
      requireState(current.epoch && current.at>=previous.at && Date.now()-current.at<2500,
        'unverified focus or stale snapshot')
      const ticket=lease.enter(true,seconds)
      if (ticket.busy) {
        log({event:'busy',position:ticket.position})
        return ticket
      }
      parallel=ticket.count>1
      if (!current.active) {
        const [source,name,url]=JSON.parse(current.epoch.key)
        requireState(ticket.peer(source,name,url,current.epoch.time),'foreground unavailable')
      }
      lease.check(true)
      requireState(Date.now()-current.at<2500,'stale snapshot')
      hold={start:Date.now(),until:ticket.until,state:current,switchFrom:current.active?null:current.epoch.time}
      log({event:'reserve',handoff:!current.active,holdUntil:ticket.until})
      return {busy:false,requiresFocus:!current.active,holdUntil:ticket.until}
    })
  }

  // One verification covers a single independent native interaction. The
  // caller must supply new pixels before the next decision, even on failure.
  function verify(sample,options={}) {
    return guarded(()=>{
      requireHold()
      requireState(!checked && !hold.switchFrom,'confirm foreground or finish pending check')
      requireState(Object.keys(options).every(k=>['points','keyboard','live','refresh'].includes(k)),
        'unsupported verification field')
      const {points=[],keyboard=false,live=false,refresh=false}=options
      const fresh=read(sample), g=sample.after.geo
      requireState(fresh.active && previous?.active && same(fresh,previous) && same(fresh,hold.state) &&
        fresh.request>=Math.max(hold.start,previous.at) && Date.now()-fresh.at<2000 &&
        Date.now()-previous.at<(live?5000:30000),'observe again before verification')
      requireState([keyboard,live,refresh].every(v=>typeof v==='boolean') && Array.isArray(points) &&
        (keyboard||refresh ? points.length===0 && keyboard!==refresh : [1,2].includes(points.length)) &&
        !(live && refresh),'invalid verification')
      requireState(points.every(p=>contains(g,p)) && (!points.length ||
        (g.hit===true && JSON.stringify(g.points)===JSON.stringify(points))),'outside player or obscured')
      requireState(!keyboard || g.focused===true,'keyboard focus not established')
      if (fresh.view && previous.view) {
        requireState(!fresh.view.flat && !previous.view.flat &&
          vision.difference(fresh.view,previous.view)<(live ? .35 : .03) &&
          (live || points.every(p=>vision.sameControl(previous.view,fresh.view,p,.03))),
          'scene changed or blank')
      } else {
        requireState(!live && fresh.bytes.equals(previous.bytes),'single frame changed')
      }
      requireHold()
      const validUntil=Math.min(hold.until-1000,fresh.at+2000)
      requireState(Date.now()<validUntil,'insufficient reservation time')
      checked={fresh,at:Date.now(),target:points.length?JSON.stringify(points):null}
      log({event:'verified',validUntil})
      return {validUntil,holdUntil:hold.until}
    })
  }

  function finish(samples,{keep=false}={}) {
    return guarded(()=>{
      requireHold()
      requireState(checked && typeof keep==='boolean','verification required')
      const series=collect(samples,plan(10).frames)
      requireState(series[0].active && same(checked.fresh,series[0]) &&
        series[0].request>=checked.at,'post-check focus or layout changed')
      requireHold()
      const result=publish([checked.fresh,...series])
      checked=undefined
      if (!keep) release()
      return result
    })
  }

  let initial
  try {initial=observe(options.initial)} catch (error) {
    lease?.close({handoff:false})
    throw error
  }
  const frame=n=>{
    const f=recent.find(f=>f.number===n)
    requireState(f && !closed,'unknown frame')
    return Buffer.from(f.bytes)
  }
  return Object.freeze({
    initial,get health(){return health},observe,plan,claim,verify,finish,frame,release,
    save(n) {
      const bytes=frame(n)
      const name='tab-'+session+'-'+n+'.'+recent.find(f=>f.number===n).ext
      const path=join(run,'Evidence')
      requireState(lstatSync(path).isDirectory(),'invalid evidence folder')
      writeFileSync(join(path,name),bytes,{flag:'wx',mode:0o600})
      return 'Evidence/'+name
    },
    close({handoff=true}={}) {
      if (closed) return
      closed=true
      lease?.close({handoff:handoff===true && !checked && !hold?.switchFrom && health.mode!=='blocked'})
      clear()
    }
  })
}
