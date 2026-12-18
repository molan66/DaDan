"""Client-facing reads with independent deadlines and stale-result rejection."""
from time import monotonic
from . import presentation as fmt
from .power import Power


class Queries:
    def __init__(self, bridge):
        self.b = bridge
        self.power = Power()
        self.generation = 0
        self.detail_id = 0
        self.next_refresh = 0
        self.pending_power = False
        self.power_key = None
        self.notified = set()
        self.initial = None
        self.waiting_result = False

    def clear(self):
        self.generation += 1
        self.detail_id += 1
        self.power = Power()
        self.power_key = None
        self.notified.clear()
        self.next_refresh = 0
        self.initial = None
        self.waiting_result = False
        self.b.hero_sync.disconnect()
        self.b.publish(profile={},matches=[],detail={},team=[],busy=False,record='',historyHint='等待客户端数据')

    def refresh(self):
        b = self.b
        if b.demo or b.busy:
            return
        if not b.snapshot.get('connected'):
            b.toast.emit('请先连接客户端')
            return
        b.publish(busy=True)
        paths, gen, uid = b.paths, self.generation, b.account_id
        self.next_refresh = monotonic()+100

        def fetch():
            c=b.data.get(paths)
            self.ensure_account(c,uid)
            profile=fmt.account(c.profile(), b.root)
            rows=[fmt.summary(m) for m in c.matches() if m.get('game_id')]
            self.ensure_account(c,uid)
            return profile,rows

        def received(result,err):
            if gen!=self.generation:
                return
            b.publish(busy=False)
            if err:
                self.next_refresh=monotonic()+10
                b.publish(historyHint='战绩暂时无法读取')
                b.log('账号或战绩读取失败，稍后重试','warn')
                return
            profile,rows=result
            if profile:
                b.publish(profile=profile)
            else:
                self.next_refresh=monotonic()+12
            if rows:
                if self.waiting_result and b.live['running']:
                    if rows[0]['id']!=self.initial:
                        b.score[int(not rows[0]['win'])]+=1
                        self.waiting_result=False
                    else:
                        self.next_refresh=monotonic()+12
                self.initial=rows[0]['id']
            b.set_matches(rows)
        b.data.submit(fetch,received)

    @staticmethod
    def ensure_account(c,uid):
        snap=c.snapshot()
        if not snap.get('connected') or (uid and uid!=snap.get('account_id')):
            raise RuntimeError('连接已变更')

    def asset(self,c,kind,i,tables):
        blank=dict(id=i,name='',icon='',rarity='')
        if not i:
            return blank
        if kind not in tables:
            tables[kind]=c.asset_names(kind) or {}
            if kind=='augment':
                tables['rarities']=c.rarities()
        rarity=tables.get('rarities',{}).get(i,'') if kind=='augment' else ''
        if rarity not in fmt.RARITIES:
            rarity=''
        key=f'{kind}-{i}'+rarity
        path=self.b.root/'cache'/'icons'/(key+'.png')
        name=tables[kind].get(i,'')
        return dict(blank,name=str(name or i),icon=path.as_uri() if path.exists() else '',
                    rarity=fmt.RARITIES[rarity][0] if rarity else '',tint=rarity)

    def open_detail(self,gid):
        b=self.b
        self.detail_id+=1
        seq=self.detail_id
        if not gid:
            b.publish(detail={})
            return
        if b.demo:
            from .demo import match_detail
            b.publish(detail=fmt.detail(match_detail(gid,b.demo_matches),lambda kind,i:dict(id=i,name='',icon='',rarity='')))
            return
        paths,uid=b.paths,b.account_id
        b.publish(detail=dict(id=gid,loading=True,error='',players=[]))

        def load():
            c=b.details.get(paths)
            self.ensure_account(c,uid)
            tables={}
            result=fmt.detail(c.detail(gid), lambda kind,i:self.asset(c,kind,i,tables))
            self.ensure_account(c,uid)
            result['id']=gid
            return result

        def show(result,err):
            if seq!=self.detail_id:
                return
            if err:
                b.publish(detail=dict(id=gid,loading=False,error='读取详情失败，请刷新后重试',players=[]))
                return
            b.publish(detail=result)
            if result['players']:
                b.details.submit(lambda:hydrate(result),updated)

        def hydrate(result):
            from copy import deepcopy
            result=deepcopy(result)
            c=b.details.get(paths)
            seen={}
            for p in result['players']:
                for kind in ['item','augment','spell']:
                    for a in p[kind+'s']:
                        if seq!=self.detail_id or b.details.done.is_set():
                            return None
                        key=f"{kind}-{a['id']}"+a.get('tint','')
                        if not a['icon'] and a['id']:
                            if key not in seen:
                                image=c.asset(kind,a['id'])
                                if a.get('tint'):
                                    image=fmt.tint_mask(image,a['tint'])
                                seen[key]=fmt.store_image(b.root,'icons',key,image)
                            a['icon']=seen[key]
            return result

        def updated(result,err):
            if seq==self.detail_id and result:
                b.publish(detail=result)
        b.details.submit(load,show)

    def update(self,previous):
        b=self.b
        s=b.snapshot
        if not s.get('connected') or b.demo:
            return
        b.hero_sync.update()
        if previous in ('InProgress','GameStart','Reconnect') and s['phase'] in ('EndOfGame','PreEndOfGame','WaitingForStats','Lobby'):
            self.waiting_result=b.live['running'] and self.initial is not None
            self.next_refresh=monotonic()+3
        if monotonic()>=self.next_refresh and s['phase']!='InProgress':
            self.refresh()
        if not self.enabled():
            self.power_key=None
            if b.team:
                b.publish(team=[])
            return
        if self.pending_power:
            return
        sig=self.signature()
        if sig==self.power_key and b.team:
            self.post(b.team)
            return
        if not s.get('team'):
            return
        self.pending_power=True
        paths,settings,power=b.paths,b.settings,self.power

        def lookup():
            c=b.ratings.get(paths)
            self.ensure_account(c,s.get('account_id'))
            return power.refresh(c,s,settings)

        def ready(rows,err):
            self.pending_power=False
            if sig!=self.signature() or not self.enabled():
                return
            if rows:
                self.power_key=sig
                b.publish(team=rows)
                self.post(rows)
            elif err:
                b.log('队友数据查询失败','warn')
        b.ratings.submit(lookup,ready)

    def enabled(self):
        b=self.b
        return b.live['running'] and not b.live['stopping'] and b.snapshot.get('phase')=='ChampSelect' and b.settings['team_power_panel']

    def signature(self):
        s=self.b.snapshot
        return self.generation,s.get('session_id'),str(s.get('team')),self.b.settings['team_power_fetch_count']

    def post(self,rows):
        b=self.b
        sid=b.snapshot.get('session_id')
        if (not sid or sid in self.notified or not b.settings['team_power_post_chat']
                or not any(r['fetch']=='ok' for r in rows)):
            return
        self.notified.add(sid)
        b.queue_chat(sid,self.power.chat_text(rows))
