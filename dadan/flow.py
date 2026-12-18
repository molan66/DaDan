"""Single-threaded game flow, with no clocks, UI objects or client calls.

Use one Flow per client. Supply fresh snapshots in order and monotonic seconds.
Dispatch actions in order, reporting each original action to result() once,
including skipped attempts. A newer decision invalidates stale replies.
Session IDs identify a check, a selection or one whole post-game sequence.
The optional ready_state is authoritative. Zero ready_seconds means unknown.
Delays are deterministic so a recorded sequence is replayable.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from math import ceil

from .game.cards import SUPPORTED_QUEUES


_POST_GAME = {'WaitingForStats', 'PreEndOfGame', 'EndOfGame'}
_ARAM = {450, 451, 452, 720, 721, 860, 861, 2400, 2401, 2403, 2405, 2410, 2450, 3270}
_LABELS = {
    'queue': '匹配', 'accept': '接受对局', 'decline': '拒绝对局',
    'pick': '选择英雄', 'swap': '更换英雄', 'honor': '点赞', 'return': '返回房间',
}


def _number(value, default=0):
    try:
        return int(value)
    except (TypeError, ValueError, OverflowError):
        return default


def _heroes(values):
    if not isinstance(values, (list, tuple)):
        return []
    return list(dict.fromkeys(cid for v in values if (cid := _number(v)) > 0))


@dataclass
class _Stage:
    """Everything here expires on a phase group or session change."""

    group: str = ''
    session: str = ''
    pending: dict[str, dict] = field(default_factory=dict)
    done: set[str] = field(default_factory=set)
    timer: tuple[str, float] | None = None
    timer_start: float | None = None
    timer_cap: float = float('inf')
    retry: dict[str, float] = field(default_factory=dict)
    response: str = ''
    honor_phase: str = ''
    preinput: int = 0
    protected: int = 0
    confirmed: int = 0
    swap_after: dict[int, float] = field(default_factory=dict)


class Flow:
    """Policy only. The caller owns execution, connectivity and cancellation."""

    def __init__(self):
        self._serial = 0
        self._running = False
        self._paused = False
        self._owns_queue = False
        self._offline = False
        self._notice = ''
        self._stage = _Stage()

    def start(self) -> None:
        if not self._running:
            self._running = True
            self._notice = '已启动'

    def stop(self) -> list[dict]:
        """Only a successful queue request can establish ownership."""
        actions = [self._action('cancel_queue')] if self._owns_queue else []
        self._running = self._paused = self._owns_queue = self._offline = False
        self._stage = _Stage()
        self._notice = '已停止'
        return actions

    def view(self, now: float) -> dict:
        countdown = ''
        if self._stage.timer:
            kind, deadline = self._stage.timer
            countdown = f'{_LABELS[kind]}倒计时 {max(0, ceil(deadline - now))} 秒'
        return dict(running=self._running, paused=self._paused,
                    preinput=self._stage.preinput, countdown=countdown, notice=self._notice)

    def _action(self, kind, target=0, *, manual=False, candidates=None, **extra):
        self._serial += 1
        action = dict(id=self._serial, kind=kind, target=target, manual=manual,
                      candidates=candidates or [], session_id=self._stage.session, **extra)
        self._stage.pending[kind] = action.copy()
        return action

    def _observe(self, snapshot, settings):
        if not self._running:
            return False
        if not snapshot.get('connected'):
            # Reconnection can mean a different client. Never cancel its queue.
            # Keep only completed actions with a verifiable session identity.
            stage = self._stage
            self._stage = _Stage(stage.group, stage.session, done=stage.done)
            self._offline = True
            self._owns_queue = False
            self._notice = '等待客户端连接'
            return False

        phase = snapshot.get('phase') or 'None'
        group = 'post_game' if phase in _POST_GAME else phase
        session = str(snapshot.get('session_id') or '')
        stage = self._stage
        if (stage.group != group or (self._offline and not (stage.session and session))
                or (stage.session and session and stage.session != session)):
            if group != 'Matchmaking' or stage.group != 'Lobby':
                self._owns_queue = False
            # The client can briefly bounce from a refusal back to Matchmaking.
            # Only a fresh search from the lobby clearly indicates user intent.
            if group == 'Matchmaking' and stage.group in ('Lobby', 'None'):
                self._paused = False
            self._notice = ''
            stage = self._stage = _Stage(group, session)
        elif session:
            stage.session = session
        if self._offline:
            self._offline = False
            self._notice = ''

        if group == 'ReadyCheck':
            response = snapshot.get('ready_response')
            if response in ('Accepted', 'Declined') and response != stage.response:
                stage.response = response
                stage.timer = None
                stage.done.add('accept')
                if response == 'Declined':
                    stage.pending.pop('accept', None)
                    self._paused = True
                    self._notice = '已拒绝，自动匹配和接受已暂停'
                elif 'decline' not in stage.pending:
                    self._notice = '已接受对局'
        if not settings.get('auto_preinput_champion', True) and stage.preinput:
            stage.preinput = stage.protected = 0
        return True

    def tick(self, snapshot: dict, settings: dict, now: float) -> list[dict]:
        if not self._observe(snapshot, settings):
            return []
        stage = self._stage
        if stage.group == 'Lobby':
            enabled = (settings.get('auto_queue', True) and not self._paused
                       and not snapshot.get('searching'))
            return self._delayed('queue', enabled, settings.get('auto_queue_delay', 2), now)
        if stage.group == 'ReadyCheck':
            enabled = (settings.get('auto_accept', True) and not self._paused
                       and snapshot.get('ready_state', 'InProgress') == 'InProgress')
            return self._delayed('accept', enabled, settings.get('auto_accept_delay', 1),
                                 now, _number(snapshot.get('ready_seconds')))
        if stage.group == 'ChampSelect':
            return self._select(snapshot, settings, now)
        if stage.group == 'post_game':
            # A missing ballot can be checked again at the next settlement phase.
            # Its outcome never gates the independent return deadline.
            actions = []
            if (settings.get('auto_honor', True) and 'honor' not in stage.done
                    and 'honor' not in stage.pending and stage.honor_phase != snapshot['phase']):
                stage.honor_phase = snapshot['phase']
                actions.append(self._action('honor'))
            actions.extend(self._delayed('return', settings.get('auto_play_again', True),
                                         settings.get('auto_play_again_delay', 2), now))
            return actions
        return []

    def _delayed(self, kind, enabled, delay, now, seconds_left=0):
        # The three countdowns belong to mutually exclusive phase groups.
        stage = self._stage
        if not enabled or kind in stage.done or kind in stage.pending:
            stage.timer = None
            return []
        if not stage.timer:
            stage.timer_start = None if kind in stage.retry else now
            stage.timer_cap = stage.retry.pop(kind, float('inf'))
        if seconds_left > 0:
            stage.timer_cap = min(stage.timer_cap, now + seconds_left - 1)
        # A delay edit applies to the running countdown without restarting it
        # or overriding a client deadline or a retry interval.
        deadline = stage.timer_cap
        if stage.timer_start is not None:
            seconds = max(0, _number(delay, 1 if kind == 'accept' else 2))
            if kind == 'accept':
                seconds = min(15, seconds)
            deadline = min(deadline, stage.timer_start + seconds)
        stage.timer = (kind, deadline)
        if now < stage.timer[1]:
            return []
        stage.timer = None
        return [self._action(kind)]

    def manual(self, name: str, value, snapshot: dict, settings: dict, now: float) -> list[dict]:
        """Pass a champion ID for bench. The other commands ignore value."""
        if not self._observe(snapshot, settings):
            return []
        stage = self._stage
        if name == 'resume':
            self._paused = False
            self._notice = '已恢复'
        elif name in ('accept', 'decline') and stage.group == 'ReadyCheck':
            if snapshot.get('ready_state', 'InProgress') != 'InProgress' or name in stage.pending:
                return []
            stage.timer = None
            stage.done.add('accept')
            stage.pending.pop('decline' if name == 'accept' else 'accept', None)
            if name == 'decline':
                self._paused = True  # A failed refusal must not trigger an auto-accept.
                self._notice = '自动匹配和接受已暂停'
            return [self._action(name, manual=True)]
        elif name == 'bench' and stage.group == 'ChampSelect':
            cid = _number(value)
            if cid <= 0:
                return []
            if settings.get('auto_preinput_champion', True):
                stage.preinput = 0 if cid == stage.preinput else cid
                stage.protected = 0
                self._notice = '已设置预输入' if stage.preinput else '已取消预输入'
                if not stage.preinput or not snapshot.get('locked'):
                    return []
                if cid == _number(snapshot.get('current')):
                    stage.protected = cid
                    return []
            if (snapshot.get('locked') and cid != _number(snapshot.get('current'))
                    and cid in _heroes(snapshot.get('bench'))):
                return self._swap(cid, now, manual=True)
        return []

    def _select(self, snapshot, settings, now):
        stage = self._stage
        preferred = _heroes(settings.get('preferred_champions'))
        if not snapshot.get('locked'):
            if (not settings.get('auto_select_champion') or 'pick' in stage.pending
                    or 'pick' in stage.done or now < stage.retry.get('pick', 0)):
                return []
            queue = _number(snapshot.get('queue_id'))
            subset = bool(snapshot.get('allow_subset'))
            fallback = bool(settings.get('auto_pick_click_fallback', True)
                            and (subset or queue in _ARAM))
            candidates = _heroes([stage.preinput, *preferred])
            card_enabled=bool(settings.get('foreground_card_click'))
            card=bool(subset and queue in SUPPORTED_QUEUES and card_enabled)
            if card and now<stage.retry.setdefault('card_ready',now+1.2):
                return []
            if not candidates and not fallback and not card:
                return []
            stage.retry['pick'] = now + 3
            return [self._action('pick', candidates=candidates, queue_id=queue,
                                  allow_subset=subset, fallback=fallback,card_click=card,
                                  foreground_card_click=card_enabled,
                                  preselected=bool(subset and _number(snapshot.get('current'))>0))]

        stage.done.add('pick')
        stage.pending.pop('pick', None)
        current = _number(snapshot.get('current'))
        bench = set(_heroes(snapshot.get('bench')))
        if current in stage.swap_after:
            del stage.swap_after[current]
            self._notice = '更换英雄成功'
        if current and current == stage.preinput:
            stage.protected = current
        if current and current == stage.confirmed:
            stage.confirmed = 0
        if not bench or stage.protected or 'swap' in stage.pending:
            return []
        if stage.preinput:
            cid = stage.preinput
            if cid in bench:
                return self._swap(cid, now)
            if now < stage.swap_after.get(cid, 0):
                return []
            stage.preinput = 0
            self._notice = '目标英雄已不在备选池，已取消预输入'
        if settings.get('auto_pick_champion', True):
            # Include the last confirmed choice while snapshots are catching up.
            for cid in preferred:
                if cid in (current, stage.confirmed):
                    break
                if cid in bench:
                    return self._swap(cid, now)
        return []

    def _swap(self, cid, now, manual=False):
        stage = self._stage
        if 'swap' in stage.pending or now < stage.swap_after.get(cid, 0):
            return []
        return [self._action('swap', cid, manual=manual, preinput=stage.preinput == cid)]

    def result(self, action: dict, status: str, now: float) -> None:
        """Report confirmed, rejected, unverified, skipped or locally cancelled work."""
        stage = self._stage
        kind = action['kind']
        pending = stage.pending.get(kind)
        if not pending or pending['id'] != action.get('id'):
            return
        del stage.pending[kind]
        if status == 'cancelled':
            if kind == 'honor':
                stage.honor_phase = ''
            return
        ok = status == 'ok'
        if kind == 'queue':
            self._owns_queue = ok
            stage.done.add(kind)  # Non-host / already searching: wait for a phase change.
        elif kind == 'accept':
            if ok and pending['manual']:
                self._paused = False
            if ok or status == 'unknown' or pending['manual']:
                stage.done.add(kind)
            else:
                stage.retry[kind] = now + 1
        elif kind == 'return':
            if ok or status == 'unknown':
                stage.done.add(kind)
            else:
                stage.retry[kind] = now + 2
        elif kind == 'honor':
            if ok or status == 'unknown':
                stage.done.add(kind)
        elif kind == 'pick' and (ok or (status=='unknown' and
                                        (pending.get('card_click') or pending.get('preselected')))):
            stage.done.add(kind)
        elif kind == 'swap':
            cid = pending['target']
            if ok:
                stage.confirmed = cid
                stage.swap_after.pop(cid, None)
                if cid == stage.preinput or (pending['manual'] and not pending['preinput']):
                    stage.protected = cid
            else:
                stage.swap_after[cid] = now + 0.5
        if status == 'skip':
            return
        if kind == 'decline' and ok:
            self._notice = '已拒绝，自动匹配和接受已暂停'
        elif kind != 'honor' or ok:
            suffix = {'ok': '成功', 'failed': '失败', 'unknown': '结果未确认'}
            self._notice = _LABELS[kind] + suffix[status]
