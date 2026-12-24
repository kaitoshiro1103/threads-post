#!/usr/bin/env python3
"""
まとめ.py — きのうのアニメニュースを1枚にまとめたInstagramストーリー（1080×1920）を作る（2026年12月4日に追加。本人の指示）

  python3 まとめ.py out/2026-12-04/news.json --out out/2026-12-04
  python3 まとめ.py out/2026-12-04/news.json --out out/2026-12-04 --アイコン 泣き   # アイコンを決めて作る

- 中身は、その朝7時に集めたニュース（＝前の日の朝から今朝までに出たニュース）。見出しの日付は news.json の「日付」の前の日
- 地の色はアイコンの水色（本人の指示「アイコンの背景色をもっと使いたい」）。ニュースは白い板に並べる
- 子ども向け（"子ども向け": true）とガンダム系は入れない
- ランク「話題」（Xで話題で記事があるもの）は、下の「Xで話題」の板にまとめる。「反応」（喜び・不満…）と「なぜ話題」を出す
- 本人のアイコンを1枚、右上に入れる（素材/アイコン/ の6枚。ニュースに合わせて自動で選ぶ。news.json の "アイコン" か --アイコン で決めることもできる）
- 書き出すのは out/日付/まとめ_MMDD.jpg（MMDD＝見出しの日付）
"""
import argparse
import datetime
import json
import os
import re
import sys

from PIL import Image, ImageDraw

from make import font, wrap, excluded, W, H, TOP_SAFE, BOTTOM_SAFE, RED

HERE = os.path.dirname(os.path.abspath(__file__))
ICON_DIR = os.path.join(HERE, '素材', 'アイコン')
ICONS = ('読書', 'キラキラ', 'にこにこ', 'ハート', 'びっくり', '泣き')
BG = (112, 231, 254)              # アイコンの地の色（画像の角を測った値）
NAVY = (22, 34, 58)
INK = (20, 24, 40)
SUB = (78, 86, 104)
SEP = (224, 232, 238)
PX, IN = 40, 44                   # 白い板の左右の余白／板の中の余白
X0 = PX + IN                      # 文字の左端
TW = W - 2 * X0                   # 文字を置ける幅
WEEK = '月火水木金土日'
MAIN_MAX, X_MAX = 8, 3
PANEL_TOP = 486

SAD = re.compile(r'(?<!編)完結(?!編)|最終回|最終話|放送終了|休止|延期|中止|逝去|死去|亡くな')   # 「完結編」は悲しい知らせではない（ヤマトで外れた）
LOVE = re.compile(r'恋|ラブ|花嫁|嫁入り|婚')
REACTION = {                      # 反応 → (札の言葉, 地の色, 字の色)
    '喜び': ('喜びの声', (255, 200, 40), INK),
    '感動': ('感動の声', (255, 200, 40), INK),
    '笑い': ('笑いの声', (255, 200, 40), INK),
    '驚き': ('驚きの声', (255, 138, 60), 'white'),
    '賛否': ('賛否両論', (140, 146, 160), 'white'),
    '不満': ('不満の声', (70, 74, 88), 'white'),
    '悲しみ': ('悲しみの声', (70, 120, 210), 'white'),
}


def pick_icon(items):
    """ニュースに合うアイコン。悲しい知らせ→泣き／アニメ化・続編が3本以上→びっくり／恋愛ものの大きいニュース→ハート／
    アニメ化・続編が1本以上→キラキラ／放送日などの続報→にこにこ／小さい続報だけ→読書"""
    ranks = [i.get('ランク') for i in items]
    if any(SAD.search('%s %s' % (i['作品'], i.get('札', ''))) for i in items):
        return '泣き'
    if ranks.count('A') >= 3:
        return 'びっくり'
    if any(LOVE.search(i['作品']) for i in items if i.get('ランク') in ('A', 'B')):
        return 'ハート'
    if 'A' in ranks:
        return 'キラキラ'
    if 'B' in ranks or '話題' in ranks:
        return 'にこにこ'
    return '読書'


def shown(text):
    """しっぽり明朝の全角「！」は斜めの線に見えて「／」と読み違えるので、半角の「!」にする"""
    return text.replace('！', '!')


def one_line(text, f, width):
    """1行に収める。はみ出す分は「…」"""
    if f.getlength(text) <= width:
        return text
    while text and f.getlength(text + '…') > width:
        text = text[:-1]
    return text + '…'


def title_lines(raw, width):
    """作品名。1行に入る大きさ（46→38）を選び、入らなければ38で2行まで（news.json で \\n を入れた所で切る）"""
    name = shown(raw.replace('\n', ' ').strip())
    for size in (46, 42, 38):
        f = font('Bold', size)
        if f.getlength(name) <= width:
            return f, [name]
    f = font('Bold', 38)
    if '\n' in raw:
        lines = [one_line(shown(l.strip()), f, width) for l in raw.split('\n', 1)]
    else:
        lines = wrap(name, f, width)
    if len(lines) > 2:
        lines = [lines[0], one_line(''.join(lines[1:]), f, width)]
    return f, lines


def point_for(item):
    """札の横に出す要点。札と同じ日付・数字をくり返す要点（「1月4日放送」と「1月4日からテレビ東京」）は飛ばす"""
    tag = item.get('札', '')
    nums = set(re.findall(r'\d+', tag))
    pts = item.get('要点') or []
    for p in pts:
        if tag in p or p in tag:
            continue
        if nums and nums & set(re.findall(r'\d+', p)):
            continue
        return p
    return pts[0] if pts else ''


def row(d, item, y, draw=True):
    """1件ぶん（作品名 → 札と一言）。描いたあとの y を返す。draw=False なら高さだけ測る。
    話題のニュースは、札の代わりに「反応」、一言に「なぜ話題」を出す"""
    f_t, t_lines = title_lines(item['作品'], TW)
    lh = round(f_t.size * 1.25)
    for line in t_lines:
        if draw:
            d.text((X0, y + lh / 2), line, font=f_t, fill=INK, anchor='lm')
        y += lh
    y += 8
    h_tag = 44
    if not draw:
        return y + h_tag
    f_tag = font('Bold', 27)
    kind = item.get('ランク')
    if kind == '話題' and item.get('反応') in REACTION:
        tag, fill, ink = REACTION[item['反応']]
        text = item.get('なぜ話題') or point_for(item)
    else:
        tag = item.get('札', '')
        fill, ink = (RED if kind == 'A' else NAVY), 'white'
        text = point_for(item)
    tag = shown(tag)
    tag_w = round(f_tag.getlength(tag)) + 30
    d.rounded_rectangle((X0, y, X0 + tag_w, y + h_tag), radius=10, fill=fill)
    d.text((X0 + tag_w / 2, y + h_tag / 2), tag, font=f_tag, fill=ink, anchor='mm')
    if text:
        f_p = font('SemiBold', 31)
        x = X0 + tag_w + 16
        d.text((x, y + h_tag / 2), one_line(shown(text), f_p, W - X0 - x), font=f_p, fill=SUB, anchor='lm')
    return y + h_tag


def build(data, icon=None):
    items = [i for i in data['ニュース'] if not i.get('子ども向け') and not excluded(i)]
    main = sorted((i for i in items if i.get('ランク') != '話題'), key=lambda i: bool(i.get('まとめだけ')))   # 知られた作品を先に
    xs = [i for i in items if i.get('ランク') == '話題'][:X_MAX]
    icon = icon or data.get('アイコン') or pick_icon(items)
    if icon not in ICONS:
        raise SystemExit('アイコンの名前が違います: %s（使えるのは %s）' % (icon, '・'.join(ICONS)))
    day = datetime.date.fromisoformat(data['日付']) - datetime.timedelta(days=1)

    canvas = Image.new('RGB', (W, H), BG)
    d = ImageDraw.Draw(canvas)

    # 見出し
    f_h = font('Bold', 70)
    d.text((PX + 16, TOP_SAFE + 52), 'きのうの', font=f_h, fill=NAVY, anchor='lm')
    d.text((PX + 16, TOP_SAFE + 140), 'アニメニュース', font=f_h, fill=NAVY, anchor='lm')
    f_date = font('Bold', 36)
    label = '%d月%d日（%s）・%d件' % (day.month, day.day, WEEK[day.weekday()], len(items))
    lw = round(f_date.getlength(label)) + 40
    d.rounded_rectangle((PX + 16, TOP_SAFE + 196, PX + 16 + lw, TOP_SAFE + 246), radius=25, fill=NAVY)
    d.text((PX + 16 + lw / 2, TOP_SAFE + 221), label, font=f_date, fill='white', anchor='mm')

    # アイコン（地の色が同じなので、四角いまま置くと溶け込む。下の切れ目は白い板で隠す）
    ic = 280
    img = Image.open(os.path.join(ICON_DIR, icon + '.png')).convert('RGB').resize((ic, ic), Image.LANCZOS)
    canvas.paste(img, (W - PX - ic + 10, PANEL_TOP + 34 - ic))

    # 入る件数と、行のあいだを決める
    foot = 56
    gap_min, gap_max = 14, 30
    x_extra = (40 + 70) if xs else 0          # 板と板のあいだ＋「Xで話題」の札の分
    rows_h = lambda ms: sum(row(d, i, 0, draw=False) for i in ms)

    def fits(ms):
        more = 46 if len(ms) < len(main) else 0
        need = 2 * 34 + rows_h(ms) + gap_min * 2 * max(len(ms) - 1, 0) + more
        if xs:
            need += x_extra + 2 * 34 + rows_h(xs) + gap_min * 2 * (len(xs) - 1)
        return need <= BOTTOM_SAFE - foot - PANEL_TOP

    picked = main[:MAIN_MAX]
    while picked and not fits(picked):
        picked = picked[:-1]
    rest = len(main) - len(picked)
    n_gaps = max(len(picked) - 1, 0) + (max(len(xs) - 1, 0) if xs else 0)
    used = 2 * 34 + rows_h(picked) + (46 if rest else 0) + ((x_extra + 2 * 34 + rows_h(xs)) if xs else 0)
    gap = gap_min if not n_gaps else max(gap_min, min(gap_max, (BOTTOM_SAFE - foot - PANEL_TOP - used) // (2 * n_gaps)))

    def panel(y0, ms, more=0):
        h = 2 * 34 + rows_h(ms) + gap * 2 * max(len(ms) - 1, 0) + more
        d.rounded_rectangle((PX, y0, W - PX, y0 + h), radius=36, fill='white')
        y = y0 + 34
        for n, i in enumerate(ms):
            if n:
                d.line((X0, y - gap, W - X0, y - gap), fill=SEP, width=2)
            y = row(d, i, y) + gap * 2
        return y0 + h

    y = PANEL_TOP
    if picked:
        y = panel(y, picked, 46 if rest else 0)
        if rest:
            f_r = font('SemiBold', 30)
            d.text((W - X0, y - 40), 'ほか%d件はThreadsで' % rest, font=f_r, fill=SUB, anchor='rm')

    # Xで話題
    if xs:
        y += 40 + 34
        top = y
        y = panel(top, xs)
        f_x = font('Bold', 36)
        lab = 'Xで話題'
        xw = round(f_x.getlength(lab)) + 44
        d.rounded_rectangle((X0 - 8, top - 30, X0 - 8 + xw, top + 30), radius=30, fill=NAVY)
        d.text((X0 - 8 + xw / 2, top), lab, font=f_x, fill='white', anchor='mm')

    # 出典
    srcs = []
    for i in items:
        if i.get('出典') and i['出典'] not in srcs:
            srcs.append(i['出典'])
    f_s = font('Medium', 24)
    credit = shown('出典：' + '・'.join(srcs[:4]) + ('ほか' if len(srcs) > 4 else ''))
    d.text((PX + 16, BOTTOM_SAFE - 22), one_line(credit, f_s, W - 2 * PX - 32), font=f_s, fill=(24, 64, 92), anchor='lm')
    return canvas, day, icon, len(picked), rest, len(xs)


def main():
    p = argparse.ArgumentParser()
    p.add_argument('news')
    p.add_argument('--out', required=True)
    p.add_argument('--アイコン', dest='icon', choices=ICONS)
    a = p.parse_args()
    data = json.load(open(a.news, encoding='utf-8'))
    if not [i for i in data.get('ニュース', []) if not i.get('子ども向け') and not excluded(i)]:
        print('まとめ: ニュースが無いので作りません')
        return 0
    canvas, day, icon, n_main, rest, n_x = build(data, a.icon)
    os.makedirs(a.out, exist_ok=True)
    out = os.path.join(a.out, 'まとめ_%02d%02d.jpg' % (day.month, day.day))
    canvas.save(out, quality=95)
    print('まとめ: %d月%d日のニュース %d件（入りきらず %d件）＋Xで話題 %d件・アイコン %s → %s' % (
        day.month, day.day, n_main, rest, n_x, icon, out))
    return 0


if __name__ == '__main__':
    sys.exit(main())
