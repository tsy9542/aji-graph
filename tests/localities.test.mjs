import test from 'node:test'
import assert from 'node:assert/strict'
import {buildLocalities} from '../localities.mjs'

const taipei = {country:'TW', city:'台北市', district:'大安區'}
const street = {...taipei, street:'永康街'}
const places = Object.freeze([
  Object.freeze({id:1, ...street}),
  {id:2, ...street, city:'臺北市'},
  {id:3, ...taipei, street:'信義路二段'},
  {id:4, country:'TW', city:'台北市', district:'中山區', street:'建國北路'},
  {id:5, country:'TW', city:'新北市', district:'甲區', street:'永康街'},
  {id:6, country:'JP', city:'東京', district:'渋谷区', street:'センター街'},
  {id:7, country:'JP', city:'東京', district:'中央区', street:'銀座'},
  {id:8, country:'JP', city:'福岡市', district:'博多区', street:'上川端町'}
])
const db = buildLocalities(places)

test('選單只受上層限制，數量是符合條件的店家數', () => {
  assert.deepEqual(db.options('country',street), [{value:'JP', count:3}, {value:'TW', count:5}])
  assert.deepEqual(db.options('city',street), [{value:'台北市', count:4}, {value:'新北市', count:1}])
  assert.equal(db.options('district',street).length,2)
  assert.deepEqual(db.options('street',street), [{value:'永康街', count:2}, {value:'信義路二段', count:1}])
  assert.deepEqual(db.options('street',{country:'TW'}).find(x=>x.value==='永康街'), {value:'永康街', count:3})
  assert.deepEqual(db.options('city',{country:'XX'}), [])
})

test('空白為萬用值，查無地區要回空陣列，物件身分和原始欄位不變', () => {
  assert.equal(db.resolve({country:'',city:' ',district:'',street:''}).length,places.length)
  const results=db.resolve({...street,city:'臺北市',country:'tw'})
  assert.equal(results.length,2)
  assert.equal(results[0],places[0])
  assert.equal(results[1].city,'臺北市')
  assert.deepEqual(db.resolve({country:'JP',city:'台北市'}),[])
  assert.deepEqual(db.resolve({district:'沒有此區'}),[])
  assert.deepEqual(db.resolve({street:'永康街'}),[places[0],places[1],places[4]])
})

test('相同 ID 只計一次，缺少 ID 的不同店家不會合併', () => {
  const a={...street}
  const local=buildLocalities([places[0],{...places[0]},a,a,{...street},null])
  assert.equal(local.resolve().length,3)
  assert.equal(local.suggest('大安')[0].count,3)
})

test('建議以完整行政路徑分組，可跳過行政區、換字形或連寫查詢', () => {
  const wanted=[{...street,count:2}]
  for(const query of ['台北 永康街','永康街  臺北','台灣 大安 永康街','臺北市大安區永康街','臺北市永康街']) {
    assert.deepEqual(db.suggest(query),wanted,query)
  }
  assert.deepEqual(db.suggest('大安'),[{...taipei,street:'',count:3}])
  assert.deepEqual(db.suggest('永康街'),[...wanted,{country:'TW',city:'新北市',district:'甲區',street:'永康街',count:1}])
  assert.deepEqual(db.suggest('永康街',{city:'臺北市'}),wanted)
  assert.deepEqual(db.suggest('永康街',{},1),wanted)
  assert.deepEqual(db.suggest('永康街',{country:'JP'}),[])
  assert.deepEqual(db.suggest('  '),[])
  assert.deepEqual(db.suggest('街',{},0),[])
  assert.deepEqual(db.suggest('台北 銀座'),[])
})

test('日本漢字異體、半形片假名、平假名及濁音比對', () => {
  assert.deepEqual(db.resolve({country:'JP',district:'澀谷區',street:'ｾﾝﾀｰ街'}),[places[5]])
  assert.equal(db.suggest('せんたー街')[0].street,'センター街')
  assert.equal(db.suggest('東京都渋谷区センター街')[0].district,'渋谷区')
  assert.equal(db.suggest('日本　博多')[0].city,'福岡市')
  assert.equal(db.suggest('東京 銀座')[0].district,'中央区')
  assert.equal(buildLocalities([{street:'ｷﾞﾝｻﾞ'}]).suggest('ぎんざ')[0].count,1)
  assert.deepEqual(buildLocalities([{street:'ｷﾞﾝｻﾞ'}]).suggest('きんざ'),[])
})

test('僅精選項目的完整地址可補街道，不覆蓋既有值，不猜一般圖資缺欄', () => {
  const guide={...taipei,note:'精選',address:'臺北市大安區永康街6巷1號'}
  const local=buildLocalities([guide,{...guide,street:'本來的街'}, {...guide,note:''},
    {country:'JP',note:'精選',address:'東京都中央区銀座4-5-7 2F'},
    {country:'US',note:'精選',address:'4 Clinton Street, New York'}])
  assert.deepEqual(local.resolve(street),[guide])
  assert.equal(guide.street,undefined)
  assert.equal(local.suggest('Clinton')[0].street,'Clinton Street')
  assert.equal(local.suggest('銀座')[0].street,'銀座')
  assert.equal(local.resolve({street:'本來的街'}).length,1)
})

test('缺區資料遵守萬用值語意，跨區建議的數量與實際結果相符', () => {
  const local=buildLocalities([{...street,district:''},{...street}])
  const suggestions=local.suggest('永康街')
  assert.equal(suggestions.length,2)
  for (const result of suggestions) assert.equal(result.count,local.resolve(result).length)
})

test('西文大小寫、重音與數字排序，無資料時不產生空地名', () => {
  const local=buildLocalities([{city:'Montréal',street:'Rue 12'},{city:'MONTREAL',street:'Rue 2'},{}])
  assert.deepEqual(local.options('city'),[{value:'Montréal',count:2}])
  assert.deepEqual(local.options('street',{city:'Montreal'}).map(x=>x.value),['Rue 2','Rue 12'])
  assert.equal(local.suggest('montreal rue 12')[0].street,'Rue 12')
  assert.deepEqual(buildLocalities([]).suggest('美食'),[])
})

test('十萬筆索引仍能依街區精確計數並只回指定數量的建議', () => {
  const local=buildLocalities(Array.from({length:100_000},(_,id)=>({
    ...taipei,id,street:'測試路'+(id%500)
  })))
  assert.equal(local.options('district',taipei)[0].count,100_000)
  assert.equal(local.resolve({street:'測試路5'}).length,200)
  assert.equal(local.suggest('測試路5',taipei,4).length,4)
  assert.equal(local.suggest('測試路5',taipei,4)[0].street,'測試路5')
})
