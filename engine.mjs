// 純函式，不存取 DOM 或網路。位置以 WGS84 經緯度輸入。
export const kinds = {
  restaurant:'餐廳', cafe:'咖啡館', coffee:'咖啡', cheese:'起司', alcohol:'酒類', fast_food:'速食', bar:'酒吧',
  pub:'酒館', ice_cream:'冰品', bakery:'麵包', pastry:'甜點', tea:'茶飲',
  confectionery:'甜點', chocolate:'巧克力', wine:'葡萄酒', beverages:'飲料',
  deli:'熟食', pasta:'麵食', food_court:'美食街', bubble_tea:'手搖飲',juice_bar:'果汁',juice:'果汁', biergarten:'啤酒花園'
}

export const topics = {
  '正餐':/餐廳|美食街|料理|聚餐|午餐|晚餐|麵食|拉麵|牛肉麵|壽司|燒肉|火鍋|便當/,
  '咖啡':/咖啡|café|coffee/i,
  '甜點':/甜點|冰品|巧克力|和菓子|蛋糕|甜食|冰淇淋|雪花冰|豆花|剉冰|泡芙|甜甜圈|馬卡龍|布丁|甜湯/,
  '麵包':/麵包|烘焙|貝果|可頌|bakery/i,
  '小吃':/小吃|點心|速食|熟食|餃|麵食|鹽酥雞|滷味|小籠包|肉圓|臭豆腐|蚵仔煎|蔥抓餅|葱抓餅|滷肉飯|刈包/,
  '飲品':/茶飲|台灣茶|烏龍茶|手搖飲|珍珠奶茶|果汁|飲料|咖啡|飲品/,
  '酒吧':/酒吧|酒館|調酒|啤酒|葡萄酒|居酒屋|酒類/
}
const categoryNames = Object.keys(topics)
const spelling = {
  '臺':'台','魯肉飯':'滷肉飯','鹹酥雞':'鹽酥雞','刨冰':'剉冰','銼冰':'剉冰','蛋撻':'蛋塔',
  '珍奶':'珍珠奶茶','意大利麵':'義大利麵','葱':'蔥','咖喱':'咖哩','割包':'刈包',
  '澁谷':'渋谷','澀谷':'渋谷','区':'區'
}
const spellingPattern = new RegExp(Object.keys(spelling).join('|'),'g')
export function norm(value) {
  const key=String(value??'').normalize('NFKD').toLowerCase().replace(/[\u0300-\u036f\s·・'’\-]/g,'')
  return key.replace(spellingPattern,word=>spelling[word])
    .replace(/[ぁ-ゖ]/gu,letter=>String.fromCharCode(letter.charCodeAt(0)+0x60))
}

// 菜系欄位和既有中文標籤轉成同一特徵。未翻譯的欄位仍可搜尋，不自動推論菜色。
const cuisineNames = {
  taiwanese:'台式料理', chinese:'中式料理', japanese:'日式料理', korean:'韓式料理',
  cantonese:'粵菜', thai:'泰式料理', vietnamese:'越式料理', vietnam:'越式料理',
  american:'美式料理', indian:'印度料理', italian:'義式料理', french:'法式料理',
  austrian:'奧地利料理', british:'英式料理', argentinian:'阿根廷料理', australian:'澳洲料理',
  mexican:'墨西哥料理', turkish:'土耳其料理', greek:'希臘料理', spanish:'西班牙料理',
  portuguese:'葡萄牙料理', german:'德式料理', indonesian:'印尼料理', malaysian:'馬來西亞料理',
  mediterranean:'地中海料理', sichuan:'川菜', yoshoku:'日式洋食', peruvian:'秘魯料理',
  sushi:'壽司', unagi:'鰻魚', sashimi:'生魚片', beef_noodle:'牛肉麵', beef_noodles:'牛肉麵',
  ramen:'拉麵', noodle:'麵食', noodles:'麵食', soba:'蕎麥麵', udon:'烏龍麵', pho:'河粉',
  yakiniku:'燒肉', yakitori:'串燒', okonomiyaki:'大阪燒', yakisoba:'炒麵', teppanyaki:'鐵板燒',
  tempura:'天婦羅', tonkatsu:'炸豬排', izakaya:'居酒屋', takoyaki:'章魚燒', gyudon:'牛丼',
  donburi:'丼飯', hotpot:'火鍋', hot_pot:'火鍋', pizza:'披薩', italian_pizza:'披薩', pasta:'義大利麵',
  burger:'漢堡', hamburger:'漢堡', burger_restaurant:'漢堡', sandwich:'三明治', sandwiches:'三明治',
  fried_chicken:'炸雞', gyoza:'餃子', dumpling:'餃子', dumplings:'餃子', dim_sum:'港點',
  seafood:'海鮮', curry:'咖哩', japanese_curry:'日式咖哩', barbecue:'燒烤', bbq:'燒烤', grill:'燒烤',
  steak:'牛排', steak_house:'牛排', salad:'沙拉', soup:'湯品', beef_soup:'牛肉湯', bagel:'貝果',
  brunch:'早午餐', breakfast:'早餐', lunch:'午餐', dinner:'晚餐', chocolate:'巧克力',
  coffee:'咖啡', coffee_shop:'咖啡', espresso:'咖啡', tea:'茶飲', bubble_tea:'手搖飲',
  juice:'果汁', beer:'啤酒', wine:'葡萄酒', cocktails:'調酒', cocktail:'調酒',
  dessert:'甜點', desserts:'甜點', cake:'蛋糕', bread:'麵包', bakery:'麵包', pastry:'甜點',
  matcha:'抹茶', wagashi:'和菓子', shaved_ice:'剉冰', ice_cream:'冰品', sorbet:'雪酪',
  gelato:'義式冰淇淋', donut:'甜甜圈', doughnut:'甜甜圈', waffle:'鬆餅', waffles:'鬆餅',
  taiwan:'台式料理',beef_bowl:'牛丼',bento:'便當',rice_ball:'飯糰',buffet:'自助餐',
  congee:'粥',porridge:'粥',rice_noodle:'米粉',fried_food:'炸物',soy_milk:'豆漿',
  vegan:'植物料理', vegetarian:'蔬食', vegan_food:'植物料理'
}
const alias = new Map(Object.entries({
  '臺灣料理':'台式料理','台灣料理':'台式料理','臺式料理':'台式料理','臺灣茶':'台灣茶',
  '日本料理':'日式料理','韓國料理':'韓式料理','意大利麵':'義大利麵','義大利料理':'義式料理',
  '臺菜':'台式料理','台菜':'台式料理','魯肉飯':'滷肉飯','鹹酥雞':'鹽酥雞',
  '割包':'刈包','咖喱':'咖哩','葱抓餅':'蔥抓餅','刨冰':'剉冰','銼冰':'剉冰','蛋撻':'蛋塔','珍奶':'珍珠奶茶','下午茶':'午茶',
  '外帶':'可外帶','露天座位':'戶外座位','可外送':'提供外送','外送':'提供外送'
}))
const canonical = s => alias.get(s) || s
const service = new Set(['可外帶','可內用','戶外座位','提供外送','寵物友善','無障礙','可訂位','外送服務'])
const styles = new Set(['午茶','早餐','早午餐','午餐','晚餐','宵夜','聚餐','一人用餐','海景','老店','老屋','伴手禮'])
const types = new Set(['飲品','餐廳','餐飲','咖啡館','酒吧','酒館','速食','美食街','熟食','飲料','小吃','酒類','啤酒花園'])
const wide = new Set(['麵食','茶飲','咖啡','甜點','麵包','冰品','海鮮','手搖飲','湯品','點心','炸物','烘焙','水果','燒烤'])
// 「在地料理」指涉的地域依店而異，跨國同名不構成風味相似的證據。
const generic = new Set(['各國料理','在地料理','亞洲料理','歐式料理','異國料理','複合式餐飲','其他','美食'])
// 詞彙全部是固定的文字常數，店名不會進入正規表示式。較長字詞優先，避免「火雞肉飯」拆成「雞肉飯」。
const cueWords = `
  牛肉麵 牛肉湯 牛肉飯 肉羹 涼麵 米糕 鴨肉 烤鴨 羊肉爐 海鮮 海產
  飯糰 糕餅 太陽餅 甜湯 冰品 甜點 手搖飲 烘焙 鍋燒 臭臭鍋 燒烤
  日本料理 日式 義式 泰式 韓式 小籠湯包 小籠包 滷肉飯 魯肉飯 肉燥飯 雞肉飯
  火雞肉飯 雞排 鹽酥雞 鹹酥雞 炸雞 臭豆腐 蚵仔煎 蚵仔麵線 大腸麵線 擔仔麵 陽春麵
  米粉湯 米粉 麵線 乾拌麵 蔥油餅 蔥抓餅 葱抓餅 碗粿 肉圓 刈包 割包
  滷味 水餃 蒸餃 鍋貼 蛋餅 燒餅 鹹粥 虱目魚 自助餐 便當 早午餐
  早餐 麻辣鍋 火鍋 涮涮鍋 鐵板燒 居酒屋 牛排 炸豬排 燒肉 串燒 鰻魚飯
  鰻魚 牛丼 丼飯 壽司 拉麵 烏龍麵 蕎麥麵 章魚燒 咖哩 咖喱 河粉
  披薩 三明治 漢堡 義大利麵 意大利麵 豆花 仙草 剉冰 刨冰 銼冰 雪花冰
  冰淇淋 紅豆湯 湯圓 鹹湯圓 鳳梨酥 蛋黃酥 甜甜圈 馬卡龍 蛋塔 蛋撻 泡芙
  蛋糕 貝果 可頌 酸種麵包 麵包 和菓子 珍珠奶茶 珍奶 奶茶 紅茶 抹茶
  烏龍茶 豆漿 咖啡 果汁 精釀啤酒 啤酒 調酒
  餃子 豚骨 沾麵 叉燒 奶酪 布丁 煎餃 麻辣燙 牛肉捲餅 肉粽 魚丸
`.trim().split(/\s+/)
const cueNames = new Map(Object.entries({
  'ラーメン':'拉麵','寿司':'壽司','うどん':'烏龍麵','焼肉':'燒肉','たい焼き':'鯛魚燒','たこ焼き':'章魚燒',
  'らーめん':'拉麵','中華そば':'拉麵','つけ麺':'沾麵','豚骨':'豚骨','焼き鳥':'串燒','やきとり':'串燒',
  'お好み焼き':'大阪燒','おにぎり':'飯糰','とんかつ':'炸豬排','天ぷら':'天婦羅','うなぎ':'鰻魚',
  '蕎麦':'蕎麥麵','餃子':'餃子','ぎょうざ':'餃子','海鮮丼':'海鮮丼','唐揚げ':'唐揚雞',
  'コーヒー':'咖啡','珈琲':'咖啡','アイスクリーム':'冰淇淋','ジェラート':'義式冰淇淋',
  'ケーキ':'蛋糕','どら焼き':'銅鑼燒','和菓子':'和菓子','たこ焼':'章魚燒','かき氷':'剉冰',
  '海產':'海鮮','日式':'日式料理','義式':'義式料理','泰式':'泰式料理','韓式':'韓式料理',
  '小籠湯包':'小籠包','臭臭鍋':'火鍋',tacos:'墨西哥捲餅',croissant:'可頌','bubble tea':'手搖飲'
}))

const literalWords=[...new Set([...cueWords,...cueNames.keys()])].filter(k=>!/^[a-z]/.test(k))
const englishWords=/\b(?:ramen|sushi|pizza|gelato|bagel|udon|tacos|espresso|matcha|croissant|bubble tea|coffee)\b/
const cue=new RegExp(literalWords.sort((a,b)=>b.length-a.length).join('|')+'|'+englishWords.source,'gi')

// 多家店共用不可變的特徵描述，只快取有限的詞彙，不以店名或定位紀錄建立全站快取。
const signalPool = new Map()
function signal(label, source) {
  const key = source+'|'+label
  const cached = signalPool.get(key)
  if (cached) return cached
  const kind = service.has(label) ? 'service' : source==='kind'||types.has(label)||generic.has(label) ? 'type'
    : styles.has(label) ? 'style' : /料理$|^(川菜|粵菜|日式洋食)$/.test(label) ? 'cuisine' : 'dish'
  const weight = kind==='service' ? 0 : kind==='type' ? .35 : kind==='style' ? .45
    : kind==='cuisine'||wide.has(label)||source==='name' ? .65 : 1
  const value = Object.freeze({label,kind,source,weight})
  if (signalPool.size < 1024) signalPool.set(key,value)
  return value
}

// 從店名只取「有出現在字面上」的特定食物詞，不推斷評價、實際菜單或店家是否仍營業。
const profiles = new Map()
export const isTourism=p=>p.source==='https://data.gov.tw/dataset/7779'
export const isRegistry=p=>p.source==='https://data.gov.tw/dataset/9400'
export const isOverture=p=>isRegistry(p)||p.source==='https://docs.overturemaps.org/guides/places/'
const sharedSource=p=>isTourism(p)||isOverture(p)
export function profile(v) {
  if (v.signals && Number.isFinite(v.totalWeight)) return v
  const hits = v.name && !/不賣|沒有|不含|不是|無售/.test(v.name)
    ? String(v.name).slice(0,160).normalize('NFKC').match(cue) : null
  const tw = v.country==='TW' && (sharedSource(v)||/^(?:node|way|relation)\//.test(v.id))
  // 相同店型、來源標籤與字面線索共用唯讀的權重向量，避免每家連鎖分店重複配置。
  const key=JSON.stringify([v.kind,v.cuisine,v.tags,v.nameTags,tw,hits])
  const cached=profiles.get(key)
  if (cached) return cached
  const result=buildProfile(v,hits,tw)
  if (profiles.size<8192 && key.length<512) profiles.set(key,result)
  return result
}
function buildProfile(v,hits,tw) {
  const type = Object.hasOwn(kinds,v.kind) ? kinds[v.kind] : '餐飲'
  const tags = [], signals = [], nameTags = []
  let totalWeight=0, specific=false
  function add(label,source) {
    if (!label || tags.includes(label)) return
    const s=signal(label,source)
    tags.push(label)
    signals.push(s)
    totalWeight+=s.weight
    if (source==='name') nameTags.push(label)
    if (s.kind==='dish'||s.kind==='cuisine'||s.kind==='style') specific=true
  }
  const coded=[]
  if (typeof v.cuisine==='string' && v.cuisine) {
    for (const code of v.cuisine.slice(0,320).toLowerCase().split(/[;,]/)) {
      const key=code.trim()
      if (Object.hasOwn(cuisineNames,key)) coded.push(cuisineNames[key])
    }
  }
  const literal=Array.isArray(v.nameTags) ? v.nameTags.filter(t=>typeof t==='string').map(canonical) : []
  if (hits) for (const word of hits) {
    const key=word.toLowerCase()
    literal.push(cueNames.get(key)||cuisineNames[key]||canonical(word))
  }
  if (Array.isArray(v.tags)) {
    for (const raw of v.tags) {
      if (typeof raw==='string' && raw.length<=64) {
        const tag=canonical(raw.trim())
        // 台灣資料產生器也從名稱擷取字詞，不能把同一字詞再算成第二份證據。
        const byName=(tw||v.nameTags) && literal.includes(tag) && !coded.includes(tag)
        if (tag!==type) add(tag,byName ? 'name' : 'tag')
      }
      if (tags.length>=32) break
    }
  }
  for (const label of coded) add(label,'cuisine')
  for (const label of literal) {
    if (nameTags.length>=3) break
    if (label!==type) add(label,'name')
  }
  add(type,'kind')
  Object.freeze(tags)
  Object.freeze(signals)
  Object.freeze(nameTags)
  return Object.freeze({type,tags,signals,nameTags,totalWeight,specific})
}
function categoryFor(tags) {
  const all=tags.join(' ')
  return categoryNames.filter(t=>topics[t].test(all))
}

// 舊版選店使用「台北」等簡稱。新竹、嘉義的市與縣須分開，不能一律刪掉行政區後綴。
const twCities = new Map(('基隆市 台北市 新北市 桃園市 新竹市 台中市 嘉義市 台南市 高雄市 苗栗縣 彰化縣 南投縣 雲林縣 屏東縣 宜蘭縣 花蓮縣 台東縣 澎湖縣 金門縣 連江縣')
  .split(' ').map(s=>[s.slice(0,-1),s]))
function cityKey(name,country) {
  const key=norm(name)
  return country==='TW' ? twCities.get(key)||key : key
}

function makeKey(v,location,f,categories) {
  return norm([v.name, v.brand, v.branch, location, v.city, v.country==='TW'?twCities.get(v.city?.replace('臺','台')):'',
    v.district, v.street, v.country, v.address, v.cuisine, v.note, ...f.tags,...categories].join(' '))
}
export function searchKey(v,location='') {
  const f=profile(v)
  return makeKey(v,location,f,categoryFor(f.tags))
}
export function decorate(v,location='') {
  const f=profile(v), category=categoryFor(f.tags)
  return {...v,...f,category,key:makeKey(v,location,f,category)}
}
function terms(query) {
  return query.trim().split(/\s+/).map(norm).filter(Boolean)
}
function matched(p,words,topic) {
  if (topic && !(p.category||categoryFor(profile(p).tags)).includes(topic)) return false
  if (!words.length) return true
  const key=p.key||searchKey(p)
  return words.every(w=>key.includes(w))
}
export function matches(p,query='',topic='') {
  const words=terms(query)
  return (!query.trim()||words.length>0) && matched(p,words,topic)
}
export function km(a,b) {
  const rad = Math.PI/180
  const h=Math.sin((a.lat-b.lat)*rad/2)**2 +
    Math.cos(a.lat*rad)*Math.cos(b.lat*rad)*Math.sin((a.lon-b.lon)*rad/2)**2
  return 12742*Math.asin(Math.sqrt(Math.min(1,h)))
}
export const distance = n => n < 1 ? Math.round(1000*n)+' m' : n.toLocaleString('zh-TW',{maximumFractionDigits:n<100?1:0})+' km'

const groupKeys = {dish:'dishes',cuisine:'cuisines',style:'styles',type:'types',service:'services'}
const cleanTags = list => (Array.isArray(list) ? list : [list]).filter(Boolean).map(canonical)
const prefSet = list => list?.length ? new Set(cleanTags(list)) : null

// 只有入選的店才配置解說欄位。候選預選與解說使用完全相同的計分函式。
// return 負數只供 rank 辨認「遠距同店型備選」，畫面與 edge 一律回傳正分。
function compare(f,g,d,mode,boost,detail) {
  let common=0, total=f.totalWeight+g.totalWeight
  let strong=false, food=false, style=false, hasDish=false
  for (let i=0;i<f.tags.length;i++) {
    const label=f.tags[i], j=g.tags.indexOf(label)
    if (j<0) continue
    const x=f.signals[i], y=g.signals[j]
    const kind=x.kind==='type'||y.kind==='type' ? 'type' : x.kind
    const w=Math.min(x.weight,y.weight)
    const preferred=!!(boost?.has(label) && kind!=='type' && w)
    // 共用特徵若有一邊僅來自店名，就只取較保守的權重。
    common+=preferred ? 2*w : w
    if (preferred) total+=x.weight+y.weight
    if (kind==='dish'||kind==='cuisine') {
      food=true
      if (kind==='dish') hasDish=true
      if (w===1) strong=true
    } else if (kind==='style') style=true
    if (detail) {
      detail.evidence.push({label,kind,sourceA:x.source,sourceB:y.source,weight:preferred ? w*2 : w,preferred})
      detail.shared.push(label)
      detail[groupKeys[kind]].push(label)
      if (x.source==='name'||y.source==='name') detail.inferred.push(label)
      if (preferred) detail.preferred.push(label)
    }
  }
  const related=food||style
  const nearbyOnly=!related && d<=3 && mode!=='taste'
  const fallback=!related && mode==='mix' && d>3 && !f.specific && f.type===g.type && f.type!=='餐飲'
  const near=1/(1+d/1.5)
  const ratio=mode==='walk' ? .24 : mode==='taste' ? 1 : .68
  // 共用字面菜名或寬泛品類時，上限 65%。只有菜系上限 45%，只共用情境時上限 35%。
  // 店型與設施皆不能單獨產生口味分數。備選只表示同店型及距離。
  const ceiling = strong ? 1 : hasDish ? .65 : food ? .45 : style ? .35 : 0
  const denominator=Math.max(2.2,total)
  const taste=Math.min(ceiling,2*common/denominator)
  const tastePoints=100*ratio*taste
  const nearPoints=fallback ? Math.max(1,10/(1+(d-3)/12))
    : related||nearbyOnly ? 100*(1-ratio)*near : 0
  const score=Math.round(tastePoints+nearPoints)
  if (detail) Object.assign(detail,{d,taste,near,score,tastePoints,nearPoints,nearbyOnly,fallback,
    ceiling,commonWeight:common,denominator})
  return fallback ? -score : score
}

function describe(a,b,mode,boost) {
  const f=profile(a),g=profile(b)
  const sameCity=!!(a.country && a.country===b.country && a.city && b.city &&
    cityKey(a.city,a.country)===cityKey(b.city,b.country))
  const sameDistrict=!!(sameCity && a.district && b.district && norm(a.district)===norm(b.district))
  const sameStreet=!!(sameCity && a.street && b.street && norm(a.street)===norm(b.street) &&
    (sameDistrict||!a.district||!b.district))
  const detail={
    evidence:[], shared:[], dishes:[], cuisines:[], styles:[], types:[], services:[], inferred:[], preferred:[],
    onlyA:f.tags.filter(t=>!g.tags.includes(t)), onlyB:g.tags.filter(t=>!f.tags.includes(t)),
    sameCity,sameDistrict,sameStreet
  }
  compare(f,g,km(a,b),mode,boost,detail)
  return detail
}
export function edge(a,b,mode='mix',prefer=[]) {
  return describe(a,b,mode,prefSet(prefer))
}

function isPoint(p) {
  return Number.isFinite(p?.lat) && Number.isFinite(p.lon) && Math.abs(p.lat)<=90 && Math.abs(p.lon)<=180
}
function inScope(p,country,city,district,street) {
  return (!country||country===p.country) &&
    (!city||cityKey(p.city,p.country)===cityKey(city,p.country)) &&
    (!district||norm(p.district)===norm(district)) &&
    (!street||norm(p.street)===norm(street))
}

// 限制圖上一個品牌最多一間。只使用明示品牌、同名或分店後綴，不以相似字串猜品牌。
// 地圖 nearest 不做這一步，同品牌不同門市仍能單獨查看。
function family(p) {
  const name=String(p.brand||p.name||'').slice(0,160)
  const base=name.replace(/專門店$/u,'').replace(/(?:\s+|[（(·｜|－–—-])[^()（）·｜|－–—-]{1,20}(?:分店|門市|本店|店|分館)[）)]?$/u,'')
  const key=norm(base)
  return key.length>1 ? key : ''
}
// 同一個點有時同時有手動選店與 OSM 名稱。僅在相近位置、名稱與聯絡線索相符時合併。
function sameShop(a,b,d) {
  if (d>.15) return false
  // 觀光署與 Overture 共用整份資料集的說明頁，不能當成單店網址。
  if ((a.source && (a.source===b.source||a.source===b.geoSource) && !sharedSource(a))||
      (b.source && b.source===a.geoSource && !sharedSource(b))) return true
  const x=norm(a.name), y=norm(b.name)
  if (Math.min(x.length,y.length)<3 || !(x.includes(y)||y.includes(x))) return false
  const phone=a.phone && b.phone && a.phone.replace(/\D/g,'')===b.phone.replace(/\D/g,'')
  const address=a.address && b.address && norm(a.address).replace(/^\d{3,6}/,'')===norm(b.address).replace(/^\d{3,6}/,'')
  return !!(phone||address||d<.01)
}
function before(score,d,id,row) {
  return score!==row.score ? score>row.score : d!==row.d ? d<row.d : id<row.p.id
}
function keep(rows,limit,p,d,score,brand='') {
  let i=rows.length
  if (i>=limit && !before(score,d,p.id,rows[i-1])) return
  for (let j=0;j<i;j++) {
    const old=rows[j]
    if (p.id===old.p.id || (brand && brand===old.brand)) {
      if (!before(score,d,p.id,old)) return
      rows.splice(j,1)
      i--
      break
    }
  }
  while (i>0 && before(score,d,p.id,rows[i-1])) i--
  rows.splice(i,0,{p,d,score,brand})
  if (rows.length>limit) rows.pop()
}
const complete = p => p.signals && p.category && p.key ? p : decorate(p)

// 直接接受原始列。每次只保留前 K 筆，先做緯度範圍與距離剪枝，再比對文字。
// 以 111 km/度當保守下界，避免在換日線附近誤刪鄰店。
export function nearest(places,center,{limit=30,radiusKm=Infinity,query='',topic='',country='',city='',district='',street=''}={}) {
  const rows=[],words=terms(query)
  if (!isPoint(center)||!(limit>=1)||!(radiusKm>=0)||(query.trim()&&!words.length)) return []
  let cut=radiusKm
  for (const p of places) {
    if (!isPoint(p)||Math.abs(p.lat-center.lat)*111>cut||!inScope(p,country,city,district,street)) continue
    const d=km(center,p)
    if (d>cut||!matched(p,words,topic)) continue
    keep(rows,limit,p,d,0)
    if (rows.length===limit) cut=rows[limit-1].d
  }
  return rows.map(({p,d})=>({p:complete(p),d}))
}

export function rank(places,a,{
  b=null,mode='mix',tag='',country='',limit=6,city='',district='',street='',radiusKm=Infinity,prefer=[],cache=null
}={}) {
  if (!isPoint(a)||(b&&!isPoint(b))||!(limit>=1)||!(radiusKm>=0)) return []
  const rows=[], reserve=[]
  const f=profile(a), g=b?profile(b):null, firstBrand=family(a),secondBrand=b?family(b):''
  const required=cleanTags(tag), boost=prefSet(prefer)
  const cut=mode==='walk'?Math.min(3,radiusKm):radiusKm
  for (const p of places) {
    if (!isPoint(p)||p.id===a.id||p.id===b?.id||Math.abs(p.lat-a.lat)*111>cut) continue
    if (!inScope(p,country,city,district,street)) continue
    const d=km(a,p)
    if (d>cut) continue
    // 呼叫端可提供 WeakMap 快取同一版不可變資料。切換批次時換新物件或重建快取。
    let candidate=cache?.get(p)
    if (!candidate) {
      candidate=profile(p)
      cache?.set(p,candidate)
    }
    if (required.length && !required.every(t=>candidate.tags.includes(t))) continue
    const left=compare(f,candidate,d,mode,boost,null)
    if (!left || (left<0 && (b||rows.length))) continue
    const otherDistance=b ? km(b,p) : Infinity
    const right=b ? compare(g,candidate,otherDistance,mode,boost,null) : null
    if (b && right<=0) continue
    const score=b ? Math.round(2*left*right/(left+right)) : Math.abs(left)
    const list=left<0 ? reserve : rows
    if (list.length>=limit && !before(score,d,p.id,list[list.length-1])) continue
    if (sameShop(a,p,d)||(b&&sameShop(b,p,otherDistance))) continue
    const brand=family(p)
    if (brand && (brand===firstBrand||brand===secondBrand)) continue
    keep(list,limit,p,d,score,brand)
  }
  // 有實質候選時，不用遠距同店型備選填滿剩餘名額。
  return (rows.length ? rows : reserve).map(r=>{
    const p=complete(r.p)
    return {p,score:r.score,left:describe(a,p,mode,boost),right:b?describe(b,p,mode,boost):null}
  })
}

export function safeLink(raw, host='') {
  try {
    const u=new URL(raw)
    if(!/^https:\/\//i.test(raw)||u.protocol!=='https:'||u.username||u.password||u.port||
       !/^[a-z0-9.-]+\.[a-z]{2,}$/i.test(u.hostname)||/\.(local|localhost|internal)$/i.test(u.hostname)||
       host&&u.hostname!==host) return ''
    return u.href
  } catch { return '' }
}
export function freshness(p,now=Date.now()){
  const day=Date.parse(p.checked),age=Math.floor((now-day)/86400000)
  if(!Number.isFinite(day)||new Date(day).toISOString().slice(0,10)!==p.checked||age<0) return '待查證'
  if(age>30) return '資料已逾 30 天'
  if(p.note) return '有店家資料來源'
  if(isTourism(p)) return '交通部觀光署資料'
  return isOverture(p)?'Overture Maps 資料':'地圖資料'
}
export function reviews(p) {
  const enc=encodeURIComponent
  const target=enc([p.name,p.address || p.city || [p.lat,p.lon].join(',')].filter(Boolean).join(' '))
  const maps='https://www.google.com/maps/search/?api=1&query='+target
  const local=(label,domain)=>[label+' 搜尋','https://www.google.com/search?q='+enc('site:'+domain+' ')+target]
  const byRegion={
    JP:safeLink(p.tabelog,'tabelog.com')?['食べログ 店家頁',safeLink(p.tabelog,'tabelog.com')]:local('食べログ','tabelog.com'),
    TW:local('愛食記','ifoodie.tw'), HK:local('OpenRice','openrice.com'), MO:local('OpenRice','openrice.com'),
    KR:['Naver 地圖','https://map.naver.com/p/search/'+enc(p.name)],
    TH:local('Wongnai','wongnai.com'), CN:local('大眾點評','dianping.com'),
    SG:local('Burpple','burpple.com'), MY:local('Burpple','burpple.com'),
    IN:local('Zomato','zomato.com'), BR:local('Restaurant Guru','restaurantguru.com'),
    AU:local('AGFG','agfg.com.au'), DE:local('OpenTable','opentable.de')
  }
  if(['US','CA','GB','IE'].includes(p.country))byRegion[p.country]=['Yelp 搜尋','https://www.yelp.com/search?find_desc='+enc(p.name)+'&find_loc='+enc(p.address || p.city || p.country)]
  if(['FR','ES','IT','PT','NL','BE','CH','SE'].includes(p.country))byRegion[p.country]=local('TheFork','thefork.com')
  return [['Google 地圖評價',maps],Object.hasOwn(byRegion,p.country)?byRegion[p.country]:local('Tripadvisor','tripadvisor.com')]
}
