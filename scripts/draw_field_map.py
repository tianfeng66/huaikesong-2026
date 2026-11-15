from PIL import Image, ImageDraw, ImageFont
import sys
F="/System/Library/Fonts/STHeiti Medium.ttc"
def f(s): return ImageFont.truetype(F,s)
W,H=1500,1000; k=2.6            # px per cm
ox=W//2-30; ly=300              # x of P5 ; y of tape line
im=Image.new("RGB",(W,H),"white"); d=ImageDraw.Draw(im)
X=lambda r: ox+r*k; Y=lambda dist: ly+dist*k
d.text((40,24),"场地实测尺寸图（俯视，机器人始终面朝墙）",font=f(34),fill="#1a1a1a")
d.text((40,70),"实线数字 = 11-16 卷尺实测；灰色小字 = 轮子里程计推算，仅供对照；桌子宽度为示意",font=f(20),fill="#5c6470")
# wall
d.rectangle([40,120,W-40,134],fill="#9aa1ab"); d.text((W-110,96),"墙",font=f(22),fill="#5c6470")
# tables: front edge 34 cm behind line
ty=Y(-34)
for x0,x1,name in [(-215,-70,"绿区桌（放置）"),(-60,70,"中间桌（灯架）"),(85,235,"红区桌（沙包）")]:
    d.rectangle([X(x0),140,X(x1),ty],fill="#1f5fbf"); d.text((X(x0)+10,150),name,font=f(22),fill="white")
# tape line: green left, red right (aligned)
d.line([X(-215),ly,X(-20),ly],fill="#2e7d32",width=7); d.line([X(20),ly,X(235),ly],fill="#d32f2f",width=7)
d.text((X(-215),ly+8),"绿线",font=f(20),fill="#2e7d32"); d.text((X(205),ly+8),"红线",font=f(20),fill="#d32f2f")
d.text((X(-20)-150,ly-30),"两条线对齐",font=f(18),fill="#5c6470")
# 34 cm dim
x=X(245); d.line([x,ty,x,ly],fill="#1a1a1a",width=3)
for yy in (ty,ly): d.line([x-10,yy,x+10,yy],fill="#1a1a1a",width=3)
d.text((x-64,(ty+ly)/2-16),"34",font=f(30),fill="#1a1a1a"); d.text((x-150,(ty+ly)/2+18),"桌布到线 cm",font=f(17),fill="#5c6470")
# yellow box around P5 (schematic)
d.rectangle([X(-45),Y(55),X(45),Y(135)],outline="#f9a825",width=6)
# measured points
pts=[("P0","起点（绿区远位）",-133,93,"#2e7d32"),("P5","黄区（停 10–15 秒）",0,94,"#c98a00"),("P4","红区远位",150,103,"#d32f2f")]
for n,name,r,dist,c in pts:
    x,y=X(r),Y(dist)
    d.line([x,ly,x,y],fill=c,width=3)
    d.ellipse([x-22,y-22,x+22,y+22],fill=c); d.text((x-15,y-13),n,font=f(22),fill="white")
    d.text((x+12,(ly+y)/2-22),f"{dist} cm",font=f(34),fill="#1a1a1a")
    d.text((x-70,y+30),name,font=f(22),fill="#1a1a1a")
# odometry-derived points (relative to P5 at 94)
for n,name,r,fw in [("P1","抬手极限位",-133,38),("P2","绿区工作位",-133,66),("P3","红区工作位",151,38)]:
    x,y=X(r),Y(94-fw)
    d.ellipse([x-16,y-16,x+16,y+16],outline="#8a919b",width=3); d.text((x-12,y-11),n,font=f(18),fill="#5c6470")
    d.text((x-150,y-11),f"{name} ≈{94-fw}",font=f(17),fill="#8a919b")
# lateral dims (odometry)
yb=Y(175)
for a,b,t in [(-133,0,"横向 ≈133 cm（里程计）"),(0,150,"横向 ≈150 cm（里程计）")]:
    d.line([X(a),yb,X(b),yb],fill="#8a919b",width=2)
    for xx in (X(a),X(b)): d.line([xx,yb-8,xx,yb+8],fill="#8a919b",width=2)
    d.text(((X(a)+X(b))/2-110,yb+8),t,font=f(18),fill="#5c6470")
d.text((40,H-70),"对照：P4 比 P5 远 9 cm，里程计记的是 10 cm，吻合。P0 实测比 P5 近 1 cm，里程计记的是近 12 cm，差 11 cm。",font=f(20),fill="#1a1a1a")
d.text((40,H-40),"距离从哪个部位量到线（车头 / 轮轴 / 车体中心）尚未注明。",font=f(20),fill="#5c6470")
im.save(sys.argv[1])
