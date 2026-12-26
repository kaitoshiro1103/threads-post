#!/usr/bin/env python3
"""
ふり返り.py — seiseki/日付.json を、読める表にする（計算はここでだけする。手で足し算しない）

    python3 ふり返り.py 2026-12-27        # 表を出して seiseki/table_日付.md にも書く

目的は「DMM TVのリンクのクリックを増やす」だけ。見る順は クリック → 案内の表示 → 話しかけの表示。
"""
import json
import os
import re
import statistics
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
BOX = os.path.join(HERE, 'seiseki')
ONE = re.compile(r'threads_talk_\d{4}_\d{4}')   # 1本ごとの印（12/27から）
ENOUGH = 20                      # 文どうしを比べてよいクリックの数（これより少なければ、差は偶然かもしれない）


def load(day):
    with open(os.path.join(BOX, '%s.json' % day), encoding='utf-8') as f:
        return json.load(f)


def kata(r):
    """話しかけの型。予約に書いていない昔の分は、その日の news.json の本文と照らす"""
    if r.get('型'):
        return r['型']
    try:
        with open(os.path.join(HERE, 'out', r['時刻'][:10], 'news.json'), encoding='utf-8') as f:
            for t in json.load(f).get('話しかけ', []):
                if t['本文'][:25] == r['本文'][:25]:
                    return t.get('型') or '？'
    except (OSError, ValueError):
        pass
    return '？'


def rate(c, v):
    return '%.2f%%' % (100 * c / v) if v else '—'


def mid(xs):
    xs = [x for x in xs if x is not None]
    return int(statistics.median(xs)) if xs else 0


def one(d):
    """1つ1つの投稿のクリック。日付入りの印（12/27から）は1本ずつ分かる。前の印は時刻ごとにしか分からない"""
    c = d['クリック']['2週間']
    for r in d['投稿']:
        r['クリック'] = c.get(r['印'], 0) if ONE.fullmatch(r['印'] or '') else None
        r['型'] = kata(r) if r['題'].startswith('話しかけ') else ''
    return d


def ours(c):
    """話しかけの案内と固定投稿のクリック（DMM TVのページへ行ったものだけ）"""
    talk = sum(v for k, v in c.items() if k.startswith('threads_talk'))
    pin = sum(v for k, v in c.items() if k.startswith('threads_pin'))
    page = sum(v for k, v in c.items() if k not in ('そのほかのサイト', 'ブログのほかのページ'))
    return talk, pin, page - talk - pin, page


def main():
    if len(sys.argv) != 2:
        print(__doc__)
        return 1
    day = sys.argv[1]
    d = one(load(day))
    L = ['# 数字の表 %s（読んだ時刻 %s）' % (day, d['読んだ時刻']), '']
    wk = {n: [r for r in d['投稿'] if d[n][0] <= r['時刻'][:10] <= d[n][1]] for n in ('今週', '先週')}
    L += ['## 1. 全体（クリックは「その週に押された数」）', '',
          '| | 今週 %s〜%s | 先週 %s〜%s |' % tuple(x[5:].replace('-', '/') for x in d['今週'] + d['先週']), '|---|---|---|']
    c = {n: ours(d['クリック'][n]) for n in wk}
    talk = {n: [r for r in wk[n] if r['題'].startswith('話しかけ')] for n in wk}
    ad = {n: [r for r in talk[n] if r['印']] for n in wk}
    s = lambda rs, k: sum(r.get(k) or 0 for r in rs)
    for name, f in (('**DMM TVのリンクのクリック（全部）**', lambda n: c[n][3]),
                    ('　うち 話しかけの案内', lambda n: c[n][0]), ('　うち 固定投稿', lambda n: c[n][1]),
                    ('　うち ほか（1作品紹介など）', lambda n: c[n][2]),
                    ('案内の返信が見られた数', lambda n: s(ad[n], '案内の表示')),
                    ('案内のクリック率', lambda n: rate(c[n][0], s(ad[n], '案内の表示'))),
                    ('案内を付けた話しかけの本数と表示', lambda n: '%d本・%d' % (len(ad[n]), s(ad[n], '表示'))),
                    ('案内の無い話しかけの本数と表示', lambda n: '%d本・%d' % (len(talk[n]) - len(ad[n]), s(talk[n], '表示') - s(ad[n], '表示'))),
                    ('話しかけ1本の表示（真ん中）', lambda n: mid([r.get('表示') for r in talk[n]])),
                    ('ニュース1本の表示（真ん中）', lambda n: mid([r.get('表示') for r in wk[n] if not r['題'].startswith('話しかけ')]))):
        L.append('| %s | %s | %s |' % (name, f('今週'), f('先週')))

    # ここから下は、今までの全部の週をためて見る（同じ投稿は、いちばん新しく読んだ数を使う）
    all_ = {}
    for fn in sorted(os.listdir(BOX)):
        if fn.endswith('.json') and fn[:-5] <= day:
            for r in one(load(fn[:-5]))['投稿']:
                if r['題'].startswith('話しかけ'):
                    all_[r['id']] = r
    known = [r for r in all_.values() if r['クリック'] is not None]

    def group(title, key, rows):
        L.extend(['', title, '', '| | 本数 | 話しかけの表示（真ん中） | 案内の表示 | クリック | クリック率 |', '|---|---|---|---|---|---|'])
        for k in sorted({key(r) or '—' for r in rows}):
            g = [r for r in rows if (key(r) or '—') == k]
            v, cl = s(g, '案内の表示'), s(g, 'クリック')
            L.append('| %s | %d | %d | %d | %d | %s |' % (k, len(g), mid([r.get('表示') for r in g]), v, cl, rate(cl, v)))
    L += ['', '---', '', '**下の3つは、1本ずつクリックが分かる投稿（12/27から）を全部ためた数。いま %d本・クリック %d**' % (len(known), s(known, 'クリック'))]
    if s(known, 'クリック') < ENOUGH:
        L.append('→ **クリックがまだ%d未満なので、文どうし・型どうしの勝ち負けは決めない**（差は偶然かもしれない）。案内の表示を増やすことを先にする' % ENOUGH)
    group('## 2. 案内の文ごと', lambda r: r.get('案内の文'), known)
    group('## 3. 時刻ごと', lambda r: r['時刻'][11:], known)
    group('## 4. 話しかけの型ごと', lambda r: r['型'], known)
    both = talk['今週'] + talk['先週']           # 12/26までの分はクリックが1本ずつ分からないので、表示だけを出す
    L += ['', '## 5. 時刻ごとの見られ方（今週と先週の話しかけ全部。クリックは数えていない）', '', '| | 本数 | 話しかけの表示（真ん中） | いちばん多い | いちばん少ない |', '|---|---|---|---|---|']
    for k in sorted({r['時刻'][11:] for r in both}):
        v = [r.get('表示') or 0 for r in both if r['時刻'][11:] == k]
        L.append('| %s | %d | %d | %d | %d |' % (k, len(v), mid(v), max(v), min(v)))
    L += ['', '## 6. 今週の話しかけ（表示の多い順）', '', '| 日時 | 型 | 話しかけの表示 | 返信 | 案内の文 | 案内の表示 | クリック | 本文 |', '|---|---|---|---|---|---|---|---|']
    for r in sorted(talk['今週'], key=lambda r: -(r.get('表示') or 0)):
        L.append('| %s | %s | %s | %s | %s | %s | %s | %s |' % (
            r['時刻'][5:], r['型'], r.get('表示', '—'), r.get('返信', '—'), r.get('案内の文') or ('昔の文' if r['印'] else 'なし'),
            r.get('案内の表示', '—'), '—' if r['クリック'] is None else r['クリック'], r['本文'].replace('\n', ' ／ ')))
    news = sorted((r for r in wk['今週'] if not r['題'].startswith('話しかけ')), key=lambda r: -(r.get('表示') or 0))
    L += ['', '## 7. 今週のニュースで、よく見られた5本', ''] + ['- %s　%s（表示 %s）' % (r['時刻'][5:], r['題'], r.get('表示', '—')) for r in news[:5]]
    lost = [r for r in d['投稿'] if '読めなかった' in r]
    if lost:
        L += ['', '読めなかった投稿: %d本' % len(lost)]
    text = '\n'.join(L) + '\n'
    with open(os.path.join(BOX, 'table_%s.md' % day), 'w', encoding='utf-8') as f:
        f.write(text)
    print(text)
    return 0


if __name__ == '__main__':
    sys.exit(main())
