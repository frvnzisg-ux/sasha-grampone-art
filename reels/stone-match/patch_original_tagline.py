import numpy as np, cv2, subprocess, sys
from PIL import Image, ImageDraw, ImageFont
V='/root/.claude/uploads/e84116e0-f7df-5ca6-ab08-c5a0ddd18148/017fda70-8tpfM_GBICXD2VfO93NDAQ.mp4'
OUT='/home/user/sasha-grampone-art/reels/stone-match/out/grampone_stone_match_send_us.mp4'
F='/home/user/sasha-grampone-art/reels/stone-match/assets/fonts/ReenieBeanie.ttf'
LINES=["send us your cabinets","and we will","find the stone."]
SIZE,TOP,PITCH,CX=68,1380,64,799
INK=np.array([50,42,35],np.float32)
RECT=(530,1372,1078,1578)          # old tagline area (paper only in frame 388)
T0,T1=420,459                      # original write-in frames
ft=ImageFont.truetype(F,SIZE)
masks=[]
for i,s in enumerate(LINES):
    l,t,r,b=ft.getbbox(s); im=Image.new('L',(r-l+8,b-t+8),0); ImageDraw.Draw(im).text((4-l,4-t),s,font=ft,fill=255)
    m=np.asarray(im,np.float32)/255; masks.append((m,int(CX-m.shape[1]/2),TOP+i*PITCH))
tot=sum(len(s) for s in LINES)
p=subprocess.run(['ffmpeg','-v','error','-i',V,'-f','rawvideo','-pix_fmt','rgb24','-'],capture_output=True)
fr=np.frombuffer(p.stdout,np.uint8).reshape(-1,1920,1080,3).copy()
x0,y0,x1,y1=RECT; paper=fr[388,y0:y1,x0:x1].copy()
def draw(img,k):
    img[y0:y1,x0:x1]=paper
    done=0
    for (m,x,y),s in zip(masks,LINES):
        w=np.clip((k*tot-done)/len(s),0,1); done+=len(s)
        if w<=0: continue
        edge=w*(m.shape[1]+30)-15; ramp=np.clip((edge-np.arange(m.shape[1]))/14,0,1)
        a=(m*ramp[None])[...,None]
        reg=img[y:y+m.shape[0],x:x+m.shape[1]].astype(np.float32)
        img[y:y+m.shape[0],x:x+m.shape[1]]=(reg*(1-a)+INK*a).astype(np.uint8)
for f in range(T0-4,len(fr)):
    draw(fr[f],np.clip((f-T0)/(T1-T0),0,1))
if len(sys.argv)>1:
    cv2.imwrite('patch_still.png',fr[520][...,::-1]); cv2.imwrite('patch_mid.png',fr[440][1300:1700,480:1080][...,::-1]); sys.exit()
enc=subprocess.Popen(['ffmpeg','-v','error','-y','-f','rawvideo','-pix_fmt','rgb24','-s','1080x1920','-r','30','-i','-','-c:v','libx264','-preset','slow','-crf','14','-pix_fmt','yuv420p','-movflags','+faststart',OUT],stdin=subprocess.PIPE)
enc.stdin.write(fr.tobytes()); enc.stdin.close(); enc.wait(); print('wrote',OUT)
