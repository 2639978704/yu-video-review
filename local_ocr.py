import os, re, json, math
from pathlib import Path
ROOT=Path(__file__).resolve().parent
os.environ['OMP_NUM_THREADS']='2'
import cv2 as cv, numpy as np
cv.setNumThreads(2)
_engine=None
def ocr(im):
 global _engine
 if _engine is None:
  from rapidocr_onnxruntime import RapidOCR
  _engine=RapidOCR(intra_op_num_threads=2,inter_op_num_threads=1,det_use_cuda=False,rec_use_cuda=False,cls_use_cuda=False)
 if im.shape[1]>960: im=cv.resize(im,(960,round(im.shape[0]*960/im.shape[1])),interpolation=cv.INTER_AREA)
 res,_=_engine(im,use_cls=False)
 return [(str(text),round(float(score),3),[round(float(y)/im.shape[0],3) for _,y in box]) for box,text,score in (res or [])]
def load(p):return cv.imdecode(np.fromfile(p,np.uint8),cv.IMREAD_COLOR)
def redact(x):
 x=re.sub(r'(?i)(?:https?://|www\.|[a-z]:[\\/]|[\w.+-]+@|sk-|key[:=]|token[:=]|密码|账号|微信号|抖音号)\S*|\d{7,}|[a-zA-Z0-9_/-]{16,}','[隐]',x)
 return re.sub(r'[\x00-\x1f]',' ',x)
