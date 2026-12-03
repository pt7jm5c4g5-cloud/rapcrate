import json, pathlib, re, time, urllib.request, urllib.parse, urllib.error, io, os, unicodedata
from concurrent.futures import ThreadPoolExecutor, as_completed
from PIL import Image
root=pathlib.Path(__file__).parent
out=root/'img';out.mkdir(exist_ok=True)
data=json.loads((root/'catalog.json').read_text()); albums=[a for a in data['albums'] if not a.get('retired')]
cachefile=root/'artwork-cache.json'
def load(p,default):
 try:return json.loads(p.read_text())
 except (OSError,ValueError):return default
cache=load(cachefile,{}); overrides=load(root/'artwork-overrides.json',{})
last={};blocked={}
def norm(s):
 s=unicodedata.normalize('NFKD',s).encode('ascii','ignore').decode().lower().replace('$','s')
 return re.sub(r'[^a-z0-9]','',s)
def title(s):
 return norm(re.sub(r'\s*[-–]\s*(?:single|ep)$|\s*[\[(](?:deluxe|remastered|explicit|expanded)[^\])]*[\])]$', '',s,flags=re.I))
def get(url,api=False):
 host=urllib.parse.urlsplit(url).netloc
 if api:
  if time.time()<blocked.get(host,0):return None
  time.sleep(max(0,3-(time.monotonic()-last.get(host,0))));last[host]=time.monotonic()
 try:
  with urllib.request.urlopen(urllib.request.Request(url,headers={'User-Agent':'RapCrateArtwork/3.0 (personal fan project)'}),timeout=8) as r:return r.read(12000000)
 except urllib.error.HTTPError as e:
  print('HTTP',e.code,host,flush=True)
  if api and e.code==503:
   blocked[host]=time.time()+600
   print('Pausing unavailable provider:',host,flush=True)
  if api and e.code==429:
   retry=e.headers.get('Retry-After','900');blocked[host]=time.time()+max(60,int(retry) if retry.isdigit() else 900)
 except Exception as e:print(host,type(e).__name__,flush=True)
 return None
def api(url,params):
 b=get(url+'?'+urllib.parse.urlencode(params),True)
 try:return json.loads(b) if b else None
 except ValueError:return None
def path(key):return out/(re.sub(r'[^a-zA-Z0-9_-]','_',key)+'.webp')
def save(job):
 key,urls=job
 for u in dict.fromkeys(x for x in urls if x):
  try:
   b=get(u)
   if not b:continue
   im=Image.open(io.BytesIO(b)).convert('RGB');im.thumbnail((320,320));tmp=path(key).with_suffix('.tmp');im.save(tmp,'WEBP',quality=82);tmp.replace(path(key));return key,u
  except Exception:continue
 return key,None
aliases={134:['Half Blood (BloodLuxe)','Half Blood Bloodluxe','Half Blood / Bloodluxe','Half Blood: Bloodluxe'],181:['In My Lifetime, Vol. 1'],185:['The Blueprint 2: The Gift & The Curse'],201:['War & Peace Vol. 1 (The War Disc)'],202:['War & Peace Vol. 2 (The Peace Disc)'],230:['Extinction Level Event 2: The Wrath of God'],294:['Set the Tone (Guns & Roses)'],410:["Lupe Fiasco's Food & Liquor"],411:["Lupe Fiasco's The Cool"],413:['Food & Liquor II: The Great American Rap Album Pt. 1']}
artist_alias={'JAY-Z':['Jay-Z','Jay Z'],'GZA':['GZA/Genius','GZA & DJ Muggs'],'Slayr':['slayr']}
def match(a,t,artist):
 return title(t) in {title(x) for x in [a['name'],*aliases.get(a['id'],[]),*a.get('aliases',[])]} and norm(artist) in {norm(x) for x in [a['artist'],*artist_alias.get(a['artist'],[]),*a.get('artist_aliases',[])]}
def apple(rows,a):return [x['artworkUrl100'].replace('100x100','300x300') for x in rows if x.get('artworkUrl100') and match(a,x.get('collectionName',''),x.get('artistName',''))]
def discography(n):
 k='artist:'+n
 if k in cache:return cache[k]
 j=api('https://itunes.apple.com/search',{'term':n,'entity':'musicArtist','limit':25,'country':'US'})
 if j is None:return []
 ids=[x['artistId'] for x in j.get('results',[]) if x.get('artistId') and norm(x.get('artistName',''))==norm(n)]
 rows=[]
 for i in ids[:2]:
  j=api('https://itunes.apple.com/lookup',{'id':i,'entity':'album','limit':200,'country':'US'})
  if j is None:return rows
  rows.extend(j.get('results',[]))
 if rows:cache[k]=rows
 return rows
def resolve(a):
 k='a:'+str(a['id']); direct=overrides.get(k) or a.get('artwork_url')
 if direct:return [direct] if isinstance(direct,str) else direct
 if cache.get(k):return [cache[k]]
 urls=apple(discography(a['artist']),a)
 if urls:return urls
 term=a['artist']+' '+(aliases[134][0] if a['id']==134 else a['name'])
 j=api('https://itunes.apple.com/search',{'term':term,'entity':'album','limit':30,'country':'US'}) or {}
 urls=apple(j.get('results',[]),a)
 if urls:return urls
 j=api('https://api.deezer.com/search/album',{'q':term}) or {}
 urls=[x.get('cover_medium') for x in j.get('data',[]) if match(a,x.get('title',''),x.get('artist',{}).get('name',''))]
 if urls:return urls
 if os.getenv('MUSICBRAINZ','0')!='1':return []
 j=api('https://musicbrainz.org/ws/2/release-group/',{'query':f'releasegroup:"{a["name"]}" AND artist:"{a["artist"]}"','fmt':'json','limit':10}) or {}
 return ['https://coverartarchive.org/release-group/'+x['id']+'/front-250' for x in j.get('release-groups',[]) if any(match(a,x.get('title',''),y.get('name','')) for y in x.get('artist-credit',[]))]
state=root/'artwork-progress.json'; old=load(state,{})
missing=[a for a in albums if not path('a:'+str(a['id'])).exists()]
# Rotate failures behind new items, so hard covers cannot starve the queue.
previous=set(old.get('failed',[]));missing.sort(key=lambda a:('a:'+str(a['id']) in previous,a['artist'].lower(),a['id']))
limit=max(1,int(os.getenv('BATCH','250'))); selected=missing[:limit];failed=[]
print(f'Starting: {len(selected)} missing covers; MusicBrainz enabled: {os.getenv("MUSICBRAINZ","0")=="1"}',flush=True)
with ThreadPoolExecutor(max_workers=8) as pool:
 futures={}
 for i,a in enumerate(selected,1):
  key='a:'+str(a['id'])
  print(f'[{i}/{len(selected)}] Searching {a["artist"]} - {a["name"]}',flush=True)
  try:urls=resolve(a)
  except Exception as e:
   print(key,type(e).__name__,str(e),flush=True);urls=[]
  futures[pool.submit(save,(key,urls))]=key
  for f in list(futures):
   if f.done():
    k,url=f.result();futures.pop(f)
    if url:cache[k]=url
    else:failed.append(k);cache.pop(k,None)
    print(k,'OK' if url else 'FAILED',flush=True)
 for f in as_completed(futures):
  k,url=f.result()
  if url:cache[k]=url
  else:failed.append(k);cache.pop(k,None)
  print(k,'OK' if url else 'FAILED',flush=True)
keys=['a:'+str(a['id']) for a in albums]+['p:'+n for n in data['artists']]
mapping={k:path(k).relative_to(root).as_posix() for k in keys if path(k).exists()}
remaining=[k for k in keys if k.startswith('a:') and k not in mapping]
(root/'artwork.js').write_text('window.RC_ART = '+json.dumps(mapping)+';\n')
(root/'missing-artwork.txt').write_text('\n'.join(remaining))
cachefile.write_text(json.dumps(cache,ensure_ascii=False))
state.write_text(json.dumps({'offset':0,'available':len(mapping),'attempted':len(selected),'failed':failed,'unattempted':len(missing)-len(selected)},indent=2))
print(f'{len(mapping)} available; {len(selected)} attempted; {len(failed)} failed; {len(missing)-len(selected)} not attempted',flush=True)
