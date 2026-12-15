import json,re,urllib.request,pathlib,sys
R=pathlib.Path('/workspace/tv-repo'); out=R/'data/raw/2026-11/ms_security_details_20261215'
h=json.load(open(R/'history.json'))
ids={f['n']:re.search(r'funds/(0P\w+)/',f['ms_url']).group(1) for f in h['funds'] if f.get('status')!='merged'}
res={}
for n,i in ids.items():
    u=f"https://lt.morningstar.com/api/rest.svc/klr5zyak8x/security_details/{i}?viewId=MFsnapshot&idtype=msid&responseViewFormat=json&languageId=en-GB&locale=en-GB&currencyId=EUR"
    try: raw=urllib.request.urlopen(u,timeout=40).read()
    except Exception as e: print(n,i,'ERR',e); continue
    d=json.loads(raw)[0]; (out/f'n{n}_{i}.json').write_bytes(raw)
    p=d['Portfolios'][0]; 
    def bv(typ,sp):
        for a in p['AssetAllocations']:
            if a['Type']==typ and a['SalePosition']==sp: return {b['Type']:b['Value'] for b in a['BreakdownValues']}
    def m(v): return None if v is None else dict(stocks=v.get('1'),bonds=v.get('3'),preferred=v.get('5'),convertible=v.get('6'),cash=v.get('7'),other=v.get('8'))
    res[n]=dict(secid=d['Id'],isin=d['Isin'],date=p['Date'][:10],net=m(bv('MorningStarDefault','N')),long=m(bv('MorningStarDefault','L')),oc=d.get('OngoingCharge'))
    print(n,d['Isin'],res[n]['date'],{k:round(v,2) if v is not None else None for k,v in (res[n]['net'] or {}).items()},res[n]['oc'])
json.dump(res,open(out/'summary.json','w'),indent=1)
