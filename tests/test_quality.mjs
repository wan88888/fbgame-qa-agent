// Offline rendering and filters use only embedded aggregate data and local links.
import test from 'node:test'
import assert from 'node:assert/strict'
import { readFileSync } from 'node:fs'
import { runInNewContext } from 'node:vm'

const source = readFileSync(new URL('../templates/reports/quality.html', import.meta.url), 'utf8')
const script = source.match(/<script>([\s\S]+?)<\/script>/)[1]

function screen(rows) {
  function node() {
    return {
      children:[], value:'', style:{}, classList:{toggle(){}},
      setAttribute(k,v){this[k]=v},
      append(...items){this.children.push(...items)},
      replaceChildren(...items){this.children=items}
    }
  }
  const ids = Object.fromEntries([...source.matchAll(/ id="([^"]+)"/g)].map(m=>[m[1],node()]))
  const n = rows.filter(r=>r.status==='已配对').length
  const metric = {n,d:n,value:n?1:null}
  ids.data.textContent=JSON.stringify({
    rows, generated:'2026-12-30T00:00:00+08:00', selected:rows.length, eligible:rows.length,
    reports:n, gaps:{}, inputs:{}, scope:'全部日期',
    summary:{games:n,pairs:n,firstPass:metric,fixRate:metric,regressions:metric,ranking:[],
      categories:n?{'自检漏检':1}:{},issues:n,devNew:0,inconclusive:0,pendingFixes:0,
      pendingFirst:0,unlinked:n,severeMisses:0,incompleteRetests:0}
  })
  runInNewContext(script,{document:{getElementById:id=>ids[id],createElement:node}},{timeout:2000})
  return ids
}

test('no sample never renders fabricated percentages',()=>{
  const ids=screen([])
  assert.deepEqual(ids.metrics.children.map(m=>m.children[1].textContent),['—','—','—','—'])
  assert.match(ids.notice.textContent,/暂无已确认同包/)
})

test('quality filters, reverse links and reset leave the aggregate unchanged',()=>{
  const row={game:'Demo',build:'1',number:'A',day:'2026-12-17',verdict:'FAIL',valid:1,choices:[]}
  const ids=screen([{...row,status:'待核同包'},{
    ...row,status:'已配对',first:'是',fixes:{},devStates:{},retests:0,incomplete:0,
    engineering:[{id:'BUG-001',refs:['F11'],review:'待查玩家路径',linked:[]}],
    findings:[{id:'Q-01',dev:'',category:'自检漏检',code:'F09',topic:''}]
  }])
  const click=label=>ids.views.children.find(b=>b.textContent===label).onclick()
  click('待复核')
  assert.equal(ids.total.textContent,'1 / 2 轮')
  ids.query.value='f11'
  ids.query.oninput()
  assert.equal(ids.total.textContent,'1 / 2 轮')
  click('待配对')
  assert.equal(ids.total.textContent,'0 / 2 轮')
  ids.reset.onclick()
  assert.equal(ids.total.textContent,'2 / 2 轮')
  ids.category.value='自检漏检'
  ids.category.onchange()
  assert.equal(ids.total.textContent,'1 / 2 轮')
  assert.ok(ids.runs.children[0].open)
  assert.equal(ids.metrics.children[0].children[1].textContent,'100.0%')
})
