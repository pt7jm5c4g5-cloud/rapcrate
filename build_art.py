import json, pathlib, re, time, urllib.request, urllib.parse, urllib.error, io, os
from PIL import Image
root=pathlib.Path(__file__).parent
out=root/'img';out.mkdir(exist_ok=True)
data=json.loads((root/'catalog.json').read_text()); mapping={}; missing=[]; blocked={}; last={}
def norm(s):return re.sub(r'[^a-z0-9]','',s.lower())
def get(url,api=False):
 host=urllib.parse.urlsplit(url).netloc
 if time.time()<blocked.get(host,0):return None
 if api:time.sleep(max(0,2.5-(time.monotonic()-last.get(host,0))));last[host]=time.monotonic()
 try:
  with urllib.request.urlopen(urllib.request.Request(url,headers={'User-Agent':'RapCrateArtwork/1.0 (GitHub Actions; personal fan project)'}),timeout=15) as r:return r.read(12000000)
 except urllib.error.HTTPError as e:
  if e.code==429:blocked[host]=time.time()+max(900,int(e.headers.get('Retry-After','900')) if e.headers.get('Retry-After','').isdigit() else 900)
 except Exception:pass
 return None
def api(url,params):
 b=get(url+'?'+urllib.parse.urlencode(params),True)
 try:return json.loads(b) if b else {}
 except Exception:return {}
def store(path,urls):
 for u in urls:
  if not u:continue
  try:
   b=get(u); im=Image.open(io.BytesIO(b)).convert('RGB');im.thumbnail((320,320));im.save(path,'WEBP',quality=82);return True
  except Exception:pass
 return False
def album(a):
 term=a['artist']+' '+a['name']; n=norm(a['name']); ar=norm(a['artist'])
 j=api('https://itunes.apple.com/search',{'term':term,'entity':'album','limit':30,'country':'US'})
 urls=[x['artworkUrl100'].replace('100x100','300x300') for x in j.get('results',[]) if x.get('artworkUrl100') and norm(x.get('artistName',''))==ar and norm(x.get('collectionName',''))==n]
 if urls:return urls
 j=api('https://api.deezer.com/search/album',{'q':term});urls=[x.get('cover_medium') for x in j.get('data',[]) if norm(x.get('title',''))==n and norm(x.get('artist',{}).get('name',''))==ar]
 if urls:return urls
 j=api('https://musicbrainz.org/ws/2/release-group/',{'query':f'releasegroup:"{a["name"]}" AND artist:"{a["artist"]}"','fmt':'json','limit':5})
 return ['https://coverartarchive.org/release-group/'+x['id']+'/front-250' for x in j.get('release-groups',[]) if norm(x.get('title',''))==n and any(norm(y.get('name',''))==ar for y in x.get('artist-credit',[]))]
def portrait(n):
 title={'2Pac':'Tupac Shakur','Drake':'Drake (musician)','Future':'Future (rapper)','Che':'Che (rapper)','Slayr':'Slayr (rapper)'}.get(n,n)
 j=api('https://en.wikipedia.org/w/api.php',{'action':'query','format':'json','redirects':1,'prop':'pageimages','pithumbsize':400,'pilicense':'free','titles':title})
 return [x.get('thumbnail',{}).get('source') for x in j.get('query',{}).get('pages',{}).values()]
items=[('p:'+n,n,portrait) for n in data['artists']]+[('a:'+str(a['id']),a,album) for a in data['albums']]
limit=int(os.getenv('BATCH','120')); attempted=0
state=root/'artwork-progress.json'
try: offset=json.loads(state.read_text())['offset'] % len(items)
except Exception: offset=0
items=items[offset:]+items[:offset]
next_offset=offset
for index,(key,item,fn) in enumerate(items):
 path=out/(re.sub(r'[^a-zA-Z0-9_-]','_',key)+'.webp')
 if not path.exists() and attempted<limit:
  attempted+=1
  next_offset=(offset+index+1)%len(items)
  try:store(path,fn(item))
  except Exception as e:print(key,type(e).__name__,flush=True)
 if path.exists():mapping[key]=path.relative_to(root).as_posix()
 else:missing.append(key)
 print(key,'OK' if key in mapping else 'missing',flush=True)
(root/'artwork.js').write_text('window.RC_ART = '+json.dumps(mapping)+';\n');(root/'missing-artwork.txt').write_text('\n'.join(missing));print(f'{len(mapping)} available, {len(missing)} missing')

state.write_text(json.dumps({"offset":next_offset}))
