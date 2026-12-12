"""Independent re-extraction of Spanish broiler Campylobacter MIC histograms from official reports.

2016, 2018, 2020: EFSA national reports for Spain (column-aligned tables).
2022, 2024: MAPA programme reports, annex 'CMI Campylobacter jejuni / coli'.
Compares with spain_histograms.csv cell by cell. Shares no code with the earlier transcription.
"""
import math
import re
import sys

import pandas as pd

D = './data/spain_pdf/'
ALPHA_DRUGS = ['CIP', 'ERY', 'GEN', 'NAL', 'STR', 'TET']  # EFSA tables list substances alphabetically


def key(sign, mic):
    return sign, round(math.log2(mic))


def parse_label(tok):
    tok = tok.replace(',', '.')
    for s in ('<=', '≤'):
        if tok.startswith(s):
            return '<=', float(tok[len(s):])
    if tok.startswith('>'):
        return '>', float(tok[1:])
    return '=', float(tok)


def efsa_tables(year, species='jejuni'):
    lines = open(f'{D}efsa_es{year}.txt', encoding='utf-8').read().split('\n')
    title = f'Antimicrobial susceptibility testing of Campylobacter {species} in Gallus gallus (fowl) - broilers'
    starts = [i for i, l in enumerate(lines) if title in l]
    out = []
    for s in starts:
        block = lines[s:s + 90]
        head = ' '.join(block[:8])
        ntest = next(l for l in block if 'N of tested isolates' in l)
        cols = [(m.start(), m.end(), int(m.group())) for m in re.finditer(r'\d+', ntest.split('N of tested isolates')[1])]
        off = ntest.index('N of tested isolates') + len('N of tested isolates')
        centers = [off + (a + b) / 2 for a, b, _ in cols]
        hist = {d: {} for d in ALPHA_DRUGS[:len(cols)]}
        hl = next(l for l in block if 'Highest limit' in l)
        highest = [float(x) for x in re.findall(r'[\d.]+', hl.split('Highest limit')[1])]
        started = False
        for l in block[block.index(ntest) + 1:]:
            if l.startswith('Spain - ') or l.startswith('Table '):
                break
            m = re.match(r'^\s*(?:N\s+)?((?:<=|>)?\d+(?:\.\d+)?)\s{2,}(.*)$', l)
            if not m:
                continue
            started = True
            lab = parse_label(m.group(1))
            for mm in re.finditer(r'\d+', l[m.start(2):]):
                c = m.start(2) + (mm.start() + mm.end()) / 2
                j = min(range(len(centers)), key=lambda k: abs(centers[k] - c))
                if abs(centers[j] - c) > 6:
                    raise ValueError(f'{year}: unassigned value at {c} in line: {l}')
                hist[ALPHA_DRUGS[j]][key(*lab)] = hist[ALPHA_DRUGS[j]].get(key(*lab), 0) + int(mm.group())
        n = [c[2] for c in cols]
        out.append(dict(head=head, n=n, highest=highest, hist=hist))
    return out


MAPA_DRUG = {'Cloranfenicol': 'CHL', 'Ciprofloxacina': 'CIP', 'Ertapenem': 'ETP', 'Eritromicina': 'ERY',
             'Gentamicina': 'GEN', 'Tetraciclina': 'TET'}
NUM = r'(?:≤|>)?\d+(?:,\d+)?'


def mapa_tables(year, species):
    txt = open(f'{D}es{year}.txt', encoding='utf-8').read().split('\n')
    sec = {'jejuni': '2.- CMI Campylobacter jejuni', 'coli': '3.- CMI Campylobacter coli'}[species]
    nxt = {'jejuni': '3.- CMI Campylobacter coli', 'coli': '4.- CMI'}[species]
    i0 = max(i for i, l in enumerate(txt) if l.strip().startswith(sec))
    i1 = next(i for i in range(i0 + 1, len(txt)) if txt[i].strip().startswith(nxt))
    res, drug, inb, total = {}, None, False, {}
    for l in txt[i0:i1]:
        s = l.strip()
        if s in MAPA_DRUG:
            drug, inb = MAPA_DRUG[s], False
            continue
        if drug is None:
            continue
        if s.startswith('Pollos de engorde'):
            toks = re.findall(NUM, s[len('Pollos de engorde'):])
            inb = True
            res.setdefault(drug, {})
            le = [i for i, t in enumerate(toks) if t.startswith('≤')]
            if le:
                mi = le[0]
            elif len(toks) >= 4:
                mi = 1
            elif len(toks) == 3 and ',' in toks[2]:
                mi = 0
            else:
                mi = 1
            lab = parse_label(toks[mi]); res[drug][key(*lab)] = res[drug].get(key(*lab), 0) + int(toks[mi + 1])
            continue
        if s.startswith('Pavos') or s.startswith('Gallinas') or s.startswith('Especie'):
            inb = False
            continue
        if inb and s.startswith('Total'):
            total[drug] = int(re.findall(r'\d+', s)[0]); inb = False
            continue
        if inb:
            toks = re.findall(NUM, s)
            if len(toks) in (2, 3) and re.fullmatch(NUM, s.split()[0]):
                lab = parse_label(toks[0]); res[drug][key(*lab)] = res[drug].get(key(*lab), 0) + int(toks[1])
    for d, h in res.items():
        assert sum(h.values()) == total[d], (year, species, d, sum(h.values()), total[d])
    return res, total


def main():
    ref = pd.read_csv('./data/spain_histograms.csv')
    extracted = {}
    for y in (2016, 2018, 2020):
        tabs = [t for t in efsa_tables(y) if 'Objective sampling' in t['head'] and 'Official sampling' in t['head']]
        t = max(tabs, key=lambda t: t['n'][0])
        for d, h in t['hist'].items():
            n = t['n'][ALPHA_DRUGS.index(d)]
            assert sum(h.values()) == n, (y, d, sum(h.values()), n)
            extracted[('jejuni', y, d)] = (h, n)
    for y in (2022, 2024):
        for sp in ('jejuni', 'coli'):
            h, tot = mapa_tables(y, sp)
            for d, hh in h.items():
                extracted[(sp, y, d)] = (hh, tot[d])
    mism, compared = [], 0
    for (sp, y, d), g in ref.groupby(['species', 'year', 'drug']):
        if (sp, y, d) not in extracted:
            mism.append((sp, y, d, 'not extracted'))
            continue
        h, n = extracted[(sp, y, d)]
        r = {key(s, m): int(c) for s, m, c in zip(g.sign, g.mic, g['count'])}
        compared += 1
        if r != h or int(g.n.iloc[0]) != n:
            mism.append((sp, y, d, 'csv', sorted(r.items()), 'pdf', sorted(h.items()), int(g.n.iloc[0]), n))
    print('histograms compared:', compared, 'of', ref.groupby(['species', 'year', 'drug']).ngroups)
    print('mismatches:', len(mism))
    for m in mism:
        print(m)


if __name__ == '__main__':
    main()
