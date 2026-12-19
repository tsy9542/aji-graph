// 在專案根目錄執行 node --test tests/engine.test.mjs。測試不連網，也不依賴系統時區。
import test from 'node:test'
import assert from 'node:assert/strict'
import {readFileSync, readdirSync} from 'node:fs'
import {
  decorate, distance, edge, freshness, isOverture, kinds, km, matches, norm, profile, rank, reviews, safeLink
} from '../engine.mjs'
import {localTime, scheduled, weekly} from '../hours.mjs'

const data = new URL('../data/', import.meta.url)
const read = name => JSON.parse(readFileSync(new URL(name + '.json', data), 'utf8'))
const cc = read('countries')
const guide = read('guide')
const fixed = new Date('2026-01-04T16:30:00Z')
const make = (id, lon, tags, kind = 'cafe', country = 'TW') =>
  decorate({id, name:id, country, city:'台北', lat:0, lon, tags, kind})

test('搜尋會統一全形、重音、大小寫、台臺與常用標點', () => {
  assert.equal(norm(' ＣＡＦÉ・臺北 ’12-3 '), 'cafe台北123')
  assert.equal(norm(null), '')
  assert.equal(norm('São Paulo'), norm('sao-paulo'))
  assert.equal(norm('カフェ'), norm('ｶﾌｪ'))
})

test('文字、城市、國名、標籤與主題的篩選條件必須同時成立', () => {
  const input = {name:'Café du Jour', city:'臺北', kind:'cafe', tags:['蛋糕','蛋糕','咖啡館']}
  const p = decorate(input, 'Taiwan')
  assert.deepEqual(p.tags, ['蛋糕','咖啡館'])
  assert.equal(input.tags.length, 3)
  assert.ok(matches(p, '蛋糕  台北 cafe Taiwan', '飲品'))
  assert.ok(matches(p, '  ', '甜點'))
  assert.ok(!matches(p, '咖啡 台中'))
  assert.ok(!matches(p, '蛋糕', '酒吧'))
})

test('只知道店型時仍然能依類別搜尋，未知類別不假裝是咖啡店', () => {
  for (const [kind, topic] of Object.entries({
    coffee:'咖啡', ice_cream:'甜點', bakery:'麵包', restaurant:'正餐',
    fast_food:'小吃', pub:'酒吧', tea:'飲品', bubble_tea:'飲品', juice_bar:'飲品'
  })) assert.ok(matches(decorate({kind}), '', topic), kind)
  assert.equal(decorate({kind:'unclassified'}).type,'餐飲')
})

test('球面距離對稱，穿過國際換日線時取短弧', () => {
  const a = {lat:0,lon:179.9}, b = {lat:0,lon:-179.9}
  assert.equal(km(a,a), 0)
  assert.equal(km(a,b), km(b,a))
  assert.ok(Math.abs(km(a,b) - 22.239) < 0.01)
  assert.ok(Math.abs(km(a,{lat:0,lon:-0.1}) - 20015.09) < 0.1)
  assert.equal(distance(.05),'50 m')
  assert.equal(distance(1),'1 km')
})

test('加權 Dice 分數保留共同口味，單一店型的關聯較弱', () => {
  const a = make('a', 0, ['抹茶','抹茶'])
  const b = make('b', 0, ['抹茶','紅豆'])
  const e = edge(a,b,'taste')
  assert.deepEqual(e.shared,['抹茶','咖啡館'])
  assert.ok(Math.abs(e.taste - 2*1.35/3.7) < 1e-10)
  assert.equal(e.score, 73)
  assert.equal(e.score,edge(b,a,'taste').score)
  assert.ok(edge(make('c',0,[]),make('d',0,[]),'taste').score < e.score)
  assert.equal(edge(make('c',0,[]),make('d',0,[],'bar'),'taste').score, 0)
})

test('三種排序的距離與標籤權重符合說明，分數在 0 到 100 之間', () => {
  const a = make('a',0,['抹茶']), b = make('b',0,['清酒'],'bar')
  assert.equal(edge(a,b,'taste').score, 0)
  assert.equal(edge(a,b,'mix').score, 32)
  assert.equal(edge(a,b,'walk').score, 76)
  assert.equal(edge(a,a).score, 100)
  for (const mode of ['walk','mix','taste']) {
    const far = edge(a,make('f',120,['抹茶']),mode)
    assert.ok(far.near < .001)
    assert.ok(far.score >= 0 && far.score <= 100)
    assert.equal(far.score,edge(make('f',120,['抹茶']),a,mode).score)
  }
})

test('推薦可限定國家與指定口味，排除起點、零分及超出範圍的店', () => {
  const a = make('a',0,['茶香'])
  const b = make('b',.02,['茶香'])
  const c = make('c',.03,['茶香'])
  const d = make('d',.01,['茶香'],'cafe','JP')
  const e = make('e',.01,['生啤酒'],'bar')
  const list = [c,d,e,b,a]
  const ids = options => rank(list,a,options).map(item=>item.p.id)
  assert.deepEqual(ids({country:'TW',tag:'茶香',mode:'walk'}),['b'])
  assert.deepEqual(ids({mode:'taste'}),['d','b','c'])
  assert.deepEqual(ids({mode:'mix',limit:1}),['d'])
  assert.deepEqual(ids({tag:'豆花'}),[])
  assert.deepEqual(list.map(v=>v.id),['c','d','e','b','a'])
})

test('相同距離與分數時以 ID 穩定排序，預設最多六個鄰居', () => {
  const a = make('a',0,['茶香'])
  const places = 'hellowrd'.split('').map((c,i)=>make(c+i,.01,['茶香']))
  const first = rank(places,a).map(v=>v.p.id)
  assert.equal(first.length,6)
  assert.deepEqual(first,rank([...places].reverse(),a).map(v=>v.p.id))
  assert.deepEqual(first,[...first].sort())
})

test('雙起點採兩側分數的調和平均，只跟單邊有交集的店不列入純口味推薦', () => {
  const a = make('a',0,['巧克力','牛奶'])
  const b = make('b',.02,['香草'],'ice_cream')
  const both = make('both',.01,['巧克力','牛奶','香草'],'bakery')
  const leftOnly = make('single',0,['巧克力'],'bakery')
  const rows = rank([a,b,both,leftOnly],a,{b,mode:'taste'})
  assert.equal(rows.length,1)
  const [{p,left,right,score}] = rows
  assert.equal(p.id,'both')
  assert.notEqual(left.score,right.score)
  assert.equal(score, Math.round(2 / (1/left.score + 1/right.score)))
  assert.equal(score,rank([both],b,{b:a,mode:'taste'})[0].score)
})

test('外部連結只接受 HTTPS，限定網域時拒絕變形主機名、帳密及非標準埠', () => {
  for (const v of [
    'javascript:alert(1)','data:text/plain,hello','http://example.com','//example.com',
    'https://example.com:8000','https://u@example.com','https://u:p@example.com',
    'https://127.0.0.1','https://[::1]/','https://localhost','https://foo.local',
    'https://foo.internal','https://foo.localhost','relative/path',null,undefined
  ]) assert.equal(safeLink(v),'',String(v))
  for (const v of ['tabelog.com.example.org','fake-tabelog.com','tabelog.com@other.com'])
    assert.equal(safeLink('https://'+v,'tabelog.com'),'')
  assert.equal(safeLink('https://TABELOG.com/a b','tabelog.com'),'https://tabelog.com/a%20b')
})

test('評價查詢保留店名與分店地址，特殊字元不會截斷或加入參數', () => {
  const p = {name:'A & B ? #8 + 咖啡',address:'新生路 3 號',city:'台北',country:'TW'}
  const [[,maps],[label,local]] = reviews(p)
  const url = new URL(maps)
  assert.equal(url.origin,'https://www.google.com')
  assert.equal(url.pathname,'/maps/search/')
  assert.equal(url.searchParams.get('api'),'1')
  assert.equal(url.searchParams.get('query'),p.name+' '+p.address)
  assert.equal(url.hash,'')
  assert.equal(url.searchParams.size,2)
  assert.match(label,/愛食記/)
  assert.match(new URL(local).searchParams.get('q'),/^site:ifoodie\.tw /)
})

test('日文店家優先用已核對的食べログ連結，不可信網址改用限定網域搜尋', () => {
  const p = {country:'JP',name:'茶',city:'東京',tabelog:'https://tabelog.com/tokyo/123/'}
  assert.equal(reviews(p)[1][1],p.tabelog)
  const [,url] = reviews({...p,tabelog:'https://tabelog.com.other.org'})[1]
  assert.equal(new URL(url).hostname,'www.google.com')
  assert.match(new URL(url).searchParams.get('q'),/^site:tabelog\.com /)
  for (const [country,pattern] of Object.entries({KR:/Naver/,US:/Yelp/,FR:/TheFork/,HK:/OpenRice/,ZA:/Tripadvisor/}))
    assert.match(reviews({...p,country})[1][0],pattern)
})

test('日期不明與來自未來的資料不得標成近期，超過三十天要再確認', () => {
  const now = Date.UTC(2026,3,1,12)
  const result = checked => freshness({checked}, now)
  assert.equal(result(undefined),'待查證')
  assert.equal(result('not-a-date'),'待查證')
  assert.equal(result('2026-02-30'),'待查證')
  assert.equal(result('2026-03-31T00:00Z'),'待查證')
  assert.equal(result('2026-04-02'),'待查證')
  assert.equal(result('2026-03-02'),'地圖資料')
  assert.equal(result('2026-03-01'),'資料已逾 30 天')
  assert.equal(freshness({checked:'2026-04-01',note:'菜單來源'},now),'有店家資料來源')
})

test('店家當地時間正確跨日，使用 IANA 時區，未知時區不猜測', () => {
  assert.deepEqual(localTime('Asia/Taipei',fixed),{day:1,minutes:30,text:'週一 00:30'})
  assert.deepEqual(localTime('America/New_York',fixed),{day:0,minutes:11*60+30,text:'週日 11:30'})
  assert.equal(localTime('America/New_York',new Date('2026-07-05T16:30:00Z')).minutes,12*60+30)
  assert.equal(localTime('Mars/Invalid',fixed),null)
  assert.equal(localTime('',fixed),null)
})

const check = (raw,day,h,m=0) => scheduled(raw,{day,minutes:h*60+m})
test('午晚分段包含起點，不含終點，離峰時段為 false', () => {
  const slots = 'Mo-Fr 09:30-12:00, 14:00-18:00; Sa 08:00-12:00; Su off'
  for (const [day,h,m,expected] of [
    [1,9,29,false],[1,9,30,true],[5,11,59,true],[5,12,0,false],
    [2,13,59,false],[2,14,0,true],[2,18,0,false],[6,8,0,true],[0,10,0,false]
  ]) assert.equal(check(slots,day,h,m),expected,JSON.stringify({day,h,m}))
  assert.equal(check('00:00-24:00',0,23,59),true)
  assert.equal(check('24/7',0,0),true)
  assert.equal(check('off',0,12),false)
})

test('逗號連接數個星期與逗號連接數個時段分別處理', () => {
  const s = 'Mo-Fr 07:00-23:00; Su,Sa 09:00-17:00'
  assert.equal(check(s,6,9),true)
  assert.equal(check(s,0,7),false)
  assert.equal(check(s,1,7),true)
  assert.equal(check('Mo-Th,Su 10:00-12:00,14:00-17:00',0,15),true)
  assert.equal(check('Mo-Th,Su 10:00-12:00,14:00-17:00',5,15),false)
  assert.equal(check('Mo-Fr 09:00-17:00, Sa 09:00-12:00',6,11),true)
  assert.equal(check('Mo, We 10:00-12:00',3,11),true)
})

test('明確的中文週時段可使用，含節日或另有說明的文字不推估', () => {
  assert.equal(check('每日 08:00–21:00',1,8),true)
  assert.equal(check('每日 08:00–21:00',1,21),false)
  assert.equal(check('每日 07:30–翌日 01:30',5,1,29),true)
  assert.equal(check('週二至日 12:30–翌日 00:30',1,0,30),false)
  assert.equal(check('週一至六 07:15–20:00，週日休息',0,12),false)
  assert.equal(check('週三至日 10:00–20:00',3,10),true)
  assert.equal(check('每日 10:00–20:30，除夕及初一休息',6,12),null)
  assert.equal(check('11:30 起，午休與收店時間請先電洽',5,12),null)
})

test('跨午夜與週末接續到下週一，午夜結束的時段不會延長一天', () => {
  assert.equal(check('Sa 22:00-02:00',6,23),true)
  assert.equal(check('Sa 22:00-02:00',0,1,59),true)
  assert.equal(check('Sa 22:00-02:00',0,2),false)
  assert.equal(check('Sa 22:00-02:00',6,1),false)
  assert.equal(check('Fr-Mo 20:00-01:00',2,0,59),true)
  assert.equal(check('Fr-Mo 20:00-01:00',2,20),false)
  assert.equal(check('We 12:00-00:00',4,0),false)
  assert.equal(check('Sa 22:00-02:00; Su off',0,1),null)
})

test('假日例外、重疊規則、錯誤時間、無資料一律保留未知', () => {
  assert.equal(scheduled('24/7',null),null)
  for (const input of [
    '',null,'請先預約','Mo-Fr 10:00-20:00; PH off','Mo-Fr 10:00-20:00; Tu off',
    'Mo 10:00-12:00; Mo 14:00-18:00','Mo 24:00-25:00','10:00-24:30','13:60-14:00',
    '12:00-12:00','Xx 08:00-09:00','Mo-Fr-Sa 08:00-10:00','Mo 10:00-15:00; by appointment'
  ]) assert.equal(check(input,1,11),null,String(input))
})

test('時段顯示保留未解析原文，不將缺值誤寫成休息', () => {
  assert.equal(weekly('24/7'),'每日 24 小時')
  assert.equal(weekly(null),'尚無時段資料')
  assert.equal(weekly('請先預約'),'請先預約')
  assert.match(weekly('Mo 12:00-20:00; Tu off'),/週一 12:00-20:00.*週二 休息/)
})

// 發布檢查依資料的關係與欄位驗證，不固定店家總數、城市數或今天的日期。
function coordinates(lat,lon,key) {
  assert.ok(Number.isFinite(lat) && Math.abs(lat)<=85, '緯度 '+key)
  assert.ok(Number.isFinite(lon) && Math.abs(lon)<=180, '經度 '+key)
}
function isoDay(value,key) {
  assert.match(value,/^\d{4}-\d{2}-\d{2}$/,key)
  assert.equal(new Date(value).toISOString().slice(0,10),value,key)
}
function filled(value,key) {
  assert.equal(typeof value,'string',key)
  assert.ok(value.trim(),key)
  assert.doesNotMatch(value,/[\x00-\x1f\x7f\u202a-\u202e\u2066-\u2069]/,key)
}

test('世界地圖路徑只含繪圖指令，所有國別都能查到地名資料', () => {
  const land = read('land')
  assert.ok(land.length)
  for (const [code,info] of Object.entries(cc)) {
    assert.match(code,/^[A-Z]{2}$/)
    filled(info[0],code)
    assert.match(info[1],/^(AF|AN|AS|EU|NA|SA|OC)$/)
  }
  for (const [code,path] of land) {
    assert.ok(Object.hasOwn(cc,code),code)
    assert.match(path,/^M[\dMZ .,-]+Z$/,code)
  }
})

test('世界地名索引皆有有效座標與國別', () => {
  const cityFiles = readdirSync(data).filter(n=>/^cities\d+\.json$/.test(n))
  assert.ok(cityFiles.length)
  for (const file of cityFiles) {
    const rows = read(file.slice(0,-5))
    assert.ok(rows.length,file)
    for (const [code,name,lat,lon,alias] of rows) {
      assert.ok(Object.hasOwn(cc,code),code)
      filled(name,code)
      assert.equal(typeof alias,'string',name)
      coordinates(lat,lon,name)
    }
  }
})

// 分區清單、時區、店家跨來源去重與分檔驗證見 catalog.test.mjs。
test('精選店家的日期、電話、姓名與來源均可核對，食べログ連結只供日本店家使用', () => {
  const ids = new Set()
  assert.ok(guide.length)
  for (const p of guide) {
    const id = p.id
    assert.match(id,/^[a-z0-9-]+$/)
    assert.ok(!ids.has(id),'重複 ID '+id)
    ids.add(id)
    assert.ok(Object.hasOwn(cc,p.country),id)
    for (const field of ['name','note','city']) filled(p[field],id)
    coordinates(p.lat,p.lon,id)
    assert.ok(Object.hasOwn(kinds,p.kind),id+' '+p.kind)
    assert.ok(Array.isArray(p.tags) && p.tags.length,id)
    assert.equal(new Set(p.tags).size,p.tags.length,id)
    for (const tag of p.tags) filled(tag,id)
    isoDay(p.checked,id)
    if (p.edited) {
      isoDay(p.edited,id)
      assert.ok(p.edited<=p.checked,id)
    }
    assert.ok(safeLink(p.source),id)
    if (p.web) assert.ok(safeLink(p.web),id)
    if (p.geoSource) assert.ok(safeLink(p.geoSource),id)
    if (p.phone) assert.match(p.phone,/^[+\d\s().-]+$/,id)
    if (p.tabelog) {
      assert.equal(p.country,'JP',id)
      assert.ok(safeLink(p.tabelog,'tabelog.com'),id)
    }
    for (const [,url] of reviews(p)) assert.ok(safeLink(url),id)
  }
})

test('照片對應到編目店家，原始頁、作者、授權和實際檔案皆齊全', () => {
  const photos = read('photos')
  const ids = new Set(guide.map(p=>p.id))
  for (const [id,p] of Object.entries(photos)) {
    assert.ok(ids.has(id),id)
    for (const key of ['title','author','license']) filled(p[key],id)
    assert.ok(safeLink(p.url,'commons.wikimedia.org'),id)
    assert.ok(safeLink(p.licenseUrl,'creativecommons.org'),id)
    assert.match(p.file,/^[a-zA-Z0-9_-]+\.jpe?g$/i,id)
    const jpg = readFileSync(new URL('../assets/'+p.file,import.meta.url))
    assert.equal(jpg.readUInt16BE(0),0xffd8,id)
    assert.equal(jpg.readUInt16BE(jpg.length-2),0xffd9,id)
  }
})

test('縮圖和照片授權一一對應，整包小於 480 KiB',()=>{
  const album=readFileSync(new URL('../assets/album.json',import.meta.url))
  assert.ok(album.length<480*1024)
  const photos=JSON.parse(album)
  assert.deepEqual(Object.keys(photos).sort(),Object.keys(read('photos')).sort())
  for(const item of Object.values(photos)){
    const bytes=Buffer.from(item,'base64')
    assert.equal(bytes.toString('ascii',0,4),'RIFF')
    assert.equal(bytes.toString('ascii',8,12),'WEBP')
    assert.equal(bytes.readUInt32LE(4)+8,bytes.length)
  }
})

test('同一份觀光署資料集內的附近店家仍可互相關聯',()=>{
  const source='https://data.gov.tw/dataset/7779'
  const a={...make('tw-tour-a123456789-000001',0,['咖啡']),name:'山邊咖啡',source}
  const b={...make('tw-tour-a123456789-000002',.0003,['咖啡']),name:'河畔咖啡',source}
  assert.equal(rank([a,b],a)[0].p.id,b.id)
  assert.equal(freshness({...b,checked:'2026-01-04'},fixed.getTime()),'交通部觀光署資料')
})

const overture = {
  id:'tw-ov-abcdef01-1234-5678-9012-012345abcdef',source:'https://docs.overturemaps.org/guides/places/',
  checked:'2026-12-16',country:'TW',city:'台北市',lat:25.033,lon:121.53,
  kind:'restaurant',name:'山邊牛肉麵',tags:['牛肉麵','餐廳'],phone:'02-2345-6789'
}
test('Overture 只認完整的來源網址，按月版日期顯示資料新舊',()=>{
  assert.ok(isOverture(overture))
  assert.ok(!isOverture({source:overture.source+'?shop=1'}))
  assert.ok(!isOverture({source:'https://data.gov.tw/dataset/7779'}))
  assert.ok(!isOverture({id:overture.id}))
  const asOf = day => freshness(overture,Date.parse(day))
  assert.equal(asOf('2026-12-15'),'待查證')
  assert.equal(asOf('2026-12-16'),'Overture Maps 資料')
  assert.equal(asOf('2027-01-15'),'Overture Maps 資料')
  assert.equal(asOf('2027-01-16'),'資料已逾 30 天')
})
test('Overture 台灣店名與標籤重疊的口味只算一次，明示菜系保留原權重',()=>{
  const p=profile(overture)
  assert.deepEqual(p.nameTags,['牛肉麵'])
  assert.deepEqual(p.signals.filter(s=>s.label==='牛肉麵'),[
    {label:'牛肉麵',kind:'dish',source:'name',weight:.65}
  ])
  const coded=profile({...overture,cuisine:'beef_noodle'})
  assert.deepEqual(coded.nameTags,[])
  assert.equal(coded.signals.find(s=>s.label==='牛肉麵').weight,1)
  assert.deepEqual(profile({...overture,country:'JP'}).nameTags,[])
})
test('Overture 不同店共用說明頁仍可互推，相近同店有聯絡佐證才合併',()=>{
  const neighbor={...overture,id:'tw-ov-abcdef02-1234-5678-9012-012345abcdef',
    name:'河畔牛肉麵',phone:'02-2345-6780',lon:121.5303}
  const duplicate={...neighbor,id:'tw-ov-abcdef03-1234-5678-9012-012345abcdef',
    name:'山邊牛肉麵總舖',phone:'(02) 2345 6789'}
  const list=[overture,neighbor,duplicate]
  assert.deepEqual(rank(list,overture).map(row=>row.p.id),[neighbor.id])
  assert.deepEqual(rank([overture],neighbor).map(row=>row.p.id),[overture.id])
  assert.deepEqual(rank([{...duplicate,phone:'02-1234-1234'}],overture).map(row=>row.p.id),[duplicate.id])
})
