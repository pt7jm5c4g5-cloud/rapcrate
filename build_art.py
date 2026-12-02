import json, pathlib, re, time, urllib.request, urllib.parse, urllib.error, io, os, unicodedata
from PIL import Image
root=pathlib.Path(__file__).parent
out=root/'img'; out.mkdir(exist_ok=True)
data=json.loads((root/'catalog.json').read_text()); mapping={}; missing=[]; last={}; blocked={}; cache={}
def norm(s):
 s=unicodedata.normalize('NFKD',s).encode('ascii','ignore').decode().lower().replace('$','s')
 return re.sub(r'[^a-z0-9]','',s)
def title(s):
 return norm(re.sub(r'\s*[\[(][^\])]*(?:deluxe|remaster|expanded|anniversary|explicit|bonus track)[^\])]*[\])]\s*$|\s+-\s+(?:deluxe|remaster|expanded|anniversary).*$', '',s,flags=re.I))
def get(url,api=False):
 host=urllib.parse.urlsplit(url).netloc
 if time.time()<blocked.get(host,0): return None
 if api:
  time.sleep(max(0,3-(time.monotonic()-last.get(host,0))));last[host]=time.monotonic()
 for attempt in range(2):
  try:
   with urllib.request.urlopen(urllib.request.Request(url,headers={'User-Agent':'RapCrateArtwork/2.0 (personal fan project)'}),timeout=20) as r:return r.read(12000000)
  except urllib.error.HTTPError as e:
   print('HTTP',e.code,host,flush=True)
   if e.code==429:
    retry=e.headers.get('Retry-After','900'); delay=max(60,int(retry)) if retry.isdigit() else 900
    blocked[host]=time.time()+delay; return None
   if e.code<500:return None
  except Exception as e:print(host,type(e).__name__,str(e),flush=True)
  time.sleep(3)
 return None
def api(url,params):
 b=get(url+'?'+urllib.parse.urlencode(params),True)
 try:return json.loads(b) if b else {}
 except Exception as e:print('JSON error',url,e,flush=True);return {}
def store(path,urls):
 for u in dict.fromkeys(x for x in urls if x):
  try:
   b=get(u)
   if not b:continue
   im=Image.open(io.BytesIO(b)).convert('RGB');im.thumbnail((320,320));im.save(path,'WEBP',quality=82);return True
  except Exception as e:print('Image error',type(e).__name__,flush=True)
 return False
def apple_artist(n):
 if n in cache:return cache[n]
 j=api('https://itunes.apple.com/search',{'term':n,'entity':'musicArtist','limit':25,'country':'US'})
 ids=[x['artistId'] for x in j.get('results',[]) if x.get('artistId') and norm(x.get('artistName',''))==norm(n)]
 rows=[]
 for i in ids[:2]:
  j=api('https://itunes.apple.com/lookup',{'id':i,'entity':'album','limit':200,'country':'US'});rows.extend(j.get('results',[]))
 cache[n]=rows;return rows
def apple_urls(rows,a):
 return [x['artworkUrl100'].replace('100x100','300x300') for x in rows if x.get('artworkUrl100') and title(x.get('collectionName',''))==title(a['name']) and norm(x.get('artistName',''))==norm(a['artist'])]
def album(path,a):
 term=a['artist']+' '+a['name']; n=title(a['name']); ar=norm(a['artist'])
 if store(path,apple_urls(apple_artist(a['artist']),a)):return True
 j=api('https://itunes.apple.com/search',{'term':term,'entity':'album','limit':30,'country':'US'})
 if store(path,apple_urls(j.get('results',[]),a)):return True
 j=api('https://api.deezer.com/search/album',{'q':term});urls=[x.get('cover_medium') for x in j.get('data',[]) if title(x.get('title',''))==n and norm(x.get('artist',{}).get('name',''))==ar]
 if store(path,urls):return True
 j=api('https://musicbrainz.org/ws/2/release-group/',{'query':f'releasegroup:"{a["name"]}" AND artist:"{a["artist"]}"','fmt':'json','limit':10})
 return store(path,['https://coverartarchive.org/release-group/'+x['id']+'/front-250' for x in j.get('release-groups',[]) if title(x.get('title',''))==n and any(norm(y.get('name',''))==ar for y in x.get('artist-credit',[]))])
def portrait(path,n):
 t={'2Pac':'Tupac Shakur','Drake':'Drake (musician)','Future':'Future (rapper)','Che':'Che (rapper)','Slayr':'Slayr (rapper)','Common':'Common (rapper)','Dave':'Dave (rapper)','Nas':'Nas','Logic':'Logic (rapper)'}.get(n,n)
 j=api('https://en.wikipedia.org/w/api.php',{'action':'query','format':'json','redirects':1,'prop':'pageimages','pithumbsize':400,'pilicense':'free','titles':t})
 return store(path,[x.get('thumbnail',{}).get('source') for x in j.get('query',{}).get('pages',{}).values()])
items=[('p:'+n,n,portrait) for n in data['artists']]+[('a:'+str(a['id']),a,album) for a in data['albums']]
limit=int(os.getenv('BATCH','120')); attempted=0; failed=[]; deferred=[]
state=root/'artwork-progress.json'
try:offset=json.loads(state.read_text())['offset']%len(items)
except Exception:offset=0
items=items[offset:]+items[:offset]; next_offset=offset
for index,(key,item,fn) in enumerate(items):
 path=out/(re.sub(r'[^a-zA-Z0-9_-]','_',key)+'.webp')
 if not path.exists() and attempted<limit:
  attempted+=1;next_offset=(offset+index+1)%len(items)
  try:fn(path,item)
  except Exception as e:print(key,type(e).__name__,str(e),flush=True)
  if not path.exists():failed.append(key)
  print(key,'OK' if path.exists() else 'FAILED',flush=True)
 elif not path.exists():deferred.append(key)
 if path.exists():mapping[key]=path.relative_to(root).as_posix()
 else:missing.append(key)
(root/'artwork.js').write_text('window.RC_ART = '+json.dumps(mapping)+';\n');(root/'missing-artwork.txt').write_text('\n'.join(missing))
state.write_text(json.dumps({'offset':next_offset,'available':len(mapping),'attempted':attempted,'failed':failed,'unattempted':len(deferred)},indent=2))
print(f'{len(mapping)} available; {attempted} attempted; {len(failed)} failed; {len(deferred)} not attempted this run',flush=True)
