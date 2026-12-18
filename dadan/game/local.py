"""Local HTTPS only. Public CA: https://static.developer.riotgames.com/docs/lol/riotgames.pem"""

import os
from pathlib import Path
import re
import ssl
import time

import psutil
import requests


_CA = str(Path(__file__).with_name('riotgames.pem'))
_CLIENTS = {'leagueclient.exe', 'leagueclientux.exe'}


class _RiotTLS(requests.adapters.HTTPAdapter):
    def init_poolmanager(self, *args, **kwargs):
        context = ssl.create_default_context(cafile=_CA)
        # The Riot-signed legacy certificate omits Authority Key Identifier.
        # Python 3.13+ enables X509_STRICT by default, rejecting that extension
        # omission. Keep CA signature, validity and hostname checks enabled.
        context.verify_flags &= ~ssl.VERIFY_X509_STRICT
        kwargs['ssl_context'] = context
        return super().init_poolmanager(*args, **kwargs)


class Unavailable(Exception):
    """Safe to surface to the UI. Never include request URLs or replies."""


class Rejected(Unavailable):
    """The client explicitly rejected a request."""


def _local(path):
    return path.is_absolute() and not str(path).startswith(('\\\\', '//'))


def _owned_client(process):
    try:
        if (process.name().lower() in _CLIENTS
                and process.username().casefold() == psutil.Process().username().casefold()):
            exe = Path(process.exe())
            if _local(exe) and exe.name.lower() in _CLIENTS:
                return exe.parent
    except (OSError, psutil.Error):
        pass
    return None


def _running_folders():
    for proc in psutil.process_iter(['name']):
        if (proc.info.get('name') or '').lower() in _CLIENTS:
            folder = _owned_client(proc)
            if folder:
                yield folder


def _locations(directory, running=None):
    if directory:
        root = Path(directory)
        if _local(root):
            yield root
        return
    yield from _running_folders() if running is None else running
    # Only named installation paths. No recursive search or logs.
    drives = (Path(f'{letter}:/') for letter in 'CDEFGH')
    for root in (*drives, Path(os.getenv('LOCALAPPDATA') or '.')):
        if not _local(root):
            continue
        yield root / 'Riot Games/League of Legends'
        for base in ('WeGame/WeGameApps', 'WeGameApps', 'WeGame', '腾讯游戏'):
            for title in ('英雄联盟', '英雄联盟（含经典模式）', 'League of Legends'):
                yield root / base / title


def _launcher_paths(directory):
    for root in _locations(directory):
        # Selecting the client subdirectory is valid for connection discovery.
        # The Tencent login program lives one level above it, in a sibling.
        install = root.parent if root.name.casefold() == 'leagueclient' else root
        yield install / 'TCLS/client.exe'
        yield install / 'Launcher/Client.exe'
        yield root / 'LeagueClient.exe'


def _binding(folder):
    # Only accept the lockfile for the exact running application and Windows user.
    lock = folder / 'lockfile'
    try:
        if not lock.is_file() or lock.is_symlink():
            return None
        with lock.open('r', encoding='ascii') as stream:
            app, pid, port, password, scheme = stream.read(513).strip().split(':')
        if (app.lower() not in {'leagueclient', 'leagueclientux'} or scheme != 'https'
                or not pid.isdecimal() or not port.isdecimal() or not 0 < int(port) <= 65535
                or not re.fullmatch('[!-~]{1,256}', password)):
            return None
        if _owned_client(psutil.Process(int(pid))) == folder:
            return int(port), password
    except (OSError, ValueError, OverflowError, psutil.Error):
        pass
    return None


def _parse_connection_args(args):
    """Read only the LCU flags, never the Riot Client port or unrelated options."""
    if not isinstance(args, (list, tuple)) or not all(isinstance(a, str) for a in args):
        return None
    values = {}
    index = 0
    while index < len(args):
        arg = args[index].strip('"')
        key, equal, value = arg.partition('=')
        if key in ('--app-port', '--remoting-auth-token'):
            if key in values:
                return None
            if not equal:
                index += 1
                if index >= len(args):
                    return None
                value = args[index]
            values[key] = value.strip('"')
        index += 1
    port = values.get('--app-port', '')
    password = values.get('--remoting-auth-token', '')
    if (re.fullmatch(r'[0-9]{1,5}', port) and 0 < int(port) <= 65535
            and re.fullmatch(r'[!-~]{1,256}', password) and not password.startswith('--')):
        return int(port), password
    return None


def _process_binding(folder):
    # Same discovery source as 5.1.31. Inspect only the current user's exact
    # LeagueClient/LeagueClientUx executable in the selected installation.
    for process in psutil.process_iter(['name']):
        if ((process.info.get('name') or '').lower() not in _CLIENTS
                or _owned_client(process) != folder):
            continue
        try:
            binding = _parse_connection_args(process.cmdline())
            if binding and process.is_running() and _owned_client(process) == folder:
                return process, binding
        except (OSError, psutil.Error):
            continue
    return None


class Local:
    def __init__(self, game_dir=None, launcher=None):
        self.directory = game_dir or os.getenv('DADAN_GAME_DIR')
        self.launcher = launcher or os.getenv('DADAN_LAUNCHER')
        self._folder = None
        self._process = None
        self.discovery_source = ''
        self._next_search = 0.0
        self._session = None
        self._origin = ''
        self.generation = 0
        self.diagnostic = ''

    def _find(self):
        if self._process:
            process, binding = self._process
            try:
                if process.is_running() and _owned_client(process) == self._folder:
                    return binding
            except (OSError, psutil.Error):
                pass
            self._process = None
            self._folder = None
            self.discovery_source = ''
            self._next_search = 0.0
        if self._folder:
            existing = _binding(self._folder)
            if existing:
                return existing
            self._folder = None
        if time.monotonic() < self._next_search:
            return None
        self._next_search = time.monotonic() + 3
        self.diagnostic = ''
        running = tuple(dict.fromkeys(_running_folders()))
        if not running:
            # A leftover file must not hide the login button after game exit.
            return None
        self.diagnostic = '客户端已运行，等待连接信息'
        checked = set()
        for root in _locations(self.directory, running):
            for path in (root, root / 'LeagueClient'):
                if path in checked or path not in running:
                    continue
                checked.add(path)
                candidate = _process_binding(path)
                if candidate:
                    self._process = candidate
                    self._folder = path
                    self.discovery_source = 'process'
                    self.diagnostic = ''
                    return candidate[1]
                binding = _binding(path)
                if binding:
                    self.diagnostic = ''
                    self._folder = path
                    self.discovery_source = 'lockfile'
                    return binding
                lock = path / 'lockfile'
                try:
                    if lock.is_file() and not lock.is_symlink():
                        self.diagnostic = ('客户端已运行，连接文件为空' if not lock.stat().st_size
                                           else '本地连接信息未通过校验，请检查游戏目录')
                except OSError:
                    self.diagnostic = '无法读取本地连接文件，请检查目录权限'
        if self.directory and not checked:
            self.diagnostic = '客户端已运行，配置的游戏目录不匹配'
        return None

    def connect(self):
        if os.getenv('DADAN_OFFLINE') == '1':
            self.close()
            raise Unavailable('离线模式')
        try:
            binding = self._find()
        except (OSError, psutil.Error):
            binding = None
        if not binding:
            self.close()
            raise Unavailable(self.diagnostic or '等待本机英雄联盟客户端启动并登录')
        port, password = binding
        origin = f'https://127.0.0.1:{port}'
        if self._session and self._origin == origin and self._session.auth == ('riot', password):
            return
        self._drop_session()
        session = requests.Session()
        session.trust_env = False
        session.verify = _CA
        session.mount('https://127.0.0.1:', _RiotTLS())
        session.auth = ('riot', password)
        self._session, self._origin = session, origin
        self.generation += 1

    def request(self, method, path, data=None, *, image=False):
        if not self._session or os.getenv('DADAN_OFFLINE') == '1':
            raise Unavailable('客户端未连接')
        if not path.startswith('/') or path.startswith('//'):
            raise Rejected('本地资源路径无效')
        try:
            response = self._session.request(method, self._origin + path, json=data,
                                             timeout=(0.7, 1.8), allow_redirects=False)
        except requests.exceptions.SSLError:
            raise Unavailable('客户端证书校验失败') from None
        except (requests.RequestException, OSError):
            raise Unavailable('客户端连接中断或响应超时') from None
        status = response.status_code
        if not 200 <= status < 300:
            problem = Rejected if status < 500 else Unavailable
            raise problem(f'客户端请求未完成（HTTP {status}）')
        if image:
            content = response.content
            if len(content) <= 4_194_304 and content.startswith((b'\x89PNG\r\n\x1a\n', b'\xff\xd8\xff')):
                return content
            return b''
        if method != 'GET' or not response.content:
            return None
        try:
            return response.json()
        except ValueError:
            raise Unavailable('客户端响应格式异常') from None

    def card(self,allowed,candidate=0):
        from .cards import foreground_card
        return foreground_card(self._folder,allowed,candidate)

    def launch(self):
        if os.name != 'nt' or os.getenv('DADAN_OFFLINE') == '1':
            return 'skip', '当前环境不支持启动游戏'
        try:
            if any(_running_folders()):
                return 'skip', '客户端已运行，请检查连接状态和游戏目录'
            if self.launcher:
                paths = [Path(self.launcher)]
            else:
                paths = _launcher_paths(self.directory)
            for path in paths:
                if not _local(path) or path.is_symlink() or not path.is_file():
                    continue
                if path.name.lower() == 'client.exe' and path.parent.name.lower() in ('tcls', 'launcher'):
                    args = ''
                elif path.name.lower() == 'leagueclient.exe':
                    args = ''
                elif path.name.lower() == 'riotclientservices.exe':
                    args = '--launch-product=league_of_legends --launch-patchline=live'
                else:
                    continue
                os.startfile(str(path), 'open', args, str(path.parent))
                return 'ok', '已请求启动英雄联盟，请在官方登录器中登录'
        except (OSError, psutil.Error):
            return 'failed', '无法打开登录器，请手动启动英雄联盟'
        return 'failed', '找不到登录器，请配置安装路径或手动启动英雄联盟'

    def close(self):
        self._process = None
        self._folder = None
        self.discovery_source = ''
        self._drop_session()

    def _drop_session(self):
        if self._session:
            self._session.auth = None
            self._session.close()
            self._session = None
        self._origin = ''
