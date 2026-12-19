"""Independent recount of NARMS strata (n, A, M) from the raw long file, standard library only.

Rules restated from the data-flow table (S1 Table), implemented without pandas and without the earlier code:
plate present (plate code CVM3AGPF read as CMV3AGPF); drug codes CIP2/SUF dropped; (plate, drug) in the registry; taxon in the 7 eligible taxa;
source present; sign in {=, <=, >} with numeric MIC; isolate ID present; an ID must map to one
(taxon, source, year, state); identical readings collapsed; ID-drug pairs with more than one distinct
reading dropped. A = '>' at or above U, or a numeric value above U; M = '>' below U.
"""
import csv
import gzip
from collections import Counter, defaultdict

RAW = './data/narms_fda_long.csv.gz'
REG = './data/narms_plate_registry.csv'

U = {}
with open(REG, newline='', encoding='utf-8') as fh:
    for r in csv.DictReader(fh):
        U[(r['plate'], r['drug'])] = float(r['U'])


def taxon(genus, species):
    if genus == 'Salmonella':
        return 'Salmonella'
    if genus == 'Escherichia' and species == 'coli':
        return 'E. coli'
    if genus == 'Enterococcus' and species in ('faecalis', 'faecium', 'hirae'):
        return 'E. ' + species
    if genus == 'Campylobacter' and species in ('jejuni', 'coli'):
        return 'C. ' + species
    return None


rows = []
with gzip.open(RAW, 'rt', newline='', encoding='utf-8') as fh:
    for r in csv.DictReader(fh):
        plate, drug = r['PLATE'], r['drug']
        if plate == 'CVM3AGPF':
            plate = 'CMV3AGPF'
        if not plate or drug in ('CIP2', 'SUF') or (plate, drug) not in U:
            continue
        tx = taxon(r['GENUS_NAME'], r['SPECIES'])
        if tx is None or not r['SOURCE'] or r['sign'] not in ('=', '<=', '>'):
            continue
        try:
            v = float(r['mic'])
        except ValueError:
            continue
        iid = r['ISOLATE_ID'].strip()
        if not iid:
            continue
        rows.append((iid, tx, r['SOURCE'], r['YEAR'], r['STATE'], plate, drug, r['sign'], v))

meta = defaultdict(set)
for iid, tx, src, yr, st, *_ in rows:
    meta[iid].add((tx, src, yr, st))
rows = [x for x in rows if len(meta[x[0]]) == 1]
rows = list(dict.fromkeys((iid, tx, src, yr, st, pl, dr, sg, v) for iid, tx, src, yr, st, pl, dr, sg, v in rows))
per = Counter((x[0], x[6]) for x in rows)
rows = [x for x in rows if per[(x[0], x[6])] == 1]

S = defaultdict(lambda: [0, 0, 0])
for iid, tx, src, yr, st, pl, dr, sg, v in rows:
    u = U[(pl, dr)]
    s = S[(pl, dr, tx, src, int(yr))]
    s[0] += 1
    if (sg == '>' and v >= u) or (sg != '>' and v > u):
        s[1] += 1
    elif sg == '>' and v < u:
        s[2] += 1

print('readings', len(rows), 'isolates', len({x[0] for x in rows}), 'strata', len(S))
ref = {}
with open('./data/narms_strata_audit.csv', newline='', encoding='utf-8') as fh:
    for r in csv.DictReader(fh):
        ref[(r['PLATE'], r['drug'], r['taxon'], r['SOURCE'], int(r['YEAR']))] = [int(r['n']), int(r['A']), int(r['M'])]
missing = set(ref) ^ set(S)
diff = [k for k in ref if k in S and ref[k] != S[k]]
print('strata only in one of the two:', len(missing), '| strata with different n/A/M:', len(diff))
for k in list(missing)[:5] + diff[:5]:
    print(k, ref.get(k), S.get(k))
