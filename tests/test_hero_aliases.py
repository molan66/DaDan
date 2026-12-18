"""Offline alias parity and the real QML filter state, with a fake bridge only."""
import json
import os
from pathlib import Path
import subprocess
import sys

import pytest

from dadan.local import heroes, merge_heroes


ROOT = Path(__file__).resolve().parents[1]
ALIASES = ROOT / 'assets' / 'heroes' / 'aliases.json'


def test_preserved_legacy_aliases_are_all_available_offline():
    resource = json.loads(ALIASES.read_text(encoding='utf-8'))
    legacy = resource['legacy']
    assert len(legacy) == 173
    assert sum(len(values) for values in legacy.values()) == 656
    catalogue = {row['id']: row for row in heroes()}
    for cid, values in legacy.items():
        hero = catalogue[int(cid)]
        assert set(values) <= set(hero['aliases'])
        assert all(alias.lower() in hero['search'] for alias in values)
    assert '文森特' in catalogue[119]['aliases']
    assert catalogue[119]['name'] == '德莱文'


@pytest.mark.parametrize('query,cid', [
    ('文森特', 119), ('斧子哥', 119), ('奶妈', 16), ('天使', 10),
    ('女刀', 39), ('女坦', 89), ('电耗子', 85), ('小鹿', 876),
    ('熬夜波比', 711), ('剪刀妹', 887), ('佛爷', 234), ('小火龙', 901),
    ('机械先驱', 112), ('金属大师', 82), ('水晶先锋', 72), ('流浪法师', 13),
])
def test_player_nicknames_are_searchable(query, cid):
    hero = next(row for row in heroes() if row['id'] == cid)
    assert query in hero['aliases']
    assert query.lower() in hero['search']


def test_alias_refresh_preserves_official_pinyin_lanes_icons_and_copies():
    before = heroes()
    original = {row['id']: row for row in before}
    remote = [dict(id=cid, name='新名称' + str(cid), alias='LiveAlias' + str(cid),
                   roles=['marksman']) for cid in original]
    after = {row['id']: row for row in merge_heroes(remote, before)}
    for cid, old in original.items():
        current = after[cid]
        assert set(old['aliases']) <= set(current['aliases'])
        assert old['name'] in current['aliases']
        assert current['title'] == old['title']
        assert current['roles'] == old['roles']
        assert current['positions'] == old['positions']
        assert current['icon'] == old['icon']
        assert set(old['search'].lower().split()) <= set(current['search'].split())
    assert '文森特' in after[119]['aliases']
    assert 'delaiwen' in after[119]['search'] and 'dlw' in after[119]['search']
    assert 'Draven' in after[119]['aliases']
    assert 'LiveAlias119' in after[119]['aliases']
    after[119]['aliases'].append('test-isolated-result')
    assert 'test-isolated-result' not in original[119]['aliases']
    original[119]['aliases'].append('test-isolated-copy')
    assert 'test-isolated-copy' not in next(row for row in heroes() if row['id'] == 119)['aliases']


def test_existing_callers_without_alias_field_keep_player_nicknames():
    base = [dict(id=119, name='德莱文', title='荣耀行刑官', roles=['射手'],
                 positions=['下路'], search='delaiwen dlw', icon='file:///local/119.png')]
    result = merge_heroes([dict(id=119, name='德莱文', alias='Draven', roles=['marksman'])], base)
    assert '文森特' in result[0]['aliases'] and '文森特' in result[0]['search']
    assert result[0]['positions'] == ['下路'] and result[0]['icon'] == base[0]['icon']


def test_qml_search_clears_old_lane_then_allows_explicit_combined_filter():
    # Use a fresh Qt process so this also runs after tests using QCoreApplication.
    script = r'''
from pathlib import Path
from PySide6.QtCore import QObject, Property, Signal, Slot, QUrl, QMetaObject
from PySide6.QtQml import QQmlEngine, QQmlComponent
from PySide6.QtQuick import QQuickItem
from PySide6.QtTest import QTest
from dadan.local import heroes
from main import create_app

class FakeBridge(QObject):
    heroesChanged = Signal()
    settingsChanged = Signal()
    demo = Property(bool, lambda self: True, constant=True)
    live = Property('QVariantMap', lambda self: {'connected': True}, constant=True)
    heroStatus = Property('QVariantMap', lambda self: {'state': 'idle'}, constant=True)
    heroIcons = Property('QVariantMap', lambda self: {}, constant=True)
    _heroes = [row for row in heroes() if row['id'] in (119, 86)]
    heroes = Property('QVariantList', lambda self: self._heroes, notify=heroesChanged)
    settings = Property('QVariantMap', lambda self: {'preferred_champions': [], 'theme': 'dark', 'glass': False, 'reduced_motion': True}, notify=settingsChanged)
    @Slot(int, result='QVariantMap')
    def hero(self, cid):
        return next((row for row in self._heroes if row['id'] == cid), {})
    @Slot(str, 'QVariant')
    def send(self, *_args):
        raise AssertionError('Search tests must not change preferences')

app = create_app()
bridge = FakeBridge()
engine = QQmlEngine()
engine.rootContext().setContextProperty('bridge', bridge)
component = QQmlComponent(engine, QUrl.fromLocalFile(str(Path('ui/Heroes.qml').resolve())))
root = component.create()
assert root is not None, '\n'.join(error.toString() for error in component.errors())
root.setProperty('width', 1000)
root.setProperty('height', 620)
def find(item, name):
    if item.objectName() == name:
        return item
    for child in item.childItems():
        match = find(child, name)
        if match is not None:
            return match
    return None

search = find(root, 'heroSearch')
all_lanes = find(root, 'heroLane0')
top = find(root, 'heroLane1')
bot = find(root, 'heroLane4')
assert all(item is not None for item in (search, all_lanes, top, bot))

def ids():
    value = root.property('results')
    return [row['id'] for row in value.toVariant()]

def query(text):
    search.setProperty('text', text)
    QTest.qWait(140)

root.setProperty('lane', 1)
assert ids() == [86]
search.setProperty('text', '文森特')
assert root.property('lane') == 0
assert all_lanes.property('tone') == 'primary'
QTest.qWait(140)
assert ids() == [119]
assert QMetaObject.invokeMethod(top, 'clicked')
assert root.property('lane') == 1 and ids() == []
query('文森')
assert root.property('lane') == 1 and ids() == []
assert QMetaObject.invokeMethod(bot, 'clicked')
assert ids() == [119]

# A lane clicked during the debounce interval is also an explicit filter.
query('')
root.setProperty('lane', 1)
search.setProperty('text', '文森特')
assert root.property('lane') == 0
assert QMetaObject.invokeMethod(bot, 'clicked')
QTest.qWait(140)
assert root.property('lane') == 4 and ids() == [119]

# New text sessions clear a previously chosen lane; English aliases retain
# the legacy substring match, while pinyin and initials retain prefix matches.
for text in ('  文森特  ', 'raven', 'delai', 'dlw'):
    query('')
    root.setProperty('lane', 1)
    query(text)
    assert root.property('lane') == 0 and ids() == [119], (text, ids())
query('laiwen')
assert ids() == []
root.deleteLater()
app.processEvents()
print('hero-search-ui-ok')
'''
    result = subprocess.run(
        [sys.executable, '-B', '-c', script], cwd=ROOT,
        env={**os.environ, 'DADAN_OFFLINE': '1', 'QT_QPA_PLATFORM': 'offscreen',
             'QT_QUICK_BACKEND': 'software'},
        capture_output=True, text=True, encoding='utf-8', errors='replace', timeout=20,
    )
    assert result.returncode == 0, result.stdout + result.stderr
    assert 'hero-search-ui-ok' in result.stdout
