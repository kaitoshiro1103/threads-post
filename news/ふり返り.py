#!/usr/bin/env python3
"""
ふり返り.py — seiseki/日付.json を、読める表にする（計算はここでだけする。手で足し算しない）

    python3 ふり返り.py 2026-12-27
      画面に出る表            … 振り返りを考える担当が読む（列が多い）
      seiseki/table_日付.md   … 本人がスマホで読む（列の多い表は使わない。2026年12月28日の本人の指示「スマホでも見やすいように」）

目的は「DMM TVのリンクのクリックを増やす」だけ。見る順は クリック → 案内の表示 → 話しかけの表示。
"""
import datetime
import html
import json
import os
import re
import statistics
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
BOX = os.path.join(HERE, 'seiseki')
ONE = re.compile(r'threads_talk_\d{4}_\d{4}')   # 1本ごとの印（12/27から）
GREW = 500                       # 「伸びた」の目安（publish.py の「あとからの表示」と同じ数。あとからの案内は、これをこえてから付く）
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
    # Threadsは週の境目の日を両方の週に数えることがある（12/30に見つけた。今週4＋先週2なのに2週間で4）。先週は「2週間−今週」で出す
    d['クリック']['先週'] = {k: max(0, v - d['クリック']['今週'].get(k, 0)) for k, v in c.items()}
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


def num(x):
    return '—' if x is None else format(x, ',') if isinstance(x, int) else str(x)


def compare(all_):
    """案内を「最初から」付けた話しかけと、「あとから」（はじめは案内なし。伸びたら付ける）の比べ。12/31から。冬アニメは入れない。
    出してから1日たっていない投稿は、まだ数が少ないので入れない"""
    out = {}
    for k in ('最初から', 'あとから'):
        g = [r for r in all_ if r.get('付け方') == k and r.get('_日') and r.get('表示') is not None]
        out[k] = {'本数': len(g), 'ふつうの1本': mid([r['表示'] for r in g]), '伸びた': sum(r['表示'] >= GREW for r in g),
                  '付いた': sum(bool(r['印']) for r in g), '案内の表示': sum(r.get('案内の表示') or 0 for r in g), 'クリック': sum(r.get('クリック') or 0 for r in g)}
    return out


def talk_block(r, head=''):
    """話しかけ1本ぶん。スマホで上から読める形（表にしない）"""
    if not r['印']:
        ad = '案内なし'
    elif r['クリック'] is None:
        ad = '案内は%s回見られた' % num(r.get('案内の表示'))
    else:
        ad = '案内は%s回見られて、クリック%s回' % (num(r.get('案内の表示')), num(r['クリック']))
    if r.get('あとから付けた'):
        ad += '（%s回見られてから付けた）' % num(r.get('その時の表示'))
    text = '<br>'.join(html.escape(x) for x in r['本文'].split('\n') if x.strip())
    day, clock = r['時刻'][5:].split(' ')
    return ['%s**%s回**　%s %s' % (head, num(r.get('表示')), day.replace('-', '/'), clock), '> ' + text, '>', '> 返信%s・%s' % (num(r.get('返信')), ad), '']


def fold(title, lines):
    """押すと開く所"""
    return ['<details><summary><b>%s</b></summary>' % title, ''] + lines + ['', '</details>', '']


def phone(day, d, wk, talk, ad, c, known, both, news, lost, cmp_):
    """本人がスマホで読むページ。列は3つまで。大事な物を上に、細かい物は押すと開く所に"""
    s = lambda rs, k: sum(r.get(k) or 0 for r in rs)
    a, b = '今週', '先週'
    span = '%s〜%s' % tuple(x[5:].replace('-', '/') for x in d[a])
    none = {n: [r for r in talk[n] if not r['印']] for n in wk}
    rows = [('**リンクのクリック**', lambda n: '**%s**' % num(c[n][3])), ('案内が見られた', lambda n: num(s(ad[n], '案内の表示'))),
            ('クリック率', lambda n: rate(c[n][0], s(ad[n], '案内の表示'))), ('話しかけの本数', lambda n: num(len(talk[n]))),
            ('案内ありの投稿', lambda n: num(s(ad[n], '表示'))), ('案内なしの投稿', lambda n: num(s(none[n], '表示'))),
            ('ふつうの1本', lambda n: num(mid([r.get('表示') for r in talk[n]]))),
            ('ニュースの1本', lambda n: num(mid([r.get('表示') for r in wk[n] if not r['題'].startswith('話しかけ')])))]
    L = ['### 今週の数字　%s' % span, '', '[← まとめにもどる](review_%s.md)' % day, '', '| | 今週 | 先週 |', '|---|--:|--:|']
    L += ['| %s | %s | %s |' % (k, f(a), f(b)) for k, f in rows]
    L += ['', '単位は「見られた回数」です（クリック・率・本数のほか）。', '', 'クリックの中身: 話しかけの案内 %s・固定投稿 %s・ほか %s' % tuple(num(x) for x in c[a][:3]), '']
    if any(v['本数'] for v in cmp_.values()):
        x, y = cmp_['最初から'], cmp_['あとから']
        L += ['### 案内はいつ付けるのがいい？', '', '12/31から試しています。「あとから」は、案内なしで出して、%d回をこえたら付ける形です。' % GREW, '',
              '| | 最初から | あとから |', '|---|--:|--:|']
        L += ['| %s | %s | %s |' % (t, num(x[k]), num(y[k])) for t, k in (('本数', '本数'), ('ふつうの1本', 'ふつうの1本'), ('%d回をこえた' % GREW, '伸びた'),
                                                                 ('案内が見られた', '案内の表示'), ('クリック', 'クリック'))]
        L += ['', '出して1日たった投稿だけ。冬アニメは入れていません。', '']
    top = sorted(talk[a], key=lambda r: -(r.get('表示') or 0))
    if len(top) > 6:
        L += ['### よく見られた話しかけ', '']
        for i, r in enumerate(top[:3], 1):
            L += talk_block(r, '%d位　' % i)
        L += ['### 見られなかった話しかけ', '', '日曜に出したばかりの投稿は、まだ少なく出ます。', '']
        for r in top[-3:][::-1]:
            L += talk_block(r)
    L += ['### くわしく見る（押すと開きます）', '']
    L += fold('話しかけ 全部（%d本）' % len(top), sum((talk_block(r) for r in top), []))
    t = ['ふつうの1本＝多い順に並べたときの真ん中の数。今週と先週の合計です。', '', '| 時刻 | 本数 | ふつうの1本 |', '|---|--:|--:|']
    for k in sorted({r['時刻'][11:] for r in both}):
        v = [r.get('表示') or 0 for r in both if r['時刻'][11:] == k]
        t.append('| %s | %d | %s |' % (k, len(v), num(mid(v))))
    L += fold('何時に出すと見られるか', t)
    g = ['1本ずつクリックが分かる投稿（12/27から）を、全部ためた数です。いま%d本・クリック%d回。' % (len(known), s(known, 'クリック')), '']
    if s(known, 'クリック') < ENOUGH:
        g += ['**クリックがまだ%d回より少ないので、どれが良いかは決めません。**' % ENOUGH, '']
    for title, key in (('案内の文', lambda r: r.get('案内の文')), ('時刻', lambda r: r['時刻'][11:]), ('話しかけの型', lambda r: r['型'])):
        g += ['**%sごと**' % title, '']
        for k in sorted({key(r) or '—' for r in known}):
            x = [r for r in known if (key(r) or '—') == k]
            g.append('- %s（%d本）<br>案内は%s回見られて、クリック%s回' % (k, len(x), num(s(x, '案内の表示')), num(s(x, 'クリック'))))
        g.append('')
    L += fold('案内ごとのクリック', g)
    L += fold('よく見られたニュース', ['- %s回　%s<br>%s' % (num(r.get('表示')), r['時刻'][5:].replace('-', '/'), html.escape(r['題'].replace('ニュース: ', ''))) for r in news[:5]])
    L += fold('言葉の意味', ['- **話しかけ**: 「〇〇なアニメってある？」と聞く投稿', '- **案内**: 話しかけの下に自分で付ける、DMM TVのリンクつきの返信',
                        '- **見られた回数（表示）**: 画面に出た回数', '- **案内ありの投稿**: 案内を付けた話しかけが見られた回数の合計', '- **ふつうの1本**: 多い順に並べたときの真ん中の数。飛び抜けた1本に引っぱられない', '- **クリック率**: 案内を見た回数のうち、リンクが押された割合', '- **—**: 数字がない'])
    L += ['数字を読んだ時刻: %s' % d['読んだ時刻'] + ('　読めなかった投稿: %d本' % len(lost) if lost else '')]
    return '\n'.join(L) + '\n'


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
            x = one(load(fn[:-5]))
            for r in x['投稿']:
                if r['題'].startswith('話しかけ'):
                    r['_読'] = x['読んだ時刻']
                    all_[r['id']] = r
    known = [r for r in all_.values() if r['クリック'] is not None]

    for r in all_.values():                      # 出してから1日たった投稿か（いちばん新しく読んだ時刻で見る）
        r['_日'] = (datetime.datetime.strptime(r['_読'], '%Y-%m-%d %H:%M') - datetime.datetime.strptime(r['時刻'], '%Y-%m-%d %H:%M')).total_seconds() >= 86400
    cmp_ = compare(all_.values())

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
    if any(v['本数'] for v in cmp_.values()):
        L += ['', '## 8. 案内の付け方くらべ（12/31からの分を全部ためた数。出して1日たった投稿だけ・冬アニメは入れない）', '',
              '| | 本数 | 話しかけの表示（真ん中） | %d回をこえた本数 | 案内が付いた本数 | 案内の表示 | クリック | クリック率 |' % GREW, '|---|---|---|---|---|---|---|---|']
        L += ['| %s | %d | %d | %d | %d | %d | %d | %s |' % (k, v['本数'], v['ふつうの1本'], v['伸びた'], v['付いた'], v['案内の表示'], v['クリック'], rate(v['クリック'], v['案内の表示'])) for k, v in cmp_.items()]
        L += ['', '見られ方の比べは「%d回をこえた本数」と「真ん中」で見る（あとからの案内は%d回をこえてから付くので、こえたかどうかには影響しない）' % (GREW, GREW)]
    lost = [r for r in d['投稿'] if '読めなかった' in r]
    if lost:
        L += ['', '読めなかった投稿: %d本' % len(lost)]
    text = '\n'.join(L) + '\n'
    with open(os.path.join(BOX, 'table_%s.md' % day), 'w', encoding='utf-8') as f:
        f.write(phone(day, d, wk, talk, ad, c, known, both, news, lost, cmp_))
    print(text)
    return 0


if __name__ == '__main__':
    sys.exit(main())
