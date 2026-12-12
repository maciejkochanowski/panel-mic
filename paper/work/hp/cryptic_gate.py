"""Gate: reproduce CRyPTIC compendium (PLoS Biol 2022, Table 1 and text) from the reuse table."""
import pandas as pd
from cryptic_load import load, DRUGS

PUB_TOTAL = dict(INH=12070, RIF=12099, EMB=12158, LEV=12163, MXF=12194, AMI=12072, KAN=12130,
                 BDQ=12068, CFZ=12049, DLM=11927, LZD=12189, ETH=12132, RFB=12150)
PUB_HIGH = dict(INH=9519, RIF=8955, EMB=7506, LEV=7774, MXF=6785, AMI=8973, KAN=9333,
                BDQ=8536, CFZ=7763, DLM=8095, LZD=7141, ETH=8821, RFB=10042)
PUB_R = dict(BDQ=109, CFZ=525, DLM=186, LZD=156)

d = load()
rows = []
for g in DRUGS:
    tot = d[g + '_MIC'].notna().sum()
    high = (d[g + '_PHENOTYPE_QUALITY'] == 'HIGH').sum()
    r = (d[g + '_BINARY_PHENOTYPE'] == 'R').sum()
    rows.append((g, tot, PUB_TOTAL[g], tot - PUB_TOTAL[g], high, PUB_HIGH[g], high - PUB_HIGH[g], r, PUB_R.get(g)))
t = pd.DataFrame(rows, columns=['drug', 'total', 'pub_total', 'd_total', 'high', 'pub_high', 'd_high', 'R', 'pub_R'])
print(t.to_string(index=False))
print('sum total', t.total.sum(), 'pub 157401 | sum high', t.high.sum(), 'pub 109243')
