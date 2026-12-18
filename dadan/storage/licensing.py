"""Offline device licenses. The v1 machine ID and signed payload remain stable."""
import datetime
import hashlib
import json
import os
from pathlib import Path
import re
import subprocess
import threading
import time

from . import license_crypto as LC, license_state as history


PUBLIC_KEY_HEX = (
    '529a4d7c3f1ab7a4d48620aba382ad9a'
    'ad3e3c33e9da287e6d594fa9afdb5d33'
)
STATE_FILENAME = 'license.json'
TRIAL_DAYS = 7
CLOCK_TOLERANCE = 300
_TRIAL_LOCK = threading.RLock()
_CACHE_LOCK = threading.Lock()
_CACHE = {}
_COLLECT_LOCK = threading.Lock()
_CLOCK_WATERMARK_FILENAMES = ('clock_watermark.json', '.clock_watermark', '.cw')
_TRIAL_FILENAMES = ('trial.json', '.trial_state', '.trial_watermark')
_MAX_EXPIRY_DAYS = 36525
_EPOCH = datetime.date(2020, 1, 1)
_ZERO = bytes(8)


class LicenseError(Exception):
    """Safe to display. Never include the code or component values."""


class ClockError(LicenseError):
    def __init__(self):
        super().__init__('系统时间异常，请校准时间后重新检查。')


class SessionClock:
    """During a session, turning back the wall clock cannot extend a term."""

    def __init__(self):
        self._anchor = None
        self._lock = threading.Lock()

    def now(self):
        with self._lock:
            wall, ticks = time.time(), time.monotonic()
            if not history.valid_timestamp(wall):
                raise ClockError
            if self._anchor is not None:
                start, since = self._anchor
                expected = start + max(0, ticks - since)
                if wall < expected - CLOCK_TOLERANCE:
                    raise ClockError
                if wall <= expected:
                    return expected
            self._anchor = wall, ticks
            return wall


clock = SessionClock()

# The slot order and hash input are part of the original license format.
SLOT_TAGS = (
    'board_uuid',
    'cpu_id',
    'board_serial',
    'disk_serial',
)

#: 组装机 / OEM 常见的无意义占位串。
#: 比对键已按「去点 + 去空格 + 小写」归一化（见 _norm_component），
#: 所以 'To be filled by O.E.M.' 与 'tobefilledbyoem' 是同一个键。
_PLACEHOLDER_KEYS = {
    'none', 'null', 'unknown', 'defaultstring', 'default',
    'tobefilledbyoem', 'tobefilledbyeom', 'filledbyoem',
    'systemserialnumber', 'systemmanufacturer', 'systemproductname',
    'notspecified', 'notapplicable', 'na', 'oem', 'oemid',
    'baseboardserialnumber', 'chassisserialnumber', 'serialnumber',
    'invalid', 'notavailable',
}

_ALL_ZERO_OR_F = re.compile(r'^(?:0+|f+)$')

def _norm_component(raw):
    """把 OEM 占位值归一化成空串 —— 空串代表"这台机器取不到该项"。

    ⚠️ 占位比对必须**先去掉点号和空格再比**：真实值形如
       'To be filled by O.E.M.'，而本函数开头已 strip 掉结尾的点 →
       拿到 'To be filled by O.E.M'，与集合里的带点写法对不上，
       占位值就会漏网（实测被测试逮到）。故两边都做「去点+去空格+小写」。
    """
    s = (raw or '').strip().strip('.').strip()
    s = re.sub(r'\s+', ' ', s)
    # 比对键：去掉 点/空格/下划线/连字符/斜杠 后转小写。
    # ⚠️ 斜杠必须在列 —— 占位串 'N/A' 靠它才能归成 'na' 命中集合；
    #    漏掉斜杠会让 'N/A' 原样留下，成为一堆机器的"共同指纹"（实测踩到）。
    key = re.sub(r'[.\s_\-/\\]', '', s).lower()
    if not key:
        return ''
    if key in _PLACEHOLDER_KEYS or _ALL_ZERO_OR_F.match(key):
        return ''
    # 磁盘序列号实测形如 "0000_..._3CE9." —— 结尾杂点已在上方 strip
    return s


_PS_COLLECT = (
    "$ErrorActionPreference='SilentlyContinue';"
    "$a=(Get-CimInstance Win32_ComputerSystemProduct).UUID;"
    "$b=(Get-CimInstance Win32_Processor).ProcessorId;"
    "$c=(Get-CimInstance Win32_BaseBoard).SerialNumber;"
    "$d=(Get-CimInstance Win32_DiskDrive | Sort-Object Index | "
    "Select-Object -First 1).SerialNumber;"
    "Write-Output ($a + '|' + $b + '|' + $c + '|' + $d)"
)


def collect_components(refresh=False):
    """返回 4 个槽位的归一化原始值 [board_uuid, cpu_id, board_serial, disk_serial]。

    取不到的槽为空串。**单次 PowerShell 调用**（用 output 分隔符解析）。
    进程内缓存：verify 会被 UI 多次调用，不必重复起进程。
    """
    with _CACHE_LOCK:
        if not refresh and 'components' in _CACHE:
            return list(_CACHE['components'])

    # 采集(1.5s 子进程)挪到 _CACHE_LOCK 之外, 用 _COLLECT_LOCK 保证同时只跑一份。
    with _COLLECT_LOCK:
        # double-check: 等锁期间别的线程可能已采集完并写回缓存, 直接复用。
        with _CACHE_LOCK:
            if not refresh and 'components' in _CACHE:
                return list(_CACHE['components'])

        vals = ['', '', '', '']
        parsed_ok = False
        if os.name == 'nt':
            txt = None
            try:
                flags = 0x08000000
                r = subprocess.run(
                    [str(Path(os.environ.get('SystemRoot', r'C:\Windows')) /
                         'System32/WindowsPowerShell/v1.0/powershell.exe'),
                     '-NoProfile', '-NonInteractive', '-Command', _PS_COLLECT],
                    capture_output=True, text=True, encoding='utf-8',
                    errors='replace', timeout=30, creationflags=flags)
                txt = (r.stdout or '').strip()
            except Exception:
                txt = None
            if txt:
                # 取最后一行含 '|' 的输出（隔离可能的警告噪音）
                for line in reversed(txt.splitlines()):
                    if '|' in line:
                        parts = line.split('|')
                        if len(parts) != 4:
                            continue
                        vals = [v.strip() for v in parts]
                        parsed_ok = True
                        break
        comps = [_norm_component(v) for v in vals]
        # v5.1.9: 只有真正解析到 PowerShell 输出才缓存 —— 采集超时/被杀软拦/被禁用
        # 时不要把全空组件写进缓存, 否则本会话内授权会误判且无法自愈。
        if parsed_ok and sum(bool(v) for v in comps) >= 2:
            with _CACHE_LOCK:
                _CACHE['components'] = comps
        return list(comps)


def _slot_digest(tag, value):
    """一个槽位的 8 字节指纹。value 为空串时返回全 0（= 该槽缺失）。"""
    if not value:
        return b'\x00' * 8
    return hashlib.sha256((tag + '|' + value).encode('utf-8')).digest()[:8]


def machine_id(components=None):
    """机器码：4 槽指纹拼成 32 字节后 base32（52 字符，无连字符）。

    这是给**买家念给卖家/发给卖家**的那串，不带签名、可以公开。
    """
    comps = components if components is not None else collect_components()
    return LC.b32e(b''.join(_slot_digest(SLOT_TAGS[i], comps[i]) for i in range(4)))


def slot_digests(components=None):
    """4 个槽位指纹（各 8 字节），顺序与 SLOT_TAGS 一致。"""
    comps = components if components is not None else collect_components()
    return [_slot_digest(SLOT_TAGS[i], comps[i]) for i in range(4)]


def machine_id_grouped(components=None):
    """带连字符的机器码（仅用于显示，便于用户核对/抄写）。"""
    return LC.group_code(machine_id(components), 4)


def days_to_expiry_from_date(d):
    """Inclusive local calendar date. Signed zero denotes a perpetual license."""
    if d is None:
        return 0
    days = (d - _EPOCH).days
    if not 0 < days <= _MAX_EXPIRY_DAYS:
        raise ValueError('到期日期超出支持范围')
    return days


def expiry_date_from_days(days):
    if type(days) is not int or not 0 <= days <= _MAX_EXPIRY_DAYS:
        raise LicenseError('授权码到期日无效。')
    return _EPOCH + datetime.timedelta(days=days) if days else None


def state_path():
    base = Path(os.environ.get('APPDATA') or Path.home())
    return str(base / 'LOLScript' / STATE_FILENAME)


def _trial_paths():
    return [str(Path(state_path()).with_name(n)) for n in _TRIAL_FILENAMES]


def trial_path():
    return _trial_paths()[0]


def _clock_watermark_paths():
    return [str(Path(state_path()).with_name(n)) for n in _CLOCK_WATERMARK_FILENAMES]


def _read_json(path):
    with open(path, 'rb') as f:
        data = f.read(16385)
    if len(data) > 16384:
        raise ValueError('record too long')
    record = json.loads(data.decode('utf-8-sig'))
    if not isinstance(record, dict):
        raise ValueError('invalid record')
    return record


def _write_legacy(paths, data):
    """For older clients only. A plaintext copy alone never authorizes a new trial."""
    payload = json.dumps(data, ensure_ascii=False).encode('utf8')
    for path in paths:
        try:
            history.atomic_write(Path(path), payload)
        except OSError:
            continue


def _legacy_day():
    days = []
    damaged = False
    for path in _clock_watermark_paths():
        try:
            day = _read_json(path)['max_date']
            days.append(datetime.date.fromisoformat(day))
        except FileNotFoundError:
            continue
        except (KeyError, TypeError, OSError, ValueError, RecursionError):
            damaged = True
    if damaged and not days:
        raise history.InvalidHistory
    return max(days, default=None)


def _legacy_trial():
    """Only called before the first protected save. Reject future-start exemptions."""
    starts, seen = [], []
    damaged = False
    for path in _trial_paths():
        try:
            obj = _read_json(path)
            if 'protected' in obj:
                raise history.InvalidHistory
            start = obj.get('started_at')
            last = obj.get('max_seen_at', start)
            if not history.valid_timestamp(start) or not history.valid_timestamp(last):
                raise ValueError
            starts.append(start)
            seen.append(max(start, last))
        except FileNotFoundError:
            continue
        except (TypeError, ValueError, OSError, RecursionError):
            damaged = True
    if not starts:
        if damaged or _legacy_day() is not None:
            raise history.InvalidHistory
        return None
    return history.History(min(starts), max(seen))


def _write_trial(started, max_seen):
    record = history.History(started, max_seen)
    if not history.save(record):
        return False
    _write_legacy(_trial_paths(), dict(started_at=started, max_seen_at=max_seen,
                                       mtime_derived=False, protected=True))
    return True


def _trial(now=None):
    """Start once, then measure exactly seven elapsed 24-hour periods."""
    if TRIAL_DAYS <= 0:
        return False, None, None
    with _TRIAL_LOCK:
        current = clock.now() if now is None else now
        if not history.valid_timestamp(current):
            raise ClockError
        record = history.read() or _legacy_trial()
        if record and record.activated:
            raise LicenseError('本机已有激活记录，请重新输入激活码。')
        if record and current < record.seen - CLOCK_TOLERANCE:
            raise ClockError
        started = record.started if record else current
        current = max(record.seen, current) if record else current
        if not _write_trial(started, current):
            raise OSError('无法保存试用记录')
        seconds = started + TRIAL_DAYS * 86400 - current
        return seconds > 0, max(0, seconds / 86400), started


def trial_state(now=None):
    """Compatibility API for callers that only need a yes/no trial decision."""
    try:
        return _trial(now)
    except (LicenseError, history.InvalidHistory):
        return False, 0, None


def _signed_info(code, components, public_key_hex):
    try:
        pk = bytes.fromhex(PUBLIC_KEY_HEX if public_key_hex is None else public_key_hex)
    except (ValueError, TypeError):
        pk = b''
    if len(pk) != 32 or not any(pk):
        raise LicenseError('客户端公钥配置错误，请联系作者。')
    try:
        payload, signature = LC.decode_license(code)
    except ValueError:
        raise LicenseError('激活码格式不正确，请粘贴完整的 164 位激活码。') from None
    if not LC.ed25519_verify(pk, signature, payload):
        raise LicenseError('激活码签名无效，请核对后重试。')
    if payload[0] != 1:
        raise LicenseError('不支持此激活码版本。')
    expiry = expiry_date_from_days(int.from_bytes(payload[33:37], 'big'))
    slots = [payload[i:i + 8] for i in range(1, 33, 8)]
    bound = [i for i in range(4) if slots[i] != _ZERO]
    if len(bound) < 2:
        raise LicenseError('激活码缺少设备信息，请重新获取激活码。')
    # Set the threshold from the signed enrollment. Missing live components
    # never reduce the number of required matches. Allow one component change.
    need = max(2, len(bound) - 1)
    mine = slot_digests(components)
    matched = [i for i in bound if slots[i] == mine[i]]
    if len(matched) < need:
        raise LicenseError('激活码与本机不匹配，请复制当前机器码重新申请。')
    return dict(payload=payload, expires=expiry, tier=payload[37],
                matched=[SLOT_TAGS[i] for i in matched], required=need,
                machine_id=LC.b32e(b''.join(mine)))


def _term_time(record):
    now = clock.now()
    if record is not None:
        if now < record.seen - CLOCK_TOLERANCE:
            raise ClockError
        now = max(now, record.seen)
    today = datetime.date.fromtimestamp(now)
    old = _legacy_day()
    if old and old > today:
        raise ClockError
    return now, today


def _check_expiry(info, today):
    if info['expires'] is not None and today > info['expires']:
        raise LicenseError(f"授权已于 {info['expires'].isoformat()} 到期，请重新激活。")


def verify_code(code, components=None, public_key_hex=None, today=None):
    """Verify without touching any file. An explicit date is for isolated checks."""
    info = _signed_info(code, components, public_key_hex)
    if info['expires'] is not None:
        if today is None:
            try:
                _, today = _term_time(history.read())
            except history.InvalidHistory:
                raise LicenseError('授权时间记录异常，请联系作者。') from None
        _check_expiry(info, today)
    return info


def _record_paid(info, *, existing):
    """Record paid use so losing a code cannot turn into a fresh trial."""
    try:
        old = history.read()
    except history.InvalidHistory:
        if info['expires'] is not None:
            raise
        old = None  # A signed perpetual code is independent of local time.
    if info['expires'] is not None:
        now, today = _term_time(old)
        if not existing:
            _check_expiry(info, today)
    else:
        now = time.time()
        if old:
            now = max(now, old.seen)
    if not history.save(history.History(old.started if old else None, now, True)):
        raise OSError('无法保存授权状态')
    if info['expires'] is not None:
        _write_legacy(_clock_watermark_paths(), dict(max_date=today.isoformat()))
        _check_expiry(info, today)


def save_license(code, info):
    path = Path(state_path())
    data = dict(code=code, machine_id=info['machine_id'],
                expires=info['expires'].isoformat() if info.get('expires') else None,
                tier=info['tier'], activated_at=time.strftime('%Y-%m-%d %H:%M:%S'))
    history.atomic_write(path, json.dumps(data, ensure_ascii=False, indent=2).encode('utf8'))
    return str(path)


def load_license():
    """A missing code and an unreadable or corrupt activation are distinct."""
    try:
        code = _read_json(state_path()).get('code')
        if not isinstance(code, str) or not code.strip():
            raise ValueError
        return code
    except FileNotFoundError:
        return None
    except (OSError, ValueError, RecursionError):
        raise LicenseError('激活记录无法读取，请重新输入激活码。') from None


class LicenseStatus:
    """One verification result. The UI only receives its public projection."""

    def __init__(self, activated, reason='', info=None, machine_id='', code='',
                 trial=False, trial_days_left=None):
        self.activated = activated
        self.reason = reason
        self.info = info or {}
        self.machine_id = machine_id
        self.code = code
        self.trial = trial
        self.trial_days_left = trial_days_left

    @property
    def usable(self):
        if self.trial:
            return bool(self.trial_days_left and self.trial_days_left > 0
                        and clock.now() < self.info['until'])
        return self.activated and (self.days_left is None or self.days_left >= 0)

    @property
    def expires_text(self):
        if self.trial:
            return datetime.datetime.fromtimestamp(self.info['until']).strftime('%Y-%m-%d %H:%M')
        expires = self.info.get('expires')
        return expires.isoformat() if expires else '永久'

    @property
    def days_left(self):
        if self.trial:
            return self.trial_days_left
        expires = self.info.get('expires')
        if expires:
            return (expires - datetime.date.fromtimestamp(clock.now())).days
        return None


def _trial_or_locked(machine_id, allow_trial, reason_if_locked):
    if allow_trial:
        try:
            ok, remaining, started = _trial()
            if ok:
                return LicenseStatus(False, '试用中', machine_id=machine_id, trial=True,
                                     trial_days_left=remaining,
                                     info={'until': started + TRIAL_DAYS * 86400})
            reason_if_locked = '7 天试用已结束，请输入激活码。'
        except OSError:
            reason_if_locked = '无法保存试用状态，请检查磁盘空间和文件夹权限后重试。'
        except history.InvalidHistory:
            reason_if_locked = '试用记录异常，请输入激活码或联系作者。'
        except LicenseError as e:
            reason_if_locked = str(e)
    return LicenseStatus(False, reason_if_locked, machine_id=machine_id)


def _machine(components):
    slots = slot_digests(components)
    # An empty or single-slot ID cannot be safely issued.
    return LC.b32e(b''.join(slots)) if sum(s != _ZERO for s in slots) >= 2 else ''


def check(components=None, public_key_hex=None, allow_trial=True):
    mid = ''
    try:
        comps = components if components is not None else collect_components()
        mid = _machine(comps)
        with _TRIAL_LOCK:
            code = load_license()
            if code is None:
                return _trial_or_locked(mid, allow_trial, '未激活')
            info = _signed_info(code, comps, public_key_hex)
            _record_paid(info, existing=True)
            return LicenseStatus(True, '已激活', info=info, machine_id=mid, code=code)
    except LicenseError as e:
        return LicenseStatus(False, str(e), machine_id=mid)
    except history.InvalidHistory:
        return LicenseStatus(False, '授权时间记录异常，请联系作者。', machine_id=mid)
    except Exception:
        return LicenseStatus(False, '授权检查失败，请检查系统时间和文件权限。', machine_id=mid)


def try_activate(code, components=None, public_key_hex=None):
    """Do not replace a working activation on an invalid paste or a failed write."""
    mid = ''
    try:
        comps = components if components is not None else collect_components()
        mid = _machine(comps)
        with _TRIAL_LOCK:
            info = verify_code(code, components=comps, public_key_hex=public_key_hex)
            canonical = LC.b32e(LC.b32d(code))
            path = Path(state_path())
            try:
                with path.open('rb') as f:
                    previous = f.read(16385)
            except FileNotFoundError:
                previous = None
            if previous is not None and len(previous) > 16384:
                raise LicenseError('原激活文件异常，请联系作者。')
            save_license(canonical, info)
            try:
                _record_paid(info, existing=False)
            except Exception:
                if previous is None:
                    path.unlink(missing_ok=True)
                else:
                    history.atomic_write(path, previous)
                raise
        return LicenseStatus(True, '已激活', info=info, machine_id=mid, code=canonical)
    except LicenseError as e:
        return LicenseStatus(False, str(e), machine_id=mid)
    except history.InvalidHistory:
        return LicenseStatus(False, '授权时间记录异常，请联系作者。', machine_id=mid)
    except Exception:
        return LicenseStatus(False, '激活信息未能保存，请检查磁盘和目录权限。', machine_id=mid)
