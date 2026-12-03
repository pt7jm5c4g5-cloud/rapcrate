import json, re, io, time, urllib.request, urllib.error
from pathlib import Path
from PIL import Image
root=Path(__file__).resolve().parent
out=root/'img/hd';out.mkdir(parents=True,exist_ok=True)
def load(name):
 p=root/name
 return json.loads(p.read_text()) if p.exists() else {}
albums=load('grail-hd-catalog.json'); cache=load('artwork-cache.json'); overrides=load('grail-hd-overrides.json')
blocked=set(); report={}
for a in albums:
 k='a:'+str(a['id']); p=out/f'a_{a["id"]}.webp'
 if p.exists(): report[k]='existing HD';continue
 urls=overrides.get(k,cache.get(k,[]));urls=[urls] if isinstance(urls,str) else urls
 if not isinstance(urls,list):urls=[]
 report[k]='no usable HD source'
 for u in urls:
  if not isinstance(u,str) or not u.startswith('https://'):continue
  from urllib.parse import urlsplit
  host=urlsplit(u).hostname
  if host and host.endswith('.mzstatic.com'):u=re.sub(r'\d+x\d+(?=[a-z]*\.(?:jpg|jpeg|png|webp))','1200x1200',u)
  if host and host.endswith('coverartarchive.org'):u=re.sub(r'/front-\d+$','/front-1200',u)
  if host in blocked:continue
  try:
   time.sleep(.5)
   with urllib.request.urlopen(urllib.request.Request(u,headers={'User-Agent':'GrailHunterArtwork/1.0'}),timeout=15) as r:b=r.read(16000001)
   if len(b)>16000000:continue
   with Image.open(io.BytesIO(b)) as im:
    w,h=im.size
    if min(w,h)<640 or not .85<=w/h<=1.18:continue
    im=im.convert('RGB');im.thumbnail((1200,1200));tmp=p.with_suffix('.tmp');im.save(tmp,'WEBP',quality=92);tmp.replace(p)
   report[k]=f'HD {im.width}x{im.height}';break
  except urllib.error.HTTPError as e:
   if e.code in (401,403,429,503):blocked.add(host)
  except (OSError,ValueError):pass
 print(k,report[k],flush=True)
(root/'grail-hd-report.json').write_text(json.dumps(report,indent=2))
print('HD covers:',sum(p.exists() for p in [out/f'a_{a["id"]}.webp' for a in albums]),'/',len(albums))
