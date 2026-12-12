"""Independent recount of n and A per drug x plate x site, sharing no code with cryptic_analysis.py."""
import csv
import json
import re
import sys

IDX = './data/cryptic/cryptic-index_20231027.json'
TAB = './data/cryptic/CRyPTIC_reuse_table_20240917.csv'
CEIL = {'UKMYC5': dict(AMI=8, BDQ=2, CFZ=4, DLM=1, EMB=8, ETH=8, INH=1.6, KAN=16, LEV=8, LZD=2, MXF=4, RIF=4, RFB=2),
        'UKMYC6': dict(AMI=16, BDQ=1, CFZ=2, DLM=0.5, EMB=32, ETH=8, INH=12.8, KAN=16, LEV=8, LZD=4, MXF=4, RIF=8, RFB=2)}

plate_of = {}
for rec in json.load(open(IDX, encoding='utf-8')).values():
    m = re.search(r'UKMYC[56]', rec.get('plate_image') or '')
    if m:
        plate_of[rec['filename']] = m.group(0)

tally = {}
with open(TAB, newline='', encoding='utf-8') as fh:
    for row in csv.DictReader(fh):
        plate = plate_of.get(row['VCF'][len('../reproducibility/'):])
        if plate is None:
            continue
        site = row['UNIQUEID'].split('.subj')[0]
        for drug, U in CEIL[plate].items():
            s = row[drug + '_MIC'].strip()
            if s in ('', 'NA'):
                continue
            key = (drug, plate, site)
            n, a = tally.get(key, (0, 0))
            is_above = s.startswith('>') or (not s.startswith('<=') and float(s) > U + 1e-9)
            tally[key] = (n + 1, a + int(is_above))

json.dump({'|'.join(k): v for k, v in tally.items()}, open(sys.argv[1], 'w', encoding='utf-8', newline='\n'))
print(len(tally), 'units')
