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
import threading
lock=threading.Lock()
retryfile=root/'artwork-progress.json'
old=load(retryfile,{})
retry=old.get('retry',{}) if old.get('engine')=='5.2' else {}
blocked.update({k:v for k,v in old.get('provider_cooldowns',{}).items() if v>time.time()})
errors=[]
healthy=set()
provider_failures={}
print('Artwork Engine 5.2 — targeted candidate recovery',flush=True)
def norm(s):
 s=unicodedata.normalize('NFKD',s.lower().translate(str.maketrans({'$':'s','ø':'o','&':' and ','’':"'"}))).encode('ascii','ignore').decode()
 return re.sub(r'[^a-z0-9]','',s)
def title(s):
 s=re.sub(r'\s*[-–]\s*(?:single|ep|deluxe(?: edition)?|expanded edition|remastered(?: \d{4})?)$','',s,flags=re.I)
 s=re.sub(r'\s*[\[(](?:deluxe|remastered|explicit|expanded|anniversary)[^\])]*[\])]$', '',s,flags=re.I)
 return norm(s)
def get(url,api=False):
 host=urllib.parse.urlsplit(url).netloc
 with lock:
  if time.time()<blocked.get(host,0):
   print('COOLDOWN',host,flush=True);return None
  interval=3.2 if api else 0.25
  time.sleep(max(0,interval-(time.monotonic()-last.get(host,0))))
  last[host]=time.monotonic()
 try:
  with urllib.request.urlopen(urllib.request.Request(url,headers={'User-Agent':'RapCrateArtwork/3.0 (personal fan project)'}),timeout=15) as r:return r.read(12000000)
 except urllib.error.HTTPError as e:
  print('HTTP',e.code,host,str(e.reason),flush=True);errors.append((host,str(e.code)))
  if e.code in (401,403,503):
   blocked[host]=time.time()+600
   print('Pausing unavailable provider:',host,flush=True)
  if e.code==429:
   delay=e.headers.get('Retry-After','900');blocked[host]=time.time()+max(60,int(delay) if delay.isdigit() else 900)
 except Exception as e:
  print('NETWORK ERROR',host,type(e).__name__,type(e).__name__,flush=True);errors.append((host,type(e).__name__))
 return None
def api(url,params):
 b=get(url+'?'+urllib.parse.urlencode(params),True)
 try:
  j=json.loads(b) if b else None
  host=urllib.parse.urlsplit(url).netloc
  if not isinstance(j,dict) or j.get('error'):
   print('API ERROR',host,str(j.get('error') if isinstance(j,dict) else 'no response'),flush=True);errors.append((host,'API failure'));return None
  print('API OK',host,'results:',len(j.get('results',j.get('data',j.get('release-groups',[])))),flush=True)
  healthy.add(host);return j
 except ValueError:
  print('INVALID JSON',url,flush=True);errors.append((url,'invalid JSON'));return None
def path(key):return out/(re.sub(r'[^a-zA-Z0-9_-]','_',key)+'.webp')
def save(job):
 key,urls=job
 for u in dict.fromkeys(x for x in urls if x):
  try:
   b=get(u)
   if not b:continue
   im=Image.open(io.BytesIO(b)).convert('RGB')
   w,h=im.size
   if min(w,h)<150 or not .85<=w/h<=1.18:continue
   im.thumbnail((320,320));tmp=path(key).with_suffix('.tmp');im.save(tmp,'WEBP',quality=82);tmp.replace(path(key));return key,u
  except Exception as e:print('IMAGE ERROR',key,type(e).__name__,str(e),flush=True);continue
 return key,None
aliases={134:['Half Blood (BloodLuxe)','Half Blood Bloodluxe','Half Blood / Bloodluxe','Half Blood: Bloodluxe'],181:['In My Lifetime, Vol. 1'],185:['The Blueprint 2: The Gift & The Curse'],201:['War & Peace Vol. 1 (The War Disc)'],202:['War & Peace Vol. 2 (The Peace Disc)'],230:['Extinction Level Event 2: The Wrath of God'],294:['Set the Tone (Guns & Roses)'],410:["Lupe Fiasco's Food & Liquor"],411:["Lupe Fiasco's The Cool"],413:['Food & Liquor II: The Great American Rap Album Pt. 1']}
artist_alias={'LL Cool J':['LL COOL J'],'GZA':['GZA/Genius','The Genius','GZA & DJ Muggs','DJ Muggs & GZA'],'8Ball & MJG':['Eightball & MJG','8Ball and MJG'],'JAY-Z':['Jay-Z','Jay Z'],'Slayr':['slayr']}
# Search aliases are separate from display titles; never change card IDs.
aliases.update({214:['G.O.A.T. Featuring James T. Smith'],223:['Extinction Level Event: The Final World Front','E.L.E. (Extinction Level Event): The Final World Front'],442:["I Don’t Like Shit, I Don’t Go Outside: An Album by Earl Sweatshirt"],519:['Bang, Pt. 2','Bang Part 2'],707:['Choices: The Album'],1117:['Animal Ambition: An Untamed Desire to Win'],1119:['Space Age 4 Eva','Space Age 4-Eva'],970:['Free Guwop EP']})
from difflib import SequenceMatcher

def edition(s):
 return set(re.findall(r'\b(?:deluxe|instrumental|remix|live|remaster(?:ed)?|expanded|anniversary|clean|sped up|slowed)\b',s.lower()))
def canonical(s,artist):
 s=s.lower().replace('ø','o').replace('$','s')
 s=re.sub(r'^'+re.escape(artist.lower())+r'\s+presents?\s+','',s)
 s=re.sub(r'\s*[\[(]soundtrack from and inspired by the motion picture[\])]', '',s)
 s=re.sub(r'\s*[\[(](?:original motion picture soundtrack|soundtrack|single|ep)[\])]$', '',s)
 return title(s)
def score(a,t,artist):
 artists={norm(x) for x in [a['artist'],*artist_alias.get(a['artist'],[]),*a.get('artist_aliases',[])]}
 if a['id']==1119:artists.add(norm('8 Ball'))
 credit=re.sub(r'\s*\(\d+\)', '',artist)
 if norm(credit) not in artists and not any(norm(part) in artists for part in re.split(r'\s+(?:&|and|x|aka|with)\s+|,\s*',credit,flags=re.I)):return 0
 names=[a['name'],*aliases.get(a['id'],[]),*a.get('aliases',[])]
 if edition(t)-set().union(*(edition(n) for n in names)):return 0
 x=canonical(t,artist)
 if not x:return 0
 best=0
 for n in names:
  y=canonical(n,a['artist'])
  if x==y:best=max(best,1.0)
  elif min(len(x),len(y))>=10 and abs(len(x)-len(y))<=3:
   r=SequenceMatcher(None,x,y,autojunk=False).ratio()
   if r>=.94:best=max(best,r)
 return best

def match(a,t,artist):return score(a,t,artist)>=.94

def ranked(a,rows,source):
 ranked_rows=sorted([(score(a,t,ar),t,ar,u) for t,ar,u in rows if u],reverse=True)
 if not ranked_rows or ranked_rows[0][0]<.94:return []
 top=ranked_rows[0]
 if top[0]<1 and any(r[0]>=top[0]-.025 and canonical(r[1],r[2])!=canonical(top[1],top[2]) for r in ranked_rows[1:]):return []
 print('MATCH',source,repr(top[2]),repr(top[1]),f'{top[0]:.0%}',flush=True)
 return [r[3] for r in ranked_rows if r[0]>=.94 and canonical(r[1],r[2])==canonical(top[1],top[2])]
def apple(rows,a,verbose=True):
 return ranked(a,[(x.get('collectionName',''),x.get('artistName',''),x.get('artworkUrl100','').replace('100x100','300x300')) for x in rows],'Apple')
disc_attempted=set()
def discography(n):
 k='artist:'+n
 if k in cache:return cache[k] if isinstance(cache[k],list) else []
 if n in disc_attempted:return []
 disc_attempted.add(n)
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
def resolve_primary(a):
 k='a:'+str(a['id']); direct=overrides.get(k) or a.get('artwork_url')
 if direct:return [direct] if isinstance(direct,str) else direct
 if isinstance(cache.get(k),str):return [cache[k]]
 urls=apple(discography(a['artist']) if artist_counts.get(a['artist'],0)>=3 else cache.get('artist:'+a['artist'],[]),a,False)
 if urls:return urls
 names=list(dict.fromkeys([*aliases.get(a['id'],[]),*a.get('aliases',[]),a['name']]))
 term=a['artist']+' '+names[0]
 for name in names[:3]:
  term=a['artist']+' '+name
  j=api('https://itunes.apple.com/search',{'term':term,'entity':'album','limit':30,'country':'US'}) or {}
  urls=apple(j.get('results',[]),a)
  if urls:return urls
  j=api('https://api.deezer.com/search/album',{'q':term}) or {}
  urls=ranked(a,[(x.get('title',''),x.get('artist',{}).get('name',''),x.get('cover_medium')) for x in j.get('data',[])],'Deezer')
  if any(urls):return urls
 for hint in hints.get(k,[])[:2]:
  term=hint['artist']+' '+hint['title']
  j=api('https://itunes.apple.com/search',{'term':term,'entity':'album','limit':30,'country':'US'}) or {}
  urls=apple(j.get('results',[]),a)
  if urls:return urls
  j=api('https://api.deezer.com/search/album',{'q':term}) or {}
  urls=ranked(a,[(x.get('title',''),x.get('artist',{}).get('name',''),x.get('cover_medium')) for x in j.get('data',[])],'Deezer')
  if urls:return urls
 if a.get('type')=='single':
  j=api('https://itunes.apple.com/search',{'term':term,'entity':'song','limit':30,'country':'US'}) or {}
  urls=[x['artworkUrl100'].replace('100x100','300x300') for x in j.get('results',[]) if x.get('artworkUrl100') and x.get('trackCount')==1 and match(a,x.get('trackName',''),x.get('artistName','')) and title(x.get('collectionName',''))==title(a['name'])]
  if urls:return urls
 if os.getenv('MUSICBRAINZ','0')!='1':return []
 j=api('https://musicbrainz.org/ws/2/release-group/',{'query':f'releasegroup:"{a["name"]}" AND artist:"{a["artist"]}"','fmt':'json','limit':10}) or {}
 return ['https://coverartarchive.org/release-group/'+x['id']+'/front-250' for x in j.get('release-groups',[]) if any(match(a,x.get('title',''),y.get('name','')) for y in x.get('artist-credit',[]))]
# Additional providers are opt-in; metadata discovery does not grant artwork rights.
# Approved URLs can be placed in artwork-overrides.json using stable a:ID keys.
candidates=load(root/'artwork-candidates.json',{})
# Metadata-only hints; no Discogs images are copied into the public game.
hints=load(root/'artwork-search-hints.json',{})
for k, entries in hints.items():
 try:i=int(k.split(':')[1])
 except (ValueError,IndexError):continue
 for entry in entries:
  ar,t=entry['artist'],entry['title']
  aliases.setdefault(i,[]).append(t)
  # Full credits are searched only for this release.
  for a in albums:
   if a['id']==i:
    a.setdefault('artist_aliases',[]).append(ar)
    break
def discover(a):
 k='a:'+str(a['id']); found=[]
 term=a['artist']+' '+a['name']
 token=os.getenv('DISCOGS_TOKEN')
 if token:
  j=api('https://api.discogs.com/database/search',{'artist':a['artist'],'release_title':a['name'],'type':'release','per_page':15,'token':token}) or {}
  for x in j.get('results',[]):
   found.append({'source':'Discogs','title':x.get('title'),'page':'https://www.discogs.com'+x.get('uri',''),'image':x.get('cover_image')})
 key=os.getenv('LASTFM_API_KEY')
 if key:
  j=api('https://ws.audioscrobbler.com/2.0/',{'method':'album.getinfo','artist':a['artist'],'album':a['name'],'api_key':key,'format':'json'}) or {}
  x=j.get('album',{})
  if x and match(a,x.get('name',''),x.get('artist','')):
   found.append({'source':'Last.fm','title':x.get('name'),'page':x.get('url'),'image':next((i.get('#text') for i in reversed(x.get('image',[])) if i.get('#text')),None)})
 if os.getenv('MB_DISCOVERY','1')=='1':
  j=api('https://musicbrainz.org/ws/2/release-group/',{'query':f'releasegroup:"{a["name"]}" AND artist:"{a["artist"]}"','fmt':'json','limit':10}) or {}
  for x in j.get('release-groups',[]):
   if any(match(a,x.get('title',''),y.get('name','')) for y in x.get('artist-credit',[])):
    found.append({'source':'Cover Art Archive','title':x.get('title'),'page':'https://musicbrainz.org/release-group/'+x['id'],'image':'https://coverartarchive.org/release-group/'+x['id']+'/front-250'})
 if found:candidates[k]= {'artist':a['artist'],'title':a['name'],'matches':found}
 return found

def resolve(a):
 urls=resolve_primary(a)
 if urls:return urls
 if a['id']>=0 and key(a) not in hints and os.getenv('DISCOVERY','0')=='1':discover(a)
 return []
from collections import Counter
artist_counts=Counter(a['artist'] for a in albums if not path('a:'+str(a['id'])).exists())
state=root/'artwork-progress.json'
limit=max(1,int(os.getenv('BATCH','250')))
batches=max(1,min(8,int(os.getenv('BATCHES','3'))))
deadline=time.monotonic()+max(60,int(os.getenv('ARTWORK_SECONDS','3000')))
failed=[]; attempted=set()
allkeys=['a:'+str(a['id']) for a in data['albums']]+['p:'+n for n in data['artists']]
def key(a):return 'a:'+str(a['id'])
def checkpoint():
 mapping={k:path(k).relative_to(root).as_posix() for k in allkeys if path(k).exists()}
 remaining=[key(a) for a in albums if key(a) not in mapping]
 for k in list(retry):
  if k in mapping:retry.pop(k,None)
 report={'missing_releases':[{'id':key(a),'artist':a['artist'],'title':a['name'],'type':a.get('type','unclassified'),'retry':retry.get(key(a),{})} for a in albums if key(a) in remaining],'engine':'5.2','provider_errors':errors[-100:],'available':len(mapping),'active_available':len(albums)-len(remaining),'active_total':len(albums),'active_missing':len(remaining),'attempted':len(attempted),'failed':failed,'unattempted':sum(k not in attempted and k not in retry for k in remaining),'cooldown':sum(retry.get(k,{}).get('next',0)>time.time() for k in remaining),'retry':retry,'provider_cooldowns':blocked}
 for p,content in [(root/'artwork.js','window.RC_ART = '+json.dumps(mapping)+';\n'),(root/'missing-artwork.txt','\n'.join(remaining)),(cachefile,json.dumps(cache,ensure_ascii=False)),(state,json.dumps(report,indent=2)),(root/'artwork-candidates.json',json.dumps(candidates,indent=2,ensure_ascii=False))]:
  tmp=p.with_suffix(p.suffix+'.tmp');tmp.write_text(content);tmp.replace(p)
 print(f'Active covers: {report["active_available"]}/{len(albums)}; missing: {len(remaining)}; attempted: {len(attempted)}; cooldown: {report["cooldown"]}',flush=True)
# Probe known releases before spending a full batch on unavailable providers.
probe={'id':-1,'artist':'Kendrick Lamar','name':'DAMN.','type':'album'}
print('Provider diagnostic: Kendrick Lamar — DAMN.',flush=True)
probe_urls=resolve(probe)
print('Diagnostic matched URLs:',len(probe_urls),flush=True)
if not probe_urls and not healthy and not any(isinstance(v,str) for v in cache.values()) and not overrides:
 print('STOP: no provider returned a usable API response. Check HTTP/network errors above.',flush=True)
 checkpoint()
 raise SystemExit(0)
consecutive_failures=0
for batch in range(batches):
 missing=[a for a in albums if not path(key(a)).exists() and key(a) not in attempted and retry.get(key(a),{}).get('next',0)<=time.time()]
 missing.sort(key=lambda a:(key(a) not in hints,a.get('type')=='single',retry.get(key(a),{}).get('count',0),a['artist'].lower(),a['id']))
 if not missing or time.monotonic()>=deadline:break
 print(f'Batch {batch+1}/{batches}: up to {min(limit,len(missing))} covers',flush=True)
 with ThreadPoolExecutor(max_workers=4) as pool:
  pending={}
  def finish(f):
   global consecutive_failures
   k,url=f.result();pending.pop(f,None)
   if url:cache[k]=url;retry.pop(k,None);consecutive_failures=0
   else:
    failed.append(k);cache.pop(k,None);consecutive_failures+=1
    count=retry.get(k,{}).get('count',0)+1
    retry[k]={'count':count,'next':time.time()+min(604800,21600*2**min(count-1,5))}
   print(k,'OK' if url else 'RETRY LATER', '| attempted:',len(attempted),'| failed:',len(failed),flush=True)
  for a in missing[:limit]:
   if time.monotonic()>=deadline :
    print('Stopping batch: time budget',flush=True);break
   if all(blocked.get(h,0)>time.time() for h in ['itunes.apple.com','api.deezer.com']) and os.getenv('MUSICBRAINZ','0')!='1' and not (cache.get(key(a)) or overrides.get(key(a)) or a.get('artwork_url')):break
   k=key(a);attempted.add(k)
   print('Searching',a['artist'],a['name'],flush=True)
   try:urls=resolve(a)
   except Exception as e:print(k,type(e).__name__,str(e),flush=True);urls=[]
   pending[pool.submit(save,(k,urls))]=k
   for f in list(pending):
    if f.done():finish(f)
   if len(pending)>=8:finish(next(as_completed(pending)))
  for f in as_completed(list(pending)):finish(f)
 checkpoint()
checkpoint()
