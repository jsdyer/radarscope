"""Publish a dated, inert Radar directory. Never execute patterns or handle visitor data."""
import json
import os
from collect import ROOT, encode, now, request, sha, LICENCE

SOURCE = '/radar/bots'
PAGE = 1000

def fetch(read):
    bots = {}
    for offset in range(0, 20000, PAGE):
        page = read(SOURCE, {'limit':PAGE, 'offset':offset})['bots']
        if not isinstance(page, list) or len(page)>PAGE:
            raise ValueError('Invalid directory page')
        for row in page:
            slug = row['slug']
            if type(slug) is not str or not slug or slug in bots:
                raise ValueError('Non-unique Radar identifier')
            bots[slug] = row
        if len(page) < PAGE:
            if not bots:
                raise ValueError('Empty Radar response')
            return bots
    raise ValueError('Directory truncated')

def field(value):
    if not isinstance(value,str) or not value.strip() or len(value)>200 or any(ord(ch)<32 for ch in value):
        raise ValueError('Invalid directory field')
    return value.strip()

def project(bots, previous, date):
    old = {e['id']:e for e in previous.get('entries',[])}
    if len(bots)<0.85*len(old) or previous.get('asOf','')>date:
        raise ValueError('Unexpected fall or date regression. Check provider before replacing.')
    entries=[]
    names=set()
    for slug, row in sorted(bots.items()):
        name=field(row['name'])
        if name in names:
            name += ' (' + field(slug) + ')'
        names.add(name)
        patterns=row['userAgentPatterns']
        if not isinstance(patterns,list) or any(type(x)!=str for x in patterns):
            raise ValueError('Invalid Radar declarations')
        facts=dict(id=field(slug),name=name,operator=field(row['operator'] or 'Unlisted'),
                   category=field(row['category']),patternCount=len(patterns),
                   signature=sha(encode(sorted(patterns)))[:24])
        before=old.get(slug,{})
        changed=any(before.get(k)!=v for k,v in facts.items())
        entries.append(dict(**facts,first=before.get('first',date),changed=date if changed else before['changed']))
    removed=[r for r in previous.get('removed',[]) if r['id'] not in bots]
    removed.extend(dict(id=key,name=old[key]['name'],date=date) for key in sorted(old.keys()-bots.keys()))
    return dict(asOf=date,total=len(entries),entries=entries,removed=removed,
                source='Cloudflare Radar',license=LICENCE)

def main():
    target=ROOT/'data/directory.json'
    prior=json.loads(target.read_text()) if target.exists() else {}
    date=now()[:10]
    if prior.get('asOf')==date:
        return
    token=os.environ['CLOUDFLARE_RADAR_API_TOKEN']
    if not token.strip():
        raise ValueError('Missing Radar credential')
    bots=fetch(lambda path,params:request(path,params,token.strip())[0])
    result=project(bots,prior,date)
    content=encode(result)
    temp=target.with_suffix('.tmp')
    temp.write_bytes(content)
    temp.replace(target)
    print('Validated', result['total'], 'Cloudflare Radar entries for', date)

if __name__=='__main__':
    main()
