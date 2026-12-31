import json, os, re, shutil, subprocess, threading, uuid, urllib.request, webbrowser
from http.server import ThreadingHTTPServer, BaseHTTPRequestHandler
from pathlib import Path
from urllib.parse import urlparse
ROOT=Path(__file__).resolve().parent
DATA=ROOT/'projects'; DATA.mkdir(exist_ok=True)
JOBS={}; LOCK=threading.Lock()
def run(args, **kw):
 return subprocess.run(args, stdout=subprocess.PIPE, stderr=subprocess.PIPE, check=True, **kw)
def duration(p):
 return float(json.loads(run(['ffprobe','-v','error','-show_entries','format=duration','-of','json',str(p)]).stdout)['format']['duration'])
def ollama(model,prompt,images=None):
 body={'model':model,'prompt':prompt,'stream':False,'format':'json','options':{'temperature':0.1}}
 if images: body['images']=images
 req=urllib.request.Request('http://127.0.0.1:11434/api/generate',json.dumps(body).encode(),{'Content-Type':'application/json'})
 with urllib.request.urlopen(req,timeout=600) as r: return json.loads(json.load(r)['response'])
def caption(p,t,model):
 import base64
 img=run(['ffmpeg','-v','error','-ss',str(max(0,t)),'-i',str(p),'-frames:v','1','-vf','scale=512:-2','-f','image2pipe','-vcodec','mjpeg','-']).stdout
 return str(ollama(model,'Describe this video frame briefly. Return JSON {"description":"..."}.',[base64.b64encode(img).decode()]).get('description',''))
def cuts(p):
 d=duration(p)
 r=run(['ffmpeg','-hide_banner','-i',str(p),'-vf',"select='gt(scene,0.35)',showinfo",'-an','-f','null','-'])
 times=[float(x) for x in re.findall(r'pts_time:([\d.]+)',r.stderr.decode(errors='replace'))]
 points=[0.0]+[x for x in times if x>=0.5 and x<=d-0.5]+[d]
 return [(a,b) for a,b in zip(points,points[1:]) if b-a>=0.25]
def status(j,msg,**kw):
 with LOCK: JOBS[j].update(message=msg,**kw)
def work(j,folder,files,ai):
 try:
  ref=folder/files[0]; clips=[folder/f for f in files[1:]]
  status(j,'Analyzing reference cuts…'); scenes=cuts(ref)
  if not scenes: raise ValueError('No usable reference duration')
  if len(scenes)>100: raise ValueError('Reference has more than 100 scenes; use a shorter reference.')
  lens=[duration(p) for p in clips]; descriptions=['']*len(clips); refs=['']*len(scenes)
  if ai:
   status(j,'Describing reference and clip frames with local vision model…')
   for i,(a,b) in enumerate(scenes): refs[i]=caption(ref,(a+b)/2,'qwen2.5vl:3b')
   for i,p in enumerate(clips): descriptions[i]=caption(p,lens[i]/2,'qwen2.5vl:3b')
  plan=[]; used=[0.0]*len(clips)
  for i,(a,b) in enumerate(scenes):
   idx=i%len(clips)
   if ai:
    status(j,f'Planning scene {i+1}/{len(scenes)}…')
    ans=ollama('deepseek-r1:7b','Choose the best clip index for this reference scene. Return JSON {"index": integer}. Reference: '+refs[i]+' Clips (zero indexed): '+json.dumps(descriptions))
    idx=int(ans.get('index',idx)); idx=idx if 0<=idx<len(clips) else i%len(clips)
   length=b-a; start=used[idx] if used[idx]+length<=lens[idx] else 0
   plan.append({'clip':files[idx+1],'start':round(start,3),'duration':round(length,3),'reference_start':round(a,3)})
   used[idx]=start+length
  (folder/'plan.json').write_text(json.dumps(plan,indent=2))
  for i,item in enumerate(plan):
   status(j,f'Rendering scene {i+1}/{len(plan)}…')
   src=folder/item['clip']; d=item['duration']; start=item['start']
   run(['ffmpeg','-v','error','-y','-stream_loop','-1','-ss',str(start),'-i',str(src),'-t',str(d),'-an','-vf','scale=1280:720:force_original_aspect_ratio=decrease,pad=1280:720:(ow-iw)/2:(oh-ih)/2,setsar=1,fps=30','-c:v','libx264','-preset','veryfast','-pix_fmt','yuv420p',str(folder/f'seg{i:03}.mp4')])
  listing=folder/'concat.txt'; listing.write_text(''.join(f"file 'seg{i:03}.mp4'\n" for i in range(len(plan))))
  status(j,'Joining scenes…')
  run(['ffmpeg','-v','error','-y','-f','concat','-safe','0','-i',str(listing),'-c','copy',str(folder/'output.mp4')])
  for p in folder.glob('seg*.mp4'): p.unlink()
  status(j,'Complete',done=True)
 except Exception as e:
  detail=e.stderr.decode(errors='replace')[-1800:] if isinstance(e,subprocess.CalledProcessError) else str(e)
  status(j,'Error: '+detail,done=True,error=True)
class Handler(BaseHTTPRequestHandler):
 def send(self,obj,code=200):
  b=json.dumps(obj).encode(); self.send_response(code); self.send_header('Content-Type','application/json'); self.end_headers(); self.wfile.write(b)
 def do_GET(self):
  path=urlparse(self.path).path
  if path=='/':
   b=(ROOT/'index.html').read_bytes(); self.send_response(200); self.send_header('Content-Type','text/html; charset=utf-8'); self.end_headers(); self.wfile.write(b); return
  parts=path.strip('/').split('/')
  if len(parts)==2 and parts[0]=='status':
   with LOCK: data=JOBS.get(parts[1])
   return self.send(data or {'error':'Unknown job'},200 if data else 404)
  if len(parts)==3 and parts[0]=='download' and re.fullmatch('[a-f0-9]{32}',parts[1]) and parts[2] in ('output.mp4','plan.json'):
   p=DATA/parts[1]/parts[2]
   if not p.exists(): return self.send({'error':'Not found'},404)
   self.send_response(200); self.send_header('Content-Type','application/octet-stream'); self.send_header('Content-Disposition',f'attachment; filename="{p.name}"'); self.send_header('Content-Length',str(p.stat().st_size)); self.end_headers()
   with p.open('rb') as f: shutil.copyfileobj(f,self.w)
   return
  self.send({'error':'Not found'},404)
 def do_POST(self):
  try:
   if self.path=='/new':
    j=uuid.uuid4().hex; (DATA/j).mkdir(); return self.send({'id':j})
   if self.path=='/start':
    obj=json.loads(self.rfile.read(int(self.headers['Content-Length']))); j=obj['id']; files=obj['files']
    if not re.fullmatch('[a-f0-9]{32}',j) or len(files)<2 or any(not re.fullmatch(r'\d+\.[a-zA-Z0-9]+',f) for f in files): raise ValueError('Invalid project')
    folder=DATA/j
    if not all((folder/f).is_file() for f in files): raise ValueError('Missing uploads')
    with LOCK:
     if j in JOBS: raise ValueError('Job already started')
     JOBS[j]={'message':'Starting…','done':False}
    threading.Thread(target=work,args=(j,folder,files,bool(obj.get('ai'))),daemon=True).start(); return self.send({'id':j})
   self.send({'error':'Not found'},404)
  except Exception as e: self.send({'error':str(e)},400)
 def do_PUT(self):
  try:
   parts=self.path.strip('/').split('/')
   if len(parts)!=3 or parts[0]!='upload' or not re.fullmatch('[a-f0-9]{32}',parts[1]) or not re.fullmatch(r'\d+\.[a-zA-Z0-9]+',parts[2]): raise ValueError('Invalid path')
   folder=DATA/parts[1]; size=int(self.headers['Content-Length'])
   if not folder.is_dir() or size>10*1024**3: raise ValueError('Invalid upload')
   with (folder/parts[2]).open('wb') as f:
    while size:
     chunk=self.rfile.read(min(size,1024*1024))
     if not chunk: raise ValueError('Incomplete upload')
     f.write(chunk); size-=len(chunk)
   self.send({'ok':True})
  except Exception as e: self.send({'error':str(e)},400)
if __name__=='__main__':
 for cmd in ('ffmpeg','ffprobe'):
  if not shutil.which(cmd): raise SystemExit(cmd+' not found. Install FFmpeg and add it to PATH.')
 print('Open http://127.0.0.1:8765 in your browser',flush=True)
 ThreadingHTTPServer(('127.0.0.1',8765),Handler).serve_forever()
