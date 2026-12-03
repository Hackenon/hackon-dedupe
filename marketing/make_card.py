from PIL import Image, ImageDraw, ImageFont, ImageFilter
W,H=1200,627; G=(51,255,102); A=(255,176,0); DIM=(30,150,60)
B="/usr/share/fonts/truetype/liberation2/LiberationMono-Bold.ttf"
R="/usr/share/fonts/truetype/liberation2/LiberationMono-Regular.ttf"
f=lambda p,s: ImageFont.truetype(p,s)
def layer(draw_fn):
    im=Image.new("RGBA",(W,H),(0,0,0,0)); draw_fn(ImageDraw.Draw(im)); return im
def content(d):
    d.text((60,48),"HACKON SYSTEMS",font=f(B,26),fill=G+(255,))
    d.text((60,100),"HackOn Photo & Video DeDupe",font=f(B,52),fill=G+(255,))
    d.text((60,172),"Now it fixes your library, not just finds the problems.",font=f(R,26),fill=A+(255,))
    items=[("SWAP","Better file in. Tracked file to _review. Arr re-registers."),
           ("IDENTIFIED AS","IMDb / TMDb / TVDb / MusicBrainz on every file."),
           ("FIND MATCH","No match? Search the arr and register it."),
           ("NOT CHECKED","Register, remove, or search for a download.")]
    y=252
    for k,v in items:
        d.text((60,y),"> "+k,font=f(B,30),fill=G+(255,))
        d.text((90,y+38),v,font=f(R,22),fill=DIM+(255,))
        y+=78
    d.text((60,H-46),"Free & open source  |  Radarr  Sonarr  Whisparr  Lidarr  Mylar3",font=f(R,20),fill=DIM+(255,))
    d.text((W-60-len("hackonsystems.com")*17,H-50),"hackonsystems.com",font=f(B,28),fill=A+(255,))
    d.rectangle((60,236,W-60,238),fill=DIM+(255,))
bg=Image.new("RGBA",(W,H),(0,0,0,255))
c=layer(content)
glow=c.filter(ImageFilter.GaussianBlur(7)); bg=Image.alpha_composite(bg,glow); bg=Image.alpha_composite(bg,glow)
bg=Image.alpha_composite(bg,c)
sl=Image.new("RGBA",(W,H),(0,0,0,0)); sd=ImageDraw.Draw(sl)
for y in range(0,H,3): sd.line((0,y,W,y),fill=(0,0,0,70))
bg=Image.alpha_composite(bg,sl)
d=ImageDraw.Draw(bg); d.rectangle((14,14,W-15,H-15),outline=DIM+(255,),width=2)
bg.convert("RGB").save("marketing/linkedin-update-card.png")
