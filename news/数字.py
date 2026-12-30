#!/usr/bin/env python3
"""
数字.py — 投稿の表示と、DMM TVのリンクのクリックを読んで seiseki/日付.json に書く（GitHubの上だけで動く）

    THREADS_TOKEN=… python3 news/数字.py      # 日付は news/seiseki/request.txt の頭（無ければ今日）

- 動かすのは .github/workflows/suuji.yml（news/seiseki/request.txt が送られたとき）。Macでは動かさない
- 記録（ログ）は誰でも見られるので、数字も合言葉も画面に出さない
- 読むのは自分の投稿の数だけ。ほかの人の返信の文は読まない
- 公式の説明: https://developers.facebook.com/docs/threads/insights/
"""
import concurrent.futures as cf
import datetime
import json
import os
import sys
import urllib.error
import urllib.parse
import urllib.request

API = 'https://graph.threads.net/v1.0/'
JST = datetime.timezone(datetime.timedelta(hours=9))
HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
TOKEN = os.environ.get('THREADS_TOKEN', '')
DAYS = 14                        # 今週と先週の2週間ぶん


def get(path, **p):
    p['access_token'] = TOKEN
    for turn in (1, 2):
        try:
            with urllib.request.urlopen(API + path + '?' + urllib.parse.urlencode(p), timeout=40) as r:
                return json.loads(r.read().decode())
        except urllib.error.HTTPError as e:
            if turn == 2 or e.code < 500:
                raise RuntimeError('Threadsが断りました（%s）' % e.code)
        except OSError:
            if turn == 2:
                raise RuntimeError('つながりませんでした')


def media(mid):
    """1つの投稿の 表示・いいね・返信"""
    out = {}
    for m in get('%s/insights' % mid, metric='views,likes,replies').get('data', []):
        v = m.get('values') or [m.get('total_value') or {}]
        out[m['name']] = v[0].get('value')
    return {'表示': out.get('views'), 'いいね': out.get('likes'), '返信': out.get('replies')}


def clicks(uid, since, until):
    """リンクのアドレスごとのクリック。ブログのリンクは印（ref）ごと、ほかは「そのほか」にまとめる"""
    out = {}
    d = get('%s/threads_insights' % uid, metric='clicks', since=int(since.timestamp()), until=int(until.timestamp()))
    for m in d.get('data', []):
        for x in m.get('link_total_values', []):
            u = urllib.parse.urlparse(x.get('link_url') or '')
            ref = urllib.parse.parse_qs(u.query).get('ref', [''])[0]
            if 'manga31500.com' not in u.netloc:
                key = 'そのほかのサイト'
            elif 'dmmtv-pro' in u.path:
                key = ref or '印なし'
            else:
                key = 'ブログのほかのページ'
            out[key] = out.get(key, 0) + (x.get('value') or 0)
    return out


def main():
    if not TOKEN:
        print('✕ 合言葉が入っていません')
        return 1
    now = datetime.datetime.now(JST)
    try:                                         # 日付は request.txt の頭（2026-12-27 …）。無ければ今日
        with open(os.path.join(HERE, 'seiseki', 'request.txt'), encoding='utf-8') as f:
            day = min(datetime.date.fromisoformat(f.read()[:10]), now.date())
    except (OSError, ValueError):
        day = now.date()
    end = min(now, datetime.datetime.combine(day + datetime.timedelta(days=1), datetime.time(), JST))
    start = lambda n: datetime.datetime.combine(day - datetime.timedelta(days=n), datetime.time(), JST)
    queue = json.load(open(os.path.join(ROOT, 'queue.json'), encoding='utf-8'))
    done = json.load(open(os.path.join(ROOT, 'done.json'), encoding='utf-8'))
    first = start(DAYS - 1).strftime('%Y-%m-%d')
    rows, bad = [], 0
    for e in queue:
        d = done.get(e['id'], {})
        if not d.get('post_id') or not (first <= e['time'][:10] <= day.isoformat()):
            continue
        late = e.get('あとから') if d.get('late_reply_id') else None      # 伸びたので、あとから案内を付けた投稿
        reply = (late or e).get('reply') or ''
        rows.append({'id': e['id'], '時刻': e['time'], '題': e['title'], '型': e.get('型'),
                     '本文': (e.get('text') or '')[:120], 'url': d.get('url'),
                     '案内の文': (late or e).get('案内'), '印': reply.split('ref=')[-1].split()[0] if 'ref=' in reply else None,
                     '付け方': e.get('付け方'), 'あとから付けた': d.get('late_at'), 'その時の表示': d.get('late_views'),
                     '_p': d['post_id'], '_r': d.get('late_reply_id') if late else d.get('reply_id')})

    def read(row):
        try:
            row.update(media(row['_p']))
            if row['印'] and row['_r']:
                row['案内の表示'] = media(row['_r'])['表示']
            return 0
        except RuntimeError as ex:
            row['読めなかった'] = str(ex)
            return 1
    with cf.ThreadPoolExecutor(8) as ex:
        bad = sum(ex.map(read, rows))
    for r in rows:
        r.pop('_p'), r.pop('_r')
    uid = get('me', fields='id')['id']
    data = {'日付': day.isoformat(), '読んだ時刻': now.strftime('%Y-%m-%d %H:%M'),
            '今週': [start(6).date().isoformat(), day.isoformat()],
            '先週': [start(13).date().isoformat(), start(7).date().isoformat()],
            'クリック': {'今週': clicks(uid, start(6), end), '先週': clicks(uid, start(13), start(6)),
                     '2週間': clicks(uid, start(13), end)},
            '投稿': sorted(rows, key=lambda r: r['時刻'])}
    os.makedirs(os.path.join(HERE, 'seiseki'), exist_ok=True)
    with open(os.path.join(HERE, 'seiseki', '%s.json' % day), 'w', encoding='utf-8') as f:
        json.dump(data, f, ensure_ascii=False, indent=1)
        f.write('\n')
    print('○ %s の数字を書きました（投稿 %d本・読めなかった %d本）' % (day, len(rows), bad))
    return 0 if rows and bad < len(rows) else 1


if __name__ == '__main__':
    sys.exit(main())
