"""选人战力。与 snapshot 共用同一后台工作线程，数据仅来自 Client 允许的战绩。"""

from .rating import strength_score as rating
from .rating.window import locate

__all__ = ['Power', 'locate']

# 部分历史列表每场只提供一个人的数据。限制额外详情查询，避免选人期间积压请求。
_MAX_DETAILS_PER_PLAYER = 3


def _int(value, default=0):
    try:
        return int(value)
    except (TypeError, ValueError, OverflowError):
        return default


def _game(raw: dict) -> dict:
    """将客户端战绩中的 identities 与 stats 按 participantId 合并到评分结构。"""
    game = raw.get('json', raw)
    identities = {
        str(i['participantId']): (i.get('player') or {}).get('puuid')
        for i in game.get('participantIdentities') or []
        if isinstance(i, dict) and i.get('participantId') is not None
    }
    participants = []
    for p in game.get('participants') or []:
        if not isinstance(p, dict):
            continue
        item = {**p, **(p.get('stats') or {})}
        item['puuid'] = p.get('puuid') or identities.get(str(p.get('participantId')))
        item['lane'] = p.get('lane') or (p.get('timeline') or {}).get('lane')
        if item.get('teamId') is None or any(item.get(k) is None for k in ('kills', 'assists', 'deaths', 'win')):
            continue
        participants.append(item)
    mode = str(game.get('gameMode') or '').upper()
    if not mode and _int(game.get('queueId')) in (2400, 3270):
        mode = 'KIWI'
    return {**game, 'gameMode': mode, 'participants': participants}


def _matches(client, puuid, count, queue, is_hex, details):
    history = client.history(puuid, count)
    if not isinstance(history, list):
        return None
    games = []
    seen = set()
    attempts = 0
    failed = False
    for raw in history[:count]:
        game = _game(raw)
        mode = game['gameMode']
        q = _int(game.get('queueId'))
        if (is_hex and not mode) or (not is_hex and queue and not q):
            failed = True
            continue
        # 自定义海斗与常规海斗共用 KIWI 样本。其他模式只匹配当前队列。
        if (is_hex and mode != 'KIWI') or (not is_hex and queue and queue != q):
            continue
        gid = _int(game.get('gameId'))
        if gid and gid in seen:
            continue
        seen.add(gid)
        player = next((p for p in game['participants'] if p['puuid'] == puuid), None)
        if player is None:
            failed = True
            continue
        if is_hex and len(game['participants']) < rating.MIN_PARTICIPANTS:
            seconds = _int(player.get('timePlayed') or game.get('gameDuration'))
            if (gid <= 0 or rating.should_skip_game({'json': game}, player)
                    or 0 < seconds < rating.HEX_DEFAULT_OPTIONS['min_game_duration_seconds']):
                failed = True
                continue
            if attempts >= _MAX_DETAILS_PER_PLAYER:
                continue
            attempts += 1
            if gid not in details:
                raw_detail = client.raw_detail(gid)
                details[gid] = _game(raw_detail) if raw_detail else None
            game = details[gid]
            if not game or _int(game.get('gameId')) != gid:
                failed = True
                continue
        games.append({'json': game})
    return games if games or not failed else None


def _stats(client, puuid, count, queue, is_hex, details):
    """只缓存有效样本的汇总。缺少评分所需数据时不显示其他模式的替代值。"""
    failed = {'fetch': 'failed'}
    if not puuid:
        return failed
    try:
        games = _matches(client, puuid, count, queue, is_hex, details)
        if games is None:
            return failed
        if not games:
            return {'fetch': 'empty'}
        if is_hex:
            score = rating.calculate_hex_mayhem_score(games, puuid)
        else:
            score = rating.calculate_player_strength_score(games, puuid)
        if not score:
            return failed
        ref = score['games']
        key = 'hex_mayhem_score' if is_hex else 'strength_score'
        return {
            'fetch': 'ok', key: {'score': score['score']}, 'samples': len(ref),
            'score': str(int(score['score'])) if is_hex else f"{score['score']:.1f}",
            'win': f"{sum(g['win'] for g in ref) / len(ref):.0%}",
            'kda': f"{sum(g['kda'] for g in ref) / len(ref):.2f}",
        }
    except Exception:
        # 网络失败、权限受限或响应不合法均局限于单行，避免把失败当作空战绩。
        return failed


class Power:
    def __init__(self):
        self.reset()

    def reset(self):
        self._session = None
        self._stats = {}

    def refresh(self, client, snapshot: dict, settings: dict) -> list[dict]:
        team = snapshot.get('team')
        if (not settings.get('team_power_panel') or snapshot.get('phase') != 'ChampSelect'
                or not team or snapshot.get('connected') is False):
            self.reset()
            return []
        count = min(50, max(5, _int(settings.get('team_power_fetch_count') or 20, 20)))
        queue = _int(snapshot.get('queue_id'))
        is_hex = queue in (2400, 3270) or rating.is_hex_mayhem_mode(snapshot.get('game_mode'))
        session = (snapshot.get('account_id'), snapshot.get('session_id'), queue, is_hex, count)
        if self._session != session:
            self.reset()
            self._session = session

        # 换楼只重排，队员变化只查询新增玩家。匿名玩家仍占一行，保持头像对齐。
        details, active, players = {}, {}, []
        for i, p in enumerate(team[:5], 1):
            puuid = str(p.get('puuid') or '').strip()
            if str(p.get('nameVisibilityType')).upper() == 'HIDDEN':
                puuid = ''
            if puuid not in self._stats:
                self._stats[puuid] = _stats(client, puuid, count, queue, is_hex, details)
            active[puuid] = self._stats[puuid]
            players.append({**active[puuid], 'floor': _int(p.get('floor'), i), 'me': bool(p.get('is_me'))})
        self._stats = active

        titles = rating.assign_team_titles(players, is_hex)
        rating.fill_missing_titles(players, is_hex, titles)
        rows = []
        for i, p in enumerate(players):
            title = ' '.join(titles.get(i, rating.format_title(99)))
            rows.append({
                'floor': p['floor'], 'me': p['me'], 'fetch': p['fetch'],
                'title': '未评级' if p['fetch'] == 'failed' else title,
                'score': p.get('score', '--'), 'win': p.get('win', '--'),
                'kda': p.get('kda', '--'), 'samples': p.get('samples', 0),
                'win_label': '海斗胜率' if is_hex else '胜率',
                'score_label': '海斗战力' if is_hex else '综合评分',
            })
        return sorted(rows, key=lambda r: r['floor'])

    @staticmethod
    def chat_text(rows: list[dict]) -> str:
        """仅拼接一条多行文本。是否发送及发送去重由调用方决定。"""
        lines = []
        for r in rows:
            if r['fetch'] == 'ok':
                stats = (f"{r.get('win_label', '胜率')}{r['win']} KDA{r['kda']} "
                         f"{r.get('score_label', '综合评分')}{r['score']}")
            else:
                stats = '无战绩' if r['fetch'] == 'empty' else '查询失败'
            lines.append(f"{r['floor']}楼 {r['title']} {stats}")
        return '\n'.join(lines)
