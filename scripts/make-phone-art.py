#!/usr/bin/env python3
# SPDX-License-Identifier: MIT
# Copyright (c) 2026 The Leptron contributors
"""Draw lib/leptron/phone.png, the phone on generated Steam covers.

    make-phone-art.py LEPTON.png LEPTRON.png LEPTRONATOR.png OUTPUT.png

The logos are 256 x 256 renderings (rsvg-convert) of the projects' own icons.
The phone's screen is a sheet, pulled up to where the app's icon will be.
Needs pycairo, NumPy, Pillow and Pango. Only maintainers run this: Leptron
ships the picture. lib/leptron/artwork_phone.py has the same U, V, PULL,
SCALE and CORNER to place the app's icon; keep them in step.
"""
import math
import random
import sys

import cairo
import gi
import numpy as np
from PIL import Image, ImageFilter

gi.require_version("Pango", "1.0")
gi.require_version("PangoCairo", "1.0")
from gi.repository import Pango, PangoCairo  # noqa: E402

# The sheet: CENTRE and HALF size of the part under the icon, how far it moves
# (GO), how much it GROWs towards the viewer, and the slope around it.
PULL = dict(at=(162, 315), half=52, go=(-77, -38), grow=.45, power=1.85, reach=162)
SCALE, CORNER, SIZE = 1.22, (244, 24), (720, 610)
W,H,R=300,620,46
U,V=(.955,.235),(-.262,.965)      # the phone's own right and down, on the picture
D=(25,8)                          # towards its back
LINES=True                        # the grid on the screen; make-hero-art.py draws its own
def surf(w,h): return cairo.ImageSurface(cairo.FORMAT_ARGB32,int(w),int(h))
def rr(c,x,y,w,h,r):
    c.new_sub_path()
    for cx,cy,a in ((x+w-r,y+r,-90),(x+w-r,y+h-r,0),(x+r,y+h-r,90),(x+r,y+r,180)):
        c.arc(cx,cy,r,math.radians(a),math.radians(a+90))
    c.close_path()
def hexc(s): return tuple(int(s[i:i+2],16)/255 for i in (1,3,5))
def lin(x0,y0,x1,y1,*stops):
    g=cairo.LinearGradient(x0,y0,x1,y1)
    for o,col,*a in stops: g.add_color_stop_rgba(o,*hexc(col),a[0] if a else 1)
    return g
def blur(s,r):
    im=Image.frombuffer("RGBA",(s.get_width(),s.get_height()),bytes(s.get_data()),"raw","RGBA",s.get_stride(),1)
    im=im.filter(ImageFilter.GaussianBlur(r))
    return cairo.ImageSurface.create_for_data(bytearray(im.tobytes()),cairo.FORMAT_ARGB32,*im.size)
def image(c,s,x,y,w,h):
    c.save(); c.translate(x,y); c.scale(w/s.get_width(),h/s.get_height()); c.set_source_surface(s,0,0)
    c.get_source().set_filter(cairo.FILTER_BEST); c.paint(); c.restore()
def png(p): return cairo.ImageSurface.create_from_png(p)
# ---- small app icons, 50 x 50
def tile(c,a,b): rr(c,0,0,50,50,12); c.set_source(lin(0,0,0,50,(0,a),(1,b))); c.fill(); c.set_source_rgb(1,1,1); c.set_line_width(3.2); c.set_line_cap(1); c.set_line_join(1)
def circ(c,x,y,r): c.new_sub_path(); c.arc(x,y,r,0,7)
def poly(c,*p):
    c.move_to(*p[0]); [c.line_to(*q) for q in p[1:]]
def music(c): tile(c,"#ff5f8f","#d81b60"); circ(c,17,35,5); circ(c,33,31,5); c.fill(); poly(c,(21,35),(21,15),(37,11),(37,31)); c.stroke(); poly(c,(21,19),(37,15)); c.stroke()
def gallery(c):
    tile(c,"#5ec8ff","#2979ff"); rr(c,10,12,30,26,4); c.stroke(); circ(c,19,20,2.8); c.fill(); poly(c,(13,35),(22,26),(27,31),(32,24),(38,35)); c.close_path(); c.fill()
def camera(c): tile(c,"#78909c","#37474f"); rr(c,9,16,32,22,5); c.fill(); rr(c,19,11,12,8,2); c.fill(); c.set_source_rgb(*hexc("#37474f")); circ(c,25,27,7); c.fill(); c.set_source_rgb(*hexc("#80d8ff")); circ(c,25,27,4); c.fill()
def mail(c): tile(c,"#ff8a65","#e64a19"); rr(c,9,14,32,23,3); c.stroke(); poly(c,(10,16),(25,28),(40,16)); c.stroke()
def chat(c): tile(c,"#69e08a","#1faa4b"); rr(c,9,12,32,21,9); c.fill(); poly(c,(15,30),(14,40),(26,32)); c.fill(); c.set_source_rgb(*hexc("#1faa4b")); [(circ(c,x,22.5,2),c.fill()) for x in (18,25,32)]
def clock(c): tile(c,"#3b4252","#151a26"); circ(c,25,25,14); c.fill(); c.set_source_rgb(*hexc("#151a26")); poly(c,(25,16),(25,25),(32,29)); c.stroke()
def weather(c): tile(c,"#4fc3f7","#0277bd"); c.set_source_rgb(*hexc("#ffd54f")); circ(c,31,19,7); c.fill(); c.set_source_rgb(1,1,1); circ(c,19,30,7); circ(c,28,27,8); c.fill(); rr(c,13,28,26,9,4.5); c.fill()
def maps(c): tile(c,"#aed581","#558b2f"); c.arc(25,21,9,math.radians(150),math.radians(390)); c.line_to(25,40); c.close_path(); c.fill(); c.set_source_rgb(*hexc("#558b2f")); circ(c,25,21,3.6); c.fill()
def calendar(c): tile(c,"#ffffff","#e3e7ee"); rr(c,10,11,30,29,4); c.set_source_rgb(*hexc("#e53935")); c.fill(); c.rectangle(12.5,19,25,18.5); c.set_source_rgb(1,1,1); c.fill(); c.set_source_rgb(*hexc("#455a64")); [(c.rectangle(16+7*i,22.5+7*j,4,4),c.fill()) for i in range(3) for j in range(2)]
def video(c): tile(c,"#b388ff","#651fff"); poly(c,(19,14),(37,25),(19,36)); c.close_path(); c.fill_preserve(); c.stroke()
def phonecall(c): tile(c,"#4dd0a0","#00897b"); c.set_line_width(6.5); c.arc_negative(37,13,24,math.radians(170),math.radians(100)); c.stroke(); c.set_line_width(9); poly(c,(14,16),(15,20)); c.stroke(); poly(c,(31,36),(34,36.6)); c.stroke()
def notes(c): tile(c,"#ffe082","#ffb300"); c.set_source_rgb(*hexc("#6d4c00")); [(poly(c,(13,16+8*i),(37 if i<2 else 28,16+8*i)),c.stroke()) for i in range(3)]
def game(c): tile(c,"#7986cb","#303f9f"); rr(c,8,16,34,19,9.5); c.fill(); c.set_source_rgb(*hexc("#303f9f")); poly(c,(17,21.5),(17,29.5)); c.stroke(); poly(c,(13,25.5),(21,25.5)); c.stroke(); circ(c,31,28,2.2); circ(c,35.5,23,2.2); c.fill()
def files(c): tile(c,"#90a4ae","#546e7a"); poly(c,(10,14),(21,14),(24,18),(40,18),(40,37),(10,37)); c.close_path(); c.fill()
def logo(path,a,b,pad=4):
    s=png(path)
    def f(c): tile(c,a,b); image(c,s,pad,pad,50-2*pad,50-2*pad)
    return f
LE=logo(sys.argv[1],"#f4fffa","#bfeedd",3); LO=logo(sys.argv[2],"#22345c","#0a1530",3); LT=logo(sys.argv[3],"#ffe9d9","#ffb38a",3)
GRID=[[LE,music,LO,gallery],[camera,LT,weather,chat],[maps,game,video,mail],[],[],[gallery,mail,LE,camera],[clock,chat,notes,files]]
def grid(c,ax,ay,half):
    c.save(); c.rectangle(0,0,W,H); rr(c,ax-half,ay-half,2*half,2*half,half*.45); c.set_fill_rule(cairo.FILL_RULE_EVEN_ODD); c.clip()
    c.set_line_width(1.1); c.set_source(lin(0,215,0,300,(0,"#99ffff",0),(1,"#99ffff",.34)))
    for i in range(-20,40):
        poly(c,(ax+15*i+7.5,200),(ax+15*i+7.5,H)); c.stroke(); poly(c,(0,ay+15*i+7.5),(W,ay+15*i+7.5)); c.stroke()
    c.restore()
def phone(k, U=U, V=V, D=D):
    """The phone (no app icon) at K pixels a unit, and where its corner is."""
    ox,oy=H*.262+30,30
    s=surf((ox+W*.955+D[0]+50)*k,(oy+W*.235+H*.965+60)*k); c=cairo.Context(s); c.scale(k,k)
    face=cairo.Matrix(*U,*V,ox,oy)
    # soft shadow behind
    sh=surf(s.get_width(),s.get_height()); q=cairo.Context(sh); q.scale(k,k); q.translate(16,14); q.transform(face); rr(q,4,4,W,H,R); q.set_source_rgba(0,0,0,.6); q.fill()
    c.save(); c.identity_matrix(); c.set_source_surface(blur(sh,13*k)); c.paint(); c.restore()
    # brushed aluminium: fine layers along the depth, each its own shade
    random.seed(7); n=int(D[0]*k*1.3); drift=0
    for i in range(n,-1,-1):
        t=i/n; c.save(); c.translate(D[0]*t,D[1]*t); c.transform(face); rr(c,0,0,W,H,R)
        drift=.75*drift+random.gauss(0,.045)
        edge=.20*math.exp(-((t-.06)/.05)**2)-.22*math.exp(-((t-1)/.07)**2)
        m=lambda v:max(0,min(1,v+drift+edge))
        g=cairo.LinearGradient(W,0,W,H)
        for o,v in ((0,.66),(.06,.95),(.13,.70),(.30,.60),(.42,.86),(.52,.66),(.75,.55),(1,.45)): g.add_color_stop_rgb(o,m(v)*.975,m(v)*.985,m(v))
        c.set_source(g); c.fill(); c.restore()
    # side buttons and antenna line, sunk in the metal
    def side(y0,y1,a,b,col,al):
        c.save(); mx=lambda y,t:(face.transform_point(W,y)[0]+D[0]*t,face.transform_point(W,y)[1]+D[1]*t)
        poly(c,mx(y0,a),mx(y1,a),mx(y1,b),mx(y0,b)); c.close_path(); c.set_source_rgba(*hexc(col),al); c.set_line_join(1); c.set_line_width(2); c.fill_preserve(); c.stroke(); c.restore()
    side(70,73,.04,.97,"#6b7178",.75)
    for y0,y1 in ((120,160),(185,235)):
        side(y0-1,y1+2,.30,.76,"#4c5157",.8); side(y0,y1,.32,.68,"#d9dde2",1); side(y0,y1,.32,.36,"#ffffff",.8)
    c.save(); c.transform(face)
    # front: metal rim, black glass, screen
    rr(c,0,0,W,H,R); c.set_source(lin(0,0,W,H,(0,"#ffffff"),(.25,"#aeb4bb"),(.5,"#eef1f4"),(1,"#8b9198"))); c.fill()
    rr(c,3,3,W-6,H-6,R-3); c.set_source_rgb(.02,.025,.035); c.fill()
    rr(c,10,10,W-20,H-20,R-10); c.clip()
    c.set_source(lin(0,0,W*.8,H*.8,(0,"#123a6b"),(.35,"#0e6f7c"),(.7,"#1b2a5c"),(1,"#0a1024"))); c.paint()
    for x,y,r,col,a in ((40,60,190,"#2ee6c0",.45),(280,260,210,"#3b7bff",.5)):
        g=cairo.RadialGradient(x,y,0,x,y,r); g.add_color_stop_rgba(0,*hexc(col),a); g.add_color_stop_rgba(1,*hexc(col),0); c.set_source(g); c.paint()
    c.set_source_rgb(1,1,1); lay=PangoCairo.create_layout(c); lay.set_font_description(Pango.FontDescription("Sans Bold 9")); lay.set_text("12:25",-1); c.move_to(28,17); PangoCairo.show_layout(c,lay)
    rr(c,246,20,20,10,3); c.set_line_width(1.4); c.stroke(); rr(c,248.2,22.2,13,5.6,1.5); c.fill(); c.rectangle(267,23,1.8,4); c.fill()
    for i in range(4): c.rectangle(226+4*i,28-2.4*i,2.6,2+2.4*i)
    c.fill(); rr(c,W/2-30,16,60,16,8); c.set_source_rgb(0,0,0); c.fill()
    # a faint grid shows the pull; none under the icon
    if LINES: grid(c,*PULL["at"],PULL["half"])
    for j,row in enumerate(GRID):
        for i,f in enumerate(row): c.save(); c.translate(26+66*i,50+72*j); rr(c,1,3,50,50,12); c.set_source_rgba(0,0,0,.28); c.fill(); f(c); c.restore()
    poly(c,(120,0),(215,0),(40,H),(-90,H)); c.close_path(); c.set_source(lin(0,0,0,H*.75,(0,"#ffffff",.17),(1,"#ffffff",0))); c.fill()
    c.restore(); return s,(ox,oy)
G0=10  # the glass starts here
def flat(k):
    """The screen seen straight on, K pixels a unit."""
    s,_=phone(k,(1,0),(0,1),(1,0))
    a=np.ndarray((s.get_height(),s.get_width(),4),np.uint8,bytes(s.get_data()),strides=(s.get_stride(),s.get_width() and 4,1))
    ox,oy=int((H*.262+30)*k),int(30*k); return a[oy:oy+H*k,ox:ox+W*k,2::-1].astype(np.float32)/255
def rbox(x,y,cx,cy,h,r):
    qx,qy=np.abs(x-cx)-h+r,np.abs(y-cy)-h+r; return np.hypot(np.maximum(qx,0),np.maximum(qy,0))+np.minimum(np.maximum(qx,qy),0)-r
def sheet(*a,at,**p):
    """The whole screen, then its most stretched part again in finer steps."""
    out,z=part(*a,at=at,box=(G0,W-G0,G0,460),dens=6,**p)
    fine,zf=part(*a,at=at,box=(at[0]-85,min(W-G0,at[0]+105),at[1]-85,at[1]+115),dens=19,**p)
    use=zf>=z-.02; out[use]=fine[use]; return out
def part(tex,k,w,h,x0,y0,sc,at,half,go,grow,power,reach,box,dens,gloss=.6):
    """RGBA picture (W x H) of the screen; and where the icon goes."""
    gx,gy=(v.astype(np.float32) for v in np.meshgrid(np.arange(box[0],box[1],1/dens),np.arange(box[2],box[3],1/dens)))
    d=np.maximum(rbox(gx,gy,*at,half,half*.45),0); e=np.maximum(-rbox_rect(gx,gy),0)
    s=d/(d+np.minimum(e,np.maximum(reach-d,0))+1e-6); z=np.clip(1-s,0,1); z=z**power*(1-.0*z)
    dy,dx=np.gradient(z,1/dens); 
    px,py=at[0]+(gx-at[0])*(1+grow*z),at[1]+(gy-at[1])*(1+grow*z)
    X=(x0+sc*(px*U[0]+py*V[0]+go[0]*z)); Y=(y0+sc*(px*U[1]+py*V[1]+go[1]*z))
    c=tex[np.minimum((gy*k).astype(int),tex.shape[0]-1),np.minimum((gx*k).astype(int),tex.shape[1]-1)]
    depth=62; nx,ny=-dx*depth,-dy*depth; n=np.sqrt(nx*nx+ny*ny+1); nx,ny,nz=nx/n,ny/n,1/n
    L=np.array((-.50,-.55,.67)); lam=nx*L[0]+ny*L[1]+nz*L[2]; light=.58+.42*np.clip(lam/L[2],0,1.45)
    hx,hy,hz=.42,.30,.86; spec=np.clip(nx*hx+ny*hy+nz*hz,0,1)**14*.30*gloss*np.clip((1-nz)*5,0,1)
    hx,hy,hz=-.35,-.5,.79; spec+=np.clip(nx*hx+ny*hy+nz*hz,0,1)**22*.6*gloss*np.clip((1-nz)*5,0,1)
    c=c*light[...,None]+spec[...,None]*np.array((.85,1,1)); c=np.clip(c,0,1)
    ok=rbox_rect(gx,gy)<0; o=np.argsort(z[ok],kind="stable"); xi=np.round(X[ok][o]).astype(int); yi=np.round(Y[ok][o]).astype(int); c=c[ok][o]
    inside=(xi>=0)&(xi<w)&(yi>=0)&(yi<h); out=np.zeros((h,w,4),np.float32); out[yi[inside],xi[inside],:3]=c[inside]; out[yi[inside],xi[inside],3]=1
    zm=np.full((h,w),-1,np.float32); zm[yi[inside],xi[inside]]=z[ok][o][inside]; return out,zm
def rbox_rect(x,y):
    r=36; qx,qy=np.abs(x-W/2)-(W/2-10)+r,np.abs(y-H/2)-(H/2-10)+r; return np.hypot(np.maximum(qx,0),np.maximum(qy,0))+np.minimum(np.maximum(qx,qy),0)-r
def tosurf(a):
    b=(np.dstack([a[...,2]*a[...,3],a[...,1]*a[...,3],a[...,0]*a[...,3],a[...,3]])*255+.5).astype(np.uint8)
    return cairo.ImageSurface.create_for_data(bytearray(b.tobytes()),cairo.FORMAT_ARGB32,a.shape[1],a.shape[0])

def picture():
    """The phone as phone.png has it."""
    k, q, (w, h), (cx, cy) = SCALE, 3, SIZE, CORNER
    out = surf(w, h)
    c = cairo.Context(out)
    body, (ox, oy) = phone(k * 2)
    image(c, body, cx - ox * k, cy - oy * k, body.get_width() / 2, body.get_height() / 2)
    image(c, tosurf(sheet(flat(4), 4, w * q, h * q, cx * q, cy * q, k * q, **PULL)), 0, 0, w, h)
    return out


if __name__ == "__main__":
    picture().write_to_png(sys.argv[4])
