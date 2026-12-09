"""Query the evidence catalogue using only Python's standard library."""
import argparse,json
from pathlib import Path
def select(d,branch,start,end,level,query,track,family=None,jurisdiction=None,line=None):
 desc={x['id']:x for x in d['descriptors']}
 if branch and branch not in desc:raise ValueError('未知目录 ID：'+branch)
 def gov(e):
  g=e.get('governance')
  if not (family or jurisdiction or line):return True
  if not g:return False
  if family and family not in g['families']:return False
  if jurisdiction and jurisdiction not in (g['jurisdiction'],g['jurisdiction_name'],g['jurisdiction_group']):return False
  return not line or g['line']==line
 def keep(e):
  if not start<=int(e['date'][:4])<=end or (track and e['track']!=track) or not gov(e):return False
  if query and query.casefold() not in ' '.join([e['title'],e['actor'],e['action'],e['evidence'],*[m['why'] for m in e['matches']]]).casefold():return False
  return any((not branch or m['id']==branch or desc[m['id']]['group_id']==branch) and (not level or m['level']==level) for m in e['matches'])
 events=[e for e in d['events'] if keep(e)]
 involved={m['id'] for e in events for m in e['matches']};involved.update(desc[x]['group_id'] for x in list(involved))
 return {'as_of':d['as_of'],'descriptors':[v for k,v in desc.items() if k in involved],'events':events}
if __name__=='__main__':
 a=argparse.ArgumentParser(description=__doc__);a.add_argument('--input',type=Path,default=Path(__file__).resolve().with_name('history.json'));a.add_argument('--id',default='');a.add_argument('--from-year',type=int,default=2018);a.add_argument('--through',type=int,default=2026);a.add_argument('--level',choices=['直接记录','方法例证','局部先例']);a.add_argument('--query');a.add_argument('--track',choices=['研究与技术','企业治理','政府与社会治理'])
 a.add_argument('--family',help='技术家族代码，如 X03');a.add_argument('--jurisdiction',help='辖区代码、名称或辖区组，如 EU、加州、美国各州');a.add_argument('--line',help='事件线，如 治理解药、治理回退、事故症状');a.add_argument('--out',type=Path);p=a.parse_args();h=json.loads(p.input.read_text(encoding='utf-8'))
 if not 2018<=p.from_year<=p.through<=2026:a.error('年份范围须在2018–2026')
 sub=select(h,p.id,p.from_year,p.through,p.level,p.query,p.track,p.family,p.jurisdiction,p.line)
 if p.out:p.out.write_text(json.dumps(sub,ensure_ascii=False,indent=1),encoding='utf-8')
 else:print(json.dumps(sub,ensure_ascii=False,indent=1))
