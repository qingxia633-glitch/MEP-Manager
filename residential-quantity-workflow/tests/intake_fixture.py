"""Original synthetic DXF fixtures, with independent diagram and dimensional specifications."""
from pathlib import Path
import json
import hashlib
from struct import pack


def pairs(*values):
    return ''.join(str(x)+'\n' for x in values)


class Document:
    def __init__(self, seed):
        self.n = seed
        self.owners = {}
        self.objects = {}
        self.block('*Model_Space')

    def handle(self):
        self.n += 1
        return format(self.n, 'X')

    def block(self, name):
        self.owners[name] = self.handle()
        self.objects[name] = ''

    def add(self, owner, kind, layer, *extra, parent=None):
        h = self.handle()
        self.objects[owner] += pairs(0,kind,5,h,330,parent or self.owners[owner],8,layer,*extra)
        return h

    def text(self, value, x, y):
        self.add('*Model_Space','TEXT','注释',1,value,10,x,20,y,40,160)

    def insert(self, block, x, y, layer, attributes=None, owner='*Model_Space', extra=()):
        h = self.add(owner,'INSERT',layer,2,block,10,x,20,y,66,int(bool(attributes)),*extra)
        for i,(key,value) in enumerate((attributes or {}).items()):
            self.add(owner,'ATTRIB',layer,2,key,1,value,10,x+50*i,20,y,40,140,70,int(key=='A'),parent=h)
        if attributes:
            self.add(owner,'SEQEND',layer,parent=h)

    def path(self, pts, layer, owner='*Model_Space', closed=False):
        coords = [v for x,y in pts for v in (10,x,20,y)]
        self.add(owner,'LWPOLYLINE',layer,70,int(closed),90,len(pts),*coords)

    def label(self, text, pos, tip=None):
        # Minimal proxy subset used by the existing capture reader.
        def bits(data):
            return ''.join(format(v,'08b') for v in data)

        def point(xy):
            return bits(pack('<d',xy[0]))+bits(pack('<d',xy[1]))

        value = text.encode("gb18030")+bytes(1)
        title = bits(bytes([len(value)])+value)
        if tip:
            raw = '0'*186+point(pos)+'0'*76+title+'10'+'00000001'+point(tip)+'0'*66
        else:
            raw = '0'*94+title+'00'+bits(pack('<d',pos[0]))+'00'+bits(pack('<d',pos[1]))
        data = b'\x08'+bytes(7)+int(raw+'0'*(-len(raw)%8),2).to_bytes((len(raw)+7)//8,'big')
        self.add('*Model_Space' if tip else '户底图','ACAD_PROXY_ENTITY','注释',
                 91,525 if tip else 526,93,len(raw),310,data.hex().upper())

    def save(self,path,unit=4,xref=False):
        body = pairs(0,'SECTION',2,'HEADER',9,'$ACADVER',1,'AC1018',9,'$DWGCODEPAGE',3,'ANSI_936',
                     9,'$INSUNITS',70,unit,0,'ENDSEC',0,'SECTION',2,'TABLES')
        for name,h in self.owners.items():
            body += pairs(0,'BLOCK_RECORD',5,h,330,1,2,name)
        body += pairs(0,'ENDSEC',0,'SECTION',2,'BLOCKS')
        for name,h in self.owners.items():
            external = xref and name=='户底图'
            body += pairs(0,'BLOCK',5,self.handle(),330,h,8,0,2,name,3,name,70,4 if external else 0,
                          10,0,20,0,30,0,1,'未提供.dwg' if external else '')
            if name!='*Model_Space':
                body += self.objects[name]
            body += pairs(0,'ENDBLK',5,self.handle(),330,h,8,0)
        body += pairs(0,'ENDSEC',0,'SECTION',2,'ENTITIES') + self.objects['*Model_Space']
        body += pairs(0,'ENDSEC',0,'EOF')
        with path.open('xb') as f:
            f.write(body.encode('gb18030'))


def sample(root,index,defect=''):
    root=Path(root)
    root.mkdir()
    n=index
    seed = 4096*n
    building, floor, layout = f'{n+22}栋', str(n+2), str(n+71)
    code,project,rev = 'AN'+str(n), '合成测绘'+str(n), 'D'+str(n)
    width,height = 8000+n*400, 6500+n*300
    assets = [(1200,1600),(3200+n*200,1600)]
    routes = [[assets[0],assets[1]]]
    if n in (2,4,5,6):
        assets.append((4500,4700))
        routes.append([assets[0],(1200,4700),assets[2]])
    if n in (3,5):
        assets.append((6000,900))
        routes.append([assets[1],(assets[1][0],900),assets[-1]])
    if n==6:
        routes[0] = [assets[0],(1200,800),(4400,800),assets[1]]
    walls = [[(x-450,y),(x+450,y)] for x,y in assets]
    panel='DB'+str(200+n)
    circuits=['X'+str(2*n+j) for j in range(len(routes))]
    title=['住宅电气定位图','住户插座及动力布置图','非标准层动力平面图' if n==4 else '标准层动力平面图',
           '图例及主要设备材料表','配电箱回路系统图']
    sheets=['X'+str(n)+'-'+str(j+1) for j in range(5)]
    device_layer,wire_layer=('P$DEVICE-机电','P$POWER-支路') if n%2 else ('EQUIP-A','WIRE-X')
    d=Document(seed)
    for kind in ('户底图','标记','插座','控箱','图签','框','框内'):
        d.block(kind)
    d.path([(0,0),(28500,0),(28500,20000),(0,20000)],'0','框内',True)
    d.insert('框内',0,0,'0',owner='框')
    for symbol in ('控箱','插座'):
        d.path([(-100,-100),(100,-100),(100,100),(-100,100)],'0',symbol,True)
    d.path([(0,0),(width,0),(width,height),(0,height)],'A-户界','户底图',True)
    d.insert('标记',600,630,'住宅',{'DPT.TYP.':layout},owner='户底图')
    for wall in walls:
        d.path(wall,'A-Wall','户底图')
    d.label(['厨房','客厅','走道','阳台','卫生间','餐厅'][n-1],(2800,2600))
    for j in ([4,0,1,3,2] if n%2 else [0,1,2,3,4]):
        ox = 37000*(j if n%2 else j%3)+n*113
        oy = 25000*(j//3 if n%2==0 else 0)+n*207
        d.insert('框',ox,oy,'图签')
        d.insert('图签',ox,oy,'图签',{'图号':sheets[j],'图名':title[j],'工程编号':code,'项目名称':project,
                  '楼栋':building,'楼层':floor+'F','版次':rev,'单位':'mm','比例':f'1:{75 if n%2 else 100}','专业':'电气'})
        if j==4:
            d.text(panel,ox+5000,oy+18000)
            d.text(layout+' 户 回路表 对应 '+sheets[1],ox+3000,oy+17000)
            for i,circuit in enumerate(circuits):
                for col,text in enumerate([circuit,'RCB-16','L.N.PE','BV-3x2.5-PC20-FC','普通插座']):
                    d.text(text,ox+1800+col*3600,oy+14000-i*1600)
        elif j==3:
            names=['配电箱','普通五孔插座' if n%2 else '带保护接点插座']
            if defect=='legend':
                names.append('备用插座')
            for i,name in enumerate(names):
                y=oy+17000-2000*i
                d.insert('插座' if i else '控箱',ox+1800,y,device_layer,{'A':'T' if i else 'D'})
                d.text(name,ox+3000,y)
                d.text('220V 10A' if i else '220V 63A',ox+7100,y)
                d.text('底边距地0.3m安装' if i else '底边距地1.5m安装',ox+14500,y)
                d.text('暗装',ox+20000,y)
        else:
            d.text(f'户型 {layout} 户配电箱 {panel} 系统图见 {sheets[4]} 图例见 {sheets[3]}',ox+2000,oy+18500)
            mirror,rotate=j==1 and n in (4,5),j==1 and n in (5,6)
            base=(ox+(16000 if mirror or rotate else 2600), oy+(14500 if mirror and rotate else 2900))
            def world(p):
                x,y=p
                if mirror:
                    x=-x
                if rotate:
                    x,y=-y,x
                return x+base[0],y+base[1]
            d.insert('户底图',*base,'宅',extra=(41,-1 if mirror else 1,50,90 if rotate else 0))
            for i,pos in enumerate(assets):
                d.insert('插座' if i else '控箱',*world(pos),device_layer,{'A':'T' if i else 'D'})
            if j==2:
                d.label(panel,(ox+2000,oy+15500),world(assets[0]))
            if j==1:
                for i,route in enumerate(routes):
                    d.path(list(map(world,route)),wire_layer)
                    tip=world([(a+b)//2 for a,b in zip(*route[:2])])
                    d.label(circuits[i],(tip[0]+200,tip[1]+400),tip)
                    if defect=='gap':
                        d.path([tip,world((2050,3000))],wire_layer)
                if defect=='shared':
                    d.text('本户与隔壁住户共用一根导管，范围待确认。',ox+2000,oy+17000)
                    d.path([world(assets[1]),world((width+600,1600))],wire_layer)
    if defect=='duplicate':
        d.objects['*Model_Space'] += pairs(0,'TEXT',5,d.owners['标记'],330,d.owners['*Model_Space'],1,'同号',10,1,20,1)
    d.save(root/'电气.dxf',unit=0 if defect=='unit' else 4,xref=defect=='xref')
    for i,(label,rows) in enumerate([
        ('建筑剖面图',[(floor+'F',0,0),('12.10',900,0),('3000',2200,0)]),
        ('结构层表',[(floor,0,0),('12.00',900,-320)]),
        ('独立复核层表',[(floor,0,0),('12.00',900,-320),('15.00',900,320)])]):
        table=Document(seed+600+i*50)
        headers=['工程编号：'+code,'图名：'+label,'单位：mm','楼栋：'+building,'版次：'+rev]
        if n==6:
            headers=['；'.join(headers)]
        for k,header in enumerate(headers):
            table.text(header,0,2500+400*k)
        for cell in rows:
            table.text(*cell)
        table.save(root/(label+'.dxf'))
    for role in ('plan','detail'):
        block='墙'+code
        items=[dict(t='LWPOLYLINE',l=code+'$A-Wall',h=format(20+i,'X'),visible=True,closed=False,
                    v=[[*p,0] for p in line]) for i,line in enumerate(walls)]
        doc=dict(t='synthetic-wall-capture',role=role,building=building,floor=floor,project=project,
                 revision=rev,unit='mm',errs=[],root=dict(h='A',t='INSERT',visible=True,s=[1,1],r=0,
                 base=[0,0],p=[0,0],name=block),blocks={block:dict(items=items)})
        doc['sha']=hashlib.sha256(json.dumps(doc).encode()).hexdigest()
        with (root/(role+'.json')).open('x',encoding='utf8') as f:
            json.dump(doc,f,ensure_ascii=False)
    return dict(building=building,floor=floor,layout=layout)
