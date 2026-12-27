#!/usr/bin/env python3
"""Kronos K 線預測(分佈版)—— 用上游 shiyu-coder/Kronos(MIT,Copyright (c) 2025 ShiYu)抽多條獨立路徑。

為什麼自己寫:常見的包裝只抽 1 次樣本就寫「機率分佈 / 模型很有信心」,那一條路徑的最高減最低不是信賴區間。
這支:
  - 抽 N 條獨立路徑(predict_batch 放 N 份同一段資料、sample_count=1;sample_count>1 上游會把路徑平均掉)
  - 只用訊號日(含)以前的資料;除權息可還原(只往回調舊的,訊號日收盤不動)
  - 預測日期用交易日(給交易日曆就用它,沒給就跳週末),不把週末當交易日
  - 上游程式釘在固定版本;權重版本可指定,輸出會記錄用的是哪一版與發布日
  - 每一組(代號, 日)固定亂數種子,重跑結果一樣
輸出是「模型抽樣的分佈」,⛔ 未經驗證時不是目標價、不是勝率。

用法:
  python3 kronos_forecast.py selftest                          # 離線自我測試(不需要 torch)
  python3 kronos_forecast.py --data DIR --symbol 2330 --out out.json
  python3 kronos_forecast.py --data DIR --pairs pairs.json --shard 0/8 --out out.json
資料格式:DIR/{代號}.json = [{"date":"2026/12/23","open":..,"high":..,"low":..,"close":..,"volume":..}, ...](舊到新)
需要:torch、numpy、pandas、einops、huggingface_hub、safetensors、tqdm;要連得到 huggingface.co。
"""
import argparse
import bisect
import hashlib
import json
import os
import subprocess
import sys
import time

UPSTREAM_REPO = 'https://github.com/shiyu-coder/Kronos'
UPSTREAM_SHA = '67b630e67f6a18c9e9be918d9b4337c960db1e9a'
HZ = [1, 5, 10, 20]
QS = [0.10, 0.25, 0.50, 0.75, 0.90]


def norm_date(s):
    return str(s or '')[:10].replace('/', '-')


def q(sorted_vals, p):
    """分位數:排序後第 round((n−1)·p) 個(跟回測端用同一個定義)"""
    n = len(sorted_vals)
    return sorted_vals[min(n - 1, max(0, int(round((n - 1) * p))))]


def summarize(returns_by_h):
    """{天期: [每條路徑的報酬(小數)]} → 分位數 / 平均 / 路徑(百分比)"""
    out = {'q': {}, 'mean': {}, 'paths': {}}
    for h, vals in returns_by_h.items():
        v = sorted(float(x) for x in vals)
        out['q'][h] = [round(q(v, p) * 100, 3) for p in QS]
        out['mean'][h] = round(sum(v) / len(v) * 100, 3)
        out['paths'][h] = [round(x * 100, 3) for x in v]
    return out


def adjust(rows, events, asof):
    """除權息還原:asof(含)以前的除權息日,把那天以前的價格乘上 參考價 ÷ 除權息前價。
    events = [[除權息日, 金額, 類別, 除權息前價, 參考價], ...]"""
    out = [dict(r) for r in rows]
    dates = [r['date'] for r in out]
    for ev in events:
        d, pre, ref = norm_date(ev[0]), ev[3], ev[4]
        if not (d <= asof and pre and ref and pre > 0 and 0.3 < ref / pre <= 1.0):
            continue
        f = ref / pre
        for r in out[:bisect.bisect_left(dates, d)]:
            for c in ('open', 'high', 'low', 'close'):
                r[c] *= f
    return out


def future_days(calendar, last, n):
    """last 之後的 n 個交易日:日曆有的用日曆(休市日事先公告,不是偷看股價),不夠的跳週末"""
    from datetime import date, timedelta
    i = bisect.bisect_right(calendar, last)
    out = list(calendar[i:i + n])
    d = date.fromisoformat(out[-1] if out else last)
    while len(out) < n:
        d += timedelta(days=1)
        if d.weekday() < 5:
            out.append(d.isoformat())
    return out


def load_rows(path):
    with open(path, encoding='utf-8') as fh:
        raw = json.load(fh)
    rows = []
    for r in raw if isinstance(raw, list) else raw.get('data', []):
        try:
            o, h, l, c = float(r['open']), float(r['high']), float(r['low']), float(r['close'])
        except (KeyError, TypeError, ValueError):
            continue
        if not (o > 0 and h > 0 and l > 0 and c > 0):
            continue
        rows.append({'date': norm_date(r.get('date')), 'open': o, 'high': h, 'low': l, 'close': c, 'volume': float(r.get('volume') or 0)})
    return rows


def anchored(day1_pct, max_day1):
    """模型有沒有接住現價:第一天預測中位的漲跌超過市場一天最大幅度(台股 10%)= 起點就錯了,整份分佈不可用。
    max_day1 <= 0 = 不檢查(沒有漲跌停的市場自己調大或關掉)。"""
    return max_day1 <= 0 or abs(day1_pct) <= max_day1


def seed_of(sym, asof):
    return int(hashlib.sha256(f'{sym}|{asof}'.encode()).hexdigest()[:8], 16)


def upstream_dir(given):
    """給了就用;沒給就把上游釘版抓到快取(只抓那一個 commit)"""
    if given:
        return given
    d = os.path.join(os.path.expanduser('~'), '.cache', f'kronos-upstream-{UPSTREAM_SHA[:12]}')
    if not os.path.exists(os.path.join(d, 'model')):
        os.makedirs(d, exist_ok=True)
        for cmd in (['git', 'init', '-q'], ['git', 'fetch', '-q', '--depth', '1', UPSTREAM_REPO, UPSTREAM_SHA], ['git', 'checkout', '-q', 'FETCH_HEAD']):
            subprocess.run(cmd, cwd=d, check=True)
    return d


def run(a):
    sys.path.insert(0, os.path.abspath(upstream_dir(a.kronos)))
    import pandas as pd
    import torch
    from huggingface_hub import HfApi, snapshot_download
    from model import Kronos, KronosTokenizer, KronosPredictor

    api = HfApi()
    meta_rev, local = {}, {}
    for name, rev in ((a.model, a.model_rev), (a.tokenizer, a.tok_rev)):
        info = api.model_info(name, revision=rev)
        commits = api.list_repo_commits(name, revision=info.sha)
        lic = (info.card_data or {}).get('license') if info.card_data else None
        meta_rev[name] = {'sha': info.sha, 'date': commits[0].created_at.strftime('%Y-%m-%d'),
                          'first': commits[-1].created_at.strftime('%Y-%m-%d'), 'license': lic}
        local[name] = snapshot_download(name, revision=info.sha)
    print('權重版本:', json.dumps(meta_rev, ensure_ascii=False), flush=True)

    torch.set_num_threads(os.cpu_count() or 4)
    predictor = KronosPredictor(Kronos.from_pretrained(local[a.model]).eval(),
                                KronosTokenizer.from_pretrained(local[a.tokenizer]).eval(), device='cpu', max_context=512)

    div = {}
    if a.div and os.path.exists(a.div):
        with open(a.div, encoding='utf-8') as fh:
            div = json.load(fh).get('d', {})
    cal_path = a.calendar or os.path.join(a.data, '^TWII.json')
    calendar = [r['date'] for r in load_rows(cal_path)] if os.path.exists(cal_path) else []

    if a.pairs:
        with open(a.pairs, encoding='utf-8') as fh:
            pairs = [(str(s), norm_date(d)) for s, d in json.load(fh)]
    else:
        rows = load_rows(os.path.join(a.data, f'{a.symbol}.json'))
        pairs = [(a.symbol, rows[-1]['date'] if a.asof == 'latest' else norm_date(a.asof))]
    i_s, n_s = (int(x) for x in a.shard.split('/'))
    pairs = pairs[i_s::n_s]
    if a.limit:
        pairs = pairs[:a.limit]

    cache, res, skipped, t0 = {}, [], [], time.time()
    for k, (sym, asof) in enumerate(pairs):
        if sym not in cache:
            p = os.path.join(a.data, f'{sym}.json')
            cache[sym] = load_rows(p) if os.path.exists(p) else None
        rows = cache[sym]
        if not rows:
            skipped.append([sym, asof, 'no-data'])
            continue
        past = [r for r in rows if r['date'] <= asof]
        if len(past) < 120 or past[-1]['date'] != asof:
            skipped.append([sym, asof, 'short' if len(past) < 120 else 'no-bar'])
            continue
        past = adjust(past[-a.lookback:], (div.get(sym) or {}).get('h', []), asof)
        df = pd.DataFrame(past)
        x_ts = pd.Series(pd.to_datetime(df['date']))
        y_ts = pd.Series(pd.to_datetime(future_days(calendar, asof, a.pred)))
        df = df[['open', 'high', 'low', 'close', 'volume']]
        torch.manual_seed(seed_of(sym, asof))
        t1 = time.time()
        preds = predictor.predict_batch([df] * a.samples, [x_ts] * a.samples, [y_ts] * a.samples, pred_len=a.pred,
                                        T=1.0, top_p=0.9, sample_count=1, verbose=False)
        last = float(df['close'].iloc[-1])
        rets = {h: [float(p['close'].iloc[h - 1]) / last - 1 for p in preds] for h in HZ if h <= a.pred}
        item = {'s': sym, 'd': asof, 'lc': last, 'n': len(df), **summarize(rets)}
        item['ok'] = anchored(item['q'][HZ[0]][2], a.max_day1)
        res.append(item)
        if k < 3 or (k + 1) % 20 == 0:
            print(f'  {k + 1}/{len(pairs)} {sym} {asof} {time.time() - t1:.1f}s(平均 {(time.time() - t0) / (k + 1):.1f}s/組)', flush=True)

    meta = {'weights': meta_rev, 'upstream': UPSTREAM_SHA, 'samples': a.samples, 'lookback': a.lookback, 'pred': a.pred,
            'T': 1.0, 'top_p': 0.9, 'torch': torch.__version__, 'threads': torch.get_num_threads(), 'shard': a.shard,
            'sec_per_pair': round((time.time() - t0) / max(1, len(res)), 2), 'n': len(res), 'skipped': skipped,
            'max_day1': a.max_day1, 'n_unusable': sum(not r['ok'] for r in res),
            'note': '模型抽樣的分佈,未經驗證時不是目標價、不是勝率'}
    with open(a.out, 'w', encoding='utf-8') as fh:
        json.dump({'meta': meta, 'res': res}, fh, ensure_ascii=False)
    print(json.dumps({k: v for k, v in meta.items() if k != 'skipped'}, ensure_ascii=False))
    print(f'略過 {len(skipped)} 組', flush=True)
    if not a.pairs and res:
        r = res[0]
        if not r['ok']:
            print(f'  ⛔ 這次不可用:模型第一天就預測 {r["q"][HZ[0]][2]:+.1f}%(超過一天最大 {a.max_day1:g}%)= 沒接住現價,不要看它的範圍')
            return
        for h, v in r['q'].items():
            print(f'  抱 {h} 天:{a.samples} 條路徑的中間一半 {v[1]:+.1f}% ~ {v[3]:+.1f}%,八成 {v[0]:+.1f}% ~ {v[4]:+.1f}%(未驗證,僅供參考)')


def selftest():
    bad = []

    def ok(name, cond, got=''):
        print(('✅ ' if cond else '❌ ') + name + ('' if cond else f'  → {got}'))
        if not cond:
            bad.append(name)

    v = [float(i) for i in range(30)]
    ok('① 分位數:30 條的第 10 / 90 百分位 = 第 3 / 26 個', q(v, 0.10) == 3 and q(v, 0.90) == 26, (q(v, 0.10), q(v, 0.90)))
    s = summarize({20: [0.01, -0.02, 0.03, 0.0, -0.01]})
    ok('② 摘要:分位數排序、單位是 %', s['q'][20] == sorted(s['q'][20]) and s['q'][20][2] == 0.0 and s['paths'][20][0] == -2.0, s)
    rows = [{'date': d, 'open': 100, 'high': 100, 'low': 100, 'close': 100, 'volume': 1} for d in ('2026-01-02', '2026-01-05', '2026-01-06')]
    a = adjust(rows, [['2026-01-05', 5, '息', 100, 95]], '2026-01-06')
    ok('③ 除權息:只往回調(除息日以前 ×0.95),之後不動', [r['close'] for r in a] == [95.0, 100, 100], [r['close'] for r in a])
    ok('③b 除權息日在訊號日之後 → 不調(⛔ 不偷看)', [r['close'] for r in adjust(rows, [['2026-01-07', 5, '息', 100, 95]], '2026-01-06')] == [100, 100, 100])
    ok('③c 離譜的比例(參考價 > 前價)不套', [r['close'] for r in adjust(rows, [['2026-01-05', 0, '?', 100, 130]], '2026-01-06')] == [100, 100, 100])
    fd = future_days(['2026-12-31', '2027-01-04'], '2026-12-31', 3)
    ok('④ 交易日:日曆有的用日曆(跳元旦),不夠的跳週末', fd == ['2027-01-04', '2027-01-05', '2027-01-06'], fd)
    ok('④b 沒給日曆:週五之後接週一', future_days([], '2026-12-25', 2) == ['2026-12-28', '2026-12-29'], future_days([], '2026-12-25', 2))
    ok('⑤ 同一組固定種子、不同組不同', seed_of('2330', '2026-01-02') == seed_of('2330', '2026-01-02') != seed_of('2330', '2026-01-05'))
    ok('⑥ 接住現價:第一天 −3% 可用、−33% 不可用(決定性對照:關掉檢查就放行)', anchored(-3, 10) and not anchored(-33, 10) and anchored(-33, 0))
    print('\n' + ('❌ SELFTEST_FAIL ' + str(len(bad)) if bad else '✅ SELFTEST_PASS'))
    return 1 if bad else 0


def main():
    if len(sys.argv) > 1 and sys.argv[1] == 'selftest':
        return selftest()
    ap = argparse.ArgumentParser(description='Kronos K 線預測(分佈版);`selftest` 跑離線自我測試')
    ap.add_argument('--data', required=True, help='K 線資料夾({代號}.json)')
    g = ap.add_mutually_exclusive_group(required=True)
    g.add_argument('--symbol', help='單一代號')
    g.add_argument('--pairs', help='[[代號, 訊號日], ...] 的 JSON')
    ap.add_argument('--asof', default='latest', help='--symbol 用:訊號日(預設最後一根)')
    ap.add_argument('--calendar', default='', help='交易日曆 JSON(預設 data/^TWII.json)')
    ap.add_argument('--div', default='', help='除權息 JSON(可省略)')
    ap.add_argument('--kronos', default='', help='上游 repo 路徑(省略就自動抓釘版)')
    ap.add_argument('--model', default='NeoQuasar/Kronos-small')
    ap.add_argument('--model-rev', default='main')
    ap.add_argument('--tokenizer', default='NeoQuasar/Kronos-Tokenizer-base')
    ap.add_argument('--tok-rev', default='main')
    ap.add_argument('--samples', type=int, default=30)
    ap.add_argument('--lookback', type=int, default=400)
    ap.add_argument('--pred', type=int, default=20)
    ap.add_argument('--max-day1', type=float, default=10.0, help='第一天預測中位超過這個 %% 就標不可用(台股 10;0 = 不檢查)')
    ap.add_argument('--shard', default='0/1')
    ap.add_argument('--limit', type=int, default=0)
    ap.add_argument('--out', required=True)
    run(ap.parse_args())
    return 0


if __name__ == '__main__':
    sys.exit(main())
