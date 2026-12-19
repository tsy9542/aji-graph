import {manifests,loadParts,taiwanCoverage} from './catalog.mjs?v=5'
import {buildLocalities} from './localities.mjs?v=2'
import {searchKey,decorate,distance,edge,freshness,isTourism,isOverture,isRegistry,km,norm,rank,reviews,safeLink,topics} from './engine.mjs?v=5'
import {localTime,scheduled,weekly} from './hours.mjs'
import {foodLayer} from './layer.mjs'

const $=sel=>document.querySelector(sel)
const app=$('#app'),panel=$('#panel'),body=$('#body')
const esc=v=>String(v??'').replaceAll('&','&amp;').replaceAll('<','&lt;').replaceAll('>','&gt;').replaceAll('"','&quot;').replaceAll("'",'&#39;')
const enc=encodeURIComponent
const icon=name=>`<svg aria-hidden="true" class="icon"><use href="assets/icons.svg#${name}"/></svg>`
const btn=(op,text,arg='',cls='')=>`<button type="button" class="${cls}" data-do="${op}" data-v="${esc(arg)}">${text}</button>`
const out=(url,text,cls='')=>safeLink(url)?`<a href="${esc(safeLink(url))}" class="${cls}" rel="noopener noreferrer" target="_blank">${text}${icon('arrow-up-right')}</a>`:''
const tagList=p=>p.tags.slice(0,4).map(t=>`<span>${esc(t)}</span>`).join('')
const storageKey='aji-graph:bookmarks:v1'
const isLive=p=>p.id.startsWith('live-')
// 只有照片進入可見範圍才抓整批縮圖。請求固定、與店家 ID 或個人位置無關。
let albumRequest
const photo=p=>photos[p.id]?`<span class="shot" data-photo="${esc(p.id)}">${icon(symbol[p.category[0]]||'store')}</span>`:''
async function revealPhotos(){
  if(!albumRequest)albumRequest=fetch('assets/album.json?v=1',{credentials:'omit',redirect:'error',priority:'low'}).then(async r=>{
    if(!r.ok)throw Error('相簿讀取失敗')
    const packed=await r.text()
    if(packed.length>480*1024)throw Error('相簿過大')
    return JSON.parse(packed)
  })
  try{
    const album=await albumRequest
    for(const slot of document.querySelectorAll('.shot[data-photo]')){
      const id=slot.dataset.photo,entry=photos[id],p=get(id)
      if(!entry||!p||typeof album[id]!=='string'||!/^UklGR[A-Za-z0-9+/]+=*$/.test(album[id]))continue
      const img=new Image()
      img.alt=`${p.name} 實景，攝影 ${entry.author}`
      img.decoding='async'
      img.onload=()=>{if(slot.isConnected){slot.replaceChildren(img);delete slot.dataset.photo}}
      img.src='data:image/webp;base64,'+album[id]
    }
  }catch{albumRequest=null}
}
const photoWatcher='IntersectionObserver' in window?new IntersectionObserver(entries=>{
  if(entries.some(e=>e.isIntersecting)){
    photoWatcher.disconnect()
    revealPhotos()
  }
}):null
function deferPhotos(){
  photoWatcher?.disconnect()
  if(!photoWatcher)return
  for(const slot of document.querySelectorAll('.shot[data-photo]'))photoWatcher.observe(slot)
}
const symbol={正餐:'utensils',咖啡:'coffee',甜點:'cake-slice',麵包:'croissant',小吃:'sandwich',飲品:'glass-water',酒吧:'wine'}
const cityLabel=p=>[region(p.country),p.city,p.district].filter(Boolean).filter((v,i,a)=>i===a.indexOf(v)).join(' ・ ')
const fetchData=async key=>{
  const r=await fetch('data/'+key+'.json',{credentials:'omit',cache:'no-cache'})
  if(!r.ok)throw Error(key)
  return r.json()
}
let countries,photos,guide,all=[],areas=[],cities=[],byId=new Map(),book=new Set()
let fullCatalog,cityPromise,page='home',destroyMap,changeMap,live=[],toastTimer,filter='',query='',showCount=24
let currentA,currentB,searchMode='place',searchCC='',photoStart=0
const ccNames=new Intl.DisplayNames(['zh-Hant-TW'],{type:'region'})
const region=c=>c==='TW'?'台灣':c&&/^[A-Z]{2}$/.test(c)?ccNames.of(c):''
const localKey=(c,s)=>norm([c,region(c),countries[c]?.[0],s].join(' '))
const venue=p=>decorate(p,cityKeys.get(p.country+p.city)||'')
const rich=p=>!p||p.type?p:venue(p)
const get=id=>rich(byId.get(id))||live.find(p=>p.id===id)||[currentA,currentB].find(p=>p?.id===id)
const timeByCity=new Map()
const clock=p=>localTime(timeByCity.get(p.city))
let holds=new Set(),statusDB={}
const stateOf=id=>statusDB[id]?.state||statusDB[id]?.status
const excluded=id=>holds.has(id)||['temporary','closed','moved'].includes(stateOf(id))
const outdated=p=>p.edited&&Date.parse(p.checked)-Date.parse(p.edited)>730*86400000
const ready=p=>stateOf(p.id)!=='uncertain'&&!outdated(p)&&!['資料已逾 30 天','待查證'].includes(freshness(p))
function toast(text){
  clearTimeout(toastTimer)
  ;(panel.open?panel:document.body).append($('#toast'))
  $('#toast').textContent=text
  toastTimer=setTimeout(()=>$('#toast').textContent='',3500)
}
function popup(html,cls=''){
  panel.className=cls
  body.innerHTML=html
  if(!panel.open) panel.showModal()
  panel.scrollTop=0
  if(body.querySelector('.shot[data-photo]'))revealPhotos()
}

const levels=['country','city','district','street']
const labels=['國家或地區','縣市','行政區','街道']
const cityKeys=new Map()

let index,complete=false,selected={country:'TW'},position=null,geoAttempt=0,radius=1,geoError=''
let options={hours:false,official:false},visible=[],searchTimer,sets=[]
let scopeMode='any',graphPrefs={mode:'mix',tag:'',country:''},connections=[],originList=null,activeRow=0
let keyCache=new WeakMap()
const words=s=>s.trim().split(/\s+/).map(norm).filter(Boolean)
function testPlace(p,tokens,t){
  if(!tokens.length&&!t)return true
  let key=keyCache.get(p)
  if(!key){key=searchKey(p,cityKeys.get(p.country+p.city)||'');keyCache.set(p,key)}
  return tokens.every(x=>key.includes(x))&&(!t||key.includes(t))
}
function statusLine(p){
  if(stateOf(p.id)==='uncertain')return '營業狀態有待確認，請先查閱店家公告。'
  if(outdated(p))return '節點已超過兩年未更新，營業狀態待查。'
  if(!ready(p))return '資料過期或未經核對，請向店家查證。'
  if(p.note)return '選店附有資料來源，尚未向現場確認是否營業。'
  if(isRegistry(p))return 'Overture Maps 的店名、門牌和餐飲類別與財政部稅籍相符（'+(sets.find(m=>m.scope==='tw')?.registryDate||'日期待核對')+' UTC）。登記資料無法確認現場是否營業。出發前請查看近期公告。'
  if(isOverture(p))return 'Overture Maps 收錄的餐飲地點，缺少可靠的營業時間，尚未向店家確認營業狀態。建議先致電。'
  if(isTourism(p))return '觀光署收錄，營業狀態待確認。'+(p.hours?'一般時段由公開資料整理。':'缺少可判讀的營業時間。')
  if(!p.hours)return '有地圖紀錄，缺少可靠的營業時間。'
  return '已排除來源中明確標註停業的紀錄，仍可能搬遷或臨休。'
}
function addRows(rows){
  for(const p of rows)if(!excluded(p.id)&&!byId.has(p.id)){
    byId.set(p.id,p)
    all.push(p)
  }
}
let startup,loadingText='正在載入店家目錄…'
function progress(n,total){
  loadingText=`正在載入店家目錄　${n} / ${total}`
  for(const el of document.querySelectorAll('[data-progress]'))el.textContent=loadingText
}
async function downloadCatalog(){
  const catalog=await manifests()
  progress(0,catalog.reduce((n,m)=>n+m.parts.length,0))
  return {catalog,rows:await loadParts(catalog,progress)}
}
async function loadCatalog(){
  if(!fullCatalog)fullCatalog=(async()=>{
    const batch=await (startup||downloadCatalog())
    startup=null
    if(batch.error)throw batch.error
    const {catalog,rows}=batch
    sets=catalog
    for(const [cc,name,lat,lon,zone,alias] of sets.flatMap(m=>m.centers)){
      const key=localKey(cc,name+' '+alias)
      areas.push({cc,name,lat,lon,key})
      cityKeys.set(cc+name,key)
      timeByCity.set(name,zone)
    }
    addRows(rows)
    index=buildLocalities(all)
    complete=true
    $('#loadState').innerHTML=''
    for(const e of document.querySelectorAll('.home-progress'))e.remove()
    if($('#hits'))updateHits()
    if($('#coverage'))$('#coverage').textContent=coverage()
  })().catch(err=>{
    console.error(err)
    fullCatalog=null;startup=null;sets=[]
    for(const e of document.querySelectorAll('.home-progress'))e.remove()
    index=buildLocalities(all)
    $('#loadState').innerHTML='完整目錄暫時無法載入，目前只顯示選店。請使用支援解壓縮的新版瀏覽器。 '+btn('retry','重試','','under')
  })
  await fullCatalog
}
function loadCities(){
  if(!cityPromise)cityPromise=Promise.all([0,1,2,3,4].map(i=>fetchData('cities'+i))).then(arrays=>{
    cities=arrays.flat().map(([cc,name,lat,lon,aliases])=>({cc,name,lat,lon,key:norm(name+aliases)}))
  }).catch(()=>{cityPromise=null;toast('地名索引載入失敗，仍可使用選店與地圖。')})
  return cityPromise
}
async function init(){
  // 清單、目錄與首頁同時下載，顯示店家前必須先載入停用資料。
  startup=downloadCatalog().catch(error=>({error}))
  let blocked,review
  ;[countries,photos,guide,blocked,review]=await Promise.all(
    ['countries','photos','guide','hold','status'].map(fetchData))
  holds=new Set(blocked);statusDB=review
  guide=guide.filter(p=>!excluded(p.id))
  addRows(guide)

  try{
    const ids=JSON.parse(localStorage.getItem(storageKey)||'[]')
    if(Array.isArray(ids))book=new Set(ids.filter(x=>typeof x==='string'&&/^(?:[a-z]{2}-[a-z0-9-]+|(?:node|way|relation)\/\d+)$/.test(x)).slice(0,2000))
  }catch{}
  count()
  $('#welcome').inert=false
  window.addEventListener('hashchange',render)
  document.addEventListener('click',handle)
  render()
  loadCatalog()
}
function coverage(){
  return complete?`${all.length.toLocaleString('en-US')} 家店　·　${index.options('country',{}).length} 個國家與地區`:'查看資料更新進度'
}
function demo(){
  const a=get('fr-flore'),b=get('jp-ginza-kimuraya')
  if(!a||!b)return
  const e=edge(a,b,'taste')
  $('#sample').innerHTML=`<div class="line">${heading('TASTE GRAPH','兩家店，為什麼相連？')}${btn('audit',esc(coverage()),'','under totals')}</div>
    <div class="pair">
      ${btn('detail','<small>巴黎</small><b>'+esc(a.name)+'</b>',a.id,'station')}
      <div class="bridge"><strong>${esc(e.shared.filter(t=>t!==a.type).join('、')||'共同標籤')}</strong><span>口味關聯 ${e.score} 分</span></div>
      ${btn('detail','<small>東京</small><b>'+esc(b.name)+'</b>',b.id,'station')}
      ${btn('example','看推薦理由 '+icon('arrow-right'),'','primary')}
    </div>`
  $('.totals').id='coverage'
}


function count(){$('#n').textContent=book.size?book.size:''}
function saveButton(p){
  return `<button class="bookmark ${book.has(p.id)?'marked':''}" aria-label="${book.has(p.id)?'移除收藏':'收藏'} ${esc(p.name)}" aria-pressed="${book.has(p.id)}" data-do="save" data-v="${esc(p.id)}">${icon('bookmark')}</button>`
}
function save(p){
  if(isLive(p))return
  if(book.has(p.id))book.delete(p.id)
  else if(book.size<2000)book.add(p.id)
  else return toast('收藏已達 2,000 家上限。')
  count()
  document.querySelectorAll('[data-do="save"]').forEach(b=>{if(b.dataset.v===p.id)b.outerHTML=saveButton(p)})
  if(page==='saved')listUpdate()
  try{localStorage.setItem(storageKey,JSON.stringify([...book]));toast(book.has(p.id)?'已加入這台裝置的收藏':'已移除收藏')}
  catch{toast('瀏覽器未允許儲存，收藏只保留到離開本頁。')}
}
function heading(en,zh){return `<div class="heading"><h2>${zh}</h2><span class="latin">${en}</span></div>`}
function home(){
  app.innerHTML=`<section class="flavors">${Object.keys(topics).map(t=>btn('topic',icon(symbol[t])+t,t)).join('')}${btn('surprise',icon('shuffle')+'隨機探索')}</section>
  <section class="preview" id="sample"></section><section class="feature"><div class="line">${heading('FIELD NOTES','城市選店')}<div class="row">${btn('roll',icon('rotate-ccw')+' 換一批')}${btn('all','全部店家 '+icon('arrow-right'))}</div></div><div id="featured"></div></section>
  <section class="invite"><div>${heading('TASTE GRAPH','風味關係')}<p>喜歡咖啡，也喜歡老店的氣氛？選兩家店，找出兩者的交集。</p></div><a class="primary" href="#graph/fr-flore/jp-ginza-kimuraya/taste">試試巴黎與東京的咖啡館${icon('arrow-right')}</a></section>`
  featured()
  demo()
}
function featured(){
  const list=Object.keys(photos).map(get).filter(Boolean)
  const src=list.length>=4?list:guide.map(x=>get(x.id)).filter(Boolean)
  if(!src.length)return
  const items=Array.from({length:4},(_,i)=>src[(photoStart+i)%src.length])
  $('#featured').innerHTML=items.map((p,i)=>`<article class="story">
    <button data-do="detail" data-v="${esc(p.id)}" class="storylink">
    <div class="picture">${photo(p)||icon(symbol[p.category[0]]||'store')}</div>
    <div class="storybody"><small>${icon('map-pin')} ${esc(cityLabel(p))}</small><h3>${esc(p.name)}</h3><p>${esc(p.note)}</p></div></button>
    ${saveButton(p)}<div class="storyfoot">${btn('graph',icon('waypoints')+' 相似店家',p.id)}${photos[p.id]?btn('credits','攝影來源',p.id):''}</div></article>`).join('')
  deferPhotos()
}
function item(p,op='detail',end='',saveable=true){
  p=rich(p)
  const sub=p.tags.filter(t=>t!==p.type).slice(0,2).join(' · ')
  return `<div class="item"><button class="choose" data-do="${op}" data-v="${esc(p.id)}">
    <span class="type">${icon(symbol[p.category[0]]||'store')}</span>
    <span><b>${esc(p.name)}</b><small>${esc([p.city||region(p.country),p.district,p.street,p.type,sub].filter(Boolean).join(' · '))}</small></span>
    ${end?'<em>'+esc(end)+'</em>':''}</button>${saveable?btn('graph',icon('waypoints')+' 看關聯',p.id,'hop quick-graph'):''}${saveable&&!isLive(p)?saveButton(p):''}</div>`
}
function areaRows(list){
  return list.map(c=>btn('area',icon('map-pin')+`<b>${esc(c.name)}</b><small>${esc(region(c.cc))}</small>`+icon('arrow-right'),JSON.stringify([c.cc,c.name,c.lat,c.lon]),'area')).join('')
}

const joinArea=s=>[region(s.country),s.city,s.district,s.street].filter(Boolean).filter((x,i,a)=>a.indexOf(x)===i).join(' ・ ')
const countText=n=>n.toLocaleString('en-US')
const cleanSelection=s=>Object.fromEntries(levels.filter(k=>s[k]).map(k=>[k,s[k]]))
function searchBox(mode='place',cc='',start=''){
  searchMode=mode;searchCC=cc
  const title=mode==='second'?'加入第二家店':mode==='first'?'選擇起點':cc?region(cc):mode==='world'?'選擇國家或地區':'找地區或店家'
  popup(`${heading('SEARCH',esc(title))}
    <div class="field">${icon('search')}<input type="search" id="find" placeholder="例如：大安區、永康街、福岡 拉麵" value="${esc(start)}" maxlength="90" autocomplete="off" spellcheck="false" autocorrect="off" enterkeyhint="search"></div>
    <div id="hits"></div>`,'search-panel')
  $('#find').focus()
  updateHits()
  Promise.all([loadCatalog(),mode==='world'?null:loadCities()]).then(()=>{if($('#hits'))updateHits()})
}
function updateHits(){
  if(!$('#find'))return
  const q=$('#find').value.trim(),key=norm(q),cc=searchCC,mode=searchMode
  const choose=['first','second'].includes(mode)
  const ccs=Object.keys(countries).filter(k=>!cc&&localKey(k,'').includes(key)).sort((a,b)=>region(a).localeCompare(region(b),'zh-Hant'))
  const shown=areas.filter(a=>(!cc||cc===a.cc)&&a.key.includes(key)).slice(0,q?5:cc?24:5)
  const more=cc||q?cities.filter(c=>(!cc||c.cc===cc)&&c.key.includes(key)&&!shown.some(z=>z.cc===c.cc&&Math.abs(c.lat-z.lat)<.09&&Math.abs(c.lon-z.lon)<.09)).slice(0,cc?12:4):[]
  const regions=cc?btn('cc',icon('arrow-left')+' 所有國家或地區','','under'):!q&&mode!=='world'?'':`<div class="chips">${ccs.slice(0,q?7:250).map(k=>btn('cc',esc(region(k)),k)).join('')}</div>`
  if(!index||mode==='world'&&!q){
    $('#hits').innerHTML=regions+(mode==='world'&&!q?'':'<p data-progress>'+esc(loadingText)+'</p>')
    return
  }
  let locs=q?index.suggest(q,{country:cc},5):[]
  if(!locs.length)locs=shown.map(c=>({country:c.cc,city:c.name}))
  const addresses=locs.map(loc=>btn('selectArea',icon('map-pin')+'<b>'+esc(joinArea(loc))+'</b><small>'+(loc.count?countText(loc.count)+' 家':'')+'</small>'+icon('arrow-right'),JSON.stringify(cleanSelection(loc)),'area')).join('')
  const where=addresses?'<h4>選這一帶的店</h4><div class="paths">'+addresses+'</div>':''
  const tokens=words(q)
  const matchesHere=all.filter(p=>(!cc||cc===p.country)&&!(mode==='second'&&p.id===currentA?.id)&&testPlace(p,tokens,''))
  if(choose&&!q)matchesHere.sort((a,b)=>Number(book.has(b.id))-Number(book.has(a.id)))
  const results=matchesHere.slice(0,choose?40:10)
  const op=mode==='second'?'other':mode==='first'?'graph':'detail'
  const shops=results.length?
    `<h4>${q||cc?'店家':'選店'} · ${countText(matchesHere.length)}</h4>${results.map(p=>item(p,op,'',false)).join('')}`+
    (!choose?btn('results','查看全部結果 '+icon('arrow-right'),'','under'):''):
    '<p class="muted">沒有符合的店，試試其他關鍵字。</p>'
  const maps=more.length?`<h4>更多地名 · 線上地圖</h4><div class="cityrows">${areaRows(more)}</div>`:''
  $('#hits').innerHTML=choose?shops:regions+(mode==='world'&&!q?'':(!cc&&!q?btn('zone',icon('map-pin')+' 選縣市、行政區、街道','','under'):'')+where+(results.length?shops+maps:maps+shops))
}
function chips(chosen,action){
  return `<div class="chips">${['',...Object.keys(topics)].map(t=>btn(action,t||'全部',t,t===chosen?'on':'')).join('')}</div>`
}
function clearPosition(){geoAttempt++;position=null;geoError=''}
function clearArea(){clearPosition();visible=[];selected={};originList=null;filter='';query='';showCount=24;options={hours:false,official:false}}
function openArea(s={},text='',topic=''){
  clearArea()
  selected=cleanSelection(s);query=text;filter=topic
  go('list')
}
function geo(){
  clearArea()
  const request=geoAttempt
  geoError='正在取得這一次的位置…'
  go('list')
  const stop=message=>{
    if(geoAttempt!==request)return
    geoError=message
    if(page==='list'&&index)listPage()
  }
  if(!navigator.geolocation)return stop('無法使用定位，請直接選擇縣市與街道。')
  navigator.geolocation.getCurrentPosition(({coords})=>{
    if(geoAttempt!==request||page!=='list')return
    position={lat:coords.latitude,lon:coords.longitude,accuracy:Math.round(coords.accuracy)}
    geoError='';radius=1
    if(index)listPage()
  },()=>stop('未取得位置。可直接選擇縣市與街道，或稍後再試。'),{timeout:10000,maximumAge:0,enableHighAccuracy:false})
}
function selectCountry(cc){
  return '<option value="">所有地區</option>'+index.options('country',{}).map(({value:k})=>`<option value="${k}" ${k===cc?'selected':''}>${esc(region(k))}</option>`).join('')
}
function areaSelect(s,key,i){
  if(i>0&&!s[levels[i-1]]&&!(i===3&&s.city))return ''
  let list=index.options(key,s)
  if(key==='country')list=list.slice().sort((a,b)=>(a.value==='TW'?-2:a.value==='JP'?-1:0)-(b.value==='TW'?-2:b.value==='JP'?-1:0))
  if(!list.length)return ''
  return `<label>${labels[i]}<select autocomplete="off" data-level="${key}" aria-label="${labels[i]}"><option value="">全部${labels[i]}</option>${list.map(({value:v,count:n})=>`<option value="${esc(v)}" ${s[key]===v?'selected':''}>${esc(i===0?region(v):v)}（${n}）</option>`).join('')}</select></label>`
}
function listPage(saved=false){
  showCount=24
  const headingText=saved?'我的收藏':position?'我附近的店':'從地區找美食'
  app.innerHTML=`<section class="sub browse">
  <div class="line">${heading(saved?'MY PLACES':'NEIGHBORHOOD',headingText)}
  ${saved?btn('all','全部店家','','under'):btn('nearby',icon('locate-fixed')+' 只定位一次','','outline')}</div>
  ${saved?'<p class="muted">收藏僅留在這台裝置。若店家已移出新目錄，將不再顯示。</p>':`<div class="privacyline">${icon('info')} 查詢與定位僅用於本頁，不寫入網址或搜尋紀錄。${btn('clearArea','清除本次位置與搜尋','','under')}</div>`}
  ${geoError?`<p role="status">${esc(geoError)}</p>`:''}
  ${position?`<div class="chips">${[.3,.5,1,3,5,10].map(r=>btn('radius',distance(r),r,radius===r?'on':'')).join('')}<small>定位精度約 ${position.accuracy} 公尺</small></div>`:
    `<div class="local-select">${levels.map((k,i)=>areaSelect(selected,k,i)).join('')}</div>`}
  <div class="filters"><div class="field">${icon('search')}<input id="keyword" type="search" autocomplete="off" autocorrect="off" spellcheck="false" maxlength="90" value="${esc(query)}" placeholder="輸入街道、店名或料理"></div>
  <label><input id="guide" type="checkbox" ${options.official?'checked':''}> 有店家來源</label>
  <label><input id="hours" type="checkbox" ${options.hours?'checked':''}> 符合一般時段</label>
  </div>
  <div id="quickstreet"></div><div id="categories">${chips(filter,'filter')}</div>
  <div id="list" aria-live="polite"></div></section>`
  listUpdate()
}
function listUpdate(){
  if(!$('#list'))return
  const timeCache=new Map(),tokens=words(query)
  const check=p=>{
    if(page==='saved'&&!book.has(p.id)||options.official&&!p.note||!testPlace(p,tokens,filter))return false
    if(!options.hours)return true
    if(!p.hours||!ready(p))return false
    if(!timeCache.has(p.city))timeCache.set(p.city,clock(p))
    return scheduled(p.hours,timeCache.get(p.city))===true
  }
  if(position){
    visible=[]
    for(const p of all){
      const d=km(p,position)
      if(d<=radius&&check(p))visible.push({p,d})
    }
    visible.sort((a,b)=>a.d-b.d)
    visible=visible.map(r=>r.p)
  }else visible=index.resolve(selected).filter(check)
  const suggestions=query&&!position&&page!=='saved'?index.suggest(query,selected,5):[]
  $('#quickstreet').innerHTML=suggestions.length?'<div class="chips">'+suggestions.map(s=>btn('selectArea',icon('map-pin')+' '+esc(joinArea(s))+' · '+s.count,JSON.stringify(cleanSelection(s)))).join('')+'</div>':''
  const destination=position?'距離我 '+distance(radius)+' 內':joinArea(selected)||'全部地區'
  const list=visible.slice(0,showCount)
  $('#list').innerHTML=`<div class="list-summary"><div><b>${esc(destination)} · ${countText(visible.length)} 家</b>
    <small>${options.hours?'當地時間符合一般時段，未排除臨時變動。':'點「看關聯」，以該店為起點比較其他店家。'}</small></div>
    <div class="row">${visible.length?btn('localGraph',icon('waypoints')+' 看這區的關聯','','primary'):''}
    ${position||visible.length?btn('localMap',icon('map')+' 街區地圖','','outline'):''}</div></div>`+
    (list.length?`<div class="listgrid">${list.map(p=>item(p,'detail',position?distance(km(position,p)):p.note?'選店':'')).join('')}</div>`+
    (visible.length>showCount?btn('more','再看更多','','outline more'):''):
    `<div class="empty">${page==='saved'&&!book.size?'點店名旁的書籤，把想去的店留在這裡。':position?'附近沒有符合條件的店，試試放大範圍。':'目前沒有符合的店家，試試其他地區或放寬條件。'}<br>${btn('all','瀏覽全部店家','','under')}</div>`)
}
function districtFrom(p){
  return cleanSelection({country:p.country,city:p.city,district:p.district,street:p.street})
}
function mapConsent(p){
  if(!p)return
  pendingMap=p
  popup(`${heading('MAP','開啟線上街區地圖')}<p class="disclose">地圖會向 OpenStreetMap 和 OpenFreeMap 下載圖磚。供應商可看到你的 IP 與地圖範圍。${position?'目前使用了定位，這個範圍可能接近你的位置。':''}不想連線時可留在本機清單與關係圖。</p><div class="actions">${btn('mapYes','載入這次的地圖','','primary')}${btn('close','先不要','','outline')}</div>`)
}
let pendingMap
function showMap(){
  const p=pendingMap
  if(!p)return
  pendingMap=null
  dismiss()
  destroyMap?.()
 
  page='map'
  history.replaceState(null,'','#map')
  updateNav()
  window.scrollTo(0,0)
  mapPage(p.country||'',p.city||'目前範圍',p.lat,p.lon)
}


function mapPage(cc,name,lat,lon){
  if(!Number.isFinite(lat)||!Number.isFinite(lon)||lat>85||lat< -85||Math.abs(lon)>180||(cc&&!Object.hasOwn(countries,cc))) return go('list')
  app.innerHTML=`<section class="sub mapview"><div class="line">
    <div class="heading"><h2>${esc(name)}</h2><span>${esc(region(cc))}</span></div>
    <div class="row">${btn('backList',icon('list')+' 回地區清單','','outline')}${btn('zone',icon('map-pin')+' 換地區','','outline')}</div>
    </div><div class="maplayout">
    <div id="map" aria-label="街區地圖"></div>
    <aside>
      <div class="field">${icon('search')}<input id="mapword" autocomplete="off" type="search" autocorrect="off" spellcheck="false" placeholder="搜尋這一區的店名與分類" maxlength="70"></div>
      <div id="mchips">${chips('','mfilter')}</div>
      <div id="mstatus" role="status"></div>
      <div id="near"></div>
    </aside></div>
    <div class="legend"><b>●</b> 編目店家　<strong>●</strong> 線上地圖店家　距離從地圖中心計算。地圖標記未確認營業狀態。</div>
    <p class="muted">© ${out('https://www.openstreetmap.org/copyright','OpenStreetMap contributors')} · ${out('https://opendatacommons.org/licenses/odbl/1-0/','ODbL')} · ${out('https://www.openstreetmap.org/fixthemap','回報地圖問題')}</p></section>`
  const L=window.L
  const map=L.map('map',{scrollWheelZoom:false,preferCanvas:true,minZoom:3,maxZoom:19,worldCopyJump:true}).setView([lat,lon],16)
  const base=L.tileLayer('https://tile.openstreetmap.org/{z}/{x}/{y}.png',{maxZoom:19,attribution:'© <a href="https://www.openstreetmap.org/copyright">OpenStreetMap contributors</a>'}).addTo(map)
  map.attributionControl.addAttribution('<a href="https://openfreemap.org/">OpenFreeMap</a> © <a href="https://openmaptiles.org/">OpenMapTiles</a>')
  let tileWarnings=0
  base.on('tileerror',()=>{if(++tileWarnings===2)toast('底圖連線異常，仍可從清單查看店家。')})
  let category='',status='loading',limit=35
  const dots=L.layerGroup().addTo(map)
  const overlay=foodLayer(map,{
    onChange(rows,s){
      status=s
      const center=map.getCenter()
      const local=km({lat,lon},{lat:center.lat,lon:center.lng})<18
      live=rows.filter(p=>!excluded(p.source.replace('https://www.openstreetmap.org/',''))&&!byId.has(p.source.replace('https://www.openstreetmap.org/',''))&&
        !guide.some(v=>norm(v.name)===norm(p.name)&&km(p,v)<.1))
        .map(p=>venue({...p,country:local?cc:'',city:local?name:''}))
      update()
    },
    onPick:p=>detail(get(p.id))
  })
  function update(){
    const word=$('#mapword').value,bounds=map.getBounds(),center={lat:map.getCenter().lat,lon:map.getCenter().lng}
    const fits=p=>testPlace(p,words(word),category)
    const local=all.filter(p=>bounds.contains([p.lat,p.lon])&&fits(p))
    const online=live.filter(fits)
    const ids=new Set(online.map(p=>p.id))
    overlay.filter(p=>ids.has(p.id))
    dots.clearLayers()
    const rows=local.concat(online).map(p=>({p,d:km(p,center)})).sort((a,b)=>a.d-b.d)
    for(const {p} of rows.filter(o=>!isLive(o.p)).slice(0,300)){
      const label=document.createElement('span')
      label.textContent=p.name
      L.circleMarker([p.lat,p.lon],{radius:p.note?9:7,weight:2,color:'#fffaf1',fillColor:'#c34423',fillOpacity:1,bubblingMouseEvents:false})
        .addTo(dots).bindTooltip(label).on('click',()=>detail(p))
    }
    const msg={loading:'讀取線上圖層中…',partial:'部分點位，請放大地圖查看更多',ready:'',error:'線上圖層暫時無法讀取',zoom:'放大到街區即可讀取更多店家'}[status]
    $('#mstatus').textContent=rows.length+' 家　'+msg
    $('#near').innerHTML=rows.slice(0,limit).map(({p,d})=>item(p,'detail',distance(d),true)).join('')+
      (rows.length>limit?btn('mMore','顯示更多','','under'):'')+
      (!rows.length&&status!=='loading'?`<div class="empty">這個範圍找不到符合的店。<br>${btn('mZoom','放大至街道','','under')}</div>`:'')
  }
  map.on('moveend',()=>{
    const c=map.getCenter()
    if(km({lat,lon},{lat:c.lat,lon:c.lng})>18){
      $('.mapview h2').textContent='目前區域'
      $('.mapview .heading span').textContent=''
    }else{
      $('.mapview h2').textContent=name
      $('.mapview .heading span').textContent=region(cc)
    }
    live=[];limit=35;status='loading';update();$('#near').scrollTop=0})
  changeMap=(op,v)=>{
    if(op==='mfilter'){category=v;$('#mchips').innerHTML=chips(v,'mfilter')}
    if(op==='mMore')limit+=45
    else if(op==='mZoom')map.setZoom(Math.min(19,Math.max(16,map.getZoom()+1)))
    update()
  }
  $('#mapword').oninput=()=>changeMap('word')
  destroyMap=()=>{overlay.destroy();map.remove();changeMap=null;destroyMap=null}
  update()
}
function detail(p){
  if(!p)return toast('這家店已離開地圖範圍，請重新選擇。')
  p=rich(p)
  const t=clock(p),slot=ready(p)?scheduled(p.hours,t):null
  const phone=p.phone?.replace(/[\s()\-.]/g,'')
  const link=p.web||p.source
  const timeLabel=slot===null?'無法判斷現在是否營業':slot?'符合一般營業時段':'目前在一般時段以外'
  const ref=p.note?'資料核對':isLive(p)?'線上圖層':isTourism(p)?'觀光署資料快照':isOverture(p)?'Overture Maps 月版':'地圖快照'
  const hasPhoto=!!photos[p.id]
  popup(`<div class="sheet">
    ${hasPhoto?`<div class="banner">${photo(p)}${btn('credits','歷史實景 · 攝影與授權',p.id)}</div>`:''}
    <div class="crumb">${icon('map-pin')}${esc(cityLabel(p)||'地圖上的店家')}</div>
    <div class="line"><h2>${esc(p.name)}</h2>${isLive(p)?'':saveButton(p)}</div>
    <div class="tags">${tagList(p)}</div>
    ${p.district||p.street?btn('fromStore',icon('map-pin')+' 看'+esc(p.street||p.district)+'的其他店',p.id,'under'):''}
    ${p.nameTags?.length?'<small>從店名辨識的線索：'+esc(p.nameTags.join('、'))+'，請以店家菜單為準。</small>':''}
    ${p.note?'<p>'+esc(p.note)+'</p>':''}
    <div class="actions">${btn('graph',icon('waypoints')+' 從這家探索',p.id,'primary')}
    ${isLive(p)?'':btn('point',icon('map')+' 看位置',p.id,'outline')}${!isLive(p)?btn('share',icon('share-2')+' 分享',p.id,'outline'):''}</div>
    <section class="check"><b>${icon('clock-3')}${timeLabel}</b>
    <small>${esc(t?'當地'+t.text+'  ·  ':'')}${esc(freshness(p))}。出發前請查公告或電話確認。</small>
    <p>${esc(weekly(p.hours))}</p></section>
    ${!isLive(p)?'<p class="auditline">'+esc(statusLine(p))+'</p>':''}
    <dl><dt>地址</dt><dd>${esc(p.address||'僅有地圖參考位置')}<small>${p.lat.toFixed(5)}, ${p.lon.toFixed(5)}　${btn('copy','複製',p.address||p.lat+','+p.lon,'under')}</small></dd>
    ${phone&&/^\+?[0-9]{7,15}$/.test(phone)?`<dt>電話</dt><dd><a href="tel:${phone}">${esc(p.phone)}</a></dd>`:''}
    <dt>交通</dt><dd>${out('https://www.google.com/maps/dir/?api=1&destination='+enc(p.lat+','+p.lon),'規劃到此處的路線')}<small>位置僅供參考，請核對分店地址。</small></dd>
    ${p.note?'<dt>店家</dt><dd>'+out(link,'查看店家資訊')+'</dd>':''}</dl>
    <h3>查看近期評價</h3><div class="actions">${reviews(p).map(([n,url])=>out(url,n,'outline')).join('')}</div>
    <p class="muted">開啟外部平台或限定網站搜尋。請核對同名店家與分店地址。</p>
    <hr><small>${ref} ${esc(p.checked||'· 無店家核對日期')} ${p.edited?'／ 資料更新 '+esc(p.edited):''}<br>
    ${out(p.source,isTourism(p)?'交通部觀光署餐飲資料集':isRegistry(p)?'財政部稅籍資料集':isOverture(p)?'Overture Maps 資料說明':'原始資料')}${isRegistry(p)?'　'+out('https://docs.overturemaps.org/guides/places/','Overture Maps 資料說明'):''}${isOverture(p)?'　地點編號 <wbr>'+esc(p.id.slice(6))+' '+btn('copy','複製編號',p.id.slice(6),'under'):''}${isTourism(p)?'　編號 '+esc(p.id.slice(8).replace('-','_')):''}　${p.geoSource?out(p.geoSource,'位置來源'):''}　${btn('help','判讀方式','','under')}</small>
    ${statusDB[p.id]?.date?'<p class="muted">最近複核 '+esc(statusDB[p.id].date)+'　'+out(statusDB[p.id].url,'查閱店家來源')+'</p>':''}
    ${isLive(p)?'<p class="muted">這是地圖的即時顯示點，只在目前探索中使用。可開啟原始資料或在外部地圖儲存。</p>':''}
    </div>`,'drawer')
}

const graphCache=new WeakMap()
const evidence=e=>[...e.dishes,...e.cuisines,...e.styles]
function explanation(e,p){
  if(e.fallback)return '只有店型相同，缺少共同餐點資料。'
  const match=evidence(e)
  const place=e.sameStreet?'同在'+p.street:e.sameDistrict?'同在'+p.district:e.sameCity?'同在'+p.city:''
  const span=distance(e.d)
  const main=match.length?'都有「'+match.slice(0,3).join('」、「')+'」的線索':'沒有共同餐點或用餐情境，僅依距離推薦'
  return main+'。'+(place?place+'，':'')+'兩店直線距離 '+span+'。'
}
function shortReason(e){
  return e.fallback?'同店型':e.nearbyOnly?(e.sameStreet?'同街 ':'距離 ')+distance(e.d):evidence(e)[0]||'附近'
}
const amount=x=>Number(x.toFixed(1))
function compareCard(e,a,p,number){
  const badges=labels=>labels.map(t=>`<span>${esc(t)}</span>`).join('')
  const unique=(x,y)=>x.signals.filter(s=>!y.tags.includes(s.label)&&s.kind!=='service'&&s.kind!=='type').map(s=>s.label).slice(0,4)
  const l=unique(a,p),r=unique(p,a),taste=amount(e.tastePoints),near=amount(e.nearPoints)
  const text=e.fallback?'同類型備選，最高 10 分':e.nearbyOnly?'只看距離':e.ceiling===.35?'僅有共同用餐情境，口味相似度上限為 35%':e.ceiling===.45?'僅有共同菜系，口味相似度上限為 45%':e.ceiling===.65?'僅有品類、菜系或店名線索，口味相似度上限為 65%':'依兩家店的標籤計算'
  const fromName=e.inferred.length?'「'+e.inferred.join('、')+'」有部分依據來自店名。':''
  const metrics=`<div class="metric"><span>口味 ${taste} 分</span><span>距離 ${near} 分</span></div>
      <div class="stack" aria-hidden="true"><i style="width:${taste}%"></i><i style="width:${near}%"></i></div>`
  return `<div class="compare-block">
    <div class="from">${number} 與 ${esc(a.name)} 相比 <b>${e.score} 分</b></div>
    <p>${esc(explanation(e,a))}</p>${metrics}
    <div class="tags">${badges(evidence(e))}</div>
    ${e.preferred.length?'<small>你選了「'+esc(e.preferred.join('、'))+'」，共同權重加倍。</small>':''}
    ${fromName?'<small>'+esc(fromName)+'</small>':''}
    ${l.length||r.length?`<div class="diff">${l.length?'<div><small>起點另有</small>'+esc(l.join('、'))+'</div>':''}${r.length?'<div><small>這家另有</small>'+esc(r.join('、'))+'</div>':''}</div>`:''}
    <details class="math"><summary>計分依據與資料來源</summary>
      <small>${esc(text)}。${e.fallback?'備選依距離遞減，不代表口味相似。':e.nearbyOnly?'兩店暫時沒有足以計入口味分數的共同標籤。':`共同標籤權重 ${Number(e.commonWeight.toFixed(2))} × 2 ÷ ${Number(e.denominator.toFixed(2))}，套用上限後相似度為 ${amount(100*e.taste)}%。顯示分數經四捨五入。`}</small>
      ${e.evidence?.filter(t=>t.weight&&e.taste>0).map(t=>'<small>'+esc(t.label)+'　'+Number(t.weight.toFixed(2))+'　'+[t.sourceA,t.sourceB].map(s=>({name:'店名',kind:'店型',tag:'標籤',cuisine:'料理欄位'}[s]||'標籤')).join(' × ')+'</small>').join('')}
      ${e.services.length?'<small>共同服務「'+esc(e.services.join('、'))+'」不加分。</small>':''}
      <small>${out(a.source,'起點資料')}　${out(p.source,'候選店資料')}</small>
    </details></div>`
}
function graphFocus(i){
  const row=connections[i]
  if(!row)return
  activeRow=i
  const {p,left,right,score}=row
  document.querySelectorAll('.network [data-rank]').forEach(el=>{
    el.classList.toggle('active',+el.dataset.rank===i)
    if(el.tagName==='BUTTON')el.setAttribute('aria-pressed',String(+el.dataset.rank===i))
  })
  const summary=$('.phone-reason')
  if(summary){
    summary.innerHTML=`<b>${esc(p.name)} · ${score} 分</b><span>${right?'兩個起點分別為 '+left.score+'、'+right.score+' 分':esc(shortReason(left))+'　口味 '+amount(left.tastePoints)+' ＋ 距離 '+amount(left.nearPoints)}</span><em>看依據 ↓</em>`
  }
  $('#explanation').innerHTML=`<div class="line"><small>${esc(cityLabel(p))}</small>${isLive(p)?'':saveButton(p)}</div>
    <h3>${esc(p.name)}</h3>
    <div class="actions">${btn('detail','店家詳情',p.id,'outline')}${btn('continue','從這家繼續 '+icon('arrow-right'),p.id,'primary')}</div>
    ${right?`<p class="dual-score">雙店關聯 ${score} 分　<small>兩側 ${left.score} 分與 ${right.score} 分的調和平均</small></p>`:''}
    ${compareCard(left,currentA,p,right?'①':'')}${right?compareCard(right,currentB,p,'②'):''}
    <small>關聯分數不代表店家星等或喜歡的機率。</small>${btn('toGraph','回到關聯圖 ↑','','under to-graph')}`
}
function graph(a,b){
  if(!a)return openArea({country:'TW'})
  a=rich(a);b=b&&a.id!==b.id?rich(b):null
  currentA=a;currentB=b
  const pref=graphPrefs
  const tags=[...new Set(a.signals.filter(t=>t.kind!=='type'&&t.kind!=='service').map(t=>t.label))]
  let pool=all
  if(isLive(a)||b&&isLive(b))pool=all.concat(live)
  if(scopeMode==='selection'&&originList)pool=originList
  else if(scopeMode==='street'||scopeMode==='district'||scopeMode==='city'){
    const s=districtFrom(a)
    if(scopeMode!=='street')delete s.street
    if(scopeMode==='city')delete s.district
    pool=index.resolve(s)
  }
  const rows=rank(pool,a,{b,...pref,cache:graphCache,prefer:pref.tag?[pref.tag]:[],limit:5})
  connections=rows
  const at=i=>100*(i+.5)/Math.max(rows.length,1)
  const mid=b?[32,68]:[50]
  const lines=rows.map((r,i)=>mid.map((y,j)=>{
    const e=j?r.right:r.left
    return `<path data-rank="${i}" class="${j?'second':''} ${e.nearbyOnly||e.fallback?'local-edge':''}" d="M24 ${y} C36 ${y} 32 ${at(i)} 43 ${at(i)} H65" stroke-width="${1.2+e.score/25}"/>`
  }).join('')).join('')
  const start=(p,i)=>`<button class="startnode" data-do="detail" data-v="${esc(p.id)}" style="top:${mid[i]}%"><small>${b?i?'起點 ②':'起點 ①':'起點'} · ${esc(p.district||p.city)}</small><b>${esc(p.name)}</b></button>`
  function node({p,left,right,score},i){
    const pair=right?shortReason(left)+' / '+shortReason(right):shortReason(left)
    return `<button class="choice" data-rank="${i}" data-do="focus" data-v="${i}" style="top:${at(i)}%" aria-label="${esc(p.name+'，'+pair+'，'+score+' 分')}">
      <span class="evidence">${esc(pair)}</span>
      <span class="candidate"><b>${esc(p.name)}</b><small>${esc(p.district||p.city||p.type)} · ${distance(left.d)}</small><em>${score}</em></span></button>`
  }
  const scopeTitle=position?'距離我 '+distance(radius):selected.street||selected.district||selected.city||region(selected.country)||'剛才的範圍'
  const sizes=[...(originList?[['selection',scopeTitle]]:[]),...(a.street?[['street','同街道']]:[]),...(a.district?[['district','同行政區']]:[]),...(a.city?[['city','同縣市']]:[]),['any','世界各地']]
  app.innerHTML=`<section class="sub graphpage">
    <div class="line">${heading('TASTE GRAPH','風味關係')}${btn('help',icon('info')+' 連線怎麼算','','under')}</div>
    <div class="anchors">${btn('first',icon('search')+esc(a.name),a.id,'outline')}<span>＋</span>
    ${btn('second',b?esc(b.name):'加入第二家店','','outline')}${b?btn('clearB',icon('x')+' 移除第二家','','under'):''}
    ${!isLive(a)&&!b?.id.startsWith('live-')?btn('shareGraph',icon('share-2')+' 分享起點','','under'):''}</div>
    <div class="gfilters">
      <span class="gfield">${icon('map-pin')}<select id="graphplace" aria-label="推薦範圍" autocomplete="off">${sizes.map(([k,v])=>`<option value="${k}" ${scopeMode===k?'selected':''}>${esc(v)}${k==='selection'||k===scopeMode?' · '+pool.length+' 家':''}</option>`).join('')}</select></span>
      ${scopeMode==='any'?`<select id="graphcc" aria-label="限定推薦地區" autocomplete="off">${selectCountry(pref.country)}</select>`:''}
      ${btn('backList',icon('list-filter')+' 選地區與街道','','under')}
      <div class="chips modes">${[['mix','綜合'],['taste','相似口味'],['walk','附近 3 公里']].map(([m,s])=>btn('mode',s,m,m===pref.mode?'on':'')).join('')}</div>
    </div>
    ${tags.length?`<div class="priority"><b>想保留什麼？</b><div class="chips">${['',...tags].map(t=>btn('tag',esc(t||'不限'),t,t===pref.tag?'on':'')).join('')}</div></div>`:''}
    <div class="graphlayout"><div>
    ${rows.length?`<button class="phone-reason" data-do="explain" aria-label="看完整依據"></button><div class="network relation" style="--rows:${rows.length}"><svg viewBox="0 0 100 100" preserveAspectRatio="none" width="100%" height="100%" aria-hidden="true">${lines}</svg>
      ${start(a,0)}${b?start(b,1):''}${rows.map(node).join('')}</div>
    <div class="graphkey"><b>實線</b> 有共同特色　<span>虛線</span> 地點或店型備選　點店名看依據</div>`:
    `<div class="empty">這個範圍沒有足夠的關聯證據。<br>${btn('resetGraph','放寬至所有地區與標籤','','under')}</div>`}
    </div><aside id="explanation" aria-live="polite"></aside></div>
    ${rows.length?`<details class="detailslist"><summary>逐家對照這 ${rows.length} 家店</summary>${rows.map((r,i)=>`<div class="reason"><button data-do="focus" data-v="${i}"><b>${esc(r.p.name)}　${r.score} 分</b><small>${esc(explanation(r.left,a))}</small>${r.right?'<small>'+esc(explanation(r.right,b))+'</small>':''}</button>${btn('continue','接著探索 '+icon('arrow-right'),r.p.id,'hop')}</div>`).join('')}</details>`:''}
    </section>`
  graphFocus(0)
}
function twCoverage(){
  const {cities,total,denominator,covered,missing,sparse}=taiwanCoverage(all)
  return `<details class="math"><summary>台灣收錄 ${countText(total)} 家 · 涵蓋 ${covered} / ${denominator} 個鄉鎮市區</summary>
    <p>統計含選店。各地區只要有一家店便計入，無法據此推算全台店家收錄比例。點選縣市即可查看店家。</p>
    ${missing.length?`<p>尚未收錄店家的地區有 ${esc(missing.join('、'))}。${sparse.length?`另有 ${sparse.length} 個鄉鎮市區僅收錄一至兩家。`:''}</p>`:''}
    <div class="coverage-list">${Array.from(cities,([city,r])=>
      btn('city',esc(city)+'<span>'+countText(r.count)+' 家</span><small>'+r.covered+' / '+r.districts.size+' 區</small>',city)).join('')}</div>
    </details>`
}
function audit(){
  popup(`<article class="guide">${heading('UPDATES','店家資料更新紀錄')}
    <p>${esc(coverage())}。下列日期來自各區的資料快照。查核排除明確停業或衝突紀錄，並保留未能證實的狀態。地圖有標記不代表店家仍然營業。</p>
    ${sets.map(m=>`<h3>${{tw:'台灣',jp:'日本',world:'其他國家與地區'}[m.scope]} · ${countText(m.count)} 筆公開資料（不含選店）</h3>
      ${m.summary.bySource?.Tourism?`<p>OpenStreetMap ${countText(m.summary.bySource.OpenStreetMap)} 筆，交通部觀光署 ${countText(m.summary.bySource.Tourism)} 筆${m.summary.bySource.Overture?'，Overture Maps '+countText(m.summary.bySource.Overture)+' 筆':''}。${m.summary.registryMatches?'其中 '+countText(m.summary.registryMatches)+' 筆以財政部稅籍核對店名、門牌與主業（'+esc(m.registryDate)+' UTC），已計入 Overture。':''}停業或資料衝突的候選店會先排除。</p>${twCoverage()}`:''}
      <small>${m.checked}${m.latest!==m.checked?' 至 '+m.latest:''}　·　${m.centers.length} 個縣市或搜尋區域</small>
      <p>新增 ${countText(m.summary.added)}，資料異動 ${countText(m.summary.changed)}，本期未收錄 ${countText(m.summary.removed)}。其中 ${m.summary.removedClosed??0} 筆為停業或資料衝突候選，缺少營業時間的店家有 ${countText(m.summary.unknownHours)} 家。</p>`).join('')}
    <p>另有 ${guide.length} 家選店，各有獨立來源日期。店名與地址重疊的不同來源可能指向同一家店。營業時間與最近編輯日期都無法證明當下是否營業。</p>
    ${out('https://github.com/tsy9542/aji-graph/tree/main/tools','檢視核對流程與資料來源','under')}</article>`)
}


function credits(id){
  popup(`<article class="guide">${heading('CREDITS','攝影與授權')}<p>照片來自 Wikimedia Commons，本站依原始授權將照片縮小、轉為 WebP，僅在瀏覽照片區或店家實景時載入。點作品名可查看拍攝細節與原檔。這些照片呈現拍攝當時的樣貌。</p>
    ${Object.entries(photos).filter(([k])=>!id||k===id).map(([k,f])=>`<p><b>${esc(get(k)?.name)}</b><br>${out(f.url,esc(f.title))}<br>© ${esc(f.author)}　${out(f.licenseUrl,esc(f.license))}</p>`).join('')}
    ${id?btn('detail','回到店家',id,'under'):''}
    <p>地名取自 GeoNames，已篩選與重排。國界使用 Natural Earth 簡化資料。地圖與店家資料依頁尾授權條款提供。字型採源泉圓體月 TW、Noto Serif CJK、Bebas Neue 與裝置字型，圖示來自 Lucide。</p></article>`)
}
async function copy(value){
  try{await navigator.clipboard.writeText(value);toast('已複製')}
  catch{window.prompt('請複製下方內容',value)}
}


function help(){
  popup(`<article class="guide">${heading('ABOUT AJI','從一間喜歡的店開始')}
    <p>先在「找地區」選縣市、行政區與街道，或直接輸入街名。點「看關聯」就能以那家店為起點。按線上的文字或候選店會展開理由。加入第二間店，找兩者都有連結的選擇。</p>
    <h3>為什麼推薦這家？</h3>
    <p>從料理欄位、店家資料和店名找共同線索。明確菜色權重為 1，品類、菜系和店名線索最高 0.65，用餐情境 0.45，店型 0.35。外帶等服務不加分。指定偏好後只看符合的店，相關共同標籤的權重會加倍。</p>
    <p>口味使用加權戴斯相似係數（weighted Dice coefficient）。共同權重乘二，除以兩店的總權重，分母至少 2.2。只有情境、只有菜系、僅有品類或店名推測，分別最高 35%、45%、65%。店型相同且線索不足時才列為備選，最高 10 分。</p>
    <p>綜合模式中口味占 68 分、距離占 32 分。相似口味只看口味。附近模式以第一家為中心 3 公里，口味占 24 分、距離占 76 分。距離分數在直線 1.5 公里時減半，同街或同區不重複加分。雙起點以調和平均（harmonic mean）選出兩邊都有關聯的店。</p>
    <h3>店家狀態和評價</h3>
    <p>台灣整合 OpenStreetMap、交通部觀光署和 Overture Maps 的餐飲資料，部分無市話店家另以財政部稅籍核對。稅籍無法證明現場仍有營業。系統依地址、電話、店名和座標去重。會篩除明確停業和資料衝突的候選店。時段只按當地一般週期估算，臨時公休與假日可能不同。少了時段、資料過期或太久沒更新，就不推定營業。Overture 的信心分數用於篩選地點，無法證實目前有營業。部分英文地址會依 120 公尺內唯一吻合的雙語道路加入中文街名供搜尋。日本與其他國家的城市以採樣中心為準。</p>
    <p>店內資訊提供 Google 地圖、日本食べログ和各地評價平台的查詢入口。請核對分店。站內關聯分數未採用外站星等或未授權的評論。</p>
    <h3>你的位置留在哪裡？</h3>
    <p>地區、街名、搜尋和定位只用於這一頁。按「找我附近」才向瀏覽器請求單次定位，距離由裝置計算。可用「清除本次位置與搜尋」移除。只有按下收藏的店家代碼會保留在這個瀏覽器。</p>
    <p>街區地圖需另外同意載入圖磚，供應商可看見 IP 與瀏覽範圍。開啟外站、分享起點或規劃路線會帶入店家資訊。伺服器與作業系統本身仍可能有連線或權限紀錄。</p>
    ${btn('audit','資料更新紀錄','','under')}　${btn('credits','攝影與授權','','under')}</article>`)
}
let epoch=0
const defaults=()=>({mode:'mix',tag:'',country:''})
function updateNav(){
  $('#welcome').hidden=!['home','place'].includes(page)
  if($('#welcome').hidden)photoWatcher?.disconnect()
  document.querySelectorAll('[data-tab]').forEach(n=>n.setAttribute('aria-current',n.dataset.tab===(page==='list'?'map':page)?'page':'false'))
}
function dismiss(){
  clearTimeout(searchTimer)
  if(panel.open)panel.close()
  body.replaceChildren()
  pendingMap=null
  searchCC='';searchMode='place'
}
function resetMemory(){
  clearArea()
  visible=[];live=[];currentA=currentB=null
  graphPrefs=defaults();scopeMode='any';connections=[]
  dismiss()
}
function go(next){
  history.replaceState(null,'','#'+next)
  return render()
}
function jump(a,b,example=false,continued=false){
  if(!a)return toast('請重新選擇起點。')
  if(!continued){
    const inList=['list','saved'].includes(page)&&visible.some(v=>v.id===a.id)
    originList=inList?visible:null
    scopeMode=inList?'selection':'any'
    if(inList&&visible.length===1){
      scopeMode=a.street&&index.resolve(districtFrom(a)).length>1?'street':a.district?'district':a.city?'city':'any'

      toast('清單只有一家店，已擴大推薦範圍。')
    }
    graphPrefs=defaults()
    if(inList&&visible.length===1&&scopeMode==='any')graphPrefs.mode='walk'
    if(example)graphPrefs.mode='taste'
  }else if(!a.tags?.includes(graphPrefs.tag))graphPrefs.tag=''
  currentA=rich(a);currentB=rich(b)
  go('graph')
}
async function render(){
  const step=++epoch
  dismiss()
  destroyMap?.()
  let parts
  try{parts=location.hash.slice(1).split('/').map(decodeURIComponent)}catch{parts=[]}
  const [name,x,y,z]=parts
  page=['saved','graph','list','place'].includes(name)?name:name==='map'?'list':'home'
  if(name==='map'&&!selected.country&&!position&&!query)selected={country:'TW'}
  if(page==='home'||page==='saved'||page==='place')resetMemory()
  if(parts.length>1||name==='map')history.replaceState(null,'','#'+(page==='place'?'home':page))
  if(page!=='graph'){live=[];currentA=currentB=null;connections=[];originList=null}
  updateNav()
  window.scrollTo(0,0)
  if(page!=='home'){
    if(!complete)app.innerHTML='<div class="empty" data-progress role="status">'+esc(loadingText)+'</div>'
    await loadCatalog()
    if(step!==epoch)return
  }
  if(page==='graph'){
    if(x){resetMemory();graphPrefs.mode=['taste','walk'].includes(z)?z:'mix'}
    const a=x?get(x):currentA||get('tw-yongkang-beef')||get(all[0]?.id)
    const b=x?get(y):currentB
    if(!a||y&&!b){toast('分享的店家已不在本期目錄中。');return openArea({country:'TW'})}
    graph(a,b)
  }else if(page==='list'||page==='saved'){
    listPage(page==='saved')
  }else{
    home()
    if(page==='place'){
      page='home';updateNav()
      if(get(x))detail(get(x));else toast('這家店目前不在目錄內。')
    }
  }
}
function handle(e){
  const nav=e.target.closest('a[href^="#"]')
  if(nav&&!e.ctrlKey&&!e.metaKey&&!e.shiftKey){
    e.preventDefault()
    const key=nav.hash.slice(1)
    if(key==='graph'&&page!=='graph'){
      if(page==='list'&&visible.length)return jump(get(visible[0].id))
      resetMemory()
    }
    go(key);return
  }
  const target=e.target.closest('[data-do]')
  if(!target)return
  const {do:op,v=''}=target.dataset
  const p=get(v)
  switch(op){
    case 'close':dismiss();break
    case 'credits':credits(v);break
    case 'help':help();break
    case 'audit':loadCatalog().then(audit);break
    case 'retry':loadCatalog().then(render);break
    case 'openSearch':searchBox();break
    case 'cc':searchBox(v?'area':'world',v);break
    case 'first':searchBox('first');break
    case 'second':searchBox('second');break
    case 'other':jump(currentA,p,false,true);break
    case 'clearB':jump(currentA,null,false,true);break
    case 'city':{
      const c=areas.find(a=>a.name===v||a.name===v+'市')
      if(c)openArea({country:c.cc,city:c.name})
      else searchBox('place','',v)
      break
    }
    case 'point':mapConsent(p);break
    case 'area':{
      const [country,city,lat,lon]=JSON.parse(v)
      mapConsent({country,city,lat,lon});break
    }
    case 'zone':openArea({country:'TW'});break
    case 'clearArea':resetMemory();openArea();break
    case 'nearby':geo();break
    case 'radius':radius=+v;listPage();break
    case 'selectArea':openArea(JSON.parse(v));break
    case 'fromStore':openArea(districtFrom(p));break
    case 'localGraph':if(visible.length)jump(get(visible[0].id));break
    case 'localMap':mapConsent(position?{...position,city:'目前範圍',country:''}:visible[0]);break
    case 'mapYes':showMap();break
    case 'backList':if(!originList&&!visible.length)openArea(currentA?.city?{country:currentA.country,city:currentA.city}:{country:'TW'});else go('list');break
    case 'mfilter':case 'mZoom':case 'mMore':changeMap?.(op,v);break
    case 'detail':detail(p);break
    case 'save':save(p);break
    case 'share':copy(location.origin+location.pathname+'#place/'+enc(v));break
    case 'shareGraph':copy(location.origin+location.pathname+'#graph/'+enc(currentA.id)+'/'+enc(currentB?.id||'')+'/'+graphPrefs.mode);break
    case 'copy':copy(v);break
    case 'graph':jump(p,null,false,page==='graph'&&!$('#find'));break
    case 'continue':jump(p,null,false,true);break
    case 'example':jump(get('fr-flore'),get('jp-ginza-kimuraya'),true);break
    case 'focus':graphFocus(+v);$('#explanation').scrollIntoView({block:'nearest'});break
    case 'explain':$('#explanation').scrollIntoView({block:'start'});break
    case 'toGraph':$('.phone-reason').scrollIntoView({block:'start'});break
    case 'tag':case 'mode':graphPrefs[op]=v;graph(currentA,currentB);break
    case 'resetGraph':graphPrefs=defaults();scopeMode='any';graph(currentA,currentB);break
    case 'surprise':detail(all[Math.floor(Math.random()*all.length)]);break
    case 'topic':openArea({},'',v);break
    case 'results':openArea({country:searchCC},$('#find').value);break
    case 'all':openArea();break
    case 'filter':filter=v;showCount=24;$('#categories').innerHTML=chips(v,'filter');listUpdate();break
    case 'more':showCount+=32;listUpdate();break
    case 'roll':photoStart=(photoStart+4)%Math.max(8,Object.keys(photos).length);featured();break
  }
}
document.addEventListener('input',e=>{
  if(!['find','keyword'].includes(e.target.id))return
  clearTimeout(searchTimer)
  if(e.target.id==='find')searchTimer=setTimeout(updateHits,130)
  else{query=e.target.value;showCount=24;searchTimer=setTimeout(listUpdate,130)}
})
document.addEventListener('change',e=>{
  const {id,value,dataset,checked}=e.target
  if(dataset.level){
    for(const key of levels.slice(levels.indexOf(dataset.level)))delete selected[key]
    if(value)selected[dataset.level]=value
    listPage(page==='saved')
  }
  if(['hours','guide'].includes(id)){
    options[id==='guide'?'official':'hours']=checked;showCount=24;listUpdate()
  }
  if(id==='graphplace'){scopeMode=value;graphPrefs.country='';graph(currentA,currentB)}
  if(id==='graphcc'){graphPrefs.country=value;graph(currentA,currentB)}
})
document.addEventListener('keydown',e=>{
  if(e.isComposing||!countries)return
  if(e.key==='/'&&!panel.open&&!e.target.closest('input,select,textarea')){e.preventDefault();searchBox()}
  if(e.key==='Enter'&&e.target.id==='find'){
    clearTimeout(searchTimer);updateHits()
    const choice=$('#hits .area')||$('#hits .choose')||$('#hits .chips button')
    choice?.click()
  }
})
panel.addEventListener('click',e=>{
  const r=panel.getBoundingClientRect()
  if(e.target===panel&&(e.clientX<r.left||e.clientX>r.right||e.clientY<r.top||e.clientY>r.bottom))dismiss()
})
panel.addEventListener('close',()=>{if(!panel.open){body.replaceChildren();pendingMap=null}})
window.addEventListener('pagehide',()=>{
  epoch++
  destroyMap?.()
  resetMemory()
  app.replaceChildren()
})
window.addEventListener('pageshow',e=>{if(e.persisted)go('home')})
init().catch(err=>{
  console.error(err)
  app.innerHTML='<div class="empty">資料讀取失敗，請檢查連線。<br><a href="./" class="under">重新載入</a></div>'
})

