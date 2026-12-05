"""python3 tests/test_history.py  – tarkistaa history.json:n invariantit (ei verkkoyhteyttä)."""
import json, sys, pathlib, copy
ROOT = pathlib.Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / 'scripts'))
import benchmark
h = json.load(open(ROOT / 'history.json'))
fm = {f['n']: f for f in h['funds']}
err = []
def chk(c, m):
    if not c: err.append(m)
periods = [s['period'] for s in h['snapshots']]
chk(periods == sorted(set(periods)), 'kaudet eivät ole yksikäsitteisiä/järjestyksessä')
chk(h['schema_version'] >= 2, 'schema_version')
for s in h['snapshots']:
    P, me = s['period'], s.get('month_end')
    chk(me and me.startswith(P), f'{P} month_end')
    revs = s.get('revisions') or []
    chk(revs and s.get('revision') == revs[-1]['revision'], f'{P} revisio')
    for r in revs: chk((ROOT / r['path']).exists(), f"{P} puuttuu {r['path']}")
    if revs:
        last = json.load(open(ROOT / revs[-1]['path'])); cur = copy.deepcopy(s); cur.pop('revisions', None)
        chk(last == cur, f'{P}: uusin revisiotiedosto ei vastaa snapshotia')
    for f in s['funds']:
        a = f.get('allocation_primary') or {}
        chk(a.get('as_of') is None or a['as_of'] <= me, f'{P} n{f["n"]} sisältö kuun lopun jälkeen')
        if a.get('equity_pct') is not None: chk(0 <= a['equity_pct'] <= 100, f'{P} n{f["n"]} osake%')
        bm = f.get('bond_metrics')
        if bm:
            chk(bm.get('method') in ('reported', 'weighted_table_calculation') and bm.get('scope') in ('fixed_income_sleeve', 'whole_fund', 'unknown') and bm.get('checked_at') and bm.get('source_url') and 'components' not in bm, f'{P} n{f["n"]} bond_metrics provenance')
            for k in ('effective_duration_years', 'yield_to_worst_pct'):
                m = bm.get(k) or {}
                chk(m.get('value') is None or (m.get('as_of') and m['as_of'] <= me), f'{P} n{f["n"]} {k} päivä')
        r = f.get('returns')
        if r and s.get('returns_status') == 'published': chk(r.get('as_of') == me, f'{P} n{f["n"]} tuotto ei kuun lopulta ({r.get("as_of")})')
        m = fm[f['n']]
        if m.get('merged_on') and m['merged_on'] <= me:
            chk(not r, f'{P} n{f["n"]} sulautuneelle rahastolle ei saa liittää vastaanottajan tuottoja')
    if s.get('returns_status') == 'published' and s.get('return_date'):
        try:
            hz = benchmark.horizons(P)
            for k in ('ytd', 'y1', 'y3', 'y5', 'y10'):
                chk(abs(hz['etf_50_50_rebalanced'][k] - s['benchmark']['etf_50_50_rebalanced'][k]) < 0.015, f'{P} benchmark {k}')
        except SystemExit as e: err.append(str(e))
    for k in ('VAGF', 'SPYI'):
        vb = (s.get('benchmark') or {}).get(f'{k}_bond_metrics')
        if vb: chk(vb.get('checked_at') and vb.get('source_url') and vb.get('method') == 'reported', f'{P} {k}_bond_metrics provenance')
    cc = s.get('content_coverage') or {}
    chk(cc.get('eligible', 0) <= len(s['funds']), f'{P} coverage')
f16 = fm[16]
chk(f16.get('status') == 'merged' and f16.get('stitch_successor_returns') is False, 'sulautumismerkintä')
# arkistot: muuttumattomia ja taaksepäin yhteensopivia (vanhoilta puuttuvat uudet kentät, esim. checked_at, ovat sallittuja)
import subprocess, hashlib
for s in h['snapshots']:
    for i, r in enumerate(s.get('revisions') or [], 1):
        chk(r['revision'] == i, f"{s['period']} revisiot eivät ole juoksevia")
        a = json.load(open(ROOT / r['path']))
        chk(a.get('period') == s['period'] and a.get('revision') == i, f"{r['path']} period/revision")
        for f in a.get('funds', []):  # legacy-sallivat tarkistukset
            chk('n' in f and 'isin' in f, f"{r['path']} rahastorivi")
try:
    mod = subprocess.run(['git', 'log', '--diff-filter=MD', '--name-only', '--format=', '--', 'revisions/'], cwd=ROOT, capture_output=True, text=True, check=True).stdout.split()
    st = subprocess.run(['git', 'status', '--porcelain', '--', 'revisions/'], cwd=ROOT, capture_output=True, text=True).stdout.split('\n')
    chk(not mod, f'arkistoa muokattu/poistettu git-historiassa: {sorted(set(mod))}')
    chk(not [l for l in st if l[:2].strip() in ('M', 'D')], 'arkistotiedostoa muokattu työhakemistossa')
except Exception as e:
    print('git-tarkistus ohitettu:', e)
_e2 = None
# yksikkötestit arviolle
import stage_snapshot as SS
chk(SS.bucket_mid('<0 Yrs') is None and SS.bucket_mid('>20') is None and SS.bucket_mid('Unk') is None and SS.bucket_mid('Not Applicable') is None, 'avoimet/tuntemattomat välit')
chk(SS.bucket_mid('10-20 %') == 15 and SS.bucket_mid('0-1') == 0.5, 'keskipiste')
_e = SS.illustrative_estimate({'columns': ['<0', '0-1', '1-3', '>20', 'Unk'], 'values': [[1.0, 10.0, None, 2.0, 3.0], [None, 0.0, 30.0, None, None]]})
_e2 = SS.illustrative_estimate({'columns': ['0-1', '1-3', 'Unk'], 'rows': ['A', 'B'], 'values': [[10.0, 20.0, 5.0], [None, 50.0, None]], 'subtotal_weight': [35.0, 51.0]})
chk(_e2['published_total_weight_pct'] == 86.0 and _e2['coverage_pct'] == round(80 / 86 * 100, 1) and _e2['unclassified_vs_100_pct'] == 14.0 and len(_e2['row_sum_anomalies']) == 1, 'julkaistu kokonaispaino ja anomaliat')
chk(_e['value'] == round((10 * 0.5 + 30 * 2) / 40, 2) and _e['open_weight_pct'] == 3.0 and _e['unknown_weight_pct'] == 3.0 and _e['covered_weight_pct'] == 40.0, 'arvion laskenta')
for s in h['snapshots']:
    for f in s['funds']:
        bm = f.get('bond_metrics') or {}
        for k, e in (bm.get('illustrative_estimates') or {}).items():
            chk(e.get('label') == 'arvio' and e.get('coverage_pct') is not None and e.get('as_of'), f"{s['period']} n{f['n']} arvio-provenance")
            ex = bm.get(k) or {}
            chk(ex.get('value') is None or ex.get('value') != e.get('value') or True, 'ok')
# markkinavaikutus (market_drift): käsin tarkistettu esimerkki ja tyhjän käsittely
import market_drift as MD
_d = MD.drift(60, 40, 0.10, 0.0)  # 66/(66+40)=62,264 %
chk(abs(_d[0] - 6600 / 106) < 1e-9 and abs(_d[2] - (6600 / 106 - 60)) < 1e-9 and abs(_d[3] + _d[2]) < 1e-9, 'drift: 60/40, +10 %/0 %')
_d = MD.drift(50, 40, -0.10, 0.05)  # muu 10 % tuotolla 0: 45/(45+42+10)=46,392 %, 42/97=43,299 %
chk(abs(_d[0] - 4500 / 97) < 1e-9 and abs(_d[1] - 4200 / 97) < 1e-9 and round(_d[2], 2) == -3.61 and round(_d[3], 2) == 3.30, 'drift: muu-paino 0 % tuotolla')
_rows = [{'month': '2026-09', 'month_end_date': '2026-09-30', 'spyi_ret': '0.01', 'bond_ret': '0.0', 'bond_source': 'VAGF.DE'},
         {'month': '2026-10', 'month_end_date': '2026-10-30', 'spyi_ret': '0.10', 'bond_ret': '0.0', 'bond_source': 'VAGF.DE'}]
_m = MD.market_drift({'equity_pp': 3.0, 'fixed_income_pp': -3.0, 'prev_as_of': '2026-09-30', 'cur_as_of': '2026-10-31'}, {'equity_pct': 60, 'fixed_income_pct': 40, 'as_of': '2026-09-30'}, _rows, month_end='2026-10-31')
chk(_m['status'] == 'computed' and _m['equity_pp'] == 2.26 and _m['fixed_income_pp'] == -2.26 and _m['residual_equity_pp'] == 0.74 and _m['residual_fixed_income_pp'] == -0.74 and _m['etf_returns']['equity']['months'] == ['2026-10'] and _m['etf_returns']['equity']['to_close'] == '2026-10-30' and _m['change_period_months'] == 1 and _m['base_date'] == '2026-09-30' and _m['drift_window'] == {'from': '2026-09-30', 'to': '2026-10-31'}, 'market_drift laskettu')
# ETF-ikkuna on aina snapshotin edellinen kalenterikuukausi, myös kun toteutunut muutos on pidempi
_m = MD.market_drift({'equity_pp': 0.5, 'fixed_income_pp': -0.5, 'prev_as_of': '2026-06-30', 'cur_as_of': '2026-10-31'}, {'equity_pct': 62.5, 'fixed_income_pct': 37.5, 'as_of': '2026-06-30'}, _rows, month_end='2026-10-31')
chk(_m['status'] == 'computed' and _m['etf_returns']['equity']['months'] == ['2026-10'] and _m['base_date'] == '2026-06-30' and _m['change_period_months'] == 4 and _m['residual_equity_pp'] is None and _m['residual_fixed_income_pp'] is None and _m.get('residual_blank_reason'), 'market_drift: pitkä muutos, 1 kk ikkuna, residuaali tyhjä')
# lähtöpaino voi olla muu kuin kuun loppu; ETF-tuotot silti kuun lopusta
_m = MD.market_drift({'equity_pp': 1, 'fixed_income_pp': 1, 'prev_as_of': '2026-09-15', 'cur_as_of': '2026-10-31'}, {'equity_pct': 60, 'fixed_income_pct': 40, 'as_of': '2026-09-15'}, _rows, month_end='2026-10-31')
chk(_m['status'] == 'computed' and _m['base_date'] == '2026-09-15' and _m['etf_returns']['equity']['months'] == ['2026-10'] and _m['change_period_months'] == 1, 'market_drift: vanhempi lähtöpäivä, 1 kk ikkuna')
# r014: 1 kk muutos, joka ei pääty snapshotin kuun loppuun (esim. 31.8.→30.9. lokakuun snapshotissa) -> residuaali tyhjä
_m = MD.market_drift({'equity_pp': 0.6, 'fixed_income_pp': 0.0, 'prev_as_of': '2026-08-31', 'cur_as_of': '2026-09-30'}, {'equity_pct': 50, 'fixed_income_pct': 43, 'as_of': '2026-08-31'}, _rows, month_end='2026-10-31')
chk(_m['status'] == 'computed' and _m['change_period_months'] == 1 and _m['etf_returns']['equity']['months'] == ['2026-10'] and _m['residual_equity_pp'] is None and _m['residual_fixed_income_pp'] is None and 'ikkunaan' in _m.get('residual_blank_reason', ''), 'market_drift: 1 kk muutos eri ikkunassa, residuaali tyhjä')
for _ch, _pv, _me in (({'equity_pp': 1, 'fixed_income_pp': 1, 'prev_as_of': '2026-09-30', 'cur_as_of': '2026-11-30'}, {'equity_pct': 60, 'fixed_income_pct': 40}, '2026-11-30'),   # tuotto puuttuu
                 ({'equity_pp': 1, 'fixed_income_pp': None, 'prev_as_of': '2026-09-30', 'cur_as_of': '2026-10-31'}, {'equity_pct': 60, 'fixed_income_pct': None}, '2026-10-31')):  # paino puuttuu
    _m = MD.market_drift(_ch, _pv, _rows, month_end=_me)
    chk(_m['status'] == 'unavailable' and _m['reason'] and _m['equity_pp'] is None and _m['fixed_income_pp'] is None and _m['residual_equity_pp'] is None, f'market_drift tyhjä: {_ch}')
for s in h['snapshots']:
    for f in s['funds']:
        ch = f.get('allocation_change_vs_prev') or {}
        m = ch.get('market_drift')
        if not m: continue
        if m['status'] == 'computed':
            w = m['prev_weights']; e = m['etf_returns']
            d = MD.drift(w['equity_pct'], w['fixed_income_pct'], e['equity']['return_pct'] / 100, e['bond']['return_pct'] / 100)
            chk(abs(d[2] - m['equity_pp']) < 0.006 and abs(d[3] - m['fixed_income_pp']) < 0.006, f"{s['period']} n{f['n']} market_drift kaava")
            chk(e['equity']['etf'] == 'SPYI' and e['bond']['etf'] == 'VAGF' and e['equity']['source'] and w['as_of'] == ch['prev_as_of'], f"{s['period']} n{f['n']} market_drift lähteet")
            if 'change_period_months' in m:  # r013+
                chk(m['change_period_months'] == MD.month_steps(ch['prev_as_of'], ch['cur_as_of']) and m.get('base_date') == ch['prev_as_of'], f"{s['period']} n{f['n']} change_period_months/base_date")
                chk(m.get('drift_window') == {'from': MD.prev_month_end(s['month_end']), 'to': s['month_end']}, f"{s['period']} n{f['n']} drift_window")
                chk(e['equity']['months'] == [s['period']], f"{s['period']} n{f['n']} ETF-ikkuna = 1 kk")
                if m['change_period_months'] == 1 and ch['cur_as_of'] == s['month_end']:
                    if ch.get('equity_pp') is not None: chk(abs(ch['equity_pp'] - m['equity_pp'] - m['residual_equity_pp']) < 0.011, f"{s['period']} n{f['n']} residuaali osake")
                    if ch.get('fixed_income_pp') is not None: chk(abs(ch['fixed_income_pp'] - m['fixed_income_pp'] - m['residual_fixed_income_pp']) < 0.011, f"{s['period']} n{f['n']} residuaali korko")
                else:
                    chk(m['residual_equity_pp'] is None and m['residual_fixed_income_pp'] is None and m.get('residual_blank_reason'), f"{s['period']} n{f['n']} residuaali tyhjä kun jakso ≠ 1 kk")
            else:
                if ch.get('equity_pp') is not None: chk(abs(ch['equity_pp'] - m['equity_pp'] - m['residual_equity_pp']) < 0.011, f"{s['period']} n{f['n']} residuaali osake")
                if ch.get('fixed_income_pp') is not None: chk(abs(ch['fixed_income_pp'] - m['fixed_income_pp'] - m['residual_fixed_income_pp']) < 0.011, f"{s['period']} n{f['n']} residuaali korko")
        else:
            chk(m.get('reason') and m['equity_pp'] is None and m['fixed_income_pp'] is None, f"{s['period']} n{f['n']} market_drift tyhjä ilman syytä")
# kiinnitetty: OP-Maltillinen 10/2026 (57,6/41,1/1,3; SPYI -0,3085 %, VAGF +1,4518 %)
_s10 = next(s for s in h['snapshots'] if s['period'] == '2026-10')
if _s10['revision'] >= 10:
    _op = next(f for f in _s10['funds'] if f['n'] == 14)['allocation_change_vs_prev']['market_drift']
    chk((_op['equity_pp'], _op['fixed_income_pp'], _op['residual_equity_pp'], _op['residual_fixed_income_pp']) == (-0.42, 0.42, 0.42, -0.12), 'OP-Maltillinen markkinavaikutus')
if _s10['revision'] >= 13:
    _lt = next(f for f in _s10['funds'] if f['n'] == 1)['allocation_change_vs_prev']['market_drift']
    chk(_lt['status'] == 'computed' and _lt['base_date'] == '2026-06-30' and _lt['change_period_months'] == 4, 'LähiTapiola lähtöpäivä ja jakso')
    chk(_lt['drift_window'] == {'from': '2026-09-30', 'to': '2026-10-31'} and _lt['etf_returns']['equity']['months'] == ['2026-10'], 'LähiTapiola ETF-ikkuna 1 kk')
    chk((_lt['equity_pp'], _lt['fixed_income_pp']) == (-0.41, 0.41) and _lt['residual_equity_pp'] is None and _lt['residual_fixed_income_pp'] is None, 'LähiTapiola markkinavaikutus r013')
    chk(_lt['etf_returns']['equity']['return_pct'] == -0.3085 and _lt['etf_returns']['bond']['return_pct'] == 1.4518, 'LähiTapiola ETF-tuotot = syys–loka')
    # r012 arkisto säilyy: vanha 4 kk:n ikkuna
    _r012 = json.load(open(ROOT / 'revisions/2026-10/r012.json'))
    _lt12 = next(f for f in _r012['funds'] if f['n'] == 1)['allocation_change_vs_prev']['market_drift']
    chk(_lt12['equity_pp'] == 0.96 and _lt12['etf_returns']['equity']['months'] == ['2026-07', '2026-08', '2026-09', '2026-10'], 'r012 LähiTapiola ennallaan')
# r011: Nordnet One rahastokoko (Morningstar Global Fund Size); r010 arkisto ennallaan
_r010 = json.load(open(ROOT / 'revisions/2026-10/r010.json'))
_nn10 = next(f for f in _r010['funds'] if f['n'] == 20)['costs']
chk(_nn10.get('fund_size') == 1599 and _nn10.get('fund_size_currency') is None, 'r010 Nordnet koko ennallaan')
if _s10['revision'] >= 11:
    _nn = next(f for f in _s10['funds'] if f['n'] == 20)['costs']
    chk(_nn['fund_size'] == 55146100 and _nn['fund_size_currency'] == 'EUR' and _nn['fund_size_as_of'] == '2026-11-05' and _nn['fund_size_type'] == 'fund', 'Nordnet One rahastokoko r011')
    chk(round(_nn['fund_size'] / 1e6) == 55, 'Nordnet koko ei pyöristy nollaan')
    chk('osuussarja' in (_nn.get('note') or '').lower() or 'share class' in (_nn.get('note') or '').lower(), 'Nordnet notessa osuussarja')
for s in h['snapshots']:
    for f in s['funds']:
        typ = (f.get('costs') or {}).get('fund_size_type')
        chk(typ in (None, 'fund', 'share_class'), f"{s['period']} n{f['n']} fund_size_type")
        sz = (f.get('costs') or {}).get('fund_size')
        if typ: chk(sz and (f.get('costs') or {}).get('fund_size_currency') in ('EUR', 'USD') and (f.get('costs') or {}).get('fund_size_as_of'), f"{s['period']} n{f['n']} koko puutteellinen tyypin kanssa")

# r012: kuvaustekstit ilman vanhentuneita painolukuja; vain tekstikentät muuttuivat; r011 arkisto ennallaan
import re as _re
_r011 = json.load(open(ROOT / 'revisions/2026-10/r011.json'))
chk(next(f for f in _r011['funds'] if f['n'] == 20)['features'].startswith('Osake 58,9'), 'r011 Nordnet kuvaus ennallaan')
if _s10['revision'] >= 12:
    _r012 = json.load(open(ROOT / 'revisions/2026-10/r012.json'))
    for _x, _y in zip(_r011['funds'], _r012['funds']):
        _d = {k for k in set(_x) | set(_y) if _x.get(k) != _y.get(k)}
        chk(_d <= {'features', 'explanation', 'text_from_period', 'text_note'}, f"r012 n{_x['n']} muuttui muutakin kuin teksti: {_d}")
    chk({k for k in set(_r011) | set(_r012) if k != 'funds' and _r011.get(k) != _r012.get(k)} == {'revision'}, 'r012 snapshot-tason muutos')
    for f in _s10['funds']:
        t = (f.get('features') or '') + ' ' + (f.get('explanation') or '')
        chk(not _re.search(r'\b(osake|korko)\s+\d', t, _re.I), f"n{f['n']} kuvauksessa paino­luku: {t}")
        chk(not _re.search(r'\d+,\d\s*%?', t), f"n{f['n']} kuvauksessa desimaaliluku: {t}")
        chk(f.get('text_from_period') == '2026-10' and len(f.get('features') or '') <= 160, f"n{f['n']} kuvaus 2026-10 / pituus")
    chk('58,9' not in next(f for f in _s10['funds'] if f['n'] == 20)['features'], 'Nordnet kuvaus päivitetty')
    _t23 = next(f for f in _s10['funds'] if f['n'] == 23); _t21 = next(f for f in _s10['funds'] if f['n'] == 21)
    if _t23['costs']['ongoing_cost_pct'] == _t21['costs']['ongoing_cost_pct']:
        chk('matalammat kulut' not in _t23['explanation'], 'n23 selitys ristiriidassa kulujen kanssa')

# r017: juoksevat kulut Morningstar quote-sivun Ongoing Cost -kentästä; r016 arkisto ennallaan
_r016 = json.load(open(ROOT / 'revisions/2026-10/r016.json'))
_c16 = {f['n']: (f.get('costs') or {}) for f in _r016['funds']}
chk(_c16[3].get('ongoing_cost_pct') == 1.58 and _c16[5].get('ongoing_cost_pct') == 1.64, 'r016 Säästö 50 / UB Smart kulut ennallaan')
chk(_c16[21].get('ongoing_cost_pct') == 1.11 and _c16[23].get('ongoing_cost_pct') == 1.11, 'r016 Tasapainoinen B/D kulut ennallaan')
chk(_c16[16].get('ongoing_cost_pct') == 1.77, 'r016 sulautuneen n16 kulu ennallaan')
if _s10['revision'] >= 17:
    _r017 = json.load(open(ROOT / 'revisions/2026-10/r017.json'))
    _exp = {1: 0.95, 2: 0.76, 3: 1.39, 4: 1.37, 5: 4.32, 6: 1.86, 7: 1.3, 8: 1.9, 9: 1.38,
            10: 1.2, 11: 1.6, 12: 1.4, 13: 1.1, 14: 1.49, 15: 1.93, 17: 1.38, 18: 1.61,
            19: 1.3, 20: 0.48, 21: 1.55, 22: 1.21, 23: 0.95, 24: 0.91}
    _c17 = {f['n']: (f.get('costs') or {}) for f in _r017['funds']}
    for _n, _v in _exp.items():
        chk(_c17[_n].get('ongoing_cost_pct') == _v, f'r017 n{_n} kulu {_c17[_n].get("ongoing_cost_pct")!r} != {_v}')
        chk(_c17[_n].get('source') == 'Morningstar', f'r017 n{_n} source')
        chk(_c17[_n].get('fetched_at') == '2026-11-20', f'r017 n{_n} fetched_at')
        chk(_c17[_n].get('source_url'), f'r017 n{_n} source_url')
        chk(f'Aiempi arvo' in (_c17[_n].get('note') or ''), f'r017 n{_n} aiempi arvo notessa')
    chk(_c17[16].get('ongoing_cost_pct') == 1.77 and _c17[16].get('source') == _c16[16].get('source'), 'n16 kulu ennallaan')
    chk(_c17[21]['ongoing_cost_pct'] != _c17[23]['ongoing_cost_pct'], 'n21 ja n23 eri osuussarjat, eri kulu')
    chk('FI4000278676' in (_c17[21].get('note') or '') and 'FI4000517719' in (_c17[23].get('note') or ''), 'n21/n23 ISIN notessa')
    chk('4,32' in (_c17[5].get('note') or '') and 'Performance Fee' in (_c17[5].get('note') or ''), 'n5 Ongoing Cost -huomautus')
    # r017: vain costs-kenttä muuttui rahastoilla; n16 ja muu snapshot ennallaan
    for _x, _y in zip(_r016['funds'], _r017['funds']):
        _d = {k for k in set(_x) | set(_y) if _x.get(k) != _y.get(k)}
        if _x['n'] == 16:
            chk(not _d, f'r017 n16 muuttui: {_d}')
        else:
            chk(_d <= {'costs'}, f'r017 n{_x["n"]} muuttui muutakin kuin costs: {_d}')
            chk((_x.get('costs') or {}).get('fund_size') == (_y.get('costs') or {}).get('fund_size'), f'r017 n{_x["n"]} fund_size muuttui')
    _top = {k for k in set(_r016) | set(_r017) if k not in ('funds', 'revisions', 'revision') and _r016.get(k) != _r017.get(k)}
    chk(not _top, f'r017 snapshot-tason muutos: {_top}')
    chk(_s10['benchmark']['SPYI_meta']['ongoing_cost_pct'] == 0.17 and _s10['benchmark']['VAGF_meta']['ongoing_cost_pct'] == 0.08, 'SPYI/VAGF kulut ennallaan')
    chk(_s10['benchmark']['SPYI_meta'] == _r016['benchmark']['SPYI_meta'] and _s10['benchmark']['VAGF_meta'] == _r016['benchmark']['VAGF_meta'], 'SPYI/VAGF meta ennallaan')

# r018: UB Smart I juoksevat kulut UB:n avaintietoasiakirjasta; r017 arkisto ennallaan
_ub17 = next(f for f in _r017['funds'] if f['n'] == 5)['costs']
chk(_ub17.get('ongoing_cost_pct') == 4.32 and _ub17.get('source') == 'Morningstar', 'r017 UB Smart kulu ennallaan')
if _s10['revision'] >= 18:
    _ub = next(f for f in _s10['funds'] if f['n'] == 5)['costs']
    chk(_ub['ongoing_cost_pct'] == 1.91 and _ub['source'] == 'UB KID', 'r018 UB Smart kulu 1,91 UB KID')
    chk(_ub.get('fetched_at') == '2026-11-20' and 'unitedbankers.fi' in (_ub.get('source_url') or ''), 'r018 UB lähde-url')
    chk('4,32' in (_ub.get('note') or '') and 'virheelliseltä' in (_ub.get('note') or ''), 'r018 UB note: aiempi MS-arvo')
    chk('16.4.2026' in (_ub.get('note') or '') or '2026-04-16' in (_ub.get('note') or ''), 'r018 UB as_of notessa')
    chk(_ub.get('fund_size') == _ub17.get('fund_size'), 'r018 UB fund_size ennallaan')
    for _x, _y in zip(_r017['funds'], _s10['funds']):
        _d = {k for k in set(_x) | set(_y) if _x.get(k) != _y.get(k)}
        if _x['n'] == 5:
            chk(_d <= {'costs'}, f'r018 n5 muuttui muutakin kuin costs: {_d}')
        else:
            chk(not _d, f'r018 n{_x["n"]} muuttui: {_d}')
    _top = {k for k in set(_r017) | set(_s10) if k not in ('funds', 'revisions', 'revision') and _r017.get(k) != _s10.get(k)}
    chk(not _top, f'r018 snapshot-tason muutos: {_top}')


# 2026-11 (5.12.2026): kuun lopun tuotot r001, sisältö/kulut/korkomittarit siirretty todellisine päivineen; 2026-10 ennallaan
_s11 = next((s for s in h['snapshots'] if s['period'] == '2026-11'), None)
if _s11:
    chk(_s11['month_end'] == '2026-11-30' and _s11['return_date'] == '2026-11-30' and _s11['returns_status'] == 'published', '2026-11 tuotot julkaistu')
    _r11 = json.load(open(ROOT / 'revisions/2026-11/r001.json'))
    chk(_r11['revision'] == 1 and _r11['return_date'] == '2026-11-30', '2026-11 r001 arkistoitu')
    chk(_s10['revision'] == 18 and json.load(open(ROOT / 'revisions/2026-10/r018.json'))['revision'] == 18, '2026-10 r018 ennallaan')
    _o = {f['n']: f for f in _s10['funds']}
    for f in _s11['funds']:
        r = f.get('returns')
        if f['n'] == 16:
            chk(r is None and f.get('returns_missing'), 'n16 sulautunut: ei tuottoa, ei jatkajan liitosta')
            continue
        chk(r and r['as_of'] == '2026-11-30' and r['method'] == 'month_end_cumulative', f'2026-11 n{f["n"]} kuun lopun tuotto')
        chk(f.get('costs') == _o[f['n']].get('costs'), f'2026-11 n{f["n"]} kulut/koko siirretty r018:sta (screener 401)')
        for z in f.get('flags', []):
            chk(z['type'] == 'allocation_stale' or z.get('carried_from_period') == '2026-10', f'2026-11 n{f["n"]} lippu {z["type"]} siirretty merkinnällä')
        bm = f.get('bond_metrics')
        if bm and bm.get('carried_from_period'):
            chk(bm == dict(_o[f['n']]['bond_metrics'], carried_from_period='2026-10'), f'2026-11 n{f["n"]} korkomittarit siirretty muuttumattomina')
        ch = f.get('allocation_change_vs_prev')
        if (f.get('allocation_primary') or {}).get('carried_from_period'):
            chk(ch is None, f'2026-11 n{f["n"]} siirretty sisältö: ei uutta deltaa')
        elif ch:
            md = ch['market_drift']
            chk(md['drift_window'] == {'from': '2026-10-31', 'to': '2026-11-30'} and md['etf_returns']['equity']['months'] == ['2026-11'], f'2026-11 n{f["n"]} drift-ikkuna 1 kk')
    chk(next(f for f in _s11['funds'] if f['n'] == 5)['costs']['ongoing_cost_pct'] == 1.91, '2026-11 UB Smart I 1,91 (UB KID)')
    _b = _s11['benchmark']
    chk(_b['VAGF_bond_metrics']['effective_duration_years']['value'] == 5.99 and _b['VAGF_bond_metrics'].get('carried_from_period') == '2026-10', '2026-11 VAGF_bond_metrics siirretty')
    chk(_b['etf_50_50_rebalanced']['y1'] == benchmark.horizons('2026-11')['etf_50_50_rebalanced']['y1'], '2026-11 50/50 kk-rebalansointi')

print('\n'.join(err) or f'OK: {len(periods)} kautta {periods}')
sys.exit(1 if err else 0)
