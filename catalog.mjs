// 每次都取相同的檔案，地區查詢、輸入字串與定位不會變成網路參數。
const scopes=['tw','jp','world']
const fields='id name lat lon country city district street kind cuisine address hours phone web tags source checked edited'.split(' ')
const hex=buf=>Array.from(new Uint8Array(buf),n=>n.toString(16).padStart(2,'0')).join('')

// Date.parse 會自動校正部分不存在的日期，須再比對原本的年月日。
function utcDay(value){
  if(typeof value!=='string'||!/^\d{4}-\d{2}-\d{2}$/.test(value))return NaN
  const ms=Date.parse(value)
  return Number.isFinite(ms)&&new Date(ms).toISOString().slice(0,10)===value ? ms/86400000 : NaN
}
const text=value=>typeof value==='string'&&!/[<>\x00-\x1f\x7f-\x9f\u061c\u200e\u200f\u2028-\u202e\u2066-\u2069\ufeff]/u.test(value)
const filled=value=>text(value)&&value.trim().length>0
function overtureRecord(scope,p){
  const matched=p.source==='https://data.gov.tw/dataset/9400'
  if(scope!=='tw'||p.country!=='TW'||!matched&&p.source!=='https://docs.overturemaps.org/guides/places/'||
    typeof p.id!=='string'||!/^tw-ov-[0-9a-f]{8}(?:-[0-9a-f]{4}){3}-[0-9a-f]{12}$/.test(p.id))return false
  const age=utcDay(p.checked)-utcDay(p.edited)
  return age>=0&&age<=120&&p.web===''&&p.hours===''&&
    filled(p.name)&&filled(p.city)&&filled(p.district)&&filled(p.address)&&
    (matched?p.phone==='':text(p.phone)&&/\d/.test(p.phone)&&/^[+\d\s().-]+$/.test(p.phone))&&
    text(p.street)&&text(p.cuisine)&&Array.isArray(p.tags)&&p.tags.length>0&&p.tags.every(filled)
}
export async function manifests(){
  return Promise.all(scopes.map(async scope=>{
    const r=await fetch('data/'+scope+'.json',{credentials:'omit',cache:'no-cache',redirect:'error'})
    if(!r.ok)throw Error('找不到地區清單')
    const m=await r.json()
    if(m.scope!==scope||m.version!==1||!Array.isArray(m.parts)||!m.parts.length||m.parts.length>64||
      !Number.isSafeInteger(m.count)||m.count<1||m.count>200000||
      m.parts.some((p,i)=>p.file!==scope+'-'+String(i).padStart(2,'0')+'.bin'||!Number.isSafeInteger(p.count)||p.count<1)||
      m.parts.reduce((n,p)=>n+p.count,0)!==m.count||
      !Array.isArray(m.fields)||m.fields.length!==fields.length||!fields.every(k=>m.fields.includes(k))||
      !Array.isArray(m.centers)||m.centers.some(([cc,name,lat,lon])=>!/^[A-Z]{2}$/.test(cc)||!name||!Number.isFinite(lat)||!Number.isFinite(lon)))throw Error('清單格式不符')
    return m
  }))
}
async function block(m,part){
  const {file,bytes,rawBytes,sha256,count}=part
  if(!new RegExp('^'+m.scope+'-[0-9]{2,3}\\.bin$').test(file)||
    !Number.isSafeInteger(bytes)||bytes<=0||bytes>512000||
    !Number.isSafeInteger(rawBytes)||rawBytes<=0||rawBytes>6900000||!/^[0-9a-f]{64}$/.test(sha256))throw Error('無效檔案')
  const r=await fetch('data/'+file+'?v='+sha256.slice(0,16),{credentials:'omit',redirect:'error'})
  if(!r.ok)throw Error('下載失敗')
  const content=new Uint8Array(bytes)
  let used=0
  const stream=r.body.getReader()
  while(true){
    const {done,value}=await stream.read()
    if(done)break
    if(used+value.length>bytes){await stream.cancel();throw Error('下載上限')}
    content.set(value,used)
    used+=value.length
  }
  if(used!==bytes)throw Error('下載不完整')
  if(content.byteLength!==bytes||hex(await crypto.subtle.digest('SHA-256',content))!==sha256)throw Error('校驗失敗')
  const reader=new Blob([content]).stream().pipeThrough(new DecompressionStream('gzip')).getReader()
  let pos=0
  const plain=new Uint8Array(rawBytes)
  while(true){
    const {done,value}=await reader.read()
    if(done)break
    if(pos+value.length>rawBytes){await reader.cancel();throw Error('解壓上限')}
    plain.set(value,pos)
    pos+=value.length
  }
  if(pos!==rawBytes)throw Error('資料不完整')
  const rows=JSON.parse(new TextDecoder('utf-8',{fatal:true}).decode(plain))
  if(rows.length!==count)throw Error('筆數不符')
  return rows.map(row=>{
    if(!Array.isArray(row)||row.length!==m.fields.length)throw Error('欄位數不符')
    const p={}
    for(let j=0;j<m.fields.length;j++)p[m.fields[j]]=row[j]
    const osm=/^(node|way|relation)\/[1-9]\d*$/.test(p.id)&&p.source==='https://www.openstreetmap.org/'+p.id
    const tourism=m.scope==='tw'&&p.country==='TW'&&/^tw-tour-[a-z0-9]{10}-[a-z0-9]{6}$/.test(p.id)&&
      p.source==='https://data.gov.tw/dataset/7779'&&p.web===''&&p.address&&p.district&&
      (p.phone||p.hours)&&Date.parse(p.edited)<=Date.parse(p.checked)&&Date.parse(p.checked)-Date.parse(p.edited)<=730*86400000
    if(!(osm||tourism||overtureRecord(m.scope,p))||!p.name||!p.city||!/^[A-Z]{2}$/.test(p.country)||!Number.isFinite(p.lat)||!Number.isFinite(p.lon)||!Array.isArray(p.tags))throw Error('無效店家')
    return p
  })
}
export async function loadParts(sets,onProgress){
  const jobs=sets.flatMap(m=>m.parts.map(p=>[m,p]))
  if(jobs.reduce((n,[,p])=>n+p.rawBytes,0)>96*1024*1024)throw Error('資料量超過此版本支援範圍')
  const blocks=new Array(jobs.length)
  let completed=0,index=0
  async function next(){
    while(index<jobs.length){
      const i=index++
      blocks[i]=await block(...jobs[i])
      onProgress(++completed,jobs.length)
    }
  }
  await Promise.all([next(),next(),next(),next()])
  return blocks.flat()
}


// 2026-12-18 台灣區域檔的鄉鎮市區名稱 © OpenStreetMap contributors (ODbL 1.0)。
// 以縣市與區名組合，避免把不同縣市的東區、北區等視為同一區。
const twDistricts={
  "台北市": ["中山區","中正區","信義區","內湖區","北投區","南港區","士林區","大同區","大安區","文山區","松山區","萬華區"],
  "基隆市": ["七堵區","中山區","中正區","仁愛區","信義區","安樂區","暖暖區"],
  "新北市": ["三峽區","三芝區","三重區","中和區","五股區","八里區","土城區","坪林區","平溪區","新店區","新莊區","板橋區","林口區","樹林區","永和區","汐止區","泰山區","淡水區","深坑區","烏來區","瑞芳區","石碇區","石門區","萬里區","蘆洲區","貢寮區","金山區","雙溪區","鶯歌區"],
  "高雄市": ["三民區","仁武區","內門區","六龜區","前金區","前鎮區","大寮區","大樹區","大社區","小港區","岡山區","左營區","彌陀區","新興區","旗山區","旗津區","杉林區","林園區","桃源區","梓官區","楠梓區","橋頭區","永安區","湖內區","燕巢區","田寮區","甲仙區","美濃區","苓雅區","茂林區","茄萣區","路竹區","那瑪夏區","阿蓮區","鳥松區","鳳山區","鹽埕區","鼓山區"],
  "台南市": ["七股區","下營區","中西區","仁德區","佳里區","六甲區","北區","北門區","南化區","南區","善化區","大內區","學甲區","安南區","安定區","安平區","官田區","將軍區","山上區","左鎮區","後壁區","新化區","新市區","新營區","東區","東山區","柳營區","楠西區","歸仁區","永康區","玉井區","白河區","西港區","關廟區","鹽水區","麻豆區","龍崎區"],
  "南投縣": ["中寮鄉","仁愛鄉","信義鄉","南投市","名間鄉","國姓鄉","埔里鎮","水里鄉","竹山鎮","草屯鎮","集集鎮","魚池鄉","鹿谷鄉"],
  "桃園市": ["中壢區","八德區","大園區","大溪區","平鎮區","復興區","新屋區","桃園區","楊梅區","蘆竹區","觀音區","龍潭區","龜山區"],
  "屏東縣": ["三地門鄉","九如鄉","佳冬鄉","來義鄉","內埔鄉","南州鄉","屏東市","崁頂鄉","恆春鎮","新園鄉","新埤鄉","春日鄉","東港鎮","枋寮鄉","枋山鄉","林邊鄉","泰武鄉","滿州鄉","潮州鎮","牡丹鄉","獅子鄉","琉球鄉","瑪家鄉","竹田鄉","萬丹鄉","萬巒鄉","車城鄉","里港鄉","長治鄉","霧台鄉","高樹鄉","鹽埔鄉","麟洛鄉"],
  "嘉義市": ["東區","西區"],
  "新竹市": ["北區","東區","香山區"],
  "嘉義縣": ["中埔鄉","六腳鄉","大埔鄉","大林鎮","太保市","布袋鎮","新港鄉","朴子市","東石鄉","梅山鄉","民雄鄉","水上鄉","溪口鄉","番路鄉","竹崎鄉","義竹鄉","阿里山鄉","鹿草鄉"],
  "新竹縣": ["五峰鄉","北埔鄉","寶山鄉","尖石鄉","峨眉鄉","新埔鎮","新豐鄉","橫山鄉","湖口鄉","竹北市","竹東鎮","芎林鄉","關西鎮"],
  "宜蘭縣": ["三星鄉","五結鄉","冬山鄉","南澳鄉","員山鄉","壯圍鄉","大同鄉","宜蘭市","礁溪鄉","羅東鎮","蘇澳鎮","頭城鎮"],
  "苗栗縣": ["三灣鄉","三義鄉","公館鄉","卓蘭鎮","南庄鄉","大湖鄉","後龍鎮","泰安鄉","獅潭鄉","竹南鎮","苑裡鎮","苗栗市","西湖鄉","通霄鎮","造橋鄉","銅鑼鄉","頭份市","頭屋鄉"],
  "雲林縣": ["二崙鄉","元長鄉","北港鎮","口湖鄉","古坑鄉","台西鄉","四湖鄉","土庫鎮","大埤鄉","崙背鄉","斗六市","斗南鎮","東勢鄉","林內鄉","水林鄉","莿桐鄉","虎尾鎮","褒忠鄉","西螺鎮","麥寮鄉"],
  "彰化縣": ["二林鎮","二水鄉","伸港鄉","北斗鎮","和美鎮","員林市","埔心鄉","埔鹽鄉","埤頭鄉","大城鄉","大村鄉","彰化市","永靖鄉","溪州鄉","溪湖鎮","田中鎮","田尾鄉","社頭鄉","福興鄉","秀水鄉","竹塘鄉","線西鄉","芬園鄉","花壇鄉","芳苑鄉","鹿港鎮"],
  "台中市": ["中區","北區","北屯區","南區","南屯區","后里區","和平區","外埔區","大安區","大甲區","大肚區","大里區","大雅區","太平區","新社區","東勢區","東區","梧棲區","沙鹿區","清水區","潭子區","烏日區","石岡區","神岡區","西區","西屯區","豐原區","霧峰區","龍井區"],
  "台東縣": ["卑南鄉","台東市","大武鄉","太麻里鄉","延平鄉","成功鎮","東河鄉","池上鄉","海端鄉","綠島鄉","蘭嶼鄉","達仁鄉","金峰鄉","長濱鄉","關山鎮","鹿野鄉"],
  "花蓮縣": ["光復鄉","卓溪鄉","吉安鄉","壽豐鄉","富里鄉","新城鄉","玉里鎮","瑞穗鄉","秀林鄉","花蓮市","萬榮鄉","豐濱鄉","鳳林鎮"],
  "金門縣": ["烈嶼鄉","烏坵鄉","金城鎮","金寧鄉","金沙鎮","金湖鎮"],
  "澎湖縣": ["七美鄉","望安鄉","湖西鄉","白沙鄉","西嶼鄉","馬公市"],
  "連江縣": ["北竿鄉","南竿鄉","東引鄉","莒光鄉"],
}
export function taiwanCoverage(rows){
  const cities=new Map(Object.entries(twDistricts).map(([city,names])=>
    [city,{count:0,districts:new Map(names.map(d=>[d,0])),covered:0}]))
  const missing=[],sparse=[]
  let total=0,denominator=0,unmatched=0
  for(const p of rows){
    if(p.country!=='TW'||p.id.startsWith('live-'))continue
    const item=cities.get(p.city)
    if(!item?.districts.has(p.district)){unmatched++;continue}
    total++;item.count++
    item.districts.set(p.district,item.districts.get(p.district)+1)
  }
  for(const [city,item] of cities)for(const [name,count] of item.districts){
    denominator++
    if(!count)missing.push(city+name)
    else{
      item.covered++
      if(count<=2)sparse.push({city,district:name,count})
    }
  }
  return {cities,total,missing,sparse,unmatched,denominator,covered:denominator-missing.length}
}
