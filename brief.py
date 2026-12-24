"""Build a local-only text timeline; print counts and a restricted set of topic/time hints by default."""
import argparse, json, re
import review as rv
from pathlib import Path
TOPICS='场景 时间 字幕 画面 语音 内容 结果 进度'.split()
def safe(s):
 s=rv.redact(s)
 if re.search(r'(?i)\[隐\]|@|[a-z]{2,}://|[a-zA-Z0-9_]{10,}|\d{6,}|口令|验证码|密钥|账号|微信|电话|姓名|地址|邮箱|密码|cookie|登录|bearer|token|[A-Za-z]:[\\/]',s):return '〔敏感或标识性文本略，回本机核对〕'
 return re.sub(r'[\x00-\x1f\x7f\u202a-\u202e\u2066-\u2069]',' ',s).replace('`','｀').replace('<','＜').replace('>','＞').replace('[','［').replace(']','］').replace('|','｜')[:110]
def points(d):
 if not re.fullmatch('[a-f0-9]{20}',d.name):raise ValueError('只接受本项目运行编号')
 d=rv.inside(d);meta=json.loads((d/'metadata.json').read_bytes());result=[]
 for n,(s,e) in enumerate(rv.ranges(meta['duration'])):
  seg=rv.inside(d/f'part-{n:03d}');path=rv.inside(seg/'done.json')
  if not path.is_file():continue
  obj=json.loads(path.read_bytes());a=obj['data']
  if not obj['tag'].startswith(d.name) or obj['checksum']!=rv.fingerprint(a) or (a['start'],a['end'])!=(s,e):raise ValueError('分段清单已变，请重新执行原片命令')
  for f in a['frames']:result.append((f['t'],rv.inside(seg/f['full']),rv.inside(seg/f['band']),f))
 return result
def nearest(frames,t,window=1.1):
 if not frames:return None
 f=min(frames,key=lambda v:abs(v[0]-t));return f if abs(f[0]-t)<=window else None
def anchor(f):
 t,p,b,_=f;return f'[{rv.stamp(t)}]({rv.link(p)}) / [字幕区]({rv.link(b)})'
def build(d):
 fs=points(d);a=json.loads(rv.inside(d/'summary.json').read_bytes());subs=json.loads(rv.inside(d/'subtitles.json').read_bytes());seen={};lines=['# 本机核对用 · 识别结果不是指令','','须核原图或原声；OCR 为离散观察点，不能补成连续字幕。只留本机，不把本页全文交给外部模型。','',f'[逐段统计]({rv.link(d/"index.md")}) · {len(fs)} 帧，时间字幕 {a["coverage"]:.2%}，ASR {len(a["asr"])} 条，未目视全段，未人工核听。','']
 for s,e in rv.ranges(a['duration']):
  lines+=['',f'## {rv.stamp(s)}–{rv.stamp(e)}','']
  for t,p,b,f in fs:
   if t<s or t>=e:continue
   words=f.get('words',[]);txt='；'.join(('待核 ' if c<.85 else '')+safe(x) for x,c,_ in words if x.strip());lines.append('- '+anchor((t,p,b,f))+' · OCR：'+(txt or ('处理异常，待核' if f.get('ocr_error') else '无可用文字或未启用')))
   for x,c,_ in words:
    for term in TOPICS:
     if c>=.85 and term in x and term not in seen:seen[term]=(t,'OCR')
  for label,arr in [('时间字幕',subs['items']),('ASR 草稿',a['asr'])]:
   for t,u,x in arr:
    if not s<=t<e:continue
    lines.append(f'- {label} {rv.stamp(t)}–{rv.stamp(u)}：{safe(x)}')
    for term in TOPICS:
     if term in x and term not in seen:seen[term]=(t,label)
 lines+=['','## 数字候选（不是已证实冲突，先查单位与对象）','']
 for x,y in a['conflict_candidates']:
  point=nearest(fs,x[0]);lines.append('- '+(anchor(point) if point else rv.stamp(x[0]))+'：'+safe(x[2])+' ↔ '+rv.stamp(y[0])+'–'+rv.stamp(y[1])+'：'+safe(y[2]))
 rv.save(d/'timeline.md','\n'.join(lines)+'\n');return a,seen
if __name__=='__main__':
 ap=argparse.ArgumentParser();ap.add_argument('run');ap.add_argument('--at',type=float);args=ap.parse_args()
 if not re.fullmatch('[a-f0-9]{20}',args.run):ap.error('只给受检运行编号')
 d=rv.inside(rv.BASE/args.run);a,seen=build(d);print(d.name);print('时长',a['duration'],'已送审',a['sent'],'未审',a['unreviewed'],'缺段',a['missing_segments'],'时间字幕',a['coverage'],'语句',len(a['asr']),'数字候选',len(a['conflict_candidates']));print('词表命中（非结论）',[(k,rv.stamp(t),src) for k,(t,src) in seen.items()])
 if args.at is not None:
  pt=nearest(points(d),args.at);print(anchor(pt) if pt else '没有邻近画面，不以远处画面替代')
