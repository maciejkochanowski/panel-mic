"""CRyPTIC analyses of the written plan (ANALYSIS_PLAN_CRyPTIC.md, sha256 b817f648...); unclear readings of the
sensitivity analysis S2 are defined in counts()."""
import json
import sys
from collections import Counter

import pandas as pd

sys.path.insert(0, './work')
from rule import decision  # noqa: E402
from cryptic_load import load, parse, DRUGS  # noqa: E402

U5 = dict(AMI=8, BDQ=2, CFZ=4, DLM=1, EMB=8, ETH=8, INH=1.6, KAN=16, LEV=8, LZD=2, MXF=4, RIF=4, RFB=2)
U6 = dict(AMI=16, BDQ=1, CFZ=2, DLM=0.5, EMB=32, ETH=8, INH=12.8, KAN=16, LEV=8, LZD=4, MXF=4, RIF=8, RFB=2)
EXT = [g for g in DRUGS if U6[g] > U5[g]]
CON = [g for g in DRUGS if U6[g] < U5[g]]
PS = [0.90, 0.95, 0.99]
OUT = './work/hp/out/'


def long_table(d):
    rows = []
    for g in DRUGS:
        sub = d.loc[d.PLATE.notna() & d[g + '_MIC'].notna(), ['UNIQUEID', 'PLATE', g + '_MIC', g + '_PHENOTYPE_QUALITY']]
        for uid, pl, s, q in sub.itertuples(index=False):
            sg, v = parse(s)
            rows.append((uid.split('.subj')[0], pl, g, sg, v, q))
    return pd.DataFrame(rows, columns=['site', 'plate', 'drug', 'sign', 'mic', 'quality'])


def counts(df, U, variant):
    """Return n, A, M at ceiling U for one unit under the given counting variant."""
    if variant == 'S1':
        df = df[df.quality == 'HIGH']
    above = (df['sign'] == '>') | ((df['sign'] == '=') & (df.mic > U + 1e-9))
    if variant == 'S2':
        # S2 counts low-quality readings reported at U or above U as unclear; with the error of the dilution test of
        # about one doubling dilution such readings may lie on either side of U. S2 Appendix (section 4) compares this
        # with other definitions, including the plan's (which also named readings at U/2).
        near = above | ((df['sign'] == '=') & (abs(df.mic - U) < 1e-9))
        amb = (df.quality == 'LOW') & near
        return len(df), int((above & ~amb).sum()), int(amb.sum())
    return len(df), int(above.sum()), 0


def cause(A, M, n, p):
    dec = decision(A, M, n, p)
    if dec == 'unresolved':
        return 'unresolved: too few isolates' if A + M == 0 else 'unresolved: readings above U'
    return dec


def main():
    L = long_table(load())
    res = {'audit': [], 'info': [], 'prior': []}
    for variant in ['primary', 'S1', 'S2']:
        # 1. audit
        for (g, pl, site), df in L.groupby(['drug', 'plate', 'site']):
            U = U5[g] if pl == 'UKMYC5' else U6[g]
            n, A, M = counts(df, U, variant)
            if n == 0:
                continue
            for p in PS:
                res['audit'].append(dict(variant=variant, drug=g, plate=pl, site=site, U=U, n=n, A=A, M=M, p=p,
                                         status=decision(A, M, n, p)))
        # 2. information added (same isolates)
        for g in EXT + CON:
            pl, Ua, Ub = ('UKMYC6', U5[g], U6[g]) if g in EXT else ('UKMYC5', U5[g], U6[g])
            for site, df in L[(L.drug == g) & (L.plate == pl)].groupby('site'):
                na, Aa, Ma = counts(df, Ua, variant)
                nb, Ab, Mb = counts(df, Ub, variant)
                if na == 0:
                    continue
                for p in PS:
                    ca, cb = cause(Aa, Ma, na, p), cause(Ab, Mb, nb, p)
                    da, db = decision(Aa, Ma, na, p), decision(Ab, Mb, nb, p)
                    # arithmetic guarantees used as code checks
                    if g in EXT:
                        assert not (da == 'within' and db != 'within'), (g, site, p)
                        assert not (ca == 'unresolved: too few isolates' and db != 'unresolved'), (g, site, p)
                        assert Ab + Mb <= Aa + Ma
                    else:
                        assert not (da == 'above' and db != 'above'), (g, site, p)
                        assert Ab >= Aa
                    res['info'].append(dict(variant=variant, change='extension' if g in EXT else 'contraction', drug=g,
                                            site=site, n=na, U_old=U5[g], U_new=U6[g], A_old=Aa, M_old=Ma, A_new=Ab, M_new=Mb,
                                            p=p, old=ca, new=db))
        # 3. previous design predicts next design (different isolates)
        for g in DRUGS:
            for site in sorted(set(L[(L.drug == g) & (L.plate == 'UKMYC5')].site) & set(L[(L.drug == g) & (L.plate == 'UKMYC6')].site)):
                d5 = L[(L.drug == g) & (L.plate == 'UKMYC5') & (L.site == site)]
                d6 = L[(L.drug == g) & (L.plate == 'UKMYC6') & (L.site == site)]
                n5, A5, M5 = counts(d5, U5[g], variant)
                n6, A6, M6 = counts(d6, U6[g], variant)
                if n5 == 0 or n6 == 0:
                    continue
                n6old, A6old, M6old = counts(d6, U5[g], variant)
                # share6_above_U5: share of the UKMYC6 readings above the UKMYC5 ceiling U5. Not observable where the
                # UKMYC6 panel stops below U5 (contracted drugs BDQ, CFZ, DLM: a reading ">U6" may lie at or below U5),
                # so it is empty (NA) there; counting ">U6" as above U5 would give the share above U6 instead.
                share6 = float('nan') if g in CON else A6old / n6
                for p in PS:
                    res['prior'].append(dict(variant=variant, drug=g,
                                             change='extension' if g in EXT else 'contraction' if g in CON else 'unchanged',
                                             site=site, n5=n5, A5=A5, M5=M5, n6=n6, A6=A6, M6=M6,
                                             share5_above_U5=A5 / n5, share6_above_U5=share6,
                                             comparable=0.5 <= n6 / n5 <= 2, p=p,
                                             pred=cause(A5, M5, n5, p), outcome=decision(A6, M6, n6, p)))
    import os
    os.makedirs(OUT, exist_ok=True)
    for k, v in res.items():
        pd.DataFrame(v).to_csv(OUT + f'cryptic_{k}.csv', index=False, lineterminator='\n')
    print({k: len(v) for k, v in res.items()})


if __name__ == '__main__':
    main()
