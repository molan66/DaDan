"""Phase validation and bounded local actions. Callers supply a fresh snapshot."""

import re
import time

from .local import Rejected, Unavailable
from .cards import CARD_CANDIDATE_COUNT, CardResult, SUPPORTED_QUEUES
from .records import num, obj, rows, seq, text, uid


PHASE = '/lol-gameflow/v1/gameflow-phase'
READY = '/lol-matchmaking/v1/ready-check'
SESSION = '/lol-champ-select/v1/session'
QUEUE = '/lol-lobby/v2/lobby/matchmaking/search'
POSTGAME = ('WaitingForStats', 'PreEndOfGame', 'EndOfGame')
_SIMPLE = {
    'queue': (('Lobby',), 'POST', QUEUE, '已请求开始匹配'),
    'cancel_queue': (('Matchmaking',), 'DELETE', QUEUE, '已请求取消匹配'),
    'accept': (('ReadyCheck',), 'POST', READY + '/accept', '已提交接受对局'),
    'decline': (('ReadyCheck',), 'POST', READY + '/decline', '已提交拒绝对局'),
    'return': (POSTGAME, 'POST', '/lol-lobby/v2/play-again', '已请求返回房间'),
    'quit': (('None', 'Lobby', 'Matchmaking', *POSTGAME), 'POST',
             '/process-control/v1/process/quit', '已请求客户端正常退出'),
}


def _picks(session):
    cell = num(session.get('localPlayerCellId'), -1)
    for group in seq(session.get('actions')):
        for action in rows(group if isinstance(group, list) else [group]):
            if cell >= 0 and action.get('type') == 'pick' and num(action.get('actorCellId'), -1) == cell:
                yield action


def _champions(values):
    ids = [num(item.get('championId') if isinstance(item, dict) else item) for item in seq(values)]
    return list(dict.fromkeys(i for i in ids if 0 < i <= 1000))


def selection(session, account):
    cell = num(session.get('localPlayerCellId'), -1)
    team = []
    current = 0
    for index, player in enumerate(rows(session.get('myTeam')), 1):
        slot = num(player.get('cellId'), -1)
        me = cell >= 0 and slot == cell
        visible = text(player.get('nameVisibilityType')).upper() in ('', 'VISIBLE', 'SHOWN')
        puuid = account if me else uid(player.get('puuid')) if visible else ''
        cid = num(player.get('championId'))
        if me:
            current = cid
        team.append(dict(floor=index, is_me=me, puuid=puuid, cell_id=slot, champion_id=cid))
    queue = num(session.get('queueId'))
    bench = _champions(session.get('benchChampions') or session.get('bench'))
    locked = any(a.get('completed') is True for a in _picks(session))
    mode = text(session.get('gameMode')) or {2400: 'KIWI', 3270: 'KIWI', 450: 'ARAM'}.get(queue, '')
    side = ('蓝方' if cell < 5 else '红方') if 0 <= cell <= 9 and queue != 1700 else ''
    return dict(current=current, locked=locked, bench=bench, team=team, queue_id=queue,
                allow_subset=session.get('allowSubsetChampionPicks') is True, game_mode=mode,
                my_side=side, time_left=max(0, num(obj(session.get('timer')).get('timeLeftInPhase'))))


def identifier(session):
    return str(session.get('gameId') or session.get('id') or '')


def _hero_name(action, champion_id):
    names = obj(action.get('hero_names'))
    name = text(names.get(champion_id) or names.get(str(champion_id)))
    return name or f'英雄 {champion_id}'


def _card_blockers(action,state,session):
    queue_id=num(state.get('queue_id'))
    blockers=[]
    if not action.get('card_click'):
        blockers.append('点卡动作未获准')
    if not state.get('allow_subset'):
        blockers.append('当前模式不允许子集选人')
    if num(state.get('current')):
        blockers.append('当前英雄不为空')
    if queue_id not in SUPPORTED_QUEUES:
        blockers.append('队列不在点卡支持列表')
    if not identifier(session):
        blockers.append('选人会话缺少标识')
    if not callable(action.get('allowed')):
        blockers.append('操作有效性检查不可用')
    return blockers


def pick_diagnostic(action,state,session,*,allowed_count=None,trigger='',blockers=None):
    candidates=_champions(action.get('candidates')) or _champions([action.get('target')])
    allowed='未知' if allowed_count is None else str(allowed_count)
    blocked=blockers if blockers is not None else _card_blockers(action,state,session)
    action_id=action.get('id','未知')
    enabled=action.get('foreground_card_click')
    switch='是' if enabled is True else '否' if enabled is False else '未知'
    return (f"actionId={action_id},queueId={num(state.get('queue_id'))},自动候选数={len(candidates)},"
            f"客户端候选数={allowed},allowSubset={'是' if state.get('allow_subset') else '否'},"
            f"foregroundCardClick={switch},cardClick={'是' if action.get('card_click') else '否'},"
            f"当前英雄={num(state.get('current'))},"
            f"触发={trigger or '候选列表不可用'},点卡入口拦截={','.join(blocked) if blocked else '无'}")


def _finish_pick(client,action,state,session,pick,champion_id):
    """Complete only the same verified preselection; never inject another click."""
    try:
        phase=text(client.request('GET',PHASE))
    except Unavailable:
        return 'unknown','已预选英雄，但客户端阶段暂时无法确认，请手动检查'
    if phase!='ChampSelect':
        return 'skip','选人阶段已结束，未补锁定'
    try:
        account=uid(obj(client.request('GET','/lol-summoner/v1/current-summoner')).get('puuid'))
    except Unavailable:
        return 'unknown','已预选英雄，但账号暂时无法确认，请手动检查'
    if not account or account!=state['account_id']:
        return 'skip','账号已变化，未补锁定'
    try:
        fresh=obj(client.request('GET',SESSION))
    except Unavailable:
        return 'unknown','已预选英雄，但选人状态暂时无法确认，请手动检查'
    selected=next((a for a in _picks(fresh) if a.get('id')==pick['id']),None)
    if (identifier(fresh)!=identifier(session)
            or num(fresh.get('localPlayerCellId'),-1)!=num(session.get('localPlayerCellId'),-1)
            or not selected or num(selected.get('championId'))!=champion_id):
        return 'skip','预选英雄已变化，未补锁定'
    if selected.get('completed') is True:
        return 'ok',f'客户端已锁定{_hero_name(action,champion_id)}'
    if selected.get('isInProgress') is not True:
        return 'skip','当前已不在本人选人回合，未补锁定'
    prefix=SESSION if fresh.get('isLegacyChampSelect',True) else '/lol-lobby-team-builder/champ-select/v1/session'
    if not callable(action.get('allowed')) or not action['allowed']():
        return 'skip','操作已取消，未补锁定'
    try:
        client.request('POST',f"{prefix}/actions/{num(pick['id'])}/complete")
    except Unavailable:
        # A failed response can arrive after the client applied the request.
        # Read once, but never resend the completion write.
        try:
            check=obj(client.request('GET',SESSION))
            confirmed=next((a for a in _picks(check) if a.get('id')==pick['id']),{})
            if (identifier(check)==identifier(session) and confirmed.get('completed') is True
                    and num(confirmed.get('championId'))==champion_id):
                return 'ok',f'已选中并锁定{_hero_name(action,champion_id)}'
        except Unavailable:
            pass
        return 'unknown',f'已预选{_hero_name(action,champion_id)}，补锁定请求结果未确认，请手动检查'
    for pause in (.15,.3,.55):
        time.sleep(pause)
        try:
            check=obj(client.request('GET',SESSION))
        except Unavailable:
            return 'unknown',f'已预选{_hero_name(action,champion_id)}，补锁定后读回失败，请手动检查'
        if identifier(check)!=identifier(session):
            break
        confirmed=next((a for a in _picks(check) if a.get('id')==pick['id']),{})
        if confirmed.get('completed') is True and num(confirmed.get('championId'))==champion_id:
            return 'ok',f'已选中并锁定{_hero_name(action,champion_id)}'
        if num(confirmed.get('championId'))!=champion_id:
            break
    return 'unknown',f'已预选{_hero_name(action,champion_id)}，客户端尚未确认锁定，请手动锁定'


def _card(client,action,state,session,pick,*,allowed_count=None,trigger='候选列表不可用'):
    blockers=_card_blockers(action,state,session)
    if blockers:
        status,message='skip','客户端没有明确本轮可选英雄，请手动选择'
    else:
        status,message=_click_card(client,action,state,session,pick)
    if status=='ok':
        return status,message
    diagnostic=pick_diagnostic(action,state,session,allowed_count=allowed_count,
                                trigger=trigger,blockers=blockers)
    return status,f'{message}（{diagnostic}）'


def _click_card(client,action,state,session,pick):
    try:
        check=obj(client.request('GET',SESSION))
    except Unavailable:
        return 'skip','点卡前无法确认客户端选人状态，未发送鼠标输入'
    if (identifier(check)!=identifier(session) or num(check.get('queueId'))!=state['queue_id']
            or num(check.get('queueId')) not in SUPPORTED_QUEUES
            or not check.get('allowSubsetChampionPicks')
            or selection(check,state['account_id'])['current']
            or not any(a.get('id')==pick['id'] and a.get('isInProgress') is True
                       and not a.get('completed') and not a.get('championId') for a in _picks(check))):
        return 'skip','选人状态已变化，已取消点卡'
    attempts=CARD_CANDIDATE_COUNT
    for candidate in range(attempts):
        if not action['allowed']():
            return ('unknown','点卡已发送，操作随后取消；请手动检查客户端') if action.get('_card_sent') else ('skip','操作已取消')
        try:
            outcome=client.card(action['allowed'],candidate)
        except Unavailable:
            if action.get('_card_sent'):
                return 'unknown','点卡后客户端输入状态异常，请手动检查；为防误点未重试'
            raise
        if isinstance(outcome,CardResult) and outcome.status=='skip':
            detail='（'+outcome.detail+'）' if outcome.detail else ''
            if action.get('_card_sent'):
                return 'unknown','先前候选已发送但未确认；当前候选未发送：'+outcome.message+detail+'；为防重复点击已停止'
            return 'skip',outcome.message+detail
        if not isinstance(outcome,CardResult) and not outcome:
            if action.get('_card_sent'):
                return 'unknown','先前候选已发送但未确认，当前候选也未发送；为防重复点击已停止'
            return 'skip','请在前台客户端手动选卡'
        action['_card_sent']=True
        last_session=None
        for pause in (.15,.3,.55,.8):
            time.sleep(pause)
            try:
                check=obj(client.request('GET',SESSION))
            except Unavailable:
                return 'unknown','点卡输入已发送，但客户端读回失败；为防重复点击，请手动检查'
            if identifier(check)!=identifier(session):
                return 'unknown','点卡后选人会话已变化，请手动检查客户端'
            last_session=check
            chosen=next((a for a in _picks(check) if a.get('id')==pick['id']),None)
            if chosen and chosen.get('completed') is True and num(chosen.get('championId'))>0:
                return 'ok',f"客户端已锁定{_hero_name(action,num(chosen['championId']))}"
            if chosen and num(chosen.get('championId'))>0 and chosen.get('isInProgress') is True:
                status,message=_finish_pick(client,action,state,session,pick,num(chosen['championId']))
                if status=='skip':
                    return 'unknown','点卡后状态变化，未补锁定，请手动检查客户端'
                return status,message
        if isinstance(outcome,CardResult) and outcome.status!='sent':
            detail=f'（{outcome.detail}）' if outcome.detail else ''
            return 'unknown',outcome.message+detail+'；为防误点未继续扫描'
        if not last_session:
            return 'unknown','点卡后未取得有效客户端读回，请手动检查'
        still_my_turn=any(a.get('id')==pick['id'] and a.get('isInProgress') is True
                          and not a.get('completed') and not a.get('championId')
                          for a in _picks(last_session))
        if not still_my_turn:
            return 'unknown','点卡后选人状态无法安全确认，请手动检查客户端'
    return 'unknown',f'已安全尝试 {attempts} 个旧版卡片位置，仍未读回选中英雄，请手动选择'


def _select(client, action, state, session):
    prefix = SESSION if session.get('isLegacyChampSelect', True) else '/lol-lobby-team-builder/champ-select/v1/session'
    target = num(action.get('target'))
    swap = action['kind'] == 'swap'
    if swap:
        if (not state['locked'] or target not in state['bench'] or state['current'] == target
                or session.get('benchEnabled') is False):
            return 'skip', '当前无法交换该英雄'
        client.request('POST', f'{prefix}/bench/swap/{target}')
    else:
        pick = next((a for a in _picks(session) if a.get('isInProgress') is True
                     and not a.get('completed') and num(a.get('id'), -1) >= 0), None)
        if not pick or state['locked']:
            return 'skip', '当前没有轮到你选英雄'
        if state['allow_subset'] and num(pick.get('championId'))>0:
            return _finish_pick(client,action,state,session,pick,num(pick['championId']))
        candidates = _champions(action.get('candidates')) or _champions([target])
        # subsetChampionIds is the client's explicit candidate set for this pick.
        # The broader available/pickable endpoints can contain the whole roster,
        # so only trust those as a direct candidate list when they are small.
        allowed = _champions(session.get('subsetChampionIds'))
        authoritative = bool(allowed)
        if not allowed:
            allowed = _champions(session.get('availableChampionIds'))
        if not allowed:
            try:
                allowed = _champions(client.request('GET', '/lol-champ-select/v1/pickable-champion-ids'))
            except Unavailable:
                if action.get('card_click') and state['allow_subset'] and state['queue_id'] in SUPPORTED_QUEUES:
                    return _card(client,action,state,session,pick,trigger='客户端候选接口不可用')
                diagnostic=pick_diagnostic(action,state,session,trigger='客户端候选接口不可用')
                return 'skip',f'无法确认本轮候选，请手动选择英雄（{diagnostic}）'
        if state['allow_subset'] and (not allowed or (len(allowed) > 5 and not authoritative)):
            # Generic client endpoints sometimes return all owned champions.
            trigger='客户端候选为空' if not allowed else '客户端候选超过5项'
            return _card(client,action,state,session,pick,allowed_count=len(allowed),trigger=trigger)
        target = next((cid for cid in candidates if cid in allowed), 0)
        if (not target and action.get('fallback') and state['allow_subset'] and allowed
                and (authoritative or len(allowed) <= 5)):
            target = allowed[0]
        if not target:
            if action.get('card_click') and state['allow_subset'] and state['queue_id'] in SUPPORTED_QUEUES:
                return _card(client,action,state,session,pick,allowed_count=len(allowed),
                             trigger='偏好未命中客户端候选')
            diagnostic=pick_diagnostic(action,state,session,allowed_count=len(allowed),
                                        trigger='偏好未命中客户端候选')
            return 'skip',f'客户端没有提供可用候选，请手动选择英雄（{diagnostic}）'
        client.request('PATCH', f"{prefix}/actions/{num(pick['id'])}", {'championId': target, 'completed': True})

    # Some client versions silently ignore writes. Never retry a write on timeout.
    for pause in (0, .08, .16):
        if pause:
            time.sleep(pause)
        try:
            check = obj(client.request('GET', SESSION))
        except Unavailable:
            break
        if not check or identifier(check) != identifier(session):
            break
        if swap:
            if selection(check, state['account_id'])['current'] == target:
                return 'ok', f'已交换到{_hero_name(action,target)}'
        elif any(a.get('completed') is True and num(a.get('championId')) == target for a in _picks(check)):
            return 'ok', f'已锁定{_hero_name(action,target)}'
    if not swap and action.get('card_click'):
        return _card(client,action,state,session,pick,allowed_count=len(allowed),
                     trigger='REST选人读回未确认')
    if not swap:
        diagnostic=pick_diagnostic(action,state,session,allowed_count=len(allowed),
                                    trigger='REST选人读回未确认')
        return 'unknown',f'客户端尚未确认选人结果（{diagnostic}）'
    return 'unknown', '客户端尚未确认选人结果'


def _honor(client, account, sent):
    ballot = obj(client.request('GET', '/lol-honor-v2/v1/ballot'))
    game = num(ballot.get('gameId'))
    votes = num(obj(ballot.get('votePool')).get('votes'), 1)
    if game <= 0 or votes <= 0 or game in sent:
        return 'skip', '本局没有可用的点赞票'
    people = list(rows(ballot.get('eligibleAllies'))) + list(rows(ballot.get('eligibleOpponents')))
    chosen = set()
    submitted = 0
    for player in people:
        who = uid(player.get('puuid'))
        if not who or who in chosen or who == account:
            continue
        sent.add(game)
        try:
            client.request('POST', '/lol-honor-v2/v1/honor-player', dict(gameId=game, puuid=who,
                           summonerId=num(player.get('summonerId')), honorCategory='HEART'))
        except Rejected:
            # A definite rejection means the first vote was not accepted, so
            # allow the flow to retry. After any accepted vote, keep the game
            # marked to avoid duplicating a partial multi-vote submission.
            if submitted == 0:
                sent.discard(game)
            raise
        submitted += 1
        chosen.add(who)
        if len(chosen) >= votes:
            break
    return ('ok', f'已提交 {len(chosen)} 票点赞') if chosen else ('skip', '本局暂无可点赞玩家')


def execute(client, action, state, session, sent):
    phase, kind = state['phase'], text(action.get('kind'))
    if action.get('session_id') and action['session_id'] != state['session_id']:
        return 'skip', '对局阶段已变更'
    if kind in ('pick', 'swap') and phase == 'ChampSelect':
        return _select(client, action, state, session)
    if kind == 'honor' and phase in POSTGAME:
        return _honor(client, state['account_id'], sent)
    if kind not in _SIMPLE or phase not in _SIMPLE[kind][0]:
        return 'skip', '当前阶段不适用此操作'
    if phase == 'ReadyCheck':
        desired='Accepted' if kind=='accept' else 'Declined'
        if state['ready_response']==desired:
            return 'skip', '已是当前响应'
        if state['ready_state'] != 'InProgress':
            return 'skip', '确认阶段已结束'
    _, method, path, message = _SIMPLE[kind]
    client.request(method, path)
    return 'ok', message


def chat(client, session, body):
    body = text(body)
    if not body or len(body) > 500 or body.startswith('/'):
        return False
    room = text(obj(session.get('chatDetails')).get('multiUserChatId'))
    if room and '@' not in room:
        room += '@lol-champ-select.pvp.net'
    try:
        if not room:
            channels = client.request('GET', '/lol-chat/v1/conversations')
            choices = [text(c.get('id')) for c in rows(channels) if c.get('type') == 'championSelect']
            room = choices[0] if len(choices) == 1 else ''
        if not re.fullmatch(r'[\w.\-]+@lol-champ-select\.pvp\.net', room):
            return False
        client.request('POST', f'/lol-chat/v1/conversations/{room}/messages', {'body': body, 'type': 'chat'})
        return True
    except Unavailable:
        return False
