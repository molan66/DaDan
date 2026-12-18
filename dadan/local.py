"""桌面端使用的本地数据接口。导入时不读取用户目录或采集机器信息。"""

import json
import math
import threading
from datetime import datetime, timedelta
from functools import cache
from pathlib import Path

from .storage import licensing
from .storage.store import Store

__all__ = ['Store', 'heroes', 'check_license', 'activate']

_HEROES = Path(__file__).resolve().parents[1] / 'assets' / 'heroes'
_LICENSE_LOCK = threading.Lock()
_LANE_SEARCH = {
    '上单': '上路 top shangdan shanglu',
    '打野': '丛林 jungle jg daye',
    '中单': '中路 mid middle zhongdan zhonglu',
    '下路': '下单 adc bot bottom xialu',
    '辅助': '辅位 sup support fuzhu',
}


@cache
def _aliases() -> dict[int, tuple[str, ...]]:
    """Read the preserved 5.1.31 alias list plus curated player nicknames."""
    groups = json.loads((_HEROES / 'aliases.json').read_text(encoding='utf-8'))
    combined = {}
    for group in ('legacy', 'extra'):
        for cid, values in groups[group].items():
            combined.setdefault(int(cid), []).extend(values)
    return {cid: tuple(dict.fromkeys(values)) for cid, values in combined.items()}


@cache
def _catalog() -> list[dict]:
    # 只提供名称、别名、拼音和分路。图片由本机客户端提供，独立于文本目录。
    rows = json.loads((_HEROES / 'index.json').read_text(encoding='utf-8'))
    for row in rows:
        row['icon'] = ''
        row['aliases'] = list(dict.fromkeys([row['name'], row['title'], *_aliases().get(row['id'], ())]))
        row['search'] = ' '.join([
            row['search'], *row['aliases'], *row['roles'], *row['positions'],
            *(_LANE_SEARCH[lane] for lane in row['positions']),
        ]).lower()
    return rows


def heroes() -> list[dict]:
    """角色是职业分类，分路是常见位置。返回独立副本供界面过滤和排序。"""
    return [dict(row, roles=row['roles'].copy(), positions=row['positions'].copy(),
                 aliases=row['aliases'].copy())
            for row in _catalog()]


def merge_heroes(remote: list[dict], base: list[dict] | None = None) -> list[dict]:
    """Refresh names from LCU while retaining curated pinyin, roles and local icons."""
    source_rows = base if base is not None else heroes()
    existing = {row['id']: dict(row, roles=list(row['roles']), positions=list(row['positions']),
                              aliases=list(row.get('aliases', ())))
                for row in source_rows if type(row.get('id')) is int and 0 < row['id'] <= 1000}
    role_names = {'mage': '法师', 'support': '辅助', 'fighter': '战士', 'tank': '坦克',
                  'assassin': '刺客', 'marksman': '射手'}
    merged = dict(existing)
    for source in remote:
        if not isinstance(source, dict):
            continue
        cid = source.get('id')
        if type(cid) is not int or not 0 < cid <= 1000:
            continue
        name = source.get('name') if isinstance(source.get('name'), str) else ''
        alias = source.get('alias') if isinstance(source.get('alias'), str) else ''
        if not name.strip() or name.strip() == 'None':
            name = alias or existing.get(cid, {}).get('name', '')
        if not name:
            continue
        old = existing.get(cid, {})
        source_roles = source.get('roles') if isinstance(source.get('roles'), (list, tuple)) else []
        role_labels = list(dict.fromkeys(role_names[key] for key in source_roles
                                         if isinstance(key, str) and key in role_names))
        # The LCU asset summary also contains non-champion rows. Existing curated
        # entries remain available offline; new IDs must have champion roles.
        if not role_labels:
            continue
        roles = old.get('roles') or role_labels
        positions = old.get('positions') or []
        title = old.get('title') or alias or name
        aliases = list(dict.fromkeys(value for value in [*old.get('aliases', ()),
                            *_aliases().get(cid, ()), name.strip(), alias.strip(), title] if value))
        terms = [str(cid), name, alias, title, *positions]
        search = ' '.join(dict.fromkeys(' '.join([old.get('search', ''), *terms, *aliases]).lower().split()))
        lanes = {'上单': 'top shangdan shanglu', '打野': 'jungle jg daye',
                 '中单': 'mid middle zhongdan zhonglu', '下路': 'adc bot bottom xialu',
                 '辅助': 'sup support fuzhu'}
        search = ' '.join([search, *(lanes[lane] for lane in positions if lane in lanes)]).lower()
        merged[cid] = dict(id=cid, name=name.strip(), title=title, roles=list(roles),
                           positions=list(positions), search=search, icon=old.get('icon', ''),
                           aliases=aliases)
    return [merged[cid] for cid in sorted(merged)]


def _summary(state: licensing.LicenseStatus) -> dict:
    # 只把判定和可展示字段交给界面，不传授权码、签名或硬件明细。
    ok = state.usable
    remaining = state.days_left if ok else None
    if remaining is not None and not math.isfinite(remaining):
        return _summary(licensing.LicenseStatus(False, '授权时间记录异常，请检查本机时间。',
                                                machine_id=state.machine_id))
    result = {
        'ok': ok,
        'trial': state.trial and ok,
        'machine': state.machine_id,
        'status': state.reason,
        'days': max(0, math.ceil(remaining or 0)),
        'expiry': state.expires_text if ok else '',
    }
    if ok and remaining is not None:
        if state.trial:
            result['_until'] = state.info['until']
        else:
            result['_until'] = datetime.combine(state.info['expires'] + timedelta(days=1), datetime.min.time()).timestamp()
    return result


def check_license() -> dict:
    """Check on the disk lane. The absolute deadline stays on the Python side."""
    with _LICENSE_LOCK:
        return _summary(licensing.check())


def activate(code: str) -> dict:
    """只返回本次激活结果。失败时保留原有授权。"""
    with _LICENSE_LOCK:
        return _summary(licensing.try_activate(code.strip()))
