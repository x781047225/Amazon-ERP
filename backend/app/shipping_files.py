"""Runtime warehouse document generation. Excel values are data, never executable formulas from uploads."""
from io import BytesIO
import re,zipfile,math
from pathlib import Path
from openpyxl import Workbook,load_workbook
from openpyxl.styles import Font,PatternFill,Alignment,Border,Side
from openpyxl.utils import get_column_letter
from openpyxl.worksheet.datavalidation import DataValidation
from .settings import ROOT
from .shipping_limits import MAX_PACKING_BOXES, MAX_BOX_WEIGHT_KG, overweight_error
from openpyxl.formatting.rule import CellIsRule

BOX_METRICS={'Weight(kg)':'weight_kg','Length(cm)':'length_cm','Width(cm)':'width_cm','Height(cm)':'height_cm'}
SHORT_METRICS={label.lower():key for label,key in BOX_METRICS.items()}

def literal(cell,value):
 cell.value=value
 if isinstance(value,str):cell.data_type='s'
def packing_template(t,title,boxes,packed=()):
 w=Workbook();s=w.active;s.title='装箱清单';end=5+boxes
 s.merge_cells(start_row=1,start_column=1,end_row=1,end_column=end);literal(s.cell(1,1),title)
 headers=['SKU','FNSKU','品名','发货数量','已装箱数']+[f'第{i}箱' for i in range(1,boxes+1)]
 for c,v in enumerate(headers,1):s.cell(2,c,v)
 for r,i in enumerate(t.items,3):
  for c,v in enumerate([i['sku'],i['fnsku'],i['name'],i['quantity']],1):literal(s.cell(r,c),v)
  s.cell(r,5,f'=SUM(F{r}:{get_column_letter(end)}{r})')
 total=3+len(t.items);s.cell(total,3,'合计')
 for c in range(4,end+1):s.cell(total,c,f'=SUM({get_column_letter(c)}3:{get_column_letter(c)}{total-1})')
 for r,label in enumerate([*BOX_METRICS,'Volume(kg)'],total+1):
  s.merge_cells(start_row=r,start_column=4,end_row=r,end_column=5)
  s.cell(r,4,label)
 for c in range(6,end+1):
  col=get_column_letter(c)
  length,width,height=[f'{col}{total+i}' for i in (2,3,4)]
  volume=s.cell(total+5,c,f'=IF(COUNT({length}:{height})=3,({length}+3)*({width}+3)*({height}+3)/6000,"")')
  volume.number_format='0.00'
 s.cell(total+6,1,f'每箱实重不能超过 {MAX_BOX_WEIGHT_KG} kg。填写各箱数量及重量、尺寸后上传。可增加“第N箱”列；超出计划的装箱数量会在出库时补齐计划。')
 s.cell(total+7,1,'任务编号');s.cell(total+7,2,((getattr(t,'source_refs',None) or {}).get('document_number') or f'PL{t.created_at:%y%m%d}{t.id:06d}'))
 s.freeze_panes='F3';s.print_title_rows='1:2';s.sheet_properties.pageSetUpPr.fitToPage=True;s.page_setup.orientation='landscape';s.page_setup.paperSize=s.PAPERSIZE_A4;s.page_setup.fitToWidth=1;s.page_setup.fitToHeight=0
 for c,width in enumerate([43,18,44,14,14]+[12]*boxes,1):s.column_dimensions[get_column_letter(c)].width=width
 if packed:
  # Keep original box numbers even when the uploaded sheet skipped empty boxes.
  by_number={int(b['number']):b for b in packed}
  if len(by_number)!=len(packed) or len(packed)>boxes:raise ValueError('箱号重复或导出箱数不足')
  numbers=set(by_number)
  for n in range(1,boxes+1):
   if len(numbers)==boxes:break
   numbers.add(n)
  for col,n in enumerate(sorted(numbers),6):
   s.cell(2,col).value=f'第{n}箱'
   if n in by_number:write_box(s,t,col,by_number[n])
 edge=Side(style='thin',color='263B34')
 grid=Border(left=edge,right=edge,top=edge,bottom=edge)
 body=Font(name='SimHei',size=11,color='243E34')
 heading_font=Font(name='SimHei',size=11,bold=True,color='243E34')
 title_font=Font(name='SimHei',size=16,bold=True,color='243E34')
 entry=Font(name='SimHei',size=11,color='1565C0')
 highlight=PatternFill('solid',fgColor='E9F2ED')
 left=Alignment(horizontal='left',vertical='center',wrap_text=True)
 centered=Alignment(horizontal='center',vertical='center',wrap_text=True)
 for row in s.iter_rows(min_row=1,max_row=total+5,max_col=end):
  for cell in row:
   center=cell.column>=6 or (cell.column>=4 and cell.row<=total)
   cell.alignment=centered if center else left
   if 2<=cell.row<=total or (cell.row>total and cell.column>=4):cell.border=grid
   if cell.row in (1,2,total):
    cell.fill=highlight
    cell.font=title_font if cell.row==1 else heading_font
   else:cell.font=entry if cell.column>=6 and cell.row!=total+5 else body
  s.row_dimensions[row[0].row].height=32
 for cell in (s.cell(total+6,1),s.cell(total+7,1),s.cell(total+7,2)):cell.font=body
 weights=f'F{total+1}:{get_column_letter(end)}{total+1}'
 limit=DataValidation(type='decimal',operator='between',formula1=0.001,formula2=MAX_BOX_WEIGHT_KG,allow_blank=True,
                      errorStyle='stop',showErrorMessage=True,errorTitle='请检查单箱实重',
                      error=f'每箱实重须为 0.001 至 {MAX_BOX_WEIGHT_KG} kg，请核对小数点。')
 s.add_data_validation(limit);limit.add(weights)
 s.conditional_formatting.add(weights,CellIsRule(operator='greaterThan',formula=[str(MAX_BOX_WEIGHT_KG)],
                              fill=PatternFill('solid',fgColor='FFFFCCCC'),font=Font(name='SimHei',bold=True,color='FFB91C1C')))
 for dtype,op,f1,f2,ran in [('whole','between',0,100000,f'F3:{get_column_letter(end)}{total-1}'),('decimal','between',0.001,10000,f'F{total+2}:{get_column_letter(end)}{total+4}')]:
  v=DataValidation(type=dtype,operator=op,formula1=f1,formula2=f2,allow_blank=True);v.errorTitle='请检查输入';v.error='数量为非负整数；尺寸须大于0';v.showErrorMessage=True;s.add_data_validation(v);v.add(ran)
 b=BytesIO();w.save(b);return b.getvalue()

def numeric(v,label,whole=False):
 if isinstance(v,bool) or isinstance(v,str) and v.startswith('='):raise ValueError(f'{label}请填写实际数值，不支持公式')
 try:n=float(v)
 except (ValueError,TypeError):raise ValueError(f'{label}不是有效数字')
 if not math.isfinite(n) or n<0 or n>1000000 or whole and n!=int(n):raise ValueError(f'{label}须为有效的非负'+('整数' if whole else '数值'))
 return int(n) if whole else n

def parse_packing(raw,items,task_number,resolve_new=None):
 try:
  with zipfile.ZipFile(BytesIO(raw)) as z:
   if len(z.infolist())>3000 or sum(i.file_size for i in z.infolist())>40000000:raise ValueError('装箱文件过大，请缩小后上传')
  w=load_workbook(BytesIO(raw),data_only=False,read_only=True,keep_links=False)
 except ValueError:raise
 except Exception:raise ValueError('无法读取xlsx文件')
 sheets=[]
 for s in w:
  if s.max_row>5000 or s.max_column>MAX_PACKING_BOXES+100:continue
  for r,vs in enumerate(s.iter_rows(min_row=1,max_row=min(10,s.max_row),values_only=True),1):
   cols={str(v).strip():c for c,v in enumerate(vs) if v is not None}
   if 'FNSKU' in cols and ('MSKU' in cols or 'SKU' in cols) and '发货数量' in cols:sheets.append((s,r,cols));break
 if len(sheets)!=1:raise ValueError('须有且仅有一张装箱明细表，包含SKU/MSKU、FNSKU和发货数量')
 s,hr,cols=sheets[0];sku_col=cols.get('MSKU',cols.get('SKU'));fn_col=cols['FNSKU'];qty_col=cols['发货数量']
 box_cols={c:int(re.fullmatch(r'第\s*(\d+)\s*箱',name).group(1)) for name,c in cols.items() if re.fullmatch(r'第\s*(\d+)\s*箱',name)}
 if not box_cols or len(box_cols)>MAX_PACKING_BOXES or len(set(box_cols.values()))!=len(box_cols) or any(n<1 for n in box_cols.values()):raise ValueError(f'箱号须为不重复的第1箱、第2箱等，最多{MAX_PACKING_BOXES}箱')
 expected={i['sku']:i for i in items};original_skus=set(expected);additions=[];seen=set();result=[];box_items={n:[] for n in box_cols.values()};metadata={n:{} for n in box_cols.values()}
 allrows=list(s.iter_rows(values_only=True));finished=False
 for idx,values in enumerate(allrows,1):
  vals=list(values)
  def cell(c):return vals[c] if c<len(vals) else None
  # Only exported ERP identifiers are binding; Lingxing external task numbers are retained as reference.
  for c,v in enumerate(vals[:-1]):
   if v=='任务编号' and vals[c+1] and str(vals[c+1])!=task_number:raise ValueError('装箱单的ERP任务编号与当前计划不一致')
  if idx<=hr:continue
  labels=' '.join(str(v).lower() for c,v in enumerate(vals) if c not in box_cols and v is not None and not isinstance(v,(int,float)))
  metric=next((key for term,key in [('weight of box','weight_kg'),('length of box','length_cm'),('width of box','width_cm'),('height of box','height_cm')] if term in labels),None)
  if not metric and not cell(sku_col):
   metric=SHORT_METRICS.get(labels.strip().replace(' ',''))
  if metric:
   for c,n in box_cols.items():
    if cell(c) is not None:metadata[n][metric]=numeric(cell(c),f'第{n}箱{metric}')
   if metric=='weight_kg':
    error=overweight_error(dict(number=n,**meta) for n,meta in metadata.items())
    if error:raise ValueError(error)
   continue
  sku=str(cell(sku_col) or '').strip()
  if any(str(v)=='合计' for v in vals[:qty_col+1]):finished=True;continue
  if finished:continue
  if not sku and not cell(fn_col) and not cell(qty_col):continue
  if not sku:raise ValueError(f'第{idx}行请填写SKU')
  if sku in seen:raise ValueError(f'SKU重复：{sku}')
  if sku not in expected:
   if not resolve_new:raise ValueError(f'第{idx}行SKU不在当前发货计划中：{sku}')
   declared=numeric(cell(qty_col),f'{sku}发货数量',True)
   packed_new=sum(0 if cell(c) in (None,'') else numeric(cell(c),f'{sku}第{n}箱数量',True) for c,n in box_cols.items())
   if not packed_new:raise ValueError(f'{sku}为新增商品，请填写实际装箱数量')
   i=resolve_new(sku,str(cell(fn_col) or '').strip(),max(declared,packed_new))
   expected[sku]=i;additions.append(i)
  seen.add(sku);i=expected[sku]
  if str(cell(fn_col) or '').strip()!=i['fnsku']:raise ValueError(f'{sku}的FNSKU与计划不一致')
  if sku in original_skus and numeric(cell(qty_col),f'{sku}发货数量',True)!=i['quantity']:raise ValueError(f'{sku}的发货数量被修改，请先变更计划再下载装箱单')
  qs={}
  for c,n in box_cols.items():
   q=0 if cell(c) in (None,'') else numeric(cell(c),f'{sku}第{n}箱数量',True)
   if q:qs[str(n)]=q;box_items[n].append({'sku':sku,'fnsku':i['fnsku'],'quantity':q})
  packed=sum(qs.values())
  result.append({'sku':sku,'fnsku':i['fnsku'],'name':i['name'],'quantity':i['quantity'],'packed':packed,'remaining':max(0,i['quantity']-packed),'boxes':qs})
 if seen!=set(expected):raise ValueError('装箱表缺少计划中的SKU：'+', '.join(sorted(set(expected)-seen)[:5]))
 boxes=[]
 for n in sorted(box_items):
  if not box_items[n]:continue
  meta=metadata[n]
  if any(meta.get(k,0)<=0 for k in ['weight_kg','length_cm','width_cm','height_cm']):raise ValueError(f'第{n}箱请填写大于0的重量及长宽高（kg/cm）')
  boxes.append({'number':n,**meta,'items':box_items[n],'quantity':sum(i['quantity'] for i in box_items[n])})
 if not boxes:raise ValueError('没有填写实际装箱数量')
 return {'items':result,'boxes':boxes,'packed':sum(i['packed'] for i in result),'remaining':sum(i['remaining'] for i in result),'plan_additions':additions}

def labels_pdf(items,profile,country,title,task_number,separators=True):
 from reportlab.pdfgen import canvas
 from reportlab.pdfbase import pdfmetrics
 from reportlab.pdfbase.ttfonts import TTFont
 from reportlab.lib.units import mm
 from reportlab.graphics.barcode import createBarcodeDrawing
 from reportlab.graphics import renderPDF
 from reportlab.lib.utils import ImageReader
 font=ROOT/'assets/shipping/ArialUnicode.ttf'
 if not font.exists():raise ValueError('缺少标签中文字体，请联系管理员补齐打印字体')
 if 'ERPLabel' not in pdfmetrics.getRegisteredFontNames():pdfmetrics.registerFont(TTFont('ERPLabel',str(font)))
 if 'ERPLabelBold' not in pdfmetrics.getRegisteredFontNames():pdfmetrics.registerFont(TTFont('ERPLabelBold',str(ROOT/'assets/shipping/ArialBold.ttf')))
 def text_width(text,size):
  prefix=next((p for p in ('Manufacturer:','UK | REP','EU | REP') if text.startswith(p)),None)
  if prefix:
   return pdfmetrics.stringWidth(prefix,'ERPLabelBold',size)+pdfmetrics.stringWidth(text[len(prefix):],'ERPLabel',size)
  return pdfmetrics.stringWidth(text,'ERPLabelBold' if text in ('UK | REP','EU | REP') else 'ERPLabel',size)
 def lines(text,size,width):
  rows=[]
  for paragraph in text.split('\n'):
   line=''
   for token in re.findall(r'\S+\s*',paragraph):
    if line and text_width(line+token.rstrip(),size)>width:
     rows.append(line.rstrip());line=''
    for ch in token:
     if text_width(line+ch,size)>width:
      rows.append(line.rstrip());line=''
     line+=ch
   if line:rows.append(line.rstrip())
  return rows
 def fit(sections,width,height,sizes=(7,6.7,6.4,6.1,5.8,5.5,5.2,4.9,4.6,4.3,4.0)):
  for size in sizes:
   rows=[line for s in sections for line in lines(s,size,width)]
   if len(rows)*size*1.12<=height:return size,rows
  raise ValueError('标签文字过长，50×50mm内无法清晰完整排下，请精简标签地址格式后重试（不会截断内容）')
 b=BytesIO();c=canvas.Canvas(b,pagesize=(100*mm,50*mm),pageCompression=1);c.setTitle(title+' FNSKU标签');col=0
 def newlabel():
  nonlocal col
  if col==2:c.showPage();col=0
  x=col*50*mm;col+=1;return x
 def body(i):
  x=newlabel();left=x+2*mm;width=46*mm
  # Keep module width unchanged; lower the barcode 3mm and reserve more room for the larger text.
  barcode=createBarcodeDrawing('Code128',value=i['fnsku'],barHeight=15*mm,barWidth=.28*mm,humanReadable=False,quiet=True,lquiet=3*mm,rquiet=3*mm)
  # Barcode drawing includes 3mm quiet zones; its black bars retain over 4mm side clearance.
  if barcode.width>48*mm:raise ValueError('条码超出标签宽度')
  renderPDF.draw(barcode,c,x+(50*mm-barcode.width)/2,10*mm)
  c.setFont('ERPLabel',5.5);c.drawCentredString(x+25*mm,8*mm,i['fnsku'])
  rep='UK | REP' if country=='UK' else 'EU | REP'
  sections=['SKU: '+i['sku'],rep+' '+profile['representative_company'],'Address: '+profile['representative_address'],'Email: '+profile['representative_email'],'Manufacturer: '+profile['manufacturer_company'],'Address: '+profile['manufacturer_address'],'Email: '+profile['manufacturer_email']]
  size,ls=fit(sections,width,22*mm);y=48*mm-size;c.setFont('ERPLabel',size)
  # Use spare body height for slightly more breathing room without reducing text size.
  leading=min(size*1.18,(22*mm-size)/max(1,len(ls)-1))
  for line in ls:
   prefix=next((p for p in ('Manufacturer:',rep) if line.startswith(p)),None)
   if prefix:
    c.setFont('ERPLabelBold',size);c.drawString(left,y,prefix)
    c.setFont('ERPLabel',size);c.drawString(left+pdfmetrics.stringWidth(prefix,'ERPLabelBold',size),y,line[len(prefix):])
   else:
    c.setFont('ERPLabelBold' if line==rep else 'ERPLabel',size)
    c.drawString(left,y,line)
   y-=leading
  # Five 5mm icon slots, 2mm gaps, centered with 2mm bottom clearance.
  icons=['ukca.jpg','ce.jpg','age14.jpg','recycle.jpg','made-china.jpg'] if profile.get('show_marks',True) else ['made-china.jpg']
  for n,icon in enumerate(icons):
   slot=x+(8.5+n*7)*mm if len(icons)==5 else x+22.5*mm
   c.drawImage(str(ROOT/'assets/shipping'/icon),slot,2*mm,width=5*mm,height=5*mm,preserveAspectRatio=True,anchor='c',mask='auto')

 def separator(i,kind):
  x=newlabel();left=x+2*mm;c.setFont('ERPLabel',12);c.drawString(left,44*mm,kind)
  sections=[title,task_number,'FNSKU: '+i['fnsku'],'SKU: '+i['sku'],'品名: '+i['name'],'数量: '+str(i['quantity'])]
  size,ls=fit(sections,46*mm,36*mm,sizes=(8,7.7,7.4,7.1,6.8,6.5,6.2,6.0));y=38*mm;c.setFont('ERPLabel',size)
  for line in ls:c.drawString(left,y,line);y-=size*1.12
 for i in items:
  if not i['quantity']:continue
  if separators:separator(i,'[开始]')
  for _ in range(i['quantity']):body(i)
  if separators:separator(i,'[结束]')
 c.save();return b.getvalue()


def write_box(s,t,col,b):
  quantities={i['sku']:i['quantity'] for i in b['items']}
  if len(quantities)!=len(b['items']) or set(quantities)-{i['sku'] for i in t.items}:raise ValueError('装箱商品重复或不属于当前计划')
  for row,i in enumerate(t.items,3):s.cell(row,col,quantities.get(i['sku']))
  for row,key in enumerate(BOX_METRICS.values(),4+len(t.items)):s.cell(row,col,b[key])

def packing_from_boxes(t,title,boxes):
 """Round-trip edited data through the same Excel validator used by uploads."""
 w=load_workbook(BytesIO(packing_template(t,title,len(boxes))));s=w.active
 for col,b in enumerate(boxes,6):
  write_box(s,t,col,b)
 raw=BytesIO();w.save(raw);content=raw.getvalue()
 return content,parse_packing(content,t.items,((getattr(t,'source_refs',None) or {}).get('document_number') or f'PL{t.created_at:%y%m%d}{t.id:06d}'))
