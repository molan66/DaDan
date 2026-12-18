"""Pure normalizers for LCU profiles, native match history and end-of-game stats."""

import re
import math

from ..rating.strength_score import calculate_game_strength_score, calculate_hex_mayhem_game_score


def obj(value):
    return value if isinstance(value, dict) else {}


def seq(value):
    return value if isinstance(value, list) else []


def rows(value):
    return (entry for entry in seq(value) if isinstance(entry, dict))


def num(value, default=0):
    try:
        return default if isinstance(value, bool) else int(value)
    except (ValueError, TypeError, OverflowError):
        return default


def text(value):
    return value.strip() if isinstance(value, str) else ''


def uid(value):
    value = text(value)
    return value if re.fullmatch(r'[a-zA-Z0-9_-]{1,128}', value) and value.strip('0-') else ''


def name(player):
    game = text(player.get('gameName'))
    tag = text(player.get('tagLine'))
    if game:
        return game + (f'#{tag}' if tag and tag != '0' else '')
    return text(player.get('displayName')) or text(player.get('summonerName')) or text(player.get('internalName'))


def profile(me, ranks, honor, wallet, mastery):
    result = dict(name=name(me) or '召唤师', game_name=text(me.get('gameName')),
                  tag_line=text(me.get('tagLine')), account_id=uid(me.get('puuid')),
                  level=num(me.get('summonerLevel')), icon_id=num(me.get('profileIconId')),
                  xp_pct=max(0, min(100, num(me.get('percentCompleteForNextLevel')))),
                  honor=num(obj(honor).get('honorLevel')), wallet_ip=0, wallet_cosmetic=0,
                  wallet_mythic=0, wallet_rp=0)
    queues = obj(obj(ranks).get('queueMap'))
    for key, code in [('solo', 'RANKED_SOLO_5x5'), ('flex', 'RANKED_FLEX_SR')]:
        entry = obj(queues.get(code))
        result[key] = dict(tier=text(entry.get('tier')), division=text(entry.get('division')),
                           leaguePoints=num(entry.get('leaguePoints')), wins=num(entry.get('wins')),
                           losses=num(entry.get('losses'))) if entry else {}
    currencies = {'CURRENCY_champion': 'ip', 'CURRENCY_cosmetic': 'cosmetic',
                  'CURRENCY_mythic': 'mythic', 'CURRENCY_rp': 'rp'}
    for row in rows(wallet):
        key = currencies.get(text(row.get('lootName')))
        if row.get('type') == 'CURRENCY' and key:
            result['wallet_' + key] = num(row.get('count'))
    top = [dict(champion_id=num(m.get('championId')), level=num(m.get('championLevel')),
                points=num(m.get('championPoints')), grade=text(m.get('highestGrade')))
           for m in rows(mastery) if num(m.get('championId')) > 0]
    result['mastery_top'] = sorted(top, key=lambda m: (m['level'], m['points']), reverse=True)[:3]
    return result


def _win(value):
    key = str(value).lower()
    if key in ('win', 'true', '1', 'victory'):
        return True
    if key in ('fail', 'false', '0', 'loss', 'defeat'):
        return False
    return None


def _base(game):
    duration = num(game.get('gameDuration')) or num(game.get('gameLength'))
    if duration > 100_000:
        duration //= 1000
    created = num(game.get('gameCreation'))
    if 0 < created < 10_000_000_000:
        created *= 1000
    if not created:
        created = max(0, num(game.get('endOfGameTimestamp')) - duration * 1000)
    return dict(game_id=str(num(game.get('gameId'))), duration_s=max(0, duration),
                created_ms=created, queue_id=num(game.get('queueId')), mode=text(game.get('gameMode')))


def _stats(part):
    stats = obj(part.get('stats'))
    lane = next((text(value).upper() for value in (
        part.get('detectedTeamPosition'), part.get('teamPosition'), part.get('individualPosition'),
        obj(part.get('timeline')).get('lane'))
        if text(value).upper() not in ('', 'INVALID', 'NONE', 'UNKNOWN')), '')
    if lane in ('BOTTOM', 'BOT') and text(obj(part.get('timeline')).get('role')).upper() == 'DUO_SUPPORT':
        lane = 'UTILITY'
    return dict(win=_win(stats.get('win')), kills=num(stats.get('kills'), None),
                deaths=num(stats.get('deaths'), None), assists=num(stats.get('assists'), None),
                level=num(stats.get('champLevel') or stats.get('championLevel')),
                gold=num(stats.get('goldEarned')), dmg=num(stats.get('totalDamageDealtToChampions')),
                cs=num(stats.get('totalMinionsKilled')) + num(stats.get('neutralMinionsKilled')),
                lane=lane)


def _participants(game):
    identities = {num(i.get('participantId')): obj(i.get('player'))
                  for i in rows(game.get('participantIdentities')) if num(i.get('participantId')) > 0}
    for part in rows(game.get('participants')):
        pid = num(part.get('participantId'))
        if pid > 0:
            yield pid, part, identities.get(pid, part)


_HEX_FIELDS = ('kills', 'deaths', 'assists', 'totalDamageDealtToChampions', 'totalDamageTaken',
               'damageSelfMitigated', 'totalHealsOnTeammates', 'totalDamageShieldedOnTeammates',
               'timeCCingOthers', 'damageDealtToTurrets')
_STRENGTH_FIELDS = (*_HEX_FIELDS, 'goldEarned', 'damageDealtToObjectives', 'totalHeal',
                    'totalMinionsKilled', 'neutralMinionsKilled', 'visionScore',
                    'wardsPlaced', 'wardsKilled', 'detectorWardsPlaced', 'turretTakedowns')
_STRENGTH_CHALLENGES = ('dragonTakedowns', 'baronTakedowns', 'wardTakedowns', 'wardsGuarded')


def _counter(value):
    try:
        return type(value) in (int, float) and math.isfinite(value) and value >= 0
    except OverflowError:
        return False


def _awards(game):
    """Local estimate using 5.1.31's single-game score, never an official award.

    Native list responses often contain only the local participant. Compare only
    a complete 5v5 roster with every score input present; missing metrics are not
    silently filled with zero. Ties, remakes and known AFK games receive no badge.
    """
    mode = text(game.get('gameMode')).upper()
    if mode not in ('KIWI', 'ARAM', 'CLASSIC', 'URF', 'ONEFORALL', 'ULTBOOK'):
        return {}
    duration = _base(game)['duration_s']
    parts = list(rows(game.get('participants')))
    if num(game.get('gameId')) <= 0 or len(parts) != 10 or duration < 300:
        return {}
    required = _HEX_FIELDS if mode == 'KIWI' else _STRENGTH_FIELDS
    normalized = []
    ids = set()
    for part in parts:
        pid, team, champion = num(part.get('participantId')), num(part.get('teamId')), num(part.get('championId'))
        st = obj(part.get('stats'))
        challenges = obj(st.get('challenges')) or obj(part.get('challenges'))
        result = _win(st.get('win'))
        if (pid <= 0 or pid in ids or team not in (100, 200) or not 0 < champion <= 1000
                or result is None or any(not _counter(st.get(key)) for key in required)):
            return {}
        if any(st.get(key) is True or part.get(key) is True or challenges.get(key) is True
               for key in ('gameEndedInEarlySurrender', 'teamEarlySurrendered', 'hadAfkTeammate',
                           'leaver', 'wasAfk')):
            return {}
        if mode != 'KIWI' and any(not _counter(challenges.get(key)) for key in _STRENGTH_CHALLENGES):
            return {}
        ids.add(pid)
        normalized.append(dict(st, puuid=str(pid), championId=champion, teamId=team, win=result,
                               timePlayed=duration, teamPosition=_stats(part)['lane'], challenges=challenges))
    teams = [[p for p in normalized if p['teamId'] == team] for team in (100, 200)]
    if (any(len(team) != 5 or len({p['win'] for p in team}) != 1 for team in teams)
            or teams[0][0]['win'] == teams[1][0]['win']):
        return {}
    model = {'json': {'gameMode': mode, 'gameId': num(game.get('gameId')),
                      'gameDuration': duration, 'participants': normalized}}
    calculate = calculate_hex_mayhem_game_score if mode == 'KIWI' else calculate_game_strength_score
    scored = [(p, calculate(model, p['puuid'])) for p in normalized]
    if any(not score or not math.isfinite(score['score']) for _, score in scored):
        return {}
    awards = {}
    for team in (100, 200):
        ranked = sorted(((p, score['score']) for p, score in scored if p['teamId'] == team),
                        key=lambda pair: pair[1], reverse=True)
        if ranked[0][1] - ranked[1][1] <= 1e-9:
            continue
        player, score = ranked[0]
        award = 'MVP' if player['win'] else 'SVP'
        algorithm = '海斗单局评分' if mode == 'KIWI' else '综合单局评分'
        awards[int(player['puuid'])] = dict(
            award=award, award_score=score,
            award_source='local-5.1.31-hex' if mode == 'KIWI' else 'local-5.1.31-strength',
            award_hint=f'本机估算：沿用 5.1.31 {algorithm}，在完整十人数据中取'
                       f'{"胜方" if player["win"] else "败方"}队内最高分；并列不标记。并非客户端官方奖项。')
    return awards


def summary(game, account):
    for pid, part, player in _participants(game):
        if uid(player.get('puuid')) != account:
            continue
        data = _stats(part)
        stats = obj(part.get('stats'))
        if data['win'] is None or stats.get('gameEndedInEarlySurrender') is True:
            return None
        data.update(_base(game), champion_id=num(part.get('championId')), **_awards(game).get(pid, {}))
        if data['duration_s'] <= 0:
            data['duration_s'] = num(stats.get('timePlayed')) // 1000
        return data
    return None


def settlement(game, account):
    if num(game.get('gameId')) <= 0:
        return None
    for team in rows(game.get('teams')):
        for p in rows(team.get('players')):
            if uid(p.get('puuid')) == account:
                data = _stats(p)
                data['win'] = _win(team.get('isWinningTeam', team.get('win', data['win'])))
                if data['win'] is not None:
                    return {**_base(game), **data, 'champion_id': num(p.get('championId'))}
    return None


def detail(game, account):
    players, teams = [], []
    my_pid = -1
    awards = _awards(game)
    for pid, part, player in _participants(game):
        if uid(player.get('puuid')) == account:
            my_pid = pid
        st = obj(part.get('stats'))
        multi = next((label for key, label in [('pentaKills', '五杀'), ('quadraKills', '四杀'),
                                               ('tripleKills', '三杀'), ('doubleKills', '双杀')]
                      if num(st.get(key)) > 0), '')
        players.append(dict(_stats(part), pid=pid, name=name(player), team=num(part.get('teamId')),
                            cid=num(part.get('championId')), taken=num(st.get('totalDamageTaken')),
                            vision=num(st.get('visionScore')), wards=num(st.get('wardsPlaced')),
                            wards_killed=num(st.get('wardsKilled')), multi=multi,
                            spell1=num(part.get('spell1Id')), spell2=num(part.get('spell2Id')),
                            items=[num(st.get(f'item{i}')) for i in range(7)],
                            augments=[num(st.get(f'playerAugment{i}')) for i in range(1, 7)],
                            **awards.get(pid, {})))
    for team in rows(game.get('teams')):
        teams.append(dict(team_id=num(team.get('teamId')), win=_win(team.get('win')),
                          tower=num(team.get('towerKills')), dragon=num(team.get('dragonKills')),
                          baron=num(team.get('baronKills')), herald=num(team.get('riftHeraldKills')),
                          inhib=num(team.get('inhibitorKills'))))
    return dict(_base(game), players=players, teams=teams, my_pid=my_pid) if players else {}
