"""Stellt Walkies Kopf aus dem App-Icon frei (grauer Hintergrund raus).

    python tools/cutout_icon_head.py icons/walkie.png docs/media/walkie-head-sticker.png

Braucht numpy, scipy, Pillow. Der Hintergrund ist leicht bläulich grau, die Figur
neutral schwarz/grau – daran (Blau minus Rot) wird getrennt; Kantenpixel werden
gegen die lokale Hintergrundfarbe entmischt, damit kein grauer Saum bleibt.
Gespeichert wird die Sticker-Fassung mit hellem Rand, damit der schwarze Kopf
auch auf dunklen Seiten (GitHub Dark) steht.
"""
import sys
import numpy as np
from PIL import Image
from scipy import ndimage as nd
src, dst = sys.argv[1:3]
a=np.asarray(Image.open(src).convert('RGBA')).astype(float)
r,b,al=a[...,0],a[...,2],a[...,3]
tint=b-r
lab,_=nd.label((tint>=8)&(al>0))
bg=np.isin(lab,[lab[100,100],lab[960,960],lab[512,60]]) | (al==0)
band=nd.binary_dilation(bg,iterations=4)&~bg
f=np.clip(tint/15.0,0,1)*band
w=(bg&(al>0)).astype(float)
bgc=np.stack([nd.uniform_filter(a[...,i]*w,31)/np.maximum(nd.uniform_filter(w,31),1e-6) for i in range(3)],-1)
alpha=np.where(bg,0,1-f)
rgb=a[...,:3].copy()
m=band&(alpha>0.02)
rgb[m]=np.clip((a[...,:3][m]-f[m,None]*bgc[m])/np.maximum(alpha[m,None],1e-3),0,255)
im=Image.fromarray(np.dstack([rgb,alpha*255]).astype(np.uint8))
# Nur die größte zusammenhängende Figur behalten (keine Inselreste)
lab2,n=nd.label(alpha>0.5); sizes=nd.sum(np.ones_like(alpha),lab2,range(1,n+1))
keep=nd.binary_dilation(lab2==(1+int(np.argmax(sizes))),iterations=3)
arr=np.asarray(im).copy(); arr[~keep,3]=0; im=Image.fromarray(arr)
im=im.crop(im.getbbox())

# Sticker: weicher heller Rand, damit der schwarze Kopf auch auf dunklem Grund steht
from PIL import ImageFilter
R=14
big=Image.new('RGBA',(im.width+2*R,im.height+2*R),(0,0,0,0)); big.paste(im,(R,R))
edge=big.getchannel('A').point(lambda v:255 if v>40 else 0).filter(ImageFilter.MaxFilter(2*R+1)).filter(ImageFilter.GaussianBlur(1.2))
sticker=Image.new('RGBA',big.size,(246,243,236,0)); sticker.putalpha(edge)
sticker.alpha_composite(big)
W=480
sticker=sticker.resize((W,round(sticker.height*W/sticker.width)),Image.LANCZOS)
sticker.save(dst,optimize=True)
