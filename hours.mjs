// 僅解析沒有例外條件的每週規則。假日註記、臨時公告及不明格式不作推估。
const days=['Su','Mo','Tu','We','Th','Fr','Sa']
export function localTime(zone,date=new Date()){
  if(!zone)return null
  try {
    const parts=Object.fromEntries(new Intl.DateTimeFormat('en-US',{
      timeZone:zone,weekday:'short',hour:'2-digit',minute:'2-digit',hourCycle:'h23'
    }).formatToParts(date).map(x=>[x.type,x.value]))
    return {day:days.indexOf(parts.weekday.slice(0,2)),minutes:Number(parts.hour)*60+Number(parts.minute),text:'週'+'日一二三四五六'[days.indexOf(parts.weekday.slice(0,2))]+' '+parts.hour+':'+parts.minute}
  }catch{return null}
}
export function scheduled(raw,t){
  if(!raw||!t)return null
  // 僅將沒有日期例外、完整且單義的中文時段轉成週規則。
  if(raw==='24/7'||raw==='24 小時，可能臨時調整')return true
  raw=raw.replace(/^每日 (\d\d:\d\d)–(?:翌日 )?(\d\d:\d\d)$/,'$1-$2')
  raw=new Map([
    ['週二至日 12:30–翌日 00:30','Tu-Su 12:30-00:30'],
    ['週三至日 10:00–20:00','We-Su 10:00-20:00'],
    ['週一至六 07:15–20:00，週日休息','Mo-Sa 07:15-20:00; Su off'],
    ['週一至四、週日 08:00–23:00，週五、六 08:00–24:00','Mo-Th,Su 08:00-23:00; Fr-Sa 08:00-24:00']
  ]).get(raw)||raw
  let closed=false
  let hits=false
  const seen=new Set()
  for (const r of raw.replace(/(\d|off),(?=\s*[A-Z])/g,'$1;').replace(/([a-z]),\s+(?=[A-Z])/g,'$1,').split(';')) {
    const m=r.trim().match(/^(?:([A-Z][a-z](?:[-,][A-Z][a-z])*)\s+)?(off|(?:[0-2]\d:[0-5]\d-[0-2]\d:[0-5]\d)(?:,\s*[0-2]\d:[0-5]\d-[0-2]\d:[0-5]\d)*)$/)
    if(!m)return null
    const active=new Set()
    for(const group of (m[1]||'Mo-Su').split(',')){
      const [first,last=first]=group.split('-').map(x=>days.indexOf(x))
      if(first<0||last<0||group.split('-').length>2)return null
      for(let d=first;;d=(d+1)%7){active.add(d);if(d===last)break}
    }
    for(const d of active){if(seen.has(d))return null;seen.add(d)}
    if(m[2]==='off'){if(active.has(t.day))closed=true;continue}
    for(const slot of m[2].split(',')){
      const [start,end]=slot.split('-').map(s=>Number(s.split(':')[0])*60+Number(s.split(':')[1]))
      if(start>=1440||end>1440||start===end)return null
      if(active.has(t.day)&&t.minutes>=start&&(start>end||t.minutes<end))hits=true
      if(start>end&&active.has((t.day+6)%7)&&t.minutes<end)hits=true
    }
  }
  return closed&&hits?null:hits
}
export function weekly(raw){
  if(raw==='24/7')return '每日 24 小時'
  return raw?.replace(/\b(Su|Mo|Tu|We|Th|Fr|Sa)\b/g,d=>'週'+'日一二三四五六'[days.indexOf(d)]).replace(/\boff\b/g,'休息').replaceAll(';','／') || '尚無時段資料'
}
