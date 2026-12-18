"""Synchronous, single-worker facade for a user's own running League Client."""

import re
import time

from .game import actions, records
from .game.local import Local, Rejected, Unavailable
from .game.records import num, obj, rows, text, uid


_ME = '/lol-summoner/v1/current-summoner'
_ASSETS = '/lol-game-data/assets/'
_TABLES = {'item': 'items', 'augment': 'cherry-augments', 'spell': 'summoner-spells'}


class Cancelled(Unavailable):
    pass


class Guarded:
    """Recheck cancellation at every side-effect boundary, after blocking reads."""
    def __init__(self,io,allowed):
        self.io,self.allowed=io,allowed

    def request(self,method,path,data=None,**kwargs):
        if method!='GET' and not self.allowed():
            raise Cancelled('操作已取消')
        return self.io.request(method,path,data,**kwargs)

    def card(self,allowed,candidate=0):
        return self.io.card(lambda:self.allowed() and allowed(),candidate)


def _empty(error=''):
    return dict(connected=False, phase='', error=error, session_id='', current=0, locked=False,
                bench=[], queue_id=0, allow_subset=False, ready_response='', ready_state='',
                ready_seconds=0, account_id='', team=[], game_mode='', my_side='', time_left=0,
                checked_at=time.monotonic())


class Client:
    def __init__(self, game_dir=None, launcher=None, *, transport=None):
        self._io = transport if transport is not None else Local(game_dir, launcher)
        self._generation = None
        self._counter = 0
        self._tables = {}
        self._honored = set()
        self._known = {}
        self._reset()

    def _reset(self):
        self._state = _empty()
        self._me = {}
        self._session = {}
        self._champion_paths = {}
        self._key = None
        self._known.clear()
        self._honored.clear()
        self._settlement = None
        self._avatar = (None, b'')
        self._search = None

    def close(self):
        self._io.close()
        self._reset()
        self._tables.clear()

    def is_fresh(self, max_age=3.0) -> bool:
        return self._state['connected'] and time.monotonic() - self._state['checked_at'] <= max_age

    def _get(self, path, *, image=False):
        try:
            return self._io.request('GET', path, image=image)
        except Unavailable:
            return None

    def snapshot(self) -> dict:
        try:
            self._io.connect()
            me = obj(self._io.request('GET', _ME))
            account = uid(me.get('puuid'))
            if not account:
                raise Unavailable('等待召唤师登录')
            if self._generation != self._io.generation or account != self._state['account_id']:
                self._tables.clear()
                self._reset()
                self._generation = self._io.generation
            phase = text(self._io.request('GET', actions.PHASE))
            if not phase:
                raise Unavailable('等待客户端进入大厅')
            if phase not in ('Lobby','Matchmaking') or (phase=='Lobby' and self._state['phase']=='Matchmaking'):
                self._search=None
            state = _empty()
            state.update(connected=True, account_id=account, phase=phase, connection_id=self._generation)
            session = {}
            if phase == 'ChampSelect':
                session = obj(self._io.request('GET', actions.SESSION))
                if not session:
                    raise Unavailable('等待选人信息')
                state.update(actions.selection(session, account))
            elif phase == 'ReadyCheck':
                session = obj(self._io.request('GET', actions.READY))
                state.update(ready_response=text(session.get('playerResponse')),
                             ready_state=text(session.get('state')),
                             ready_seconds=max(0, num(session.get('timeLeft', session.get('timer')))))
            group = 'Settlement' if phase in actions.POSTGAME else phase
            key = group, actions.identifier(session)
            if self._key != key:
                self._key = key
                self._counter += 1
                self._known = {account: self._known.get(account, set())}
            # Even if the server reuses an ID, changing account/connection must
            # invalidate queued actions on this worker.
            state['session_id'] = f'{group}:{self._counter}:{key[1]}'
            state['checked_at'] = time.monotonic()
            self._state, self._session, self._me = state, session, me
        except Unavailable as err:
            self.close()
            self._state['error'] = str(err)
        return dict(self._state, team=[dict(p) for p in self._state['team']], bench=list(self._state['bench']))

    def perform(self, action: dict) -> tuple[str, str]:
        action = obj(action)
        allowed=action.get('allowed')
        allowed=allowed if callable(allowed) else lambda:True
        if not allowed():
            return 'skip','操作已取消'
        if action.get('kind') == 'launch':
            return ('skip', '客户端已连接') if self.is_fresh() else self._io.launch()
        state = self.snapshot()
        if not state['connected']:
            return 'failed', state['error']
        if action.get('account_id') and action['account_id']!=state['account_id']:
            return 'skip','账号已切换'
        kind=action.get('kind')
        if kind=='cancel_queue':
            search=self._search
            if (not search or search[:2]!=(self._generation,state['account_id'])
                    or action.get('session_id') not in (search[2],state['session_id'])
                    or state['phase']!='Matchmaking'):
                return 'skip','不取消非本次脚本发起的匹配'
            action=dict(action,session_id=state['session_id'])
        try:
            result=actions.execute(Guarded(self._io,allowed), action, state, self._session, self._honored)
            if kind=='queue' and result[0]=='ok':
                self._search=(self._generation,state['account_id'],state['session_id'])
                if not allowed():
                    cleanup=self.perform(dict(kind='cancel_queue',session_id=state['session_id'],account_id=state['account_id']))
                    if cleanup[0]=='ok':
                        return 'skip','已取消停止前已发起的匹配'
                    return 'unknown','停止时未能确认取消匹配，请检查客户端'
            elif kind=='cancel_queue' and result[0]=='ok':
                self._search=None
            return result
        except Cancelled:
            result='skip','操作已取消'
        except Rejected as err:
            result='failed',str(err)
        except Unavailable:
            result='unknown','客户端没有确认操作结果，请查看客户端'
        if kind=='pick':
            diagnostic=actions.pick_diagnostic(action,state,self._session,trigger='操作异常')
            return result[0],f'{result[1]}（{diagnostic}）'
        return result

    def send_chat(self, text: str, allowed=lambda:True) -> bool:
        before = self._state
        if before['phase'] != 'ChampSelect':
            return False
        fresh = self.snapshot()
        return (fresh['session_id'] == before['session_id'] and fresh['account_id'] == before['account_id']
                and actions.chat(Guarded(self._io,allowed), self._session, text))

    def _account(self):
        if not self.is_fresh():
            self.snapshot()
        return self._state['account_id']

    def profile(self) -> dict:
        if not self._account():
            return {}
        data = records.profile(self._me, self._get('/lol-ranked/v1/current-ranked-stats'),
                               self._get('/lol-honor-v2/v1/profile'), self._get('/lol-loot/v1/player-loot'),
                               self._get('/lol-champion-mastery/v1/local-player/champion-mastery'))
        icon = data['icon_id']
        if icon >= 0 and self._avatar[0] != icon:
            for ext in ('jpg', 'png'):
                image = self._get(f'{_ASSETS}v1/profile-icons/{icon}.{ext}', image=True)
                if image:
                    self._avatar = icon, image
                    break
        data['avatar'] = self._avatar[1] if self._avatar[0] == icon else b''
        return data

    def history(self, puuid: str, count: int) -> list[dict] | None:
        account = self._account()
        visible = {p['puuid'] for p in self._state['team'] if p['puuid']}
        if not account or not uid(puuid) or (puuid != account and puuid not in visible):
            return None
        count = min(50, max(1, num(count)))
        raw = self._get(f'/lol-match-history/v1/products/lol/{puuid}/matches?begIndex=0&endIndex={count}')
        entries = obj(obj(raw).get('games')).get('games')
        if not isinstance(entries, list):
            return None
        games = [g for g in rows(entries) if num(g.get('gameId')) > 0][:count]
        if entries and not games:
            return None
        self._known[puuid] = {num(g['gameId']) for g in games}
        return games

    def matches(self) -> list[dict]:
        # Profile I/O can span the transition into the end-of-game screen.
        account = self.snapshot()['account_id']
        if not account:
            return []
        raw = self.history(account, 20) or []
        recent = [game for g in raw if (game := records.summary(g, account))]
        if self._state['phase'] in actions.POSTGAME:
            eog = obj(self._get('/lol-end-of-game/v1/eog-stats-block'))
            self._settlement = records.settlement(eog, account) or self._settlement
        if self._settlement:
            first = self._settlement
            if (any(g['game_id'] == first['game_id'] for g in recent)
                    or (recent and recent[0]['created_ms'] > first['created_ms'] > 0)):
                self._settlement = None
            else:
                recent.insert(0, first.copy())
        return recent[:20]

    def _game(self, game_id):
        if not re.fullmatch(r'[1-9][0-9]{0,19}', str(game_id)):
            return None
        game = obj(self._get(f'/lol-match-history/v1/games/{game_id}'))
        return game if num(game.get('gameId')) == int(game_id) else None

    def raw_detail(self, game_id) -> dict | None:
        account = self._account()
        visible = {p['puuid'] for p in self._state['team'] if p['puuid']}
        if account and any(num(game_id) in self._known.get(who, ()) for who in visible | {account}):
            return self._game(game_id)
        return None

    def detail(self, game_id: str) -> dict:
        # Detail and list may be served by different workers. Verify membership.
        account = self._account()
        if not account:
            return {}
        data = records.detail(self._game(game_id) or {}, account)
        return data if data.get('my_pid', -1) > 0 else {}

    def _table(self, kind):
        if kind not in _TABLES or not self._state['connected']:
            return {}
        if kind not in self._tables:
            data = self._get(f'{_ASSETS}v1/{_TABLES[kind]}.json')
            table = {}
            for row in rows(data):
                code = num(row.get('id'))
                name = text(row.get('nameTRA') or row.get('name'))
                icon = text(row.get('augmentSmallIconPath') or row.get('iconPath'))
                if code > 0:
                    table[code] = name, icon, text(row.get('rarity'))
            if table:
                self._tables[kind] = table
            return table
        return self._tables[kind]

    def asset_names(self, kind: str) -> dict[int, str]:
        return {key: pair[0] for key, pair in self._table(kind).items()}

    def champion_catalog(self) -> list[dict]:
        """Return sanitized current champion metadata from the local LCU."""
        raw = self._io.request('GET', _ASSETS + 'v1/champion-summary.json')
        catalog = self.sanitize_catalog(raw)
        self._champion_paths.clear()
        available = {row['id'] for row in catalog}
        for row in raw:
            if not isinstance(row, dict):
                continue
            cid = row.get('id')
            if type(cid) is not int or cid not in available:
                continue
            path = text(row.get('squarePortraitPath'))
            if len(path) <= 256 and re.fullmatch(
                    rf'/lol-game-data/assets/(?:v1/champion-icons/{cid}|assets/characters/[\w/-]+)\.(?:png|jpe?g)',
                    path, re.IGNORECASE | re.ASCII):
                self._champion_paths.setdefault(cid, path)
        return catalog

    @staticmethod
    def sanitize_catalog(raw) -> list[dict]:
        if not isinstance(raw, list) or len(raw) > 1000:
            raise Unavailable('客户端英雄目录格式异常')
        result = []
        seen = set()
        for row in raw:
            if not isinstance(row, dict):
                continue
            raw_id = row.get('id')
            if type(raw_id) is not int:
                continue
            champion_id = raw_id
            name = text(row.get('name'))
            alias = text(row.get('alias'))
            raw_roles = row.get('roles')
            if not isinstance(raw_roles, list):
                raw_roles = []
            roles = [text(role).lower() for role in raw_roles
                     if isinstance(role, str) and text(role).lower() in {
                         'mage', 'support', 'fighter', 'tank', 'assassin', 'marksman'}]
            if (not 0 < champion_id <= 1000 or champion_id in seen or not name
                    or name == 'None' or len(name) > 96 or len(alias) > 96 or not roles):
                continue
            seen.add(champion_id)
            result.append(dict(id=champion_id, name=name, alias=alias, roles=list(dict.fromkeys(roles))))
        if not result:
            raise Unavailable('客户端英雄目录为空')
        return result

    def champion_icon(self, cid: int) -> bytes:
        """Only request the connected client's portrait resource for a valid champion ID."""
        if not self._state['connected'] or type(cid) is not int or not 0 < cid <= 1000:
            return b''
        default = f'{_ASSETS}v1/champion-icons/{cid}.png'
        path = self._champion_paths.get(cid, default)
        data = self._get(path, image=True)
        if not data and path != default:
            data = self._get(default, image=True)
        return data or b''

    def rarities(self):
        return {key: entry[2] for key,entry in self._table('augment').items()}

    def asset(self, kind: str, id: int) -> bytes:
        _, path, _ = self._table(kind).get(num(id), ('', '', ''))
        if (path.startswith(_ASSETS) and not any(c in path for c in ('..', '?', '#', '%', '\\'))
                and path.lower().endswith(('.png', '.jpg', '.jpeg'))):
            return self._get(path, image=True) or b''
        return b''
