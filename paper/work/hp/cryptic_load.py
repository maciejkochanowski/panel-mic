"""Load CRyPTIC reuse table, attach plate design from the sample index, report structure."""
import json, re, sys, collections
import pandas as pd

D = './data/cryptic/'
DRUGS = ['AMI','BDQ','CFZ','DLM','EMB','ETH','INH','KAN','LEV','LZD','MXF','RIF','RFB']

def load():
    d = pd.read_csv(D + 'CRyPTIC_reuse_table_20240917.csv')
    ix = json.load(open(D + 'cryptic-index_20231027.json', encoding='utf-8'))
    plate = {}
    for v in ix.values():
        m = re.search(r'UKMYC\d', v.get('plate_image') or '')
        if m:
            plate[v['filename']] = m.group(0)
    d['PLATE'] = d['VCF'].str.replace('../reproducibility/', '', regex=False).map(plate)
    return d

def parse(s):
    """Return (sign, value) with sign in {'<=', '=', '>'}; None if missing."""
    if pd.isna(s):
        return None
    s = str(s).strip()
    for sg in ('<=', '>'):
        if s.startswith(sg):
            return sg, float(s[len(sg):])
    return '=', float(s)

if __name__ == '__main__':
    d = load()
    print('rows', len(d), 'plate counts', d['PLATE'].value_counts(dropna=False).to_dict())
    for g in DRUGS:
        for pl in ['UKMYC5', 'UKMYC6']:
            v = d.loc[d.PLATE == pl, g + '_MIC'].dropna().map(parse)
            le = sorted({x[1] for x in v if x[0] == '<='})
            gt = sorted({x[1] for x in v if x[0] == '>'})
            eq = sorted({x[1] for x in v if x[0] == '='})
            print(f'{g} {pl}: n={len(v)} <= {le} | numeric {eq[:1]}..{eq[-1:]} ({len(eq)} levels) | > {gt}')
