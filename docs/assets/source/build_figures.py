from pathlib import Path
import math,json,random,base64,io,csv,os,re
from itertools import groupby
from html import escape
import fitz
from fontTools.ttLib import TTFont
from fontTools import subset
ROOT=Path(__file__).resolve().parents[1];TMP=ROOT/'.build';TMP.mkdir(exist_ok=True)
W,H=2240,1260
P={'bg':'#FBFCFD','ink':'#24384C','muted':'#68798B','edge':'#CAD6DE','white':'#FFFFFF','blue':'#377FA9','cyan':'#258D96','gold':'#B98025','purple':'#84649C','green':'#4C8F74','bluebg':'#EEF5FC','cyanbg':'#EFF9F8','goldbg':'#FFF6E5','purplebg':'#F5F0FA','greenbg':'#F0F7F2','grid':'#E8EDF1'}
D={'bg':'#0B1020','ink':'#ECF0F6','muted':'#A6B3C6','edge':'#36465D','white':'#121B2D','blue':'#83B9F4','cyan':'#61CED0','gold':'#E6B65B','purple':'#BB9AD9','green':'#81C5A5','bluebg':'#14253A','cyanbg':'#102A30','goldbg':'#2B251A','purplebg':'#241E36','greenbg':'#172B28','grid':'#213044'}
# Comic Sans MS for Latin, numerals, and supported math; Song for Han glyphs.
COMIC = Path(os.environ.get('COMIC_FONT_DIR', TMP))
families = {'han': 'Noto Serif CJK SC', 'comic': 'Comic Sans MS'}
font_files={}
for weight,filename in [('regular','Comic.TTF'),('bold','Comicbd.TTF')]:
 font_files['comic_'+weight]=COMIC/filename
comic_chars=set(TTFont(font_files['comic_regular']).getBestCmap())
def split_runs(value):
 return [(kind,''.join(chars)) for kind,chars in groupby(value,lambda ch:'comic' if ord(ch) in comic_chars else 'han')]

for name,f in [('regular','NotoSerifCJK-Regular.ttc'),('bold','NotoSerifCJK-Bold.ttc')]:
 p=TMP/('han_'+name+'.otf')
 font_files['han_'+name]=p
 if not p.exists():TTFont('/usr/share/fonts/opentype/noto/'+f,fontNumber=2).save(p)
F={k:fitz.Font(fontfile=str(v)) for k,v in font_files.items()}
P.update(bg='#FFFCF5',white='#FFFEFC',ink='#263349',muted='#5A687A',edge='#C5BDB0',grid='#E9E0D3',blue='#395FA9',bluebg='#EAF0FE',cyan='#267E85',cyanbg='#E4F5F2',green='#367F65',greenbg='#E6F3E9',purple='#775697',purplebg='#F3EAF9',gold='#9C6516',goldbg='#FFF0CD')
O=[]
def roughen(points,key,amount=2.0,closed=False):
 """Add low-frequency pen drift while preserving endpoints and closed shapes."""
 rng=random.Random(key); out=[]
 pairs=list(zip(points,points[1:]+([points[0]] if closed else [])))
 for (x1,y1),(x2,y2) in pairs:
  out.append([x1,y1]); dx,dy=x2-x1,y2-y1;length=math.hypot(dx,dy)
  if length < 24: continue
  count=max(2,math.ceil(length/45))
  a=rng.uniform(-amount,amount);b=rng.uniform(-amount,amount)
  for j in range(1,count):
   u=j/count; drift=math.sin(math.pi*u)*(a*math.sin(2*math.pi*u)+b)
   out.append([x1+u*dx-dy/length*drift,y1+u*dy+dx/length*drift])
 if not closed: out.append(list(points[-1]))
 return out
def wash(id,x,y,w,h,c,layer='structure'):
 pts=[[x+6,y+3],[x+w-8,y],[x+w+3,y+h*.33],[x+w-2,y+h-4],[x+2,y+h],[x-4,y+h*.54]]
 path(id,roughen(pts,id,3,True),None,c,0,True,layer)
def underline(id,x,y,w,c):
 line(id,roughen([[x,y],[x+w*.45,y+1],[x+w,y-3]],id,1.8),c,4.0)
def path(id,pts,stroke='edge',fill=None,sw=2,closed=False,layer='structure',dash=False):
 O.append(dict(kind='path',id=id,layer=layer,points=pts,stroke=stroke,fill=fill,sw=sw,closed=closed,dash=dash));return O[-1]
def box(id,x,y,w,h,fill='white',stroke='edge',r=18,sw=2,layer='structure'):
 pts=[];rng=random.Random(id)
 for cx,cy,a in [(x+w-r,y+r,-90),(x+w-r,y+h-r,0),(x+r,y+h-r,90),(x+r,y+r,180)]:
  for j in range(7):
   a1=math.radians(a+j*15);pts.append([cx+r*math.cos(a1)+rng.uniform(-1.1,1.1),cy+r*math.sin(a1)+rng.uniform(-1.1,1.1)])
 return path(id,roughen(pts,id,3.5,True),stroke,fill,sw*1.32,True,layer)
def line(id,pts,c='edge',sw=2,dash=False,layer='structure'):return path(id,pts,c,None,sw,False,layer,dash)
def dot(id,x,y,r,c='gold',fill=None,layer='icons'):
 return path(id,[[x+r*math.cos(i*math.pi/12),y+r*math.sin(i*math.pi/12)] for i in range(24)],c,fill,2,True,layer)
def arrow(id,pts,c='ink',sw=5,head=17):
 pp=[list(p) for p in pts];a,b=pp[-2:];dx,dy=b[0]-a[0],b[1]-a[1];l=math.hypot(dx,dy);ux,uy=dx/l,dy/l;head=min(head,l*.65);tip=b[:];base=[b[0]-ux*head,b[1]-uy*head];pp[-1]=base
 norms=[]
 for a,b in zip(pp,pp[1:]):
  dx,dy=b[0]-a[0],b[1]-a[1];l=math.hypot(dx,dy);norms.append([-dy/l,dx/l])
 left=[];right=[]
 for i,p in enumerate(pp):
  if i==0:n=norms[0]
  elif i==len(pp)-1:n=norms[-1]
  else:
   a,b=norms[i-1],norms[i];den=max(.1,1+a[0]*b[0]+a[1]*b[1]);n=[(a[0]+b[0])/den,(a[1]+b[1])/den]
  left.append([p[0]+n[0]*sw/2,p[1]+n[1]*sw/2]);right.append([p[0]-n[0]*sw/2,p[1]-n[1]*sw/2])
 out=path(id,roughen(left+[[base[0]-uy*head*.5,base[1]+ux*head*.5],tip,[base[0]+uy*head*.5,base[1]-ux*head*.5]]+right[::-1],id,1.3,True),None,c,0,True);out['arrow']=True
 return out
def text(id,x,y,s,size=32,c='ink',bold=False,align='left',role=None):
 weight='bold' if bold else 'regular'
 runs=[split_runs(t) for t in s.split('\n')]
 ww=max(sum(F[k+'_'+weight].text_length(t,fontsize=size) for k,t in row) for row in runs)
 if align=='center':x-=ww/2
 if align=='right':x-=ww
 o=dict(kind='text',id=id,layer='text',x=x,y=y,text=s,size=size,color=c,bold=bold,w=ww+3,leading=size*1.39,role=role,runs=runs);O.append(o);return o

def icon(kind,x,y,c='blue'):
 # All icons are independent editable vector paths, never bitmap text.
 pre=f'icon_{kind}_{x}_{y}'
 def l(n,p):line(pre+n,roughen([[x+a,y+b] for a,b in p],pre+n,1.5),c,3.6,layer='icons')
 def b(n,a,b,w,h):box(pre+n,x+a,y+b,w,h,'white',c,5,2.4,'icons')
 wash(pre+'backdrop',x-7,y+9,87,42,c+'bg','icons')
 if kind=='fund':
  for k in range(3):
   b(str(k),k*10,22-k*8,42,18);l('rim'+str(k),[(k*10+2,30-k*8),(k*10+40,30-k*8)])
 elif kind=='market':
  dot(pre+'head',x+15,y+12,9,c,layer='icons');l('person',[(0,47),(0,36),(8,27),(23,27),(30,36),(30,47)])
  b('chip',43,9,31,33)
  for yy in [16,26,36]:l('pins'+str(yy),[(38,yy),(43,yy)]);l('pinr'+str(yy),[(74,yy),(79,yy)])
 elif kind=='research':
  pts=[(0,28),(24,3),(31,48),(65,12),(75,47)]
  for a,b1 in [(0,1),(0,2),(1,3),(2,3),(2,4),(3,4)]:l(str(a)+str(b1),[pts[a],pts[b1]])
  for i,(a,b1) in enumerate(pts):dot(pre+str(i),x+a,y+b1,6,c,'white',layer='icons')
 elif kind=='tech':
  l('branches',[(7,43),(35,43),(35,19),(65,19)])
  l('trunk',[(7,43),(7,13),(34,13)])
  for i,(a,b1) in enumerate([(7,43),(35,43),(35,13),(65,19)]):dot(pre+str(i),x+a,y+b1,6,c,'white',layer='icons')
 elif kind=='product':
  b('screen',0,0,71,44);l('stand',[(35,44),(35,55),(16,55),(54,55)])
  l('chart',[(12,32),(27,23),(39,27),(58,10)])
 elif kind=='govern':
  l('roof',[(0,20),(35,1),(70,20),(0,20)])
  for a in [8,31,54]:b(str(a),a,25,9,30)
  l('base',[(0,60),(70,60)])
 elif kind=='globe':
  dot(pre+'outer',x+32,y+32,30,c,layer='icons');l('h',[(3,32),(61,32)]);l('v',[(32,2),(18,17),(18,47),(32,62),(46,47),(46,17),(32,2)])
 elif kind=='event':
  l('tri',[(0,59),(33,0),(67,59),(0,59)]);l('mark',[(33,17),(33,37)]);dot(pre+'point',x+33,y+47,2,c,c,layer='icons')

def main_loop():
 O.clear()
 dot('figure_number_badge',111,78,32,'blue','bluebg',layer='structure')
 text('figure_number',111,90,'01',32,c='blue',bold=True,align='center')
 text('Title',161,100,'世界每年如何转一圈',58,bold=True,role='Title')
 text('Subtitle',80,159,'国家、公司与科学家共同决策，投入、科研与市场形成闭环',32,c='muted',role='Subtitle')
 wash('brand_marker',1790,50,374,63,'purplebg')
 text('brand',1976,94,'Cyberpunk 2048',36,c='purple',bold=True,align='center')
 for i,(title,desc,c) in enumerate([('国家','财政、规则与管制','blue'),('公司','研发、雇用与发布','cyan'),('科学家','方向、机构与成果','purple')]):
  x=80+i*710;wash('actor'+str(i),x,208,660,75,c+'bg')
  text('actor_name'+str(i),x+24,259,title,36,c,bold=True)
  text('actor_actions'+str(i),x+166,258,desc,30,c)
  arrow('actor_to_world'+str(i),[[x+330,296],[x+330,310]],c,3.2,8)
 box('annual_world',49,320,2142,585,'white','edge',25)
 text('annual_label',80,375,'年度世界状态',31,c='muted',bold=True)
 underline('annual_ink',81,391,190,'edge')
 # Gold loop is the only efficiency feedback, distinct from the cash return.
 arrow('RSI_feedback',[[1520,460],[1520,406],[1100,406],[1100,460]],'gold',5,16)
 text('RSI_label',1320,370,'AI 研发方向升级，提高科研效率',32,c='gold',bold=True,align='center')
 titles=['资金与预算','要素市场','科研生产','科技树','产品与产业'];cs=['blue','cyan','green','purple','gold'];kinds=['fund','market','research','tech','product']
 desc=[['产品收入、融资与税收','决定当年可用预算'],['人才、算力、数据、设备','供需决定投入价格'],['能力与安全均需投入','积累 51 项技能存量'],['104 个技术方向','关键技能共同达标'],['技术进入产品与行业','收入、就业与市场格局']]
 for i in range(5):
  x=80+i*420;box('stage'+str(i),x,475,360,255,cs[i]+'bg',cs[i],20,2)
  dot('step_ring'+str(i),x+42,514,20,cs[i],'white',layer='structure')
  text('step'+str(i),x+42,523,str(i+1),24,c=cs[i],bold=True,align='center')
  text('stage_title'+str(i),x+24,571,titles[i],40,bold=True,role='Panel heading')
  icon(kinds[i],x+248,495,cs[i])
  underline('stage_ink'+str(i),x+24,587,min(len(titles[i])*39,205),cs[i])
  for j,s in enumerate(desc[i]):text('stage_body'+str(i)+str(j),x+24,627+j*44,s,28)
  if i<4:arrow('main_arrow'+str(i),[[x+375,602],[x+405,602]],'ink',4.8,12)
 # The three implementation stages stay inside the technology node.
 for i,s in enumerate(['方法','系统','使用']):
  x=1360+i*109;box('phase'+str(i),x,682,94,40,'white',None,5);text('phase_text'+str(i),x+47,710,s,22,c='purple',align='center')
 arrow('cash_return',[[1940,745],[1940,821],[260,821],[260,745]],'blue',5.8,19)
 text('cash_return_label',1100,873,'产品变现、融资与税收回补下一轮预算',34,c='blue',bold=True,align='center')
 text('external_label',80,977,'联动机制',32,c='muted',bold=True)
 underline('external_ink',82,992,125,'edge')
 for i,(title,a,b,c,ic) in enumerate([('治理','补贴、合规与上市规则','改变预算、成本与部署时机','blue','govern'),('大国对抗','芯片、人才与市场准入','改变供给、价格与替代路线','purple','globe'),('事件与冲击','事故、冲突与随机冲击','改变警觉、政策与终局风险','gold','event')]):
  x=80+i*710
  arrow('outside_influence'+str(i),[[x+330,1024],[x+330,922]],c,3.6,14)
  box('external'+str(i),x,1041,660,160,c+'bg',c,18,1.7)
  icon(ic,x+26,1069,c)
  text('external_title'+str(i),x+119,1092,title,36,bold=True,c=c,role='Panel heading')
  text('external_body'+str(i),x+119,1139,a,28)
  text('external_sub'+str(i),x+119,1180,b,27,c='muted')
 text('loop_scope',80,1241,'机制设计图。年度动作改变世界状态，再进入下一轮结算；参数仍需历史数据标定。',26,c='muted')
 return list(O)

eta=.7;g=.09;S0=100.;q0=10.
base=lambda t:S0+q0*t
double=lambda t:S0+2**eta*q0*t
rsi=lambda t:S0+q0*math.expm1(g*t)/g
lo,hi=.001,29.
for _ in range(100):
 m=(lo+hi)/2
 if rsi(m)>double(m):hi=m
 else:lo=m
cross=(lo+hi)/2

def curves():
 O.clear()
 dot('figure_number_badge',111,78,32,'gold','goldbg',layer='structure')
 text('figure_number',111,90,'02',32,c='gold',bold=True,align='center')
 text('Title',161,100,'同一起点，三种增长机制',58,bold=True,role='Title')
 text('Subtitle',80,159,'区分投入规模的扩大与科研效率的持续反馈',32,c='muted',role='Subtitle')
 wash('brand_marker',1790,50,374,63,'purplebg')
 text('brand',1976,94,'Cyberpunk 2048',36,c='purple',bold=True,align='center')
 text('y_label',170,232,'科研值存量 S（2026 = 100）',30,c='muted')
 X=lambda t:170+t/29*1310;Y=lambda s:985-s/1600*710
 for s in [0,400,800,1200,1600]:
  y=Y(s);line('grid'+str(s),[[170,y],[1480,y]],'grid',1.5);text('ytick'+str(s),145,y+10,str(s),28,c='muted',align='right')
 arrow('axis_x',[[170,985],[1500,985]],'muted',2.8,12)
 arrow('axis_y',[[170,985],[170,259]],'muted',2.8,12)
 for year in [2026,2035,2045,2055]:
  x=X(year-2026);line('tick'+str(year),[[x,985],[x,996]],'muted',2);text('xtick'+str(year),x,1042,str(year),30,c='muted',align='center')
 for name,fn,c,sw in [('fixed',base,'muted',4.2),('doubled',double,'blue',4.8),('RSI',rsi,'gold',6.2)]:
  pts=[[X(i*29/180),Y(fn(i*29/180))] for i in range(181)];line(name,pts,c,sw);dot(name+'_end',1480,Y(fn(29)),5.5,c,c,layer='structure')
 dot('common_start',170,Y(100),7,'ink','white',layer='structure')
 text('start_label',210,881,'相同初始存量',26,c='muted')
 cx,cy=X(cross),Y(rsi(cross));dot('crossover',cx,cy,9,'gold','white',layer='structure')
 line('crossover_leader',[[cx,cy-16],[cx,cy-110]],'gold',2.5)
 wash('crossover_marker',cx-302,cy-150,285,49,'goldbg')
 text('crossover_note',cx-30,cy-115,'本例约 10 年后反超',30,c='gold',bold=True,align='right')
 # Direct labels, with their explanatory copy outside the plotting area.
 y=Y(rsi(29));line('rsi_label_leader',[[1500,y],[1584,y]],'gold',3)
 text('rsi_title',1615,y+15,'AI 加速科研',41,c='gold',bold=True,role='Panel heading')
 underline('rsi_ink',1617,y+32,188,'gold')
 text('rsi_description',1615,y+75,'投入不变，效率持续提高\n正反馈使增长逐步加速',30,c='muted')
 wash('rsi_feedback_tag',1615,y+161,480,80,'goldbg')
 text('rsi_feedback_tag_text',1855,y+214,'AI 更强，科研更快',32,c='gold',bold=True,align='center')
 y=Y(double(29));line('doubled_label_leader',[[1500,y],[1584,y]],'blue',3)
 text('doubled_title',1615,y+10,'把要素投入翻倍',39,c='blue',bold=True,role='Panel heading')
 underline('doubled_ink',1617,y+24,245,'blue')
 text('doubled_description',1615,y+62,'年新增科研值约为 1.62 倍',29,c='muted')
 y=Y(base(29));line('fixed_label_leader',[[1500,y],[1540,y],[1540,y+89],[1584,y+89]],'muted',2.6)
 text('fixed_title',1615,y+101,'投入与效率不变',39,c='muted',bold=True,role='Panel heading')
 underline('fixed_ink',1617,y+115,245,'muted')
 text('fixed_description',1615,y+153,'每年增加相同的科研值',29,c='muted')
 # Two mechanisms, not a calibrated 2055 forecast.
 box('mechanism_note',80,1091,2080,112,'white','edge',17)
 text('returns_note',108,1138,'递减回报：四类要素都翻倍，新增产出只乘以 2^η；本例 η = 0.7',29)
 text('rsi_note',108,1183,'效率反馈：本例设定科研增量随时间加速（g = 0.09 / 年），反馈强度决定反超时点',28)
 text('disclaimer',80,1241,'机制示意，并非历史拟合或未来预测。曲线使用简化连续时间模型；完整引擎仍需数据标定。',26,c='muted')
 return list(O)

scenes=[{'name':'loop','objects':main_loop()},{'name':'curves','objects':curves()}]
(ROOT/'scene.json').write_text(json.dumps({'width':W,'height':H,'font':'Comic Sans MS','families':families,'palette_light':P,'palette_dark':D,'scenes':scenes},ensure_ascii=False,indent=2))
# Subset each face while preserving Unicode text and CFF glyph IDs.
font_blobs={}; subset_paths={}
for key,source in font_files.items():
 script,weight=key.split('_')
 used=''.join(t for scene in scenes for o in scene['objects']
              if o['kind']=='text' for row in o['runs'] for k,t in row if k==script)
 ff=TTFont(source)
 ss=subset.Subsetter(options=subset.Options(retain_gids=script=='han'))
 ss.populate(text=used);ss.subset(ff)
 subset_paths[key]=TMP/(key+'_subset'+source.suffix.lower())
 ff.save(subset_paths[key])
 ff.flavor='woff';buf=io.BytesIO();ff.save(buf)
 font_blobs[key]=base64.b64encode(buf.getvalue()).decode()
def rgb(s):return tuple(int(s[i:i+2],16)/255 for i in (1,3,5))
def render(theme,palette):
 doc=fitz.open();single=[]
 oc={k:doc.add_ocg(v) for k,v in [('structure','01 Frames and connectors'),('icons','02 Vector icons'),('text','03 Editable text')]}
 for scene in scenes:
  page=doc.new_page(width=1008,height=567);K=1008/W
  for name,fp in subset_paths.items():page.insert_font(fontname=name,fontfile=str(fp))
  page.draw_rect(page.rect,color=None,fill=rgb(palette['bg']),oc=oc['structure'])
  svg=[f'<svg xmlns="http://www.w3.org/2000/svg" width="{W}" height="{H}" viewBox="0 0 {W} {H}">','<defs><style>']
  for key,encoded in font_blobs.items():
   script,weight=key.split('_'); bold=700 if weight=='bold' else 400
   svg.append(f'@font-face{{font-family:CP{script};src:url(data:font/woff;base64,{encoded});font-weight:{bold}}}')
  svg+=['</style></defs>',f'<rect width="{W}" height="{H}" fill="{palette["bg"]}"/>']
  for layer in ['structure','icons','text']:
   svg.append(f'<g id="{layer}">')
   for o in scene['objects']:
    if o['layer']!=layer:continue
    if o['kind']=='text':
     weight='bold' if o['bold'] else 'regular';col=palette[o['color']]
     svg.append(f'<text id="{o["id"]}" font-size="{o["size"]}" font-weight="{700 if o["bold"] else 400}" fill="{col}" xml:space="preserve">')
     for j,row in enumerate(o['runs']):
      x=o['x']; y=o['y']+j*o['leading']
      for script,value in row:
       key=script+'_'+weight
       page.insert_text((x*K,y*K),value,fontsize=o['size']*K,fontname=key,color=rgb(col),oc=oc[layer])
       svg.append(f'<tspan x="{x}" y="{y}" font-family="CP{script}, {families[script]}, serif">{escape(value)}</tspan>')
       x+=F[key].text_length(value,fontsize=o['size'])
     svg.append('</text>')
    else:
     pts=[fitz.Point(x*K,y*K) for x,y in o['points']];stroke=palette[o['stroke']] if o['stroke'] else None;fill=palette[o['fill']] if o['fill'] else None
     shape=page.new_shape();shape.draw_polyline(pts);shape.finish(color=rgb(stroke) if stroke else None,fill=rgb(fill) if fill else None,width=o['sw']*K,closePath=o['closed'],lineCap=1,lineJoin=1,dashes='[8 7] 0' if o['dash'] else None,oc=oc[layer]);shape.commit()
     ps=' '.join(f'{x:.2f},{y:.2f}' for x,y in o['points']);tag='polygon' if o['closed'] else 'polyline';svg.append(f'<{tag} id="{o["id"]}" points="{ps}" fill="{fill or "none"}" stroke="{stroke or "none"}" stroke-width="{o["sw"]}" stroke-linecap="round" stroke-linejoin="round"/>')
   svg.append('</g>')
  svg.append('</svg>');(ROOT/f'{scene["name"]}_{theme}.svg').write_text('\n'.join(svg))
  page.get_pixmap(matrix=fitz.Matrix(2240/1008,2240/1008),alpha=False).save(ROOT/f'{scene["name"]}_{theme}.png')
  one=fitz.open(stream=doc.tobytes(),filetype='pdf');one.select([len(doc)-1]);one.save(ROOT/f'{scene["name"]}_{theme}.pdf',garbage=4,deflate=True)
 doc.save(ROOT/f'Cyberpunk2048_{theme}_layered.pdf',garbage=4,deflate=True)
render('light',P);render('dark',D)
with open(ROOT/'curve_data.csv','w') as f:
 w=csv.writer(f);w.writerow(['year','fixed_inputs','doubled_inputs','AI_feedback'])
 for t in range(30):w.writerow([2026+t,base(t),double(t),rsi(t)])
(ROOT/'model_parameters.json').write_text(json.dumps({'S0':S0,'q0':q0,'eta':eta,'g_per_year':g,'two_to_eta':2**eta,'crossover_year':2026+cross,'formulas':{'fixed':'S0 + q0*t','double':'S0 + 2**eta*q0*t','feedback':'S0 + q0/g * (exp(g*t)-1)'},'status':'Illustrative simplification, not a calibrated forecast'},indent=2))
print('Two figures, two themes, true text/vector SVG and layered PDFs ready. Crossover',2026+cross)
