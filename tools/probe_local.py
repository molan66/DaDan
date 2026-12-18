"""Manual phase check. No profile, history, chat or matchmaking requests."""
import argparse
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from dadan.game.actions import PHASE
from dadan.game.local import Local, Unavailable


LOBBY = '/lol-lobby/v2/lobby'
PHASES = ('None', 'Lobby', 'Matchmaking', 'CheckedIntoTournament', 'ReadyCheck',
          'ChampSelect', 'GameStart', 'FailedToLaunch', 'InProgress', 'Reconnect',
          'WaitingForStats', 'PreEndOfGame', 'EndOfGame', 'TerminatedInError')


class ReadOnly(Local):
    def request(self, method, path, data=None, **kwargs):
        if method != 'GET' or path not in (PHASE, LOBBY) or data is not None or kwargs:
            raise RuntimeError('Only phase and lobby GETs are allowed')
        return super().request(method, path)

    def launch(self):
        raise RuntimeError('Probe must not launch the client')

    def card(self, allowed):
        raise RuntimeError('Probe must not click')


def check(io, *, check_mode=False):
    report = dict(phase=None, profile_checked=False, custom_mayhem=None, stage='connect')
    try:
        io.connect()
        report['stage'] = 'phase'
        phase = io.request('GET', PHASE)
        if phase not in PHASES:
            raise Unavailable('未识别客户端阶段')
        report['phase'] = phase
        if check_mode and phase == 'Lobby':
            report['stage'] = 'lobby'
            lobby = io.request('GET', LOBBY)
            config = lobby.get('gameConfig') if isinstance(lobby, dict) else None
            if not isinstance(config, dict):
                raise Unavailable('缺少房间配置')
            custom, mode = config.get('isCustom'), config.get('gameMode')
            if not isinstance(custom, bool) or not isinstance(mode, str) or not mode.strip():
                raise Unavailable('无法确认房间类型或模式')
            report['custom_mayhem'] = custom and mode == 'KIWI'
        report['stage'] = 'done'
    except Unavailable as err:
        report['error'] = str(err)
    finally:
        io.close()
    return report


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--game-dir', required=True)
    parser.add_argument('--check-mode', action='store_true', help='仅在 Lobby 阶段核对自定义海斗')
    args = parser.parse_args()
    report = check(ReadOnly(game_dir=args.game_dir), check_mode=args.check_mode)
    print(json.dumps(report, ensure_ascii=False, indent=2))


if __name__=='__main__':
    main()
