// node tools/album.mjs   需要 ImageMagick 7。只重新編碼已標示授權的 Wikimedia Commons JPEG。
import {readFileSync,writeFileSync} from 'node:fs'
import {fileURLToPath} from 'node:url'
import {execFileSync} from 'node:child_process'
const root=new URL('../',import.meta.url)
const photos=JSON.parse(readFileSync(new URL('data/photos.json',root)))
const album={}
for(const [id,item] of Object.entries(photos)){
  if(!/^[a-z0-9-]+\.jpg$/.test(item.file))throw Error('非法圖片路徑')
  const file=fileURLToPath(new URL('assets/'+item.file,root))
  const bytes=execFileSync('magick',[file,'-auto-orient','-resize','460x355>','-strip','-quality','69','-define','webp:method=6','webp:-'])
  album[id]=bytes.toString('base64')
}
const packed=JSON.stringify(album)+'\n'
if(packed.length>480*1024)throw Error('相簿超過大小上限')
writeFileSync(new URL('assets/album.json',root),packed)

