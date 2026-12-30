#!/usr/bin/env python3
"""
publish.py — できたニュースを「見せる」「予約する」

  python3 publish.py 見せる 2026-11-17     # README.md を作り直す（スマホで開いて、画像を保存する所）
  python3 publish.py 予約 2026-11-17       # Threadsの予約（../queue.json）に入れる。設定.json の「投稿する」が true のときだけ

置き場所はリポジトリ threads-post の news/。予約は1つ上の queue.json と images/ に書く
（そこから先は、前からある post.py が時刻どおりに出す）。
"""
import datetime
import json
import os
import re
import sys
import unicodedata
import urllib.parse

from PIL import Image

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
OUT = os.path.join(HERE, 'out')
JST = datetime.timezone(datetime.timedelta(hours=9))
# 出す時刻。ニュースは大事な順に並んでいるので、人が多い時刻から先に埋める。20時は1作品紹介の時刻なので使わない
SLOTS = ['07:30', '12:15', '19:00', '21:00', '18:00', '08:30', '22:00', '17:00', '11:30', '13:30', '09:30', '15:00', '10:30']
SUMMARY_SLOT = '22:30'
# 「アニメ好きの1人」の話しかけ。1日4本（2026年12月24日に2本→4本）。news.json の並びの順に、下の時刻から埋める。
# 話しかけには、自分の返信としてDMM TVの案内を付ける（2026年12月23日の本人の指示。12/26から4本とも）。本文には宣伝を入れない。
# 時刻と、どの時刻にどの文を付けるかは 話しかけ.json に書いてあり、毎週日曜の振り返り（振り返り手順.md）で変わる。
# 文そのものはここだけ。本人がOKした文だけを入れる。数字は公式の申込ページで確かめたもの（11/18）
# 全部やめるときは 設定.json の「話しかけに案内」を false にする
TALK_DEFAULT = {'時刻': ['12:30', '21:30', '18:30', '08:00'],
                '案内': {'12:30': '3年連続1位', '21:30': '今夜から一気見', '18:30': '探してみてほしい', '08:00': '探してみてほしい'},
                '5本目からの案内': ['探してみてほしい', '3年連続1位'],      # 2026年12月27日の本人の指示「付ける」。順に使い回す。[] なら付けない
                '半分はあとから': True, 'あとからの表示': 500}      # 2026年12月30日の本人の指示「試す」。下の late_slots()
MIN_AD = 3              # 最初から案内を付ける話しかけは、1日にいちばん少なくて3本（本人「リンク付きを毎日3回は出したい」）
REPLY = {
    '3年連続1位': '''新作アニメの見放題作品数が3年連続1位のDMM TV
初めてなら14日間無料で、期間中にやめればお金はかかりません
登録のやり方はここ(ad)
''',
    '探してみてほしい': '''気になったアニメ、DMM TVで探してみてほしい
Webからの登録で月550円、初めてなら14日間無料
登録のやり方はここ(ad)
''',
    '今夜から一気見': '''今夜から一気見したい人へ
DMM TVは初めてなら14日間無料。期間中にやめれば0円です
登録のやり方はここ(ad)
''',
    # 冬アニメの話しかけに付ける文（2026年12月27日。本人「リンクはリプ欄に載せたい」）。どちらを付けるかは日付で決まる（冬アニメ.json の「案内」）
    # 前の期の見放題は12/26にDMM TVの検索で、冬の配信は公式サイトで確かめた
    '冬の前に見直したい': '''続きが始まる前に見直したい人へ
ワンパンマン、シャンフロ、SAKAMOTO DAYSの前の期は、DMM TVで見放題です
初めてなら14日間無料。期間中にやめれば0円です
登録のやり方はここ(ad)
''',
    '冬アニメをどこで見る': '''冬アニメをどこで見るか迷ってる人へ
ワンパンマンの続きもシャンフロ3期も、DMM TVで見れます
初めてなら14日間無料。期間中にやめれば0円です
登録のやり方はここ(ad)
''',
}
WINTER_TAIL = '''
初めてなら14日間無料。期間中にやめれば0円です
登録のやり方はここ(ad)
'''
WINTER = '冬アニメ'         # 話しかけの型の名前。期間・本数・時刻・作品の表は 冬アニメ.json
# リンクの印（ref）は1本ごとに変える（threads_talk_月日_時刻）。どの投稿から押されたかが1本ずつ分かる
LINK = 'https://manga31500.com/dmmtv-pro/?ref=threads_talk_%s_%s'
# 冬アニメの2本だけは、冬アニメのページ（冬アニメ.json の「ページ」）へ。印 ref は必ずリンクのいちばん最後に置く（数字.py がそこを読む）
# 1日の合計は「設定.json の 1日の本数」（10本。2026年12月26日の本人の指示「毎日10本は出すように」）。
# ニュースが少ない日は、足りない分を話しかけで埋める。5本目からの話しかけは下の時刻（ほかの話しかけと離れた所から）に出す
DAY_N = 10
TALK_EXTRA = ['15:00', '10:30', '17:00', '13:30', '09:30', '22:00', '11:30']
KEEP_DAYS = 14          # README に並べる日数


def load(path, default):
    try:
        with open(path, encoding='utf-8') as f:
            return json.load(f)
    except FileNotFoundError:
        return default


def settings():
    return load(os.path.join(HERE, '設定.json'), {'投稿する': False})


def winter(date):
    """その日が冬アニメの期間なら 冬アニメ.json の中身、ちがえば None"""
    d = load(os.path.join(HERE, '冬アニメ.json'), None)
    return d if d and d['期間'][0] <= date <= d['期間'][1] else None


def winter_one(date):
    """その日の18:30に出す「1作品だけ」の投稿（冬アニメ.json の「1作品」）。無い日は None"""
    return ((winter(date) or {}).get('1作品') or {}).get(date)


def is_one(date, text):
    one = winter_one(date)
    return bool(one) and one['本文'].strip() == text.strip()


def winter_reply(date, text):
    """冬アニメの話しかけに付ける (名前, 文)。1作品だけの投稿なら同じ作品の文、ほかは日付で変わる文。
    投稿とリプ欄を同じ作品にそろえるのは、2026年12月27日に本人が出した手本（X @newbickle2023）から"""
    w = winter(date)
    if is_one(date, text):
        name = winter_one(date)['作品']
        return '冬・' + name, w['見放題'][name] + WINTER_TAIL
    name = next((name for last, name in w['案内'] if date <= last and name in REPLY), None)
    return name, REPLY.get(name)


def talk_link(date, slot, text='', winter_talk=False):
    """案内の最後に付けるリンク。冬アニメの話しかけは冬アニメのページへ（1作品の投稿なら、その作品が最初に出る印 anime= を付ける）"""
    ref = LINK % (date[5:].replace('-', ''), slot.replace(':', ''))
    page = (winter(date) or {}).get('ページ') if winter_talk else None
    if not page:
        return ref
    mark = page['印'].get(winter_one(date)['作品']) if is_one(date, text) else None
    return page['アドレス'] + '?' + ('anime=%s&' % mark if mark else '') + ref.split('?')[1]


def talk_need(news, summary):
    """今日書く話しかけの本数。news＝1本ずつ出すニュースの数、summary＝まとめを出すか"""
    return max(len(TALK_DEFAULT['時刻']), settings().get('1日の本数', DAY_N) - news - (1 if summary else 0))


def talk():
    """話しかけの時刻と、付ける案内（話しかけ.json）。おかしな所があれば、いつもの形（TALK_DEFAULT）に戻す"""
    d = load(os.path.join(HERE, '話しかけ.json'), TALK_DEFAULT)
    times, ad = d.get('時刻'), d.get('案内')
    bad = []
    if not isinstance(times, list) or len(times) != 4 or len(set(map(str, times))) != 4:
        bad.append('時刻はちがうものを4つ')
    elif not all(re.fullmatch(r'\d\d:[0-5]\d', str(t)) and '07:45' <= t <= '23:15' for t in times):
        bad.append('時刻は 07:45〜23:15 の間')
    elif set(times) & set(SLOTS + [SUMMARY_SLOT, '20:00']):
        bad.append('ニュース・まとめ・1作品紹介と同じ時刻は使えない')
    if not isinstance(ad, dict) or not all(v is None or v in REPLY for v in ad.values()):
        bad.append('案内の文は publish.py の REPLY にある名前だけ')
    d.setdefault('5本目からの案内', TALK_DEFAULT['5本目からの案内'])
    if not isinstance(d['5本目からの案内'], list) or not all(v in REPLY for v in d['5本目からの案内']):
        bad.append('「5本目からの案内」は REPLY にある名前を並べる（付けないときは []）')
    for k in ('半分はあとから', 'あとからの表示'):
        d.setdefault(k, TALK_DEFAULT[k])
    if not isinstance(d['半分はあとから'], bool):
        bad.append('「半分はあとから」は true か false')
    if isinstance(d['あとからの表示'], bool) or not isinstance(d['あとからの表示'], int) or not 100 <= d['あとからの表示'] <= 5000:
        bad.append('「あとからの表示」は 100〜5000 の数')
    if bad:
        print('▲ 話しかけ.json がおかしいので、いつもの形で入れます: %s' % '／'.join(bad))
        return TALK_DEFAULT
    return d


def talk_ad(slot):
    """その時刻の話しかけに付ける案内の名前。5本目から（決まった4つの時刻のほか）は「5本目からの案内」を順に使う"""
    d = talk()
    more = d['5本目からの案内']
    if slot in d['時刻'] or slot not in TALK_EXTRA:
        return d['案内'].get(slot)
    return more[TALK_EXTRA.index(slot) % len(more)] if more else None


def late_slots(date, sched):
    """案内を最初は付けずに出し、伸びたらあとから付ける話しかけの時刻（2026年12月30日の本人の指示「試す」）。
    案内のせいで見られなくなっているかを、同じ日どうしで比べるため、1本おきに分ける。日ごとに入れかえるので、どの時刻も両方の形で出る。
    冬アニメの2本は、リンクを付けるために作った投稿なので、いつも最初から付ける"""
    if not talk()['半分はあとから']:
        return set()
    talks = sorted((s, p.get('ランク') or '') for s, p in sched if p['作品'] == '話しかけ')
    cold = [s for s, rank in talks if rank == WINTER and winter(date)]
    mine = [s for s, _ in talks if s not in cold and talk_ad(s)]      # 案内の文が決まっている時刻だけ
    turn = datetime.date.fromisoformat(date).toordinal()
    late = [s for i, s in enumerate(mine) if (i + turn) % 2]
    while late and len(cold) + len(mine) - len(late) < MIN_AD:
        late.pop()
    return set(late)


def plan(date):
    """その日のThreadsの投稿と時刻。もう過ぎた時刻は、今から10分後以降の空いている時刻へずらす"""
    posts = load(os.path.join(OUT, date, 'threads.json'), [])
    news = [p for p in posts if p['作品'] not in ('まとめ', '話しかけ')][:len(SLOTS)]
    summary = [p for p in posts if p['作品'] == 'まとめ']
    slots = talk()['時刻']
    talks = [p for p in posts if p['作品'] == '話しかけ']
    now = datetime.datetime.now(JST) + datetime.timedelta(minutes=10)
    free = [s for s in SLOTS if datetime.datetime.strptime('%s %s' % (date, s), '%Y-%m-%d %H:%M').replace(tzinfo=JST) > now]
    out = []
    for p, slot in zip(news, free):
        out.append((slot, p))
    singles = len(out)
    matome = bool(summary) and summary[0].get('件数', len(news)) >= 3
    if matome:
        out.append((SUMMARY_SLOT, summary[0]))
    w = winter(date)
    win = [p for p in talks if p.get('ランク') == WINTER][:w['本数']] if w else []
    win.sort(key=lambda p: not is_one(date, p['本文']))      # 1作品だけの投稿を先に（18:30に入る）
    talks = (win + [p for p in talks if p not in win])[:talk_need(singles, matome)]
    if win:                                          # 冬アニメは決まった時刻に。ほかの話しかけは残りの時刻に順に入れる
        mine = ([s for s in w['時刻'] if s in slots] + [s for s in slots if s not in w['時刻']])[:len(win)]
        slots = mine + [s for s in slots if s not in mine]
    ok = lambda s: datetime.datetime.strptime('%s %s' % (date, s), '%Y-%m-%d %H:%M').replace(tzinfo=JST) > now
    first = list(zip(talks, slots))
    out += [(slot, p) for p, slot in first if ok(slot)]
    rest = [p for p, slot in first if not ok(slot)] + talks[len(slots):]      # 5本目から先と、時刻を過ぎてしまった分
    used = {s for s, _ in out}
    out += list(zip([s for s in TALK_EXTRA if s not in used and ok(s)], rest))
    return sorted(out, key=lambda x: x[0])


def cmd_show(date):
    days = sorted((d for d in os.listdir(OUT) if os.path.isdir(os.path.join(OUT, d))), reverse=True)[:KEEP_DAYS]
    live = settings().get('投稿する')
    lines = ['# 今日のアニメニュース', '',
             'Threadsへの自動投稿: **%s**' % ('している' if live else 'していない（お試し中。ここで中身を見るだけ）'), '']
    box = os.path.join(HERE, 'seiseki')
    looks = sorted(f for f in (os.listdir(box) if os.path.isdir(box) else []) if f.startswith('review_'))
    if looks:
        lines += ['[日曜の振り返り（%s）](seiseki/%s)' % (looks[-1][7:-3], looks[-1]), '']
    for d in days:
        folder = os.path.join(OUT, d)
        stories = sorted(f for f in os.listdir(folder) if f.startswith('story_'))
        matome = sorted(f for f in os.listdir(folder) if unicodedata.normalize('NFC', f).startswith('まとめ_'))
        lines += ['## %s' % d, '']
        if matome:                                 # 前の日のニュースを1枚にまとめたストーリー（2026年12月4日に追加）
            lines += ['### きのうのまとめ（長押しで保存）', '']
            lines += ['<img src="out/%s/%s" width="270">' % (d, urllib.parse.quote(m)) for m in matome]
            lines += ['']
        if stories:
            lines += ['### ストーリー画像（長押しで保存）', '']
            lines += ['<img src="out/%s/%s" width="270">' % (d, s) for s in stories]
        else:
            lines += ['ストーリー画像: 新作・続編のニュースが無かったので、作っていません']
        posts = load(os.path.join(folder, 'threads.json'), [])
        sched = dict((p['本文'], s) for s, p in plan(d)) if d == date else {}
        if sched:                                  # 今日の分は、出す時刻の順に並べる
            posts = sorted((p for p in posts if p['本文'] in sched), key=lambda p: sched[p['本文']])
        lines += ['', '<details><summary>Threadsの投稿 %d本</summary>' % len(posts), '']
        for p in posts:
            lines += ['**%s %s**' % (sched.get(p['本文'], ''), p['作品']), '', '```', p['本文'], '```', '']
        lines += ['</details>', '']
    with open(os.path.join(HERE, 'README.md'), 'w', encoding='utf-8') as f:
        f.write('\n'.join(lines) + '\n')
    print('README.md を作りました（%d日ぶん）' % len(days))
    return 0


def cmd_reserve(date):
    sched = plan(date)
    print('■ %s のThreads: %d本' % (date, len(sched)))
    for slot, p in sched:
        print('  %s  %s（%d字・画像%s）' % (slot, p['作品'], len(p['本文']), 'あり' if p.get('画像') else 'なし'))
    if not settings().get('投稿する'):
        print('お試し中なので、予約には入れていません（設定.json の「投稿する」が false）')
        return 0
    queue = load(os.path.join(ROOT, 'queue.json'), [])
    have = {e['id'] for e in queue}
    said = {e['text'] for e in queue if e['time'].startswith(date)}      # 同じ日に2回動かしても、同じ文を2度入れない
    os.makedirs(os.path.join(ROOT, 'images'), exist_ok=True)
    added = 0
    later = late_slots(date, sched)
    for slot, p in sched:
        eid = 'news-%s-%s' % (date.replace('-', ''), slot.replace(':', ''))
        if eid in have or p['本文'] in said:
            continue
        entry = {'id': eid, 'time': '%s %s' % (date, slot), 'title': '%s: %s' % ('話しかけ' if p['作品'] == '話しかけ' else 'ニュース', p['作品'] if p['作品'] != '話しかけ' else p['本文'].split('\n')[0][:20]), 'text': p['本文']}
        if p['作品'] == '話しかけ':
            entry['型'] = p.get('ランク')
            name = talk_ad(slot)
            said_by = REPLY.get(name)
            cold = p.get('ランク') == WINTER and bool(winter(date))
            if cold:
                name, said_by = winter_reply(date, p['本文'])
            if name and settings().get('話しかけに案内'):
                said = said_by + talk_link(date, slot, p['本文'], cold)
                if slot in later:                   # 案内なしで出す。伸びたら post.py（late_reply.py）があとから付ける
                    entry['付け方'] = 'あとから'
                    entry['あとから'] = {'案内': name, 'reply': said, '表示': talk()['あとからの表示']}
                else:
                    entry['案内'] = name            # どの文を付けたか（振り返りで比べる）
                    entry['reply'] = said
                    if talk()['半分はあとから'] and not cold:
                        entry['付け方'] = '最初から'
        if p.get('画像'):
            dst = 'images/%s.jpg' % eid
            im = Image.open(os.path.join(HERE, p['画像'])).convert('RGB')
            if max(im.size) > 2000:
                im.thumbnail((2000, 2000), Image.LANCZOS)
            im.save(os.path.join(ROOT, dst), 'JPEG', quality=90)
            entry['images'] = [dst]
        queue.append(entry)
        added += 1
    with open(os.path.join(ROOT, 'queue.json'), 'w', encoding='utf-8') as f:
        json.dump(queue, f, ensure_ascii=False, indent=1)
        f.write('\n')
    print('予約に %d本 入れました' % added)
    return 0


def main():
    if len(sys.argv) != 3 or sys.argv[1] not in ('見せる', '予約'):
        print(__doc__)
        return 1
    return {'見せる': cmd_show, '予約': cmd_reserve}[sys.argv[1]](sys.argv[2])


if __name__ == '__main__':
    sys.exit(main())
