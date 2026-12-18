"""独立设置、一次性偏好迁移和可清理的运行时文件。"""

import json
import os
import re
import stat
import tempfile
import threading
from pathlib import Path


_SWITCHES = {
    'auto_queue': True,
    'auto_accept': True,
    'auto_play_again': True,
    'auto_start_on_connect': False,
    'auto_select_champion': False,
    'auto_pick_champion': True,
    'auto_preinput_champion': True,
    'auto_pick_click_fallback': True,
    'auto_honor': True,
    'lol_launch_to_overlay': False,
    'team_power_panel': False,
    'team_power_post_chat': False,
}
# 默认值、最小值、最大值、步长与 5.1.31 设置卡片一致。
_NUMBERS = {
    'auto_queue_delay': (2, 0, 30, 1),
    'auto_accept_delay': (1, 0, 15, 1),
    'auto_play_again_delay': (2, 0, 30, 1),
    'auto_start_on_connect_delay': (5, 0, 120, 1),
    'lol_launch_to_overlay_delay': (5, 0, 120, 1),
    'team_power_fetch_count': (20, 5, 50, 5),
}
_NEW_SWITCHES = {'glass': True, 'reduced_motion': False, 'agreement_accepted': False,
                 'foreground_card_click': False}
_HOME_SHORTCUTS = [
    'auto_queue', 'auto_accept', 'auto_select_champion', 'auto_pick_champion',
    'auto_preinput_champion', 'team_power_panel',
]
_HOME_SHORTCUT_OPTIONS = frozenset((*_SWITCHES, 'foreground_card_click'))
_IMAGES = re.compile(r'.+\.(?:png|jpe?g|webp|gif|bmp)', re.I)
_JSON = re.compile(r'.+\.json', re.I)
_CACHE = {
    'icons': ('cache/icons', _IMAGES),
    'avatars': ('cache/avatars', _IMAGES),
    'heroes': ('cache/heroes', re.compile(r'(?:[1-9][0-9]{0,2}|1000)\.png|catalog\.json')),
    'logs': ('logs', re.compile(r'.+\.log(?:\.\d+)?', re.I)),
    'data': ('cache/data', _JSON),
    'recent': ('cache/recent', _JSON),
}


def _settings(data: dict, *, migrate: bool = False) -> dict:
    """只接受已知字段。旧版确认、路径、手动覆盖和其它未知数据不迁移。"""
    result = dict(_SWITCHES, **_NEW_SWITCHES)
    for key in result:
        if migrate and key in _NEW_SWITCHES:
            continue
        value = data.get(key)
        if isinstance(value, bool):
            result[key] = value
        elif value == 'false':
            result[key] = False

    shortcuts = data.get('home_shortcuts') if not migrate else None
    if not isinstance(shortcuts, list):
        shortcuts = _HOME_SHORTCUTS
    result['home_shortcuts'] = list(dict.fromkeys(
        item for item in shortcuts
        if isinstance(item, str) and item in _HOME_SHORTCUT_OPTIONS
    ))

    for key, (default, lo, hi, step) in _NUMBERS.items():
        value = data.get(key)
        if isinstance(value, str) and re.fullmatch('[0-9]{1,4}', value):
            value = int(value)
        if type(value) is not int:
            value = default
        result[key] = max(lo, min(hi, value)) // step * step

    ids = data.get('preferred_champions')
    preferred = []
    if isinstance(ids, list):
        seen = set()
        for item in ids:
            if isinstance(item, str) and re.fullmatch('[0-9]{1,4}', item):
                item = int(item)
            if type(item) is int and 0 < item <= 1000 and item not in seen:
                preferred.append(item)
                seen.add(item)
    result['preferred_champions'] = preferred
    theme = data.get('theme') if not migrate else None
    result['theme'] = theme if theme in ('dark', 'light', 'system') else 'dark'
    size = data.get('text_size') if not migrate else None
    result['text_size'] = size if size in ('compact', 'standard', 'original') else 'standard'
    for key in ('game_dir', 'launcher'):
        path = data.get(key) if not migrate else None
        result[key] = path if isinstance(path, str) and '\0' not in path else ''
    return result


def _load_object(path: Path) -> dict:
    with path.open('r', encoding='utf-8-sig') as stream:
        data = json.load(stream)
    if not isinstance(data, dict):
        raise ValueError('设置文件顶层必须是对象')
    return data


def _redirected(path: Path) -> bool:
    # Windows 的目录联接也可指向根目录外，is_symlink 单独使用不足以识别。
    return path.is_symlink() or path.is_junction()


class Store:
    """root 是新版专用数据目录。旧设置只在新版首次启动时读取。"""

    def __init__(self, root: Path):
        self.root = Path(root).absolute()
        self.path = self.root / 'settings.json'
        self._legacy = Path(os.environ.get('APPDATA') or Path.home()) / 'LOLScript' / 'settings.json'
        if self.root.resolve().is_relative_to(self._legacy.parent.resolve()):
            raise ValueError('新版数据目录必须与旧版分开')
        self._lock = threading.RLock()

    def load(self) -> dict:
        with self._lock:
            try:
                return _settings(_load_object(self.path))
            except FileNotFoundError:
                try:
                    initial = _settings(_load_object(self._legacy), migrate=True)
                except (OSError, ValueError, RecursionError):
                    initial = _settings({})
            except (ValueError, RecursionError):
                # 新版文件损坏保留原始内容，不再次套用旧设置。
                backup = self.path.with_suffix('.json.broken')
                os.replace(self.path, backup)
                initial = _settings({})
            self.save(initial)
            return initial

    def save(self, settings: dict) -> None:
        """校验并原子替换整份配置。写入失败由调用方提示，保留原配置。"""
        if not isinstance(settings, dict):
            raise TypeError('设置必须是字典')
        payload = json.dumps(_settings(settings), ensure_ascii=False, indent=2)
        with self._lock:
            self.root.mkdir(parents=True, exist_ok=True)
            stream = tempfile.NamedTemporaryFile(
                'w', encoding='utf-8', dir=self.root, prefix='settings.', suffix='.tmp', delete=False,
            )
            temp = Path(stream.name)
            try:
                with stream:
                    stream.write(payload)
                    stream.flush()
                    os.fsync(stream.fileno())
                os.replace(temp, self.path)
            finally:
                temp.unlink(missing_ok=True)

    def _files(self, category: str):
        relative, pattern = _CACHE[category]
        directory = self.root / relative
        if any(_redirected(p) for p in (self.root, directory.parent, directory)):
            return
        if not directory.is_dir() or not directory.resolve().is_relative_to(self.root.resolve()):
            return
        for path in directory.iterdir():
            if not pattern.fullmatch(path.name):
                continue
            try:
                info = path.lstat()
            except FileNotFoundError:
                continue
            if stat.S_ISREG(info.st_mode) and not _redirected(path):
                yield path, info.st_size

    def scan(self) -> dict:
        """纯只读清点。内置文本目录和根目录的设置均在清理范围之外。"""
        result = {key: {'count': 0, 'bytes': 0} for key in _CACHE}
        for key, stats in result.items():
            try:
                for _, size in self._files(key):
                    stats['count'] += 1
                    stats['bytes'] += size
            except OSError:
                # 一个目录暂时不可读时，继续清点其它分类。
                continue
        return result

    def clean(self, categories: list[str]) -> dict:
        """只删除勾选项中的白名单普通文件，计数以实际成功删除为准。"""
        result = {'count': 0, 'bytes': 0, 'failed': 0}
        if not isinstance(categories, list):
            raise TypeError('缓存分类必须是列表')
        for key in _CACHE:
            if key not in categories:
                continue
            try:
                for path, size in self._files(key):
                    try:
                        path.unlink()
                    except FileNotFoundError:
                        continue
                    except OSError:
                        result['failed'] += 1
                    else:
                        result['count'] += 1
                        result['bytes'] += size
            except OSError:
                result['failed'] += 1
        return result
