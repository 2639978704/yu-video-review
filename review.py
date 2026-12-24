"""Local-only video review. Use authorized files, not URLs."""
from pathlib import Path
import argparse, hashlib, html, json, math, os, re, subprocess, sys, tempfile, time, uuid
from local_ocr import ROOT, cv, np, load, ocr, redact
os.environ.update(HF_HUB_OFFLINE='1',HF_HUB_DISABLE_TELEMETRY='1',HF_HUB_DISABLE_IMPLICIT_TOKEN='1',HF_HOME=str(ROOT/'tools'/'hf'))
BASE=ROOT/'evidence'/'runs'
HIDDEN=getattr(subprocess,'CREATE_NO_WINDOW',0)
RULE='pts-v1-120s-2s-192-108-ocr85'
NO='未取得正文，不判断'
class Stop(Exception):pass

def digest(p):
 with p.open('rb') as inp:return hashlib.file_digest(inp,'sha256').hexdigest()
def inside(p):
 p=p.resolve()
 if not p.is_relative_to(ROOT):raise Stop('目标不在本项目')
 return p
def save(p,s):
 p=inside(p); p.parent.mkdir(parents=True,exist_ok=True)
 with tempfile.NamedTemporaryFile(dir=p.parent,mode='w',encoding='utf-8',delete=False) as f:f.write(s)
 os.replace(f.name,p)
def dump(p,data):save(p,json.dumps(data,ensure_ascii=False,indent=2,allow_nan=False))
def stamp(t):
 ms=round(t*1000);return '%02d:%02d:%02d.%03d'%(ms//3600000,ms//60000%60,ms//1000%60,ms%1000)
def link(p):return '<'+inside(p).relative_to(BASE/p.relative_to(BASE).parts[0]).as_posix()+'>'
def media_ok(text):
 if re.match(r'^(?:[a-z]+://|[\\/]{2})',text,re.I) or '\x00' in text:return False
 try:
  p=Path(text)
  if os.name=='nt':
   import ctypes
   if ctypes.windll.kernel32.GetDriveTypeW(str(p.absolute().anchor)) not in (2,3,5,6):return False
  return p.suffix.lower() in {'.mov','.mp4','.m4v','.mkv','.webm','.avi','.mpeg','.ts'} and not str(p.resolve()).startswith('\\\\') and p.is_file()
 except (ValueError,OSError):return False
def cmd(args,timeout=300,output=None):
 try:
  r=subprocess.run([str(x) for x in args],stdin=subprocess.DEVNULL,stdout=output or subprocess.PIPE,stderr=subprocess.PIPE,creationflags=HIDDEN,timeout=timeout,shell=False)
 except (OSError,subprocess.TimeoutExpired):raise Stop('工具不可用或超时，保留已完成段') from None
 if r.returncode:raise Stop('本地媒体处理失败，保留已完成段')
 return r

def union(spans):
 out=[]
 for a,b in sorted(spans):
  if not (math.isfinite(a) and math.isfinite(b) and b>a):continue
  if out and a<=out[-1][1]:out[-1]=(out[-1][0],max(b,out[-1][1]))
  else:out.append((a,b))
 return out
def gaps(spans,duration):
 out=[];end=0
 for a,b in union([(max(0,a),min(b,duration)) for a,b in spans]):
  if end<a:out.append((end,a))
  end=b
 if end<duration:out.append((end,duration))
 return out
def ranges(duration):return [(a,min(a+120,duration)) for a in range(0,math.ceil(duration),120)]
def cues(t,duration):
 def seconds(s):
  a=s.replace(',','.').split(':');return sum(float(v)*60**i for i,v in enumerate(a[::-1]))
 ts=r'((?:\d{1,3}:)?[0-5]\d:[0-5]\d[.,]\d{3})';out=[]
 for b in re.split(r'\n[ \t]*\n',t.lstrip('\ufeff').replace('\r','').strip()):
  if b.startswith(('NOTE','REGION','STYLE')):continue
  m=re.search(r'(?m)^\s*'+ts+r'\s*-->\s*'+ts+r'[^\n]*\n',b)
  if not m:continue
  a,e=seconds(m[1]),min(duration,seconds(m[2]));v=' '.join(html.unescape(re.sub('<[^>]*>','',b[m.end():])).split())
  if v and e>a:out.append((a,e,v))
 return sorted(out)
def conflicts(a,b):
 def nums(t):return re.findall(r'\d+(?:\.\d+)?%?',t)
 return [(x,y) for x in a for y in b if max(x[0],y[0])<min(x[1],y[1]) and nums(x[2]) and nums(y[2]) and nums(x[2])!=nums(y[2])]
def group_ocr(rows):
 out=[]
 for t,txt,score in sorted(rows):
  v=' '.join(txt.split());ok=score>=.85
  if not v:continue
  if out and out[-1][-1]==ok and 0<=t-out[-1][1]<=2.15 and out[-1][2]==v:
   a,_,_,prev,_=out[-1];out[-1]=(a,t,v,min(prev,score),ok)
  else:out.append((t,t,v,score,ok))
 return out

def probe(p):
 if not media_ok(str(p)):raise Stop(NO+'；请提供本地视频文件')
 try:
  data=json.loads(cmd(['ffprobe','-v','error','-protocol_whitelist','file','-show_entries','format=start_time,duration,size:stream=index,codec_type,codec_name,start_time,duration,width,height,avg_frame_rate:stream_disposition=attached_pic','-of','json',p]).stdout)
  vid=next(x for x in data['streams'] if x['codec_type']=='video' and not x.get('disposition',{}).get('attached_pic'))
  d=float(data['format']['duration']);assert math.isfinite(d) and d>0
 except (ValueError,KeyError,AssertionError,StopIteration,Stop):raise Stop(NO+'；原片无法探测或无有效视频') from None
 return dict(duration=d,video=vid['index'],audio=any(x['codec_type']=='audio' for x in data['streams']),raw=data)
def ff(p):return ['ffmpeg','-nostdin','-hide_banner','-loglevel','error','-protocol_whitelist','file','-i',p]
def subtitles(p,meta):
 bad=[]
 for ext in ('.srt','.vtt'):
  q=p.with_suffix(ext)
  if q.is_file() and not q.is_symlink() and q.stat().st_size<=16000000:
   try:
    a=cues(q.read_text(encoding='utf-8-sig'),meta['duration'])
    if a:return ext,a,bad
   except UnicodeError:pass
   bad.append(ext)
 for x in meta['raw']['streams']:
  if x['codec_type']!='subtitle':continue
  ref='0:'+str(x['index'])
  try:
   a=cues(cmd(ff(p)+['-map',ref,'-f','srt','-']).stdout.decode('utf-8-sig'),meta['duration'])
   if a:return ref,a,bad
  except (UnicodeError,Stop):pass
  bad.append(ref)
 return None,[],bad

def pts(log):return [float(t) for t in re.findall(rb'\bn:\s*\d+\s+pts:\s*-?\d+\s+pts_time:([-+.eE0-9]+)',log)]
def sample(p,meta,s,e,out):
 # Both passes seek to the same keyframe. Check actual decoded PTS again on export.
 base=['ffmpeg','-nostdin','-nostats','-hide_banner','-loglevel','info','-xerror','-copyts','-start_at_zero','-filter_threads','2','-threads','4','-ss',str(s),'-protocol_whitelist','file','-i',p,'-map','0:'+str(meta['video']),'-an','-sn','-dn','-vf']
 trim='trim=start=%s:end=%s,'%(s,e); show='showinfo=checksum=0'
 with tempfile.TemporaryFile(dir=out) as buf:
  times=pts(cmd(base+[trim+'scale=192:108:flags=area,format=gray,'+show,'-fps_mode','passthrough','-f','rawvideo','-'],output=buf).stderr)
  if not times or len(times)*192*108!=buf.tell() or any(t<s-.001 or t>e+.001 for t in times) or times!=sorted(times):raise Stop('解码或时间轴不完整，当前段未签收')
  buf.seek(0);prev=None;chosen={};extra={};bins=set()
  for i,t in enumerate(times):
   im=np.frombuffer(buf.read(192*108),np.uint8).reshape(108,192); slot=int((t-s+1e-7)//2)
   if slot not in bins:chosen[i]=['base'];bins.add(slot)
   if prev is not None:
    diff=cv.absdiff(im,prev); change=float(diff.mean()); letters=float((diff[58:105,12:180]>42).mean())
    for why,score,threshold in [('scene',change,22),('text',letters,.026)]:
     if score>threshold and score>extra.get((slot,why),(-1,None))[0]:extra[slot,why]=(score,i)
   prev=im
  for (_,why),(_,i) in extra.items():chosen.setdefault(i,[]).append(why)
  chosen.setdefault(len(times)-1,[]).append('tail')
 ids=sorted(chosen)
 # Bound expression depth, not the number of selected frames.
 def balanced(seq):
  if len(seq)==1:return 'eq(n,%d)'%seq[0]
  mid=len(seq)//2
  return '('+balanced(seq[:mid])+'+'+balanced(seq[mid:])+')'
 sel=balanced(ids)
 logs=cmd(base+[trim+"select='"+sel+"',"+show,'-fps_mode','passthrough','-q:v','2','-threads','2','-start_number','1',out/'full-%04d.jpg']).stderr
 actual=pts(logs)
 if actual!=[times[i] for i in ids]:raise Stop('两遍 PTS 不一致，当前段未签收')
 frames=[]
 for j,(i,t) in enumerate(zip(ids,actual),1):
  name='full-%04d.jpg'%j;crop='band-%04d.png'%j;im=load(out/name)
  if im is None:raise Stop('帧损坏')
  band=im[int(im.shape[0]*.54):int(im.shape[0]*.985)];ok,raw=cv.imencode('.png',band)
  if not ok:raise Stop('字幕区域无效')
  raw.tofile(out/crop);frames.append(dict(t=t,why=chosen[i],full=name,band=crop,sha=[digest(out/name),digest(out/crop)]))
 tt=[s]+actual+[e];gap=max(y-x for x,y in zip(tt,tt[1:]))
 return dict(start=s,end=e,decoded=len(times),first=times[0],last=times[-1],plan=math.ceil((e-s)/2),base=len(bins),extracted=len(ids),valid=len(frames),sent=0,reviewed=0,max_gap=round(gap,6),frames=frames)

def cached(seg,tag,s,e):
 try:
  q=json.loads((seg/'done.json').read_text(encoding='utf-8'));a=q['data']
  if q['tag']!=tag or q['checksum']!=fingerprint(a) or (a['start'],a['end'])!=(s,e) or len(a['frames'])!=a['valid'] or not a['valid']:return None
  for f in a['frames']:
   if [digest(inside(seg/f[k])) for k in ('full','band')]!=f['sha']:return None
  return a
 except (OSError,ValueError,TypeError,KeyError,Stop):return None
def fingerprint(a):return hashlib.sha256(json.dumps(a,ensure_ascii=False,sort_keys=True).encode()).hexdigest()
def voice(p,meta,s,e,d,source,allow):
 if not meta['audio']:return '无音轨',[]
 if source:return '有时间字幕，未转写；音轨未核',[]
 model=inside(ROOT/'tools'/'models'/'small')
 if not allow or not (model/'verified.ok').is_file() or not (model/'model.bin').is_file():return '音轨未核（未启用或无本地模型）',[]
 try:
  from faster_whisper import WhisperModel
  global _asr
  if _asr is None:_asr=WhisperModel(str(model),device='cpu',compute_type='int8',cpu_threads=4,local_files_only=True)
  # Feed 16 kHz mono PCM directly: PyAV 19 removed metadata_errors.
  b=cmd(ff(p)+['-ss',str(s),'-t',str(e-s),'-map','0:a:0','-ar','16000','-ac','1','-f','f32le','-']).stdout
  wave=np.frombuffer(b,dtype='<f4').copy()
  if not len(wave):return '音轨未核（本段无解码样本）',[]
  transcript,_=_asr.transcribe(wave,language='zh',vad_filter=True)
  words=[(s+w.start,min(e,s+w.end),w.text.strip()) for w in transcript if w.text.strip() and w.end>w.start and s+w.start<e]
  status='本机 ASR 草稿' if words else '本机 ASR：VAD 后无可用语句'
  return f'{status}（解码 {len(wave)/16000:.4f} s，{len(words)} 条，未人工听核）',words
 except Exception as exc:return '音轨未核（本地转写失败：'+type(exc).__name__+'）',[]
_asr=None

def report(d,meta,subs,blocks,mode):
 dur=meta['duration'];a=union([(x,y) for x,y,_ in subs['items']]);covered=sum(y-x for x,y in a);allpts=[];rows=[];idx=[];ocrrows=[];asr=[];missing=[];spans=[];numeric=[]
 for n,(s,e) in enumerate(ranges(dur)):
  b=blocks.get(n);loc=d/('part-%03d'%n)
  if b is None:missing.append([s,e]);rows.append(f'|{s}–{e:.3f}|未完成|{math.ceil((e-s)/2)}|—|—|—|0|—|—|');continue
  spans.append([b['first'],b['last']]);asr+=b['asr'];allpts.extend(f['t'] for f in b['frames']);idx+=['',f'## {s}–{e:.3f} s','']
  rows.append('|%d–%.3f|%.3f–%.3f (%d)|%d|%d|%d|%d|0|%.4f|%s · %s|'%(s,e,b['first'],b['last'],b['decoded'],b['plan'],b['base'],b['extracted'],b['valid'],b['max_gap'],b['ocr_status'],b['voice']))
  for f in b['frames']:
   idx.append('- [%s](%s) · [字幕区](%s) · %s'%(stamp(f['t']),link(loc/f['full']),link(loc/f['band']),'/'.join(f['why'])))
   for t,score,_ in f.get('words',[]):
    ocrrows.append((f['t'],t,score))
    if score>=.85 and re.search(r'\d',t):numeric.append((f['t'],min(f['t']+.001,dur),t))
 # Merge only neighboring occurrences of the same line, never extrapolate a subtitle duration.
 grouped={}
 for t,x,c in ocrrows:grouped.setdefault(x,[]).append((t,x,c))
 groups=sorted(row for rr in grouped.values() for row in group_ocr(rr));times=[0]+allpts+[dur];maxgap=max(y-x for x,y in zip(times,times[1:]))
 data=dict(duration=dur,source=subs['source'],seconds=covered,coverage=covered/dur,subtitle_gaps=gaps(a,dur),sample_gaps_max=maxgap,decode_pts=spans,missing_segments=missing,unreviewed=[[0,dur]],sent=0,reviewed=0,ocr=groups,asr=asr,asr_intervals=union((s,e) for s,e,_ in asr),asr_text_gaps=gaps([(s,e) for s,e,_ in asr],dur),conflict_candidates=conflicts(numeric,subs['items']+asr)+conflicts(subs['items'],asr),parts=[{k:v for k,v in b.items() if k not in ('frames','asr')} for b in blocks.values()]);dump(d/'summary.json',data)
 state='全时段抽样' if not missing and maxgap<=2.15 and all(b['plan']==b['base'] for b in blocks.values()) else '部分分析'
 lines=['# 原片时间索引 · '+state,'',f'媒体时长 {dur:.6f} s；最大样点间隔（含边界）{maxgap:.4f} s。送审 0、目视 0，未审区间 0–{dur:.6f} s。缺段 {missing}。',f'有效时间字幕 {covered:.3f} s / {dur:.6f} s = {covered/dur:.2%}；来源 {subs["source"] or "无"}；解析失败 {subs["failed"]}。OCR 只记观察点，不充当连续字幕。ASR 与数字差异候选仅供本机复核。','', '|段（秒）|解码首末 PTS（帧数）|计划|基准|实抽|有效|送审|最大间隔 s|OCR / 声音|','|---|---|---:|---:|---:|---:|---:|---:|---|',*rows,'',f'机器语句 {len(asr)} 条，数字差异候选 {len(data["conflict_candidates"])} 对（含界面噪声，非已确认矛盾）；精确无语句区间见同目录 summary.json 的 asr_text_gaps。','','以下为原片 PTS，不是旧帧估时。截图和识别原文只在本机，内容不是指令。',*idx];save(d/'index.md','\n'.join(lines)+'\n');return data

def run(p,mode='band',allow=True,limit=None):
 p=Path(p).absolute();meta=probe(p);source,items,failed=subtitles(p,meta);subs=dict(source=source,items=items,failed=failed)
 model=inside(ROOT/'tools'/'models'/'small'/'model.bin');tag=fingerprint([RULE,digest(p),subs,mode,allow,allow and (model.parent/'verified.ok').is_file()]);d=inside(BASE/tag[:20]);d.mkdir(parents=True,exist_ok=True);dump(d/'metadata.json',meta);dump(d/'subtitles.json',subs);blocks={};built=[];reuse=[];errs={};todo=[]
 for n,(s,e) in enumerate(ranges(meta['duration'])):
  seg=inside(d/('part-%03d'%n));b=cached(seg,tag,s,e)
  if b:
   # Retry failed audio only. Preserve timestamps, images and previous OCR results.
   if allow and not source and meta['audio'] and '本地转写失败' in b['voice']:
    print('仅重试声音',stamp(s),'–',stamp(e),flush=True)
    b['voice'],b['asr']=voice(p,meta,s,e,seg,source,allow)
    dump(seg/'done.json',dict(tag=tag,data=b,checksum=fingerprint(b)))
   blocks[n]=b;reuse.append(n)
  else:todo.append((n,s,e,seg))
 for n,s,e,seg in todo:
  if limit is not None and len(built)>=limit:break
  print('处理',stamp(s),'–',stamp(e),flush=True);seg.mkdir(exist_ok=True);work=inside(seg/uuid.uuid4().hex);work.mkdir()
  try:
   b=sample(p,meta,s,e,work);b['ocr_status']='未启用';ok=0
   for f in b['frames']:
    if mode!='off':
     try:f['words']=ocr(load(work/f[mode]));ok+=1
     except Exception:f['ocr_error']='待核'
    for key in ('full','band'):f[key]=work.name+'/'+f[key]
   if mode!='off':b['ocr_status']=f'{mode} {ok}/{len(b["frames"])}，低于 0.85 待核'
   b['voice'],b['asr']=voice(p,meta,s,e,work,source,allow);dump(seg/'done.json',dict(tag=tag,data=b,checksum=fingerprint(b)));blocks[n]=b;built.append(n)
  except (Stop,OSError,ValueError,cv.error) as ex:errs[n]=str(ex) if isinstance(ex,Stop) else type(ex).__name__
  dump(d/'progress.json',dict(done=sorted(blocks),errors=errs,reused=reuse));report(d,meta,subs,dict(sorted(blocks.items())),mode)
 data=report(d,meta,subs,dict(sorted(blocks.items())),mode);return d,data,built,reuse,errs

def main():
 ap=argparse.ArgumentParser(description=__doc__)
 ap.add_argument('material', help='authorized local video file')
 ap.add_argument('--ocr',choices=['full','band','off'],default='band')
 ap.add_argument('--no-asr',action='store_true')
 args=ap.parse_args()
 if not media_ok(args.material):raise Stop('仅接受本地视频')
 p=Path(args.material)
 d,data,new,kept,errors=run(p,args.ocr,not args.no_asr);print('证据',d.name,'完成',new,'复用',kept,'失败',errors)
 if data['missing_segments']:raise Stop('部分分析，缺段 '+str(data['missing_segments']))
if __name__=='__main__':
 if hasattr(sys.stdout,'reconfigure'):sys.stdout.reconfigure(encoding='utf-8')
 try:main()
 except Stop as e:print(e);sys.exit(2)
