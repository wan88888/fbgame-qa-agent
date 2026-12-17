// Downsample only for comparison. Never re-encode the original evidence.
// The enhanced decoder expects non-interlaced, 8-bit RGB(A) PNG.
import { inflateSync } from 'node:zlib'
import { Buffer } from 'node:buffer'

export function profile(png) {
  const b = Buffer.from(png)
  if (b.length < 40 || b.toString('hex',0,8) !== '89504e470d0a1a0a' ||
      b.toString('ascii',12,16) !== 'IHDR') throw Error('expected PNG')
  const width = b.readUInt32BE(16), height = b.readUInt32BE(20)
  const channels = b[25] === 2 ? 3 : b[25] === 6 ? 4 : 0
  if (!width || !height || width*height > 5000000 || b[24] !== 8 ||
      !channels || b[26] || b[27] || b[28]) throw Error('unsupported PNG')
  const parts = []
  for (let p=8; p+12<=b.length;) {
    const size = b.readUInt32BE(p)
    if (p+12+size > b.length) throw Error('truncated PNG')
    if (b.toString('ascii',p+4,p+8) === 'IDAT') parts.push(b.subarray(p+8,p+8+size))
    p += size+12
  }
  const stride = width*channels
  const length = (stride+1)*height
  const raw = inflateSync(Buffer.concat(parts), {maxOutputLength:length})
  if (raw.length !== length) throw Error('invalid PNG length')
  const pixels = []
  let dark = 0, light = 0
  const dx = Math.max(1, Math.floor(width/80)), dy = Math.max(1, Math.floor(height/60))
  for (let y=0; y<height; y++) {
    const row = y*(stride+1)+1
    const f = raw[row-1]
    if (f > 4) throw Error('invalid PNG filter')
    for (let i=0; f && i<stride; i++) {
      const k = row+i
      const a = i>=channels ? raw[k-channels] : 0
      const b = y ? raw[k-stride-1] : 0
      if (f === 1) raw[k] += a
      if (f === 2) raw[k] += b
      if (f === 3) raw[k] += (a+b)>>1
      if (f === 4) {
        const c = y && i>=channels ? raw[k-stride-1-channels] : 0
        const pa = Math.abs(b-c), pb = Math.abs(a-c), pc = Math.abs(a+b-2*c)
        raw[k] += pa<=pb && pa<=pc ? a : pb<=pc ? b : c
      }
    }
    if (y%dy) continue
    for (let i=0; i<stride; i+=channels*dx) {
      const k = row+i, r=raw[k], g=raw[k+1], blue=raw[k+2]
      pixels.push(r,g,blue)
      dark += Math.max(r,g,blue) < 14
      light += Math.min(r,g,blue) > 241
    }
  }
  const count = pixels.length/3
  const flat = dark/count >= 0.98 ? 'near-black' : light/count >= 0.98 ? 'near-white' : null
  return {width,height,pixels,flat}
}

export function difference(a,b) {
  if (!a || a.width !== b.width || a.height !== b.height) return 1
  let changed = 0
  for (let i=0; i<a.pixels.length; i+=3) {
    if (Math.abs(a.pixels[i]-b.pixels[i]) + Math.abs(a.pixels[i+1]-b.pixels[i+1])
      + Math.abs(a.pixels[i+2]-b.pixels[i+2]) > 48) changed++
  }
  return changed/(a.pixels.length/3)
}

export function assess(frames, active) {
  const hints = new Set(), keys = new Set([0,frames.length-1])
  let anchor = 0
  for (let i=0; i<frames.length; i++) {
    const cur = frames[i].view
    if (cur.flat && active) hints.add(cur.flat)
    if (!i) continue
    if (frames[i].at - frames[i-1].at > 1600) hints.add('sampling-gap')
    if (cur.flat !== frames[i-1].view.flat || difference(frames[anchor].view,cur) >= .012) {
      keys.add(i-1)
      keys.add(i)
      anchor = i
    }
    if (active && i>=2 && difference(cur, frames[i-2].view)<.003 &&
        difference(cur, frames[i-1].view)>.12) hints.add('scene-return')
  }
  const still = frames.every(f=>difference(frames[0].view,f.view)<.002)
  if (!active) hints.add('background-unverified')
  if (active && still && frames.at(-1).at-frames[0].at>=1800) hints.add('static-sample')
  return {keys:[...keys].sort((a,b)=>a-b), hints:[...hints], still}
}

// Cursor animations elsewhere can change a few pixels. Require the actual
// control neighbourhood to remain stable even for a globally similar frame.
export function sameControl(a,b,[x,y],threshold=.002) {
  if (difference(a,b)>=threshold) return false
  const dx = Math.max(1,Math.floor(a.width/80)), dy = Math.max(1,Math.floor(a.height/60))
  const cols = Math.ceil(a.width/dx)
  for (let k=0; k<a.pixels.length; k+=3) {
    if (Math.abs((k/3%cols)*dx-x)>20 || Math.abs(Math.floor(k/3/cols)*dy-y)>20) continue
    for (let n=k; n<k+3; n++) if (Math.abs(a.pixels[n]-b.pixels[n])>12) return false
  }
  return true
}
