"""Bounded LCU phase check, without profiles, settings or license writes."""
import stat

from . import local
from .actions import PHASE


MESSAGES = {
    10: '未识别到当前用户的客户端。请确认已通过官方登录器登录。',
    11: '客户端正在运行，暂未发现可用的 LCU 连接参数。',
    12: '客户端正在运行，进程参数暂不可用且连接文件为空。请检查客户端是否完成登录。',
    13: '连接文件有内容。尚未验证大厅连接，请在助手中查看实际连接状态。',
    14: '无法确认客户端或文件状态。请检查当前 Windows 用户和游戏目录权限。',
    15: '发现多处客户端目录，暂时无法确定当前使用的客户端。',
    16: 'LCU 已响应，连接自检通过。未读取账号资料、启动脚本或执行游戏操作。',
    17: '已发现客户端，但 TLS 证书校验失败。',
}


def metadata_status() -> int:
    try:
        folders = set(local._running_folders())
        if not folders:
            return 10
        if len(folders) != 1:
            return 15
        try:
            info = (folders.pop() / 'lockfile').lstat()
        except FileNotFoundError:
            return 11
        if not stat.S_ISREG(info.st_mode) or getattr(info, 'st_file_attributes', 0) & stat.FILE_ATTRIBUTE_REPARSE_POINT:
            return 14
        return 13 if info.st_size else 12
    except (OSError, local.psutil.Error):
        return 14


def inspect_client() -> int:
    io = local.Local()
    try:
        io.connect()
        phase = io.request('GET', PHASE)
        return 16 if phase in ('None', 'Lobby', 'Matchmaking', 'CheckedIntoTournament',
            'ReadyCheck', 'ChampSelect', 'GameStart', 'FailedToLaunch', 'InProgress',
            'Reconnect', 'WaitingForStats', 'PreEndOfGame', 'EndOfGame', 'TerminatedInError') else 14
    except local.Unavailable as error:
        if str(error) == '客户端证书校验失败':
            return 17
        return 14 if io.discovery_source else metadata_status()
    finally:
        io.close()
