"""Publish a validated aji-collector export to an empty staging directory."""
import json
import sys
from pathlib import Path

def pack(src, target):
    rows = json.loads(Path(src).read_text(encoding='utf-8'))
    if not rows or len({p['id'] for p in rows}) != len(rows):
        raise ValueError("empty export or duplicate id")
    target = Path(target)
    target.mkdir(parents=True, exist_ok=False)
    def write(key, content):
        (target/(key+'.json')).write_text(json.dumps(content,ensure_ascii=False,separators=(',',':'))+'\n',encoding='utf-8')
    official = [p for p in rows if '/' not in p['id']]
    osm = [p for p in rows if '/' in p['id']]
    if not official or not osm:
        raise ValueError("catalog requires both reviewed and map sources")
    write('guide',official)
    osm.sort(key=lambda p: (p['country'],p['city'],p['id']))
    keys=[]
    for n in range(0,len(osm),700):
        key='places-%02d'%len(keys)
        write(key,osm[n:n+700])
        keys.append(key)
    write('shards',keys)
    print(len(official),'guide records,',len(osm),'map records')

if __name__=='__main__':
    pack(*sys.argv[1:])
