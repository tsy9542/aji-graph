// node tools/atlas.mjs  在建置時產生首頁與國界，不必在瀏覽器重複抓取或建構幾何。
import {readFileSync,writeFileSync} from 'node:fs'
const land=JSON.parse(readFileSync(new URL('../data/land.json',import.meta.url)))
if(!land.every(([cc,d])=>/^[A-Z]{2}$/.test(cc)&&/^[MLZ0-9., -]+$/.test(d)))throw Error('國界格式不符')
const esc=v=>String(v??'').replaceAll('&','&amp;').replaceAll('<','&lt;').replaceAll('>','&gt;').replaceAll('"','&quot;').replaceAll("'",'&#39;')
const icon=name=>`<svg aria-hidden="true" class="icon"><use href="assets/icons.svg#${name}"/></svg>`
const btn=(op,text,arg='',cls='')=>`<button type="button" class="${cls}" data-do="${op}" data-v="${esc(arg)}">${text}</button>`
const ccNames=new Intl.DisplayNames(['zh-Hant-TW'],{type:'region'})
const region=c=>c==='TW'?'台灣':c&&/^[A-Z]{2}$/.test(c)?ccNames.of(c):''
const pins=[
  ['紐約',281,124,-23,-37],['墨西哥城',205,182,-66,10],['巴黎',445,102,1,-36],
  ['東京',747,138,36,-20],['台北',720,166,33,19],['新加坡',689,230,-48,28],
  ['雪梨',776,324,19,29],['開普敦',480,324,16,29],['布宜諾斯艾利斯',309,326,-66,27]
]
function atlas(){
  const routes=[[0,2],[0,1],[2,3],[3,4],[4,5],[5,6],[8,7],[5,7]]
  const lines=routes.map(([i,j])=>{
    const [,x,y]=pins[i],[,xx,yy]=pins[j]
    return `M${x} ${y} Q${(x+xx)/2} ${Math.min(y,yy)-Math.abs(xx-x)*.35} ${xx} ${yy}`
  }).join('')
  const grid=Array.from({length:13},(_,i)=>`M${450+(i-6)*42} 2Q${450+(i-6)*102} 200 ${450+(i-6)*55} 398`).join('')+
    Array.from({length:8},(_,i)=>'M10 '+(i*49+24)+'H890').join('')
  return `<div class="atlas-block"><div class="atlas">
    <svg viewBox="0 0 900 412" role="img" aria-label="點選國家或地區查看當地美食。跨國虛線為示意連線。">
      <path d="${grid}" stroke="#d9d8c9" opacity=".55" stroke-width=".8" fill="none"/>
      <g class="land">${land.map(([cc,d])=>`<path data-do="cc" data-v="${cc}" d="${d}"><title>${esc(region(cc))}</title></path>`).join('')}</g>
      <path class="arcs" d="${lines}" fill="none" stroke="#c85034" stroke-width="1.6" stroke-dasharray="5 6"/>
    </svg>
    ${pins.map(([n,x,y,dx,dy])=>`<button class="pin" aria-label="${n}" data-do="city" data-v="${n}" style="left:${x/9}%;top:${y/4.12}%;--dx:${dx/9}cqw;--dy:${dy/9}cqw"><span>${n}</span></button>`).join('')}
    </div><div class="mapnote">${btn('cc',icon('globe')+' 選擇國家或地區 '+icon('chevron-down'))}</div>
  </div>`
}

const file=new URL('../index.html',import.meta.url)
const html=readFileSync(file,'utf8')
const start='<!-- begin atlas -->',end='<!-- end atlas -->'
if(html.indexOf(start)<0||html.indexOf(start)>=html.indexOf(end))throw Error('找不到地圖範圍')
writeFileSync(file,html.slice(0,html.indexOf(start)+start.length)+`
  <section class="hero" id="welcome" inert>
    <div class="intro">
      <div class="overline"><span></span>WORLD FOOD ATLAS</div>
      <h1>從喜歡的味道，<br>找到<span>下一家。</span></h1>
      <p>一間愛店，能帶你找到哪些相似的味道？</p>
      <button class="searchbar" data-do="openSearch">${icon('search')}搜尋街道、店名或料理<span>${icon('arrow-right')}</span></button>
      <div class="quick">${btn('zone',icon('map-pin')+' 選縣市與街道','','outline')}${btn('nearby',icon('locate-fixed')+' 找我附近','','outline')}</div>
      <div class="home-progress" role="status" data-progress>正在載入店家目錄…</div>
      <div class="popular"><small>試試</small>${['台北','嘉義','東京','福岡'].map(s=>btn('city',s,s)).join('')}</div>
    </div>
    ${atlas()}
  </section>
  
  `+html.slice(html.indexOf(end)))
