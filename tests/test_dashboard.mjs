// Exercise the actual offline template with a minimal in-memory DOM and synthetic rounds.
import test from 'node:test'
import assert from 'node:assert/strict'
import { readFileSync } from 'node:fs'
import { runInNewContext } from 'node:vm'

const source = readFileSync(new URL('../templates/reports/dashboard.html', import.meta.url), 'utf8')
const script = source.match(/<script>([\s\S]+?)<\/script>/)[1]
const sample = {
  game:'Example', build:'1', day:'2026-12-31', number:'A', mode:'完整提审', phase:'阶段性',
  verdict:'FAIL', cases:{PASS:5, FAIL:1, BLOCKED:1, 'NOT TESTED':1, 'N/A':2},
  issues:{P0:1, P1:0, P2:2, P3:0}, links:{'修复包':'../files/repair.zip'}, version:'V3.4.0'
}
const regression = {
  ...sample, day:'2027-01-01', build:'2', number:'B', mode:'专项回归', phase:'完成',
  verdict:'INCONCLUSIVE', issues:{P0:0,P1:0,P2:0,P3:0},
  regression:{'已验证修复':1,'本轮未复现':1,'仍复现':0,'阻塞':1}, links:{}
}
const pending = {
  ...sample, day:'2026-12-27', game:'Second', number:'C', phase:'已登记', limit:'停止实测',
  issues:null, cases:null, verdict:null, links:{}
}

function screen(rounds,plan) {
  function node() {
    return {
      children:[], classList:{toggle(){}}, style:{}, dataset:{}, value:'',
      setAttribute(k,v){this[k]=v},
      click(){this.onclick()}, focus(){this.focused=true},
      append(...items){this.children.push(...items)},
      replaceChildren(){this.children=[]},
      addEventListener(type,fn){this[type]=fn}
    }
  }
  const ids = Object.fromEntries([...source.matchAll(/ id="([^"]+)"/g)].map(m=>[m[1],node()]))
  const inputs = ['mode','phase','verdict','query','start','end','sort'].map(id=>ids[id])
  ids.sort.value='风险优先'
  ids.data.textContent=JSON.stringify({rounds, plan, games:2, generated:'2027-01-01T01:00:00+08:00',skipped:1})
  const document={
    getElementById:id=>id.startsWith('round-open-')
      ?ids.rows.children[2*Number(id.slice(11))].children[7].children[0].children[0]:ids[id],
    createElement:node, createElementNS:node, querySelectorAll:()=>inputs
  }
  runInNewContext(script,{document},{timeout:2000})
  return {
    ids, cards:()=>ids.tiles.children.map(tile=>tile.children[1].textContent),
    click:(id,label)=>ids[id].children.find(n=>n.textContent===label).onclick(),
    set(id,v){ids[id].value=v;ids[id].input()}
  }
}

test('combined search, local calendar week across New Year and reset',()=>{
  const {ids,cards,click,set}=screen([sample,regression,pending])
  assert.deepEqual(cards(),[2,2,1,2])
  assert.equal(ids.rows.children[0].children[6].children[0].textContent,'停止实测')
  click('period','本周')
  assert.deepEqual(cards(),[1,1,1,2])
  click('period','今天')
  assert.deepEqual(cards(),[1,0,0,1])
  click('period','上周')
  assert.deepEqual(cards(),[1,1,'—','—'])
  click('period','自定义')
  set('start','2026-12-31')
  set('end','2026-12-30')
  assert.equal(ids.empty.hidden,false)
  set('end','2027-01-01')
  set('mode','专项回归')
  set('query','EXAMPLE')
  assert.equal(ids.rows.children.length,2)
  set('phase','阶段性')
  assert.equal(ids.rows.children.length,0)
  ids.reset.onclick()
  assert.equal(ids.rows.children.length,6)
})

test('filters distinguish old issues, new defects, coverage and missing reports',()=>{
  const {ids,cards,click}=screen([sample,regression,pending])
  click('quick','P0 / P1')
  const [row,detail]=ids.rows.children
  assert.equal(row.children[4].children[0].textContent,'75%')
  assert.equal(detail.hidden,true)
  row.children[7].children[0].children[0].onclick()
  assert.equal(detail.hidden,false)
  click('quick','回归未确认修复')
  assert.deepEqual(cards(),[1,0,0,1])
  assert.match(ids.foot.textContent,/原问题未确认修复 2 项/)
  click('quick','缺修复包')
  assert.equal(ids.rows.children.length,4)
  click('quick','统计不全')
  assert.deepEqual(cards(),[1,1,'—','—'])
})

test('empty board has no invented counts or results',()=>{
  const {ids,cards}=screen([])
  assert.deepEqual(cards(),[0,0,'—','—'])
  assert.equal(ids.empty.hidden,false)
  assert.equal(ids.warning.hidden,false)
})

const plans = {
  holds:[],views:{all:'全部任务',today:'今日待办',week:'本周计划',risk:'延期风险'},
  items:[
    {id:'QA-0001',game:'Example',mode:'完整提审',build:'1',due:'2026-12-31',number:'A',ready:true,
     state:'待补测',status:'待测试',views:['all','week','risk','today','next'],level:'紧急',priority:'中',
     risk:'已逾期',action:'核对原轮',history:[{at:'2026-12-30T10:00',status:'待测试',due:'2026-12-31'}]},
    {id:'QA-0002',game:'Other',build:'',due:'2027-01-08',views:['all'],ready:false,priority:'低',
     state:'待研发提测',status:'待研发提测',level:'低',action:'等首包',history:[]}
  ]
}
test('switch between plan and actual rounds without mixing their denominators',()=>{
  const {ids,click,set,cards}=screen([sample], plans)
  assert.equal(ids.rounds.hidden,true)
  assert.deepEqual(cards(),[1,1,1,1])
  assert.equal(ids.planRows.children.length,4)
  click('planTabs','本周计划 1')
  assert.equal(ids.planRows.children.length,2)
  set('planQuery','QA-0002')
  assert.equal(ids.planEmpty.hidden,false)
  ids.planReset.onclick()
  ids.pipeline.children[0].onclick()
  assert.equal(ids.planRows.children.length,2)
  ids.planReset.onclick()
  const actions=ids.planRows.children[0].children[5].children[0].children
  actions[0].onclick()
  assert.equal(ids.planRows.children[1].hidden,false)
  actions[1].onclick()
  assert.equal(ids.schedule.hidden,true)
  assert.equal(ids.rounds.hidden,false)
  assert.equal(ids.rows.children[1].hidden,false)
  ids.showPlan.onclick()
  assert.equal(ids.schedule.hidden,false)
})
test('no synthetic schedule for unplanned rounds and stop warning wins over suggestions',()=>{
  const empty=screen([sample])
  assert.equal(empty.ids.schedule.hidden,true)
  empty.ids.showPlan.onclick()
  assert.equal(empty.ids.planEmpty.hidden,false)
  const {ids}=screen([], {...plans, holds:['QA-0001']})
  assert.match(ids.priority.children[0].textContent,/先核实停止实测限制/)
})
