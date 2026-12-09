"""Reconstruct the factual catalogue from the authoritative XLSX sheets (standard library).

事件总表 A–Q 为事件本体，R–AE 为分层与治理线字段；事件对应、事件引文、分类字典给出目录对应与来源；
治理作用给出治理事件对技术家族与目录方向的作用。"""
import argparse, json, posixpath, re
from datetime import date
from pathlib import Path
from xml.etree import ElementTree as ET
from zipfile import ZipFile
S={'m':'http://schemas.openxmlformats.org/spreadsheetml/2006/main','r':'http://schemas.openxmlformats.org/officeDocument/2006/relationships'}
def rows(z,xml,strings):
 for r in ET.fromstring(z.read(xml)).findall('.//m:sheetData/m:row',S):
  if int(r.get('r'))<5:continue
  cells={}
  for c in r.findall('m:c',S):
   col=re.match('[A-Z]+',c.get('r')).group();v=c.findtext('m:v',default='',namespaces=S)
   if c.get('t')=='s':v=strings[int(v)]
   elif c.get('t')=='inlineStr':v=''.join(k.text or '' for k in c.findall('.//m:t',S))
   cells[col]=v
  if cells.get('A'):yield cells
def build(path,cutoff):
 with ZipFile(path) as z:
  wb=ET.fromstring(z.read('xl/workbook.xml'));rel={r.get('Id'):r.get('Target') for r in ET.fromstring(z.read('xl/_rels/workbook.xml.rels'))}
  paths={s.get('name'):posixpath.normpath(posixpath.join('xl',rel[s.get('{'+S['r']+'}id')])).lstrip('/') for s in wb.findall('m:sheets/m:sheet',S)}
  strings=[''.join(x.text or '' for x in a.findall('.//m:t',S)) for a in ET.fromstring(z.read('xl/sharedStrings.xml'))] if 'xl/sharedStrings.xml' in z.namelist() else []
  def each(s):return rows(z,paths[s],strings) if s in paths else iter(())
  def take(row,letters,keys):return {k:row.get(c,'') for c,k in zip(letters,keys)}
  descriptors=[take(r,'ABCDEFG','id kind title group_id group_title scope coverage_note'.split()) for r in each('分类字典')]
  events=[];index={};ds={v['id'] for v in descriptors}
  for r in each('事件总表'):
   e=take(r,'ACOFGHIEDQ','id date date_precision title actor action evidence stage track batch'.split())
   e.update(take(r,['S','R','T'],['stage_std','claim_tier','access_state']))
   if r.get('U'):e['source_type']=r['U']
   assert re.fullmatch(r'\d{4}(-\d{2}(-\d{2})?)?',e['date']) and '2018'<=e['date']<=cutoff, e
   date.fromisoformat((e['date']+'-01-01')[:10])
   assert e['id'] not in index;e['legacy_ids']=[x.strip() for x in r.get('P','').split('|') if x.strip()]
   if r.get('V'):
    g=take(r,['V','W','AD','X','Y','Z','AA'],['line','jurisdiction','jurisdiction_name','jurisdiction_group','actor_type','instrument','direction'])
    g.update(families=[x for x in r.get('AB','').split(',') if x],relevance=r.get('AC',''),note=r.get('AE',''),governs=[])
    e['governance']=g
   e['matches']=[];e['sources']=[];events.append(e);index[e['id']]=e
  for r in each('事件对应'):
   m=take(r,'AJI','id why level'.split());assert m['id'] in ds and m['level'] in ('直接记录','局部先例','方法例证')
   ls=index[r['E']]['matches'];assert not any(n['id']==m['id'] for n in ls);ls.append(m)
  for r in each('事件引文'):
   obj=take(r,'EFG','id title url'.split());index[r['A']]['sources'].append((int(r['D']),obj))
  for r in each('治理作用'):
   index[r['A']]['governance']['governs'].append(take(r,'DFH','family target effect'.split()))
  for e in events:
   assert e['sources'] and e['matches'];e['sources']=[s for _,s in sorted(e['sources'],key=lambda x:x[0])]
 return {'as_of':cutoff,'descriptors':descriptors,'events':events}
if __name__=='__main__':
 a=argparse.ArgumentParser(description=__doc__);a.add_argument('xlsx',type=Path);a.add_argument('output',type=Path);a.add_argument('--as-of',default='2026-12-04');p=a.parse_args();p.output.write_text(json.dumps(build(p.xlsx,p.as_of),ensure_ascii=False,indent=1),encoding='utf-8')
