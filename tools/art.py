"""Bake static optical layers at 2x. Runtime needs neither Pillow nor numpy for these."""
from pathlib import Path
import numpy as np
from PIL import Image, ImageDraw

BASE = Path(__file__).resolve().parents[1] / 'ui' / 'art'
BASE.mkdir(exist_ok=True, parents=True)
paths = {
    'home':'M3 11 12 3 21 11V20H15V14H9V20H3Z',
    'heroes':'M12 2 21 6 20 14Q19 18 12 22Q5 18 4 14L3 6Z M8 9 12 15 16 9',
    'history':'M3 11A9 9 0 1 1 5 18 M3 5V11H9 M12 7V12L16 15',
    'settings':'M10 3H14L15 5 18 6 20 6 22 10 20 12 20 14 21 16 19 19 16 19 14 21H10L8 19 5 19 3 16 4 14 4 11 2 9 4 6 7 6 9 5Z M15.5 12A3.5 3.5 0 1 1 8.5 12A3.5 3.5 0 1 1 15.5 12',
    'logs':'M5 3H19V21H5Z M9 8H15 M9 12H15 M9 16H13',
    'close':'M6 6 18 18M6 18 18 6','minus':'M5 12H19','plus':'M5 12H19M12 5V19',
    'search':'M17 10A7 7 0 1 1 3 10A7 7 0 1 1 17 10 M15 15 21 21',
    'back':'M11 5 4 12 11 19 M4 12H20','next':'M9 5 16 12 9 19','up':'M5 15 12 8 19 15','down':'M5 9 12 16 19 9',
    'refresh':'M20 10A8.5 8.5 0 1 0 20 15M20 4V10H14',
    'trash':'M3 6H21 M6 6 7 21H17L18 6 M9 6V3H15V6 M10 10V17 M14 10V17',
    'check':'M4 12 10 18 20 6','grip':'M9 6h.2M15 6h.2M9 12h.2M15 12h.2M9 18h.2M15 18h.2',
    'play':'M7 4 20 12 7 20Z','stop':'M5 5H19V19H5Z','window':'M3 4H21V20H3Z M12 12H18V17H12Z',
    'copy':'M8 8H20V21H8Z M4 16V3H15','shield':'M12 2 21 6 20 14Q19 18 12 22Q5 18 4 14L3 6Z M8 11 11 14 16 9',
    'info':'M21 12A9 9 0 1 1 3 12A9 9 0 1 1 21 12 M12 11V17 M12 7V7.5',
    'arrow':'M5 12H19 M12 5 19 12 12 19', 'clock':'M21 12A9 9 0 1 1 3 12A9 9 0 1 1 21 12 M12 6V12L16 14',
    'eye':'M2 12Q12 -2 22 12Q12 26 2 12Z M15 12A3 3 0 1 1 9 12A3 3 0 1 1 15 12',
    'warning':'M12 3 22 20H2Z M12 9V13 M12 16V16.3','more':'M5 12h.2M12 12h.2M19 12h.2',
    'moon':'M20 15A9 9 0 0 1 9 3A9.2 9.2 0 1 0 20 15Z','sun':'M17 12A5 5 0 1 1 7 12A5 5 0 1 1 17 12 M12 2V4M12 20V22M2 12H4M20 12H22M5 5 6 6M18 18 19 19M5 19 6 18M18 6 19 5',
    'filter':'M3 6H21M6 12H18M10 18H14','maximize':'M5 5H19V19H5Z',
    'connect':'M2 9Q12 0 22 9 M6 13Q12 7 18 13 M9 16Q12 13 15 16 M12 20h.1',
    'user':'M16 8A4 4 0 1 1 8 8A4 4 0 1 1 16 8 M4 21Q4 15 12 15T20 21',
    'exit':'M11 4H4V20H11 M10 12H21 M16 7 21 12 16 17'
}
paths['chevron']=paths['next']
for name,d in paths.items():
    (BASE/f'{name}.svg').write_text(f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 24" width="24" height="24"><path d="{d}" stroke="#fff" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round" fill="none"/></svg>')

def emblem():
    n=768
    canvas=Image.new('RGBA',(n,n))
    dr=ImageDraw.Draw(canvas)
    for k in range(3):
        t=np.linspace(.12,2.4,160)
        r=np.linspace(.44,.26,160)
        a=t+k*2*np.pi/3-.6
        point=lambda a,r: list(zip(n*(.5+r*np.cos(a)),n*(.50+r*np.sin(a))))
        dr.polygon(point(a,r)+point(a[::-1]-.45,(r-.136)[::-1]),[(94,234,227),(149,190,255),(59,169,255)][k])
    canvas.resize((180,180),Image.Resampling.LANCZOS).save(BASE/'brand.png')
    app=Image.new('RGBA',(n,n)); ImageDraw.Draw(app).rounded_rectangle((20,20,n-20,n-20),160,fill='#0c1d37')
    app.alpha_composite(canvas)
    app.save(BASE/'app.ico',sizes=[(s,s) for s in (16,24,32,48,64,128,256)])
emblem()

def draw(light):
    w,h=1920,840
    y,x=np.mgrid[0:h,0:w].astype('f')
    x=x/w; y=y/h
    bg=np.array([227,243,253] if light else [14,34,58],dtype='f')
    blue=np.array([105,190,220] if light else [27,92,133],dtype='f')
    glow=np.exp(-((x-.86)*3.6)**2-((y-.24)*1.6)**2)
    col=bg+(blue-bg)*glow[...,None]
    # Cross-section of a twisted toroidal glass band. Reflections are baked in linear layers.
    X=(x-.776)*2.32; Y=y-.486
    for i,(rot,wid,aspect,offset) in enumerate([(-.72,.107,.69,-.105),(-.64,.115,.60,.10),(-.81,.096,.45,.019)]):
        u=X*np.cos(rot)+Y*np.sin(rot); v=(-X*np.sin(rot)+Y*np.cos(rot)+offset)/aspect
        a=np.arctan2(v,u); d=np.sqrt(u*u+v*v)
        half=wid*(.74+.29*np.sin(2*a+1+i))
        f=(d-.496-.045*np.sin(2*a+i*.65))/half
        edge=np.abs(f)
        s=np.arcsin(np.clip(f,-1,1))+.48*np.sin(a*2+i)
        reflection=np.maximum(0,np.sin(3.7*s+2*a+i))**5
        shine=np.maximum(0,np.cos(1.1*s-a*2+.6*i))**10
        mix=.5+.5*np.cos(1.75*s+2*a-i)
        tint=np.array([63,125,243])*(1-mix[...,None])+np.array([66,233,213])*mix[...,None]
        tex=tint*(.25+.5*reflection+.42*shine)[...,None]+(80*shine+16*reflection)[...,None]
        tex+=((110+92*mix)*np.exp(-np.abs(edge-.96)*66)+26*edge**8*(edge<1))[...,None]
        tex+=(18*(.5+.5*np.cos(110*f))**10*shine)[...,None]
        if light: tex=tex*.9+46
        alpha=np.clip((1-edge)*80,0,1)*(.64+.26*reflection+.1*edge)
        col=col+(tex-col)*alpha[...,None]
    noise=np.random.default_rng(320).normal(0,1.2,(h,w,1))
    out=Image.fromarray(np.uint8(np.clip(col+noise,0,255)))
    out.save(BASE/('polar.webp' if light else 'abyss.webp'),quality=94)
draw(False); draw(True)
