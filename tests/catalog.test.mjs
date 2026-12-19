// node --test tests/catalog.test.mjs。使用瀏覽器實際的解壓、校驗與欄位還原程式，全程離線。
import test from 'node:test'
import assert from 'node:assert/strict'
import {readFileSync, readdirSync} from 'node:fs'
import {createHash} from 'node:crypto'
import {gunzipSync, gzipSync} from 'node:zlib'
import {manifests, loadParts, taiwanCoverage} from '../catalog.mjs'
import {kinds, reviews, safeLink} from '../engine.mjs'
import {localTime} from '../hours.mjs'

const data = new URL('../data/', import.meta.url)
const file = name => readFileSync(new URL(name, data))
const json = name => JSON.parse(file(name + '.json'))
const hash = bytes => createHash('sha256').update(bytes).digest('hex')
const scopes = ['tw','jp','world']
const fields = 'id name lat lon country city district street kind cuisine address hours phone web tags source checked edited'.split(' ')
const registryPage = 'https://data.gov.tw/dataset/9400'
const twArchives = {
  Registry:'https://eip.fia.gov.tw/data/BGMOPEN1.zip',
  Taiwan:'https://download.geofabrik.de/asia/taiwan-latest.osm.pbf',
  Tourism:'https://media.taiwan.net.tw/XMLReleaseAll_public/v2.0/Zh_tw/Restaurant-json.zip',
  Overture:'https://stac.overturemaps.org/catalog.json'
}
const tourismPage = 'https://data.gov.tw/dataset/7779'
const tourismId = /^tw-tour-[a-z0-9]{10}-[a-z0-9]{6}$/
const overturePage = 'https://docs.overturemaps.org/guides/places/'
const overtureId = /^tw-ov-[0-9a-f]{8}(?:-[0-9a-f]{4}){3}-[0-9a-f]{12}$/
const osmId = /^(?:node|way|relation)\/[1-9]\d{0,18}$/
const countries = json('countries')
const guide = json('guide')
const cityKey = p => p.country + '/' + p.city
const point = p => JSON.stringify([p.name,p.lat,p.lon])
const scopeOf = cc => cc === 'TW' ? 'tw' : cc === 'JP' ? 'jp' : 'world'
const regions = new Map()
const table = readFileSync(new URL('../tools/world/regions.tsv', import.meta.url),'utf8')
for (const row of table.trim().split(/\r?\n/)) {
  const [key,cc,city,lat,lon,radius,max,zone] = row.split('\t')
  regions.set(cc+'/'+city, {key,cc,lat:+lat,lon:+lon,radius:+radius,max:+max,zone})
}

// 只讓測試讀到指定的清單與分檔。實際程式若嘗試請求其他位置，測試便會失敗。
function localFetch(t) {
  return t.mock.method(globalThis,'fetch',async (url,options) => {
    assert.equal(options.credentials,'omit')
    assert.equal(options.redirect,'error')
    const match = /^data\/((?:tw|jp|world)(?:\.json|-\d{2,3}\.bin))(?:\?v=([0-9a-f]{16}))?$/.exec(url)
    assert.ok(match,url)
    const bytes = file(match[1])
    if (match[1].endsWith('.json')) assert.equal(options.cache,'no-cache')
    else assert.equal(match[2],hash(bytes).slice(0,16),url)
    return new Response(bytes)
  })
}

function coordinates(lat,lon,id) {
  assert.ok(Number.isFinite(lat) && Math.abs(lat)<=85,id)
  assert.ok(Number.isFinite(lon) && Math.abs(lon)<=180,id)
}
function day(s,id) {
  assert.match(s,/^\d{4}-\d{2}-\d{2}$/,id)
  assert.equal(new Date(s).toISOString().slice(0,10),s,id)
  return Date.parse(s)/86400000
}

test('三區清單、來源快照、城市時區與全部壓縮分檔相互對應', async t => {
  const request = localFetch(t)
  const sets = await manifests()
  assert.deepEqual(sets.map(m=>m.scope),scopes)
  assert.equal(request.mock.callCount(),scopes.length)
  const files = new Set(), cities = new Set(), names = new Set()
  for (const m of sets) {
    const {scope,parts,count,centers} = m
    const receipt = json(scope+'-sources')
    assert.equal(receipt.schema,1)
    assert.equal(receipt.scope,scope)
    assert.equal(receipt.catalogSha256,hash(file(scope+'.json')),scope)
    const expected = scope==='tw' ? new Set(Object.keys(twArchives)) :
      new Set([...regions.values()].filter(r=>scopeOf(r.cc)===scope).map(r=>r.key))
    const links = new Set()
    for (const s of receipt.sources) {
      assert.ok(expected.delete(s.key),s.key)
      assert.ok(safeLink(s.url),s.url)
      const archive = new URL(s.url)
      assert.equal(archive.search+archive.hash,'',s.key)
      if (scope==='tw') assert.equal(s.url,twArchives[s.key],s.key)
      else assert.ok(['download.bbbike.org','download.geofabrik.de'].includes(archive.hostname),s.key)
      assert.ok(!links.has(s.url),s.url)
      links.add(s.url)
      assert.match(s.sha256,/^[a-f0-9]{64}$/)
      assert.ok(Number.isFinite(Date.parse(s.timestamp)),s.key)
      assert.match(s.timestamp,/(?:Z|[+-]\d{2}:\d{2})$/)
      day(s.timestamp.slice(0,10),s.key)
    }
    assert.equal(expected.size,0,'缺少來源 '+[...expected].join(','))
    for (const [cc,city,lat,lon,zone,alias] of centers) {
      const key = cc+'/'+city
      assert.ok(Object.hasOwn(countries,cc),cc)
      assert.equal(scopeOf(cc),scope,key)
      assert.ok(!names.has(city),'同名時區 '+key)
      names.add(city)
      cities.add(key)
      coordinates(lat,lon,key)
      assert.equal(typeof alias,'string',key)
      assert.ok(localTime(zone,new Date('2026-01-04T16:30:00Z')),key+' '+zone)
      if (scope==='tw') assert.equal(zone,'Asia/Taipei')
      else {
        const r = regions.get(key)
        assert.ok(r,key)
        assert.deepEqual([lat,lon,zone],[r.lat,r.lon,r.zone],key)
      }
    }
    assert.deepEqual(m.fields,fields,scope)
    assert.equal(parts.reduce((n,p)=>n+p.count,0),count,scope)
    for (const [i,part] of parts.entries()) {
      assert.equal(part.file,scope+'-'+String(i).padStart(2,'0')+'.bin')
      files.add(part.file)
      assert.ok(part.bytes>0 && part.bytes<=500*1024,part.file)
      assert.ok(part.rawBytes>0 && part.rawBytes<=6900000,part.file)
      const packed = file(part.file)
      assert.equal(packed.byteLength,part.bytes)
      assert.equal(hash(packed),part.sha256)
      const plain = gunzipSync(packed,{maxOutputLength:part.rawBytes})
      assert.equal(plain.byteLength,part.rawBytes)
      const rows = JSON.parse(plain)
      assert.ok(rows.length && rows.length===part.count,part.file)
      assert.ok(rows.every(row=>Array.isArray(row) && row.length===fields.length),part.file)
    }
  }
  assert.deepEqual(readdirSync(data).filter(n=>n.endsWith('.bin')).sort(),[...files].sort())
  for (const p of guide) assert.ok(cities.has(cityKey(p)),p.id)
})

test('逐筆檢查來源、去重、行政區或搜尋半徑、營業時段缺值與增減統計', async t => {
  localFetch(t)
  const sets = await manifests()
  const ids = new Set(guide.map(p=>p.id))
  const points = new Set(guide.map(point))
  const known = new Set(guide.map(p=>p.geoSource).filter(Boolean))
  assert.equal(points.size,guide.length)
  for (const m of sets) {
    const {scope,summary} = m
    // 各來源日期分開查核，Overture 的月版日期不隨其他資料更新而改變。
    const sourceDays = new Map(json(scope+'-sources').sources.map(s=>[s.key,new Date(s.timestamp).toISOString().slice(0,10)]))
    const centers = new Map(m.centers.map(([cc,city,lat,lon])=>[cc+'/'+city,{lat,lon,count:0}]))
    const byDate = {}, byObject = {}, byCountry = {}, bySource = {}
    const add = (counts,key) => counts[key] = (counts[key] || 0) + 1
    let unknownHours=0,completed=0
    const rows = await loadParts([m],(done,total)=>{
      assert.equal(total,m.parts.length)
      assert.equal(done,++completed)
    })
    assert.equal(completed,m.parts.length)
    assert.equal(rows.length,m.count)
    for (const p of rows) {
      const {id,name,country,lat,lon,checked,edited} = p
      const tourism = tourismId.test(id)
      const overture = overtureId.test(id)
      if (tourism || overture) {
        assert.equal(scope,'tw',id)
        assert.equal(country,'TW',id)
        assert.equal(p.source,overture ? (p.phone ? overturePage : registryPage) : tourismPage,id)
      } else {
        assert.match(id,osmId)
        assert.equal(p.source,'https://www.openstreetmap.org/'+id)
        assert.ok(!known.has(p.source),'精選與圖資重複 '+id)
      }
      assert.ok(!ids.has(id),'重複 ID '+id)
      ids.add(id)
      const signature = point(p)
      assert.ok(!points.has(signature),'同址同名 '+id)
      points.add(signature)
      assert.equal(p.web,'',id)
      assert.equal(scopeOf(country),scope,id)
      assert.ok(name.trim(),id)
      assert.ok(Object.hasOwn(kinds,p.kind),id+' '+p.kind)
      assert.ok(p.tags.length && new Set(p.tags).size===p.tags.length,id)
      assert.ok(p.tags.every(tag=>tag.trim()),id)
      for (const value of [name,p.city,p.district,p.street,p.address,p.cuisine,p.hours,...p.tags]) {
        assert.equal(typeof value,'string',id)
        assert.doesNotMatch(value,/[<>\x00-\x1f\x7f-\x9f\u061c\u200e\u200f\u2028-\u202e\u2066-\u2069\ufeff]/u,id)
      }
      if (p.phone) assert.match(p.phone,/^[+\d\s().-]+$/,id)
      for (const [,url] of reviews(p)) assert.ok(safeLink(url),id)
      coordinates(lat,lon,id)
      const center = centers.get(cityKey(p))
      assert.ok(center,id+' '+cityKey(p))
      center.count++
      const age = day(checked,id)-day(edited,id)
      assert.ok(age>=0,id)
      // 使用產生器相同的局部平面近似，另容許座標四捨五入的 10 公尺誤差。
      const km = 111.2*Math.hypot(lat-center.lat,(lon-center.lon)*Math.cos(center.lat*Math.PI/180))
      if (scope==='tw') {
        assert.equal(checked,sourceDays.get(overture?'Overture':tourism?'Tourism':'Taiwan'),id)
        assert.ok(p.district.trim() && km<=250.01,id)
        if (overture) {
          assert.ok(age<=120,id)
          assert.ok(p.address.trim() && (p.source===registryPage ? p.phone==='' : p.phone.trim()),id)
          assert.equal(p.hours,'',id)
        } else if (tourism) {
          assert.ok(age<=730,id)
          assert.ok(p.address.trim() && (p.phone.trim() || p.hours.trim()),id)
        } else assert.ok(age<=1825 && (age<=730 || p.phone || p.hours),id)
      } else {
        const region = regions.get(cityKey(p))
        assert.equal(checked,sourceDays.get(region.key),id)
        const weeks = Math.max(0,Math.min(50,Math.floor((day(checked,id)-day('2026-12-18',id))/7)))
        const limit = Math.min(8000,Math.floor(region.max*(100+weeks*2)/100))
        assert.ok(km<=region.radius+.01 && center.count<=limit,id)
        assert.ok(age<=730,id)
        assert.ok(p.hours || p.phone || p.address || p.cuisine || p.tags.length>1,id)
      }
      if (!p.hours.trim()) unknownHours++
      add(byCountry,country)
      add(byDate,checked)
      add(byObject,overture?'overture':tourism?'tourism':id.split('/')[0])
      add(bySource,overture?'Overture':tourism?'Tourism':'OpenStreetMap')
    }
    for (const [key,c] of centers) assert.ok(c.count,key)
    assert.equal(summary.unknownHours,unknownHours)
    assert.deepEqual(summary.byCountry,byCountry)
    assert.deepEqual(summary.byDate,byDate)
    assert.deepEqual(summary.byObject,byObject)
    assert.deepEqual(summary.bySource,bySource)
    assert.equal(bySource.OpenStreetMap,(byObject.node||0)+(byObject.way||0)+(byObject.relation||0))
    if(scope==='tw'){
      assert.ok(bySource.Tourism>0 && bySource.OpenStreetMap>0 && bySource.Overture>0,'台灣缺少一類資料來源')
      assert.equal(byObject.tourism,bySource.Tourism)
      assert.equal(byObject.overture,bySource.Overture)
      assert.equal(m.registryDate, sourceDays.get('Registry'))
      assert.equal(summary.registryMatches, rows.filter(p=>p.source===registryPage).length)
      assert.ok(summary.registryMatches>0)
      const held=new Set(json('hold')),states=json('status')
      const shown=[...rows,...guide].filter(p=>p.country==='TW'&&!held.has(p.id)&&
        !['temporary','closed','moved'].includes(states[p.id]?.state))
      const {cities,total,denominator,covered,missing,sparse,unmatched}=taiwanCoverage(shown)
      assert.equal(cities.size,22)
      assert.equal(denominator,368)
      assert.equal(unmatched,0,'台灣行政區名稱有異動，需先核對區界')
      assert.equal(total,shown.length)
      assert.equal(covered,new Set(shown.map(p=>p.city+'/'+p.district)).size)
      t.diagnostic(JSON.stringify({total,covered,denominator,missing,sparse}))
    } else assert.deepEqual(bySource,{OpenStreetMap:rows.length})
    assert.equal(Object.values(bySource).reduce((n,v)=>n+v,0),m.count)
    assert.equal(m.checked,Object.keys(byDate).sort()[0])
    assert.equal(m.latest,Object.keys(byDate).sort().at(-1))
    assert.equal(summary.previous+summary.added-summary.removed,m.count)
    assert.equal(summary.changed+summary.unchanged+summary.added,m.count)
    assert.equal(summary.removedClosed+summary.removedHeld+summary.missing,summary.removed)
  }
})

// 使用相同的欄位、壓縮格式和校驗方式。錯區測試也提供相符檔名，避免只測到檔名檢查。
function mockShop(t,sample) {
  let bytes
  const done = t.mock.fn()
  t.mock.method(globalThis,'fetch',async ()=>new Response(bytes))
  const load = (patch,scope='tw') => {
    const p = {...sample,...patch}
    const raw = Buffer.from(JSON.stringify([fields.map(field=>p[field])]))
    bytes = gzipSync(raw)
    const part = {file:scope+'-00.bin',count:1,bytes:bytes.length,rawBytes:raw.length,sha256:hash(bytes)}
    return loadParts([{scope,version:1,fields,count:1,parts:[part]}],done)
  }
  return {load,done}
}

test('觀光署店家必須使用台灣代碼、對應識別碼及精確資料集網址', async t => {
  const sample = {id:'tw-tour-a123456789-000001',name:'測試餐館',country:'TW',city:'台北市',
    district:'大安區',street:'信義路',address:'信義路二段',lat:25.04,lon:121.53,web:'',
    kind:'restaurant',cuisine:'',tags:['餐廳'],hours:'11:00-18:00',phone:'',
    source:tourismPage,checked:'2026-12-19',edited:'2026-12-01'}
  const {load,done} = mockShop(t,sample)
  assert.deepEqual(await load({}),[sample])
  const oldest = {edited:'2024-12-19'} // 相隔 730 天，仍在可接受範圍。
  assert.deepEqual(await load(oldest),[{...sample,...oldest}])
  for(const patch of [
    {id:'tw-tour-a123456789-00001'}, {country:'JP'}, {source:tourismPage+'?store=1'},
    {source:'https://data.gov.tw.example.org/dataset/7779'}, {id:'node/123'},
    {source:'https://www.openstreetmap.org/node/123'}, {web:'https://example.org'},
    {edited:'2024-12-18'}, {edited:'2026-12-20'}, {edited:''},
    {address:''}, {district:''}, {hours:'',phone:''}
  ]) await assert.rejects(load(patch),JSON.stringify(patch))
  assert.equal(done.mock.callCount(),2)
})

test('Overture 僅收台灣有效識別碼、完整聯絡資料及月版前 0 至 120 天的資料', async t => {
  const sample = {id:'tw-ov-abcdef01-1234-5678-9012-012345abcdef',name:'測試餐館',country:'TW',
    city:'台北市',district:'大安區',street:'永康街',address:'台北市大安區永康街1號',
    lat:25.033,lon:121.53,web:'',kind:'restaurant',cuisine:'',tags:['餐廳'],hours:'',
    phone:'+886 2 2345 6789',source:overturePage,checked:'2026-12-16',edited:'2026-12-16'}
  const {load,done} = mockShop(t,sample)
  for (const edited of ['2026-12-16','2026-08-18']) {
    assert.deepEqual(await load({edited}),[{...sample,edited}])
  }
  await assert.rejects(load({},'jp'))
  await assert.rejects(load({},'world'))
  for (const patch of [
    {country:'JP'}, {id:[sample.id]}, {id:sample.id.slice(0,-1)}, {id:sample.id.replace('abc','ABC')},
    {id:sample.id.replace('-1234-','-12345-')}, {id:'node/123'}, {id:'tw-tour-a123456789-000001'},
    {source:tourismPage}, {source:registryPage}, {source:twArchives.Overture}, {source:overturePage+'?store=1'},
    {web:'https://example.org'}, {hours:'24/7'}, {address:''}, {district:''}, {phone:''},
    {district:'  '}, {address:'　'}, {address:['永康街']}, {phone:' '}, {phone:'---'}, {phone:123456},
    {phone:'02-2345-6789\n'}, {name:' '}, {tags:['']}, {tags:['<test>']},
    {checked:''}, {checked:'2026-12-16T12:00Z'}, {edited:''}, {edited:'2026-09-31'},
    {edited:'2026-12-15T00:00Z'}, {edited:'2026-08-17'}, {edited:'2026-12-17'}
  ]) await assert.rejects(load(patch),JSON.stringify(patch))
  assert.equal(done.mock.callCount(),2)
})

test('錯區、版本異常或多餘欄位的清單一律拒絕', async t => {
  const sets = scopes.map(s=>json(s))
  let patch
  t.mock.method(globalThis,'fetch',async url=>{
    const item = sets.find(m=>url==='data/'+m.scope+'.json')
    return Response.json(item.scope==='jp' ? {...item,...patch} : item)
  })
  for (patch of [{scope:'world'},{version:2},{parts:[]},{fields:[...fields,'other']}]) {
    await assert.rejects(manifests())
  }
})

test('異常路徑或超大分檔不發出請求，損壞資料不進入進度回報', async t => {
  const m = json('jp')
  let bytes = gzipSync(Buffer.from('[]'))
  const part = {file:'jp-00.bin',bytes:bytes.length,rawBytes:2,sha256:hash(bytes),count:1}
  let count = 0
  const run = changes => loadParts([{...m,parts:[{...part,...changes}]}],()=>count++)
  const request = t.mock.method(globalThis,'fetch',async ()=>new Response(bytes))
  for (const patch of [{file:'../jp-00.bin'},{file:'tw-00.bin'},{bytes:1048577},{rawBytes:10485761},{sha256:'bad'}]) {
    await assert.rejects(run(patch))
  }
  assert.equal(request.mock.callCount(),0)
  for (const patch of [{bytes:1},{sha256:'0'.repeat(64)},{rawBytes:1},{rawBytes:3},{}]) {
    await assert.rejects(run(patch))
  }
  bytes = gzipSync(Buffer.from('[[0]]'))
  await assert.rejects(run({bytes:bytes.length,rawBytes:5,sha256:hash(bytes)}))
  assert.equal(count,0)
})

test('公開複核資訊僅接受既有選店網址、有效日期與有限狀態，停用代碼不可重複', () => {
  const records=json('status')
  for(const [id,row] of Object.entries(records)){
    const p=guide.find(g=>g.id===id)
    assert.ok(p,id)
    assert.deepEqual(Object.keys(row).sort(),['date','state','url'])
    assert.ok(['listed','uncertain','temporary','closed','moved'].includes(row.state))
    assert.ok(safeLink(row.url))
    assert.ok([p.web,p.source].includes(row.url))
    day(row.date,id)
  }
  const ids=json('hold')
  assert.equal(new Set(ids).size,ids.length)
  for(const id of ids)assert.ok(osmId.test(id)||tourismId.test(id)||overtureId.test(id),id)
})

