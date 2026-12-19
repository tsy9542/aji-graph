// node --test tests/scoring.test.mjs
// 固定小型測試資料驗證可解釋性，不依賴實際店家是否仍在營業。
import test from 'node:test'
import assert from 'node:assert/strict'
import {decorate,edge,km,matches,nearest,norm,profile,rank,searchKey} from '../engine.mjs'

const raw = (id,more={}) => ({
  id, name:'測試商號'+id, kind:'restaurant', lat:25.03, lon:121.53,
  country:'TW', city:'台北市', district:'大安區', street:'永康街', tags:[], ...more
})
const ids = list => list.map(x=>x.p.id)

test('店家手動標籤、料理欄位與明示名稱可追溯，不重複加權', () => {
  const p=raw('a',{name:'阿姨牛肉麵',cuisine:'taiwanese;beef_noodle',tags:['牛肉麵','牛肉麵']})
  const f=profile(p)
  assert.deepEqual(f.tags,['牛肉麵','台式料理','餐廳'])
  assert.deepEqual(f.nameTags,[])
  assert.deepEqual(f.signals.map(s=>s.source),['tag','cuisine','kind'])
  assert.deepEqual(f.signals.map(s=>s.weight),[1,.65,.35])
  assert.deepEqual(profile(decorate(p)).signals,f.signals)
  assert.deepEqual(p.tags,['牛肉麵','牛肉麵'])
})

test('台灣資料若已由店名取字，不得當成第二份菜單證據', () => {
  const a=raw('node/1',{name:'一號牛肉麵',tags:['餐廳','牛肉麵','麵食']})
  const b=raw('node/2',{name:'二號牛肉麵',tags:['牛肉麵','可外帶'],cuisine:'beef_noodle'})
  const inferred=profile(a), verified=profile(b)
  assert.deepEqual(inferred.nameTags,['牛肉麵'])
  assert.deepEqual(verified.nameTags,[])
  const e=edge(a,b,'taste')
  assert.deepEqual(e.inferred,['牛肉麵'])
  assert.equal(e.evidence.find(s=>s.label==='牛肉麵').weight,.65)
  assert.ok(e.score<=65)
  assert.deepEqual(profile(raw('c',{name:'本店不賣牛肉麵'})).nameTags,[])
})

test('店名線索、在地用語、日語假名與地名搜尋', () => {
  const p=raw('a',{name:'廟口鹹酥雞',district:'中正區',street:'中山南路',city:'台北'})
  assert.ok(matches(p,'臺北市 中正區 鹽酥雞 中山南路','小吃'))
  assert.ok(matches(p,'鹹酥雞'))
  assert.equal(searchKey(p,'Taipei'),decorate(p,'Taipei').key)
  assert.equal(norm('魯肉飯'),norm('滷肉飯'))
  assert.equal(norm('珍奶'),norm('珍珠奶茶'))
  assert.equal(norm('葱抓餅'),norm('蔥抓餅'))
  assert.equal(norm('渋谷区'),norm('澀谷區'))
  assert.equal(norm('ぎんざ'),norm('ｷﾞﾝｻﾞ'))
  assert.notEqual(norm('きんざ'),norm('ぎんざ'))
  assert.deepEqual(profile(raw('日',{name:'博多ラーメン'})).nameTags,['拉麵'])
  assert.ok(matches(raw('日',{name:'博多ラーメン'}),'拉麵'))
  assert.ok(matches(raw('日',{name:'博多ﾗｰﾒﾝ'}),'拉麵'))
  assert.ok(matches(raw('日',{name:'銀座珈琲'}),'咖啡'))
  assert.ok(matches(raw('日',{name:'小倉たい焼き'}),'鯛魚燒'))
  assert.ok(!matches(p,'---'))
})

test('共同餐點、菜系、情境、店型、服務與不同處都可逐一列出', () => {
  const a=raw('1',{cuisine:'japanese',tags:['蛋糕','抹茶','早餐','可外帶','草莓']})
  const b=raw('2',{cuisine:'japanese',tags:['蛋糕','抹茶','早餐','外帶','紅豆']})
  const e=edge(a,b,'mix',['抹茶'])
  assert.deepEqual(e.dishes,['蛋糕','抹茶'])
  assert.deepEqual(e.cuisines,['日式料理'])
  assert.deepEqual(e.styles,['早餐'])
  assert.deepEqual(e.types,['餐廳'])
  assert.deepEqual(e.services,['可外帶'])
  assert.deepEqual(e.onlyA,['草莓'])
  assert.deepEqual(e.onlyB,['紅豆'])
  assert.deepEqual(e.preferred,['抹茶'])
  assert.equal(e.evidence.find(x=>x.label==='可外帶').weight,0)
  assert.equal(e.evidence.find(x=>x.label==='抹茶').weight,2)
  assert.equal(e.commonWeight,e.evidence.reduce((total,x)=>total+x.weight,0))
  assert.equal(e.taste,Math.min(e.ceiling,2*e.commonWeight/e.denominator))
  assert.equal(e.score,Math.round(e.tastePoints+e.nearPoints))
  assert.ok(e.sameCity && e.sameDistrict && e.sameStreet)
})

test('地名只用來解說和篩選，避免同名街道跨區錯連', () => {
  const a=raw('a',{city:'臺北',tags:['火鍋']})
  const b=raw('b',{tags:['火鍋']})
  const c={...b,city:'新北市'}
  assert.ok(edge(a,b).sameStreet)
  assert.ok(!edge(a,{...b,district:'信義區'}).sameStreet)
  assert.ok(!edge(a,c).sameCity)
  assert.ok(!edge(a,c).sameStreet)
  assert.equal(edge(a,b).score,edge(a,c).score)
  assert.ok(!edge({...a,city:'嘉義市'},{...b,city:'嘉義縣'}).sameCity)
})

test('同一店型、在地料理、外帶或戶外座位均不足以建立跨國風味關聯', () => {
  const a=raw('1',{tags:['提拉米蘇','可外帶','在地料理','戶外座位']})
  const b=raw('2',{tags:['鰻魚','外帶','在地料理','露天座位'],country:'JP',lat:35.7,lon:139.7})
  assert.equal(edge(a,b).score,0)
  assert.equal(edge(a,b,'taste').score,0)
  assert.deepEqual(rank([b],a),[])
  const nearby=raw('3',{tags:['餃子'],lon:121.532})
  assert.ok(edge(a,nearby).nearbyOnly)
  assert.equal(edge(a,nearby).tastePoints,0)
  assert.deepEqual(rank([nearby],a,{mode:'taste'}),[])
  assert.deepEqual(ids(rank([nearby],a,{mode:'walk'})),['3'])
})

test('只有遠方同店型時顯示低分備選，有其他關聯不補空位', () => {
  const a=raw('a'), far=raw('b',{lat:22.5}), close=raw('c',{lat:25.031,kind:'cafe'})
  const [backup]=rank([far],a)
  assert.ok(backup.left.fallback)
  assert.ok(backup.score>=1 && backup.score<=10)
  assert.equal(backup.left.tastePoints,0)
  assert.equal(backup.score,Math.round(backup.left.nearPoints))
  assert.deepEqual(ids(rank([far,close],a)),['c'])
  assert.deepEqual(rank([far],a,{mode:'walk'}),[])
  assert.deepEqual(rank([far],a,{mode:'taste'}),[])
  assert.deepEqual(rank([far],a,{b:close}),[])
  assert.deepEqual(rank([{...far,kind:'bar'}],a),[])
})

test('只有情境、菜系或寬泛品類的關聯不能得到滿分', () => {
  for (const [tag,cap] of [['早餐',35],['韓式料理',45],['麵食',65]]) {
    const a=raw('a',{tags:[tag]}),b=raw('b',{tags:[tag]})
    assert.equal(edge(a,b,'taste').score,cap)
  }
})

test('使用者指定偏好會改變排序，可同時要求多個標籤與限定區域', () => {
  const a=raw('a',{tags:['紅豆','抹茶']})
  const b=raw('b',{tags:['紅豆'],lon:121.533})
  const c=raw('c',{tags:['抹茶'],lon:121.539})
  const d=raw('d',{tags:['抹茶','紅豆'],city:'台中市',lat:24.15})
  assert.deepEqual(ids(rank([b,c],a,{mode:'taste'})),['b','c'])
  assert.deepEqual(ids(rank([b,c],a,{mode:'taste',prefer:['抹茶']})),['c','b'])
  assert.deepEqual(ids(rank([b,c,d],a,{tag:['紅豆','抹茶']})),['d'])
  assert.deepEqual(ids(rank([b,c,d],a,{city:'臺北',district:'大安區',tag:'抹茶'})),['c'])
  assert.deepEqual(ids(rank([b,c,d],a,{radiusKm:.5})),['b'])
  assert.deepEqual(ids(rank([b,{...c,street:'金山南路'}],a,{street:'永康街'})),['b'])
  assert.deepEqual(ids(rank([b,c,d],a,{country:'JP'})),[])
})

test('同品牌保留分數最佳的分店，起點分店、同址重複點與未知座標均排除', () => {
  const a=raw('a',{name:'原點麵店 信義店',tags:['餛飩']})
  const b=raw('b',{name:'原點麵店 古亭店',tags:['餛飩']})
  const c=raw('c',{name:'甲牌 南門店',tags:['餛飩'],lon:121.55})
  const d=raw('d',{name:'甲牌 公園店',tags:['餛飩'],lon:121.531})
  const e=raw('e',{name:'獨立商店',tags:['餛飩'],lat:NaN})
  assert.deepEqual(ids(rank([b,c,d,e],a)),['d'])
  assert.deepEqual(ids(rank([e,d,c,b],a)),['d'])
  assert.deepEqual(ids(nearest([b,c,d,e],a)),['b','d','c'])
  const one=raw('g',{name:'老街鮮肉餛飩',address:'台北市大安區永康街1號'})
  const copy=raw('h',{name:'鮮肉餛飩',address:'106臺北市大安區永康街1號',lon:121.5303})
  assert.deepEqual(rank([copy],one),[])
})

test('雙起點每側的口味與距離貢獻可重算，排序不因資料載入順序改變', () => {
  const a=raw('a',{tags:['抹茶']}), b=raw('b',{tags:['紅豆']})
  const x=raw('x',{tags:['抹茶','紅豆']})
  const y=raw('y',{tags:['抹茶','紅豆','奶油']})
  const z=raw('z',{tags:['紅豆']})
  const opts={b,mode:'taste',prefer:['紅豆']}
  const rows=rank([z,b,x,a,y],a,opts)
  assert.deepEqual(ids(rows),['x','y'])
  assert.deepEqual(rows,rank([y,a,x,b,z],a,opts))
  for (const {p,left,right,score} of rows) {
    assert.deepEqual(left,edge(a,p,opts.mode,opts.prefer))
    assert.deepEqual(right,edge(b,p,opts.mode,opts.prefer))
    assert.equal(score,Math.round(2*left.score*right.score/(left.score+right.score)))
  }
})

test('最近店家結果與完整排序相符，包含國際換日線、主題、查詢與空結果', () => {
  const center={lat:0,lon:179.999}
  const list=[raw('a',{lat:0,lon:-179.999,kind:'cafe'}),raw('b',{lat:0,lon:179.99}),raw('c',{lat:0,lon:179.98,kind:'cafe'})]
  const expected=[...list].sort((a,b)=>km(a,center)-km(b,center)).map(p=>p.id)
  assert.deepEqual(ids(nearest(list,center)),expected)
  assert.deepEqual(ids(nearest(list,center,{topic:'咖啡',radiusKm:1,query:'大安'})),['a'])
  assert.deepEqual(nearest(list,center,{limit:0}),[])
  assert.deepEqual(nearest(list,{lat:999,lon:10}),[])
})

test('十萬筆原始列不必全量展開，快取與未快取的結果完全相同', () => {
  const a=raw('origin',{tags:['牛肉麵']})
  const list=Array.from({length:100000},(_,i)=>({
    id:'p'+i, name:'商號'+i, kind:'restaurant', lat:25.03+i/200000, lon:121.53,
    tags:i%2 ? ['牛肉麵'] : ['火鍋']
  }))
  const cache=new WeakMap()
  const first=rank(list,a,{cache})
  assert.equal(first.length,6)
  assert.deepEqual(first,rank(list,a,{cache}))
  assert.deepEqual(first,rank(list,a))
  assert.deepEqual(ids(nearest(list,a,{limit:3})),['p0','p1','p2'])
  assert.ok(!Object.hasOwn(list[0],'key') && !Object.hasOwn(list[0],'signals'))
})
