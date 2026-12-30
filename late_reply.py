#!/usr/bin/env python3
"""
late_reply.py — 案内なしで出した話しかけが伸びたら、あとからDMM TVの案内を自分の返信として付ける

post.py が、次の投稿の時刻を待っている間と、投稿を出したあとに呼ぶ（2026年12月30日の本人の「試す」から）。
どの投稿を見るかは queue.json の「あとから」で決まる（news/publish.py が書く）:
    "あとから": {"案内": 文の名前, "reply": 付ける文, "表示": 500}
付けたら done.json に late_reply_id・late_at（付けた時刻）・late_views（そのときの表示）を残す。

- 同じ投稿に2回付けない: 付けたら（断られたときも）すぐ記録し、この回の仕事を終えて記録を送る（post.py がもう1回動かす）。
  記録を送らずに待ち続けると、新しい予約の読み直し（git pull）ができなくなる
- 返事が来なくて付いたか分からないときは、やり直さない（2つ付くのを防ぐ）
- 記録（ログ）は誰でも見られるので、表示の数は画面に出さない
"""
import datetime

HOURS = 48       # 出してから48時間まで見る
TRIES = 3        # 断られたときにやり直す回数
AGAIN_MIN = 30   # 断られたら、次にやり直すまであける分


def waiting(P, queue, done, now):
    """まだ案内を付けていない「あとから」の投稿"""
    out = []
    for e in queue:
        late, d = e.get('あとから'), done.get(e['id'], {})
        if not late or not d.get('post_id') or d.get('late_reply_id') or d.get('late_stop'):
            continue
        at = lambda s: datetime.datetime.strptime(s, '%Y-%m-%d %H:%M').replace(tzinfo=P.JST)
        if d.get('late_tried') and now - at(d['late_tried']) < datetime.timedelta(minutes=AGAIN_MIN):
            continue
        when = at(d.get('posted_at') or e['time'])
        if now - when <= datetime.timedelta(hours=HOURS):
            out.append(e)
    return out


def views(P, post_id):
    for m in P.call('GET', '%s/insights' % post_id, metric='views').get('data', []):
        v = (m.get('values') or [m.get('total_value') or {}])[0].get('value')
        if v is not None:
            return int(v)
    return 0


def run(P):
    """記録を書きかえた本数（付けた・断られた）を返す。P は post.py"""
    now = datetime.datetime.now(P.JST)
    done = P.load(P.DONE, {})
    todo = waiting(P, P.load(P.QUEUE, []), done, now)
    if not todo or not P.TOKEN:
        return 0
    uid, added, wrote = None, 0, 0
    for e in todo:
        d, late = done[e['id']], e['あとから']
        try:
            n = views(P, d['post_id'])
        except Exception as ex:                  # 読めなければ、次の回にまた見る
            print('▲ 表示を読めませんでした %s（%s）' % (e['id'], type(ex).__name__))
            continue
        if n < late['表示']:
            continue
        try:
            uid = uid or P.call('GET', 'me', fields='id')['id']
            d['late_reply_id'] = P.make_post(uid, late['reply'], None, reply_to=d['post_id'])
            d['late_at'] = datetime.datetime.now(P.JST).strftime('%Y-%m-%d %H:%M')
            d['late_views'] = n
            d.pop('late_error', None)
            d.pop('late_tried', None)
            added += 1
            print('○ 伸びたので案内を付けました %s' % e['id'])
        except RuntimeError as ex:               # Threadsが断った＝付いていない。あとでやり直す
            d['late_error'] = str(ex)[:300]
            d['late_tries'] = d.get('late_tries', 0) + 1
            d['late_tried'] = datetime.datetime.now(P.JST).strftime('%Y-%m-%d %H:%M')
            if d['late_tries'] >= TRIES:
                d['late_stop'] = '%d回断られたのでやめました' % TRIES
            print('✕ 案内を付けられませんでした %s' % e['id'])
        except Exception as ex:                  # 返事が来ない＝付いたかもしれない。やり直さない
            d['late_stop'] = '付いたか分からないのでやめました（%s）' % type(ex).__name__
            print('✕ 案内が付いたか分かりません %s' % e['id'])
        P.save_done(done)
        wrote += 1
    print('あとからの案内: 見た %d本・付けた %d本' % (len(todo), added))
    return wrote
