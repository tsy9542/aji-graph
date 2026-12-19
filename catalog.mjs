// 每次都取相同的檔案，地區查詢、輸入字串與定位不會變成網路參數。
const scopes=['tw','jp','world']
const fields='id name lat lon country city district street kind cuisine address hours phone web tags source checked edited'.split(' ')
const hex=buf=>Array.from(new Uint8Array(buf),n=>n.toString(16).padStart(2,'0')).join('')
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
    if(!(osm||tourism)||!p.name||!p.city||!/^[A-Z]{2}$/.test(p.country)||!Number.isFinite(p.lat)||!Number.isFinite(p.lon)||!Array.isArray(p.tags))throw Error('無效店家')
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

