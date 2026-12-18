"""Small immutable-by-convention views for QML. No network or game commands."""
from datetime import datetime
import math
from pathlib import Path
import re

PHASES = {'None':'等待创建房间', 'Lobby':'已进入房间', 'Matchmaking':'正在匹配',
          'ReadyCheck':'确认对局', 'ChampSelect':'选择英雄', 'InProgress':'对局进行中',
          'GameStart':'对局即将开始', 'Reconnect':'等待重新连接', 'WaitingForStats':'等待统计',
          'PreEndOfGame':'对局结束', 'EndOfGame':'对局结算', 'FailedToLaunch':'游戏启动失败',
          'TerminatedInError':'对局异常结束'}
TIERS = dict(IRON='黑铁', BRONZE='青铜', SILVER='白银', GOLD='黄金', PLATINUM='铂金',
             EMERALD='翡翠', DIAMOND='钻石', MASTER='大师', GRANDMASTER='宗师', CHALLENGER='王者')
CATEGORIES = dict(icons='图标缓存', avatars='召唤师头像', heroes='英雄头像与目录',
                  data='游戏数据', recent='战绩缓存', logs='运行日志')
QUEUE_NAMES = {400:'普通匹配', 420:'单双排位', 430:'匹配模式', 440:'灵活排位',
               450:'极地大乱斗', 490:'快速模式', 700:'冠军杯赛', 720:'大乱斗冠军杯赛',
               900:'无限火力', 1020:'无限乱斗', 1300:'极限闪击', 1400:'终极魔典',
               1700:'斗魂竞技场', 1900:'无限火力', 2400:'海克斯大乱斗', 3270:'海克斯大乱斗'}
MODE_NAMES = {'CLASSIC':'经典模式', 'ARAM':'极地大乱斗', 'KIWI':'海克斯大乱斗',
              'CHERRY':'斗魂竞技场', 'STRAWBERRY':'无尽狂潮', 'URF':'无限火力',
              'NEXUSBLITZ':'极限闪击', 'ONEFORALL':'克隆大作战', 'ULTBOOK':'终极魔典',
              'TUTORIAL':'新手教程', 'PRACTICETOOL':'训练模式'}
LANE_NAMES = {'TOP':'上单', 'JUNGLE':'打野', 'MIDDLE':'中单', 'MID':'中单',
              'BOTTOM':'下路', 'BOT':'下路', 'UTILITY':'辅助', 'SUPPORT':'辅助'}
_NO_LANES = {'ARAM', 'KIWI', 'CHERRY', 'STRAWBERRY', 'NEXUSBLITZ', 'BRAWL', 'RANDOM',
             '极地大乱斗', '大乱斗', '海克斯大乱斗', '斗魂竞技场', '无尽狂潮', '极限闪击'}
_RIFT_MODES = {'CLASSIC', 'URF', 'ONEFORALL', 'ULTBOOK', 'PRACTICETOOL',
               '经典', '经典模式', '普通匹配', '匹配模式', '单双排位', '灵活排位', '训练模式'}
_NO_LANE_QUEUES = {450, 720, 1300, 1700, 2400, 3270}
_RIFT_QUEUES = {400, 420, 430, 440, 490, 700, 900, 1020, 1400, 1900}


def mode_text(match):
    raw = match.get('mode')
    mode = raw.strip() if isinstance(raw, str) else ''
    # Mode is authoritative for the card modes, including EOG without queueId.
    if mode.upper() in ('KIWI', 'CHERRY', 'STRAWBERRY'):
        return MODE_NAMES[mode.upper()]
    return (QUEUE_NAMES.get(number(match.get('queue_id'))) or MODE_NAMES.get(mode.upper())
            or (mode if mode in MODE_NAMES.values() or mode in QUEUE_NAMES.values() else '未知模式'))


def position_text(match):
    mode = str(match.get('mode') or '').strip().upper()
    queue = number(match.get('queue_id'))
    if mode in _NO_LANES or queue in _NO_LANE_QUEUES:
        return ''
    if mode not in _RIFT_MODES and queue not in _RIFT_QUEUES:
        return ''
    lane = str(match.get('lane') or '').strip()
    return LANE_NAMES.get(lane.upper(), lane if lane in LANE_NAMES.values() else '')


def award_view(row):
    award = row.get('award')
    score = row.get('award_score')
    valid = (row.get('award_source') in ('local-5.1.31-hex', 'local-5.1.31-strength')
             and award in ('MVP', 'SVP') and award == ('MVP' if row.get('win') is True else 'SVP')
             and type(score) in (int, float) and math.isfinite(score))
    return dict(award=award if valid else '', award_label=f'{award} · 估算' if valid else '',
                award_hint=row.get('award_hint', '') if valid else '', award_score=score if valid else None)


def number(v, fallback=0):
    try:
        return int(v)
    except (TypeError, ValueError, OverflowError):
        return fallback


def elapsed(seconds):
    mins, secs = divmod(max(0, number(seconds)), 60)
    hours, mins = divmod(mins, 60)
    return f'{hours:02}:{mins:02}:{secs:02}'


def summary(m):
    try:
        date = datetime.fromtimestamp(number(m['created_ms']) / 1000).strftime('%m-%d %H:%M') if m.get('created_ms') else '—'
    except (OverflowError, ValueError, OSError):
        date = '—'
    mins, secs = divmod(max(0,number(m.get('duration_s'))),60)
    return dict(id=str(m.get('game_id','')),win=bool(m.get('win')),champion=number(m.get('champion_id')),
                mode=mode_text(m),time=date,duration=f'{mins:02}:{secs:02}',
                position=position_text(m),**award_view(m),**stats(m))


def stats(row):
    keys = {'k':'kills','d':'deaths','a':'assists','cs':'cs','gold':'gold','damage':'dmg','taken':'taken','level':'level'}
    return {k:number(row.get(src)) for k,src in keys.items()}


RARITIES = {'kSilver':('银色','#adbfce'), 'kGold':('金色','#efbf65'),
            'kPrismatic':('棱彩','#d2a1f8'), 'kEventChoice':('事件','#efbf65')}


def tint_mask(data, rarity):
    from PySide6.QtCore import QBuffer, QIODevice
    from PySide6.QtGui import QImage, QPainter, QColor
    if not data or rarity not in RARITIES:
        return data
    image=QImage.fromData(data)
    if image.isNull() or image.width()*image.height()>512*512:
        return data
    pixels=image.convertToFormat(QImage.Format_RGBA8888)
    raw=pixels.constBits()
    visible=False
    for i in range(0,len(raw),4):
        if raw[i+3]>32:
            visible=True
            if min(raw[i],raw[i+1],raw[i+2])<231:
                return data
    if not visible:
        return data
    del raw
    with QPainter(pixels) as painter:
        painter.setCompositionMode(QPainter.CompositionMode_SourceIn)
        painter.fillRect(pixels.rect(),QColor(RARITIES[rarity][1]))
    buf=QBuffer()
    buf.open(QIODevice.WriteOnly)
    return bytes(buf.data()) if pixels.save(buf,'PNG') else data


def store_image(root: Path, group, file, data):
    if not data or len(data) > 2_000_000 or not data.startswith((b'\x89PNG',b'\xff\xd8',b'RIFF')):
        return ''
    path = root / 'cache' / group / f'{file}.png'
    try:
        path.parent.mkdir(parents=True,exist_ok=True)
        temp = path.with_suffix('.tmp')
        temp.write_bytes(data)
        temp.replace(path)
        return path.as_uri()
    except OSError:
        return ''


def account(data,root):
    if not data:
        return {}
    def rank(k,full=False):
        r = data.get(k) or {}
        if not r or r.get('tier') in ('UNRANKED',None,''):
            return '未定级'
        value = f"{TIERS.get(r['tier'],r['tier'])} {r.get('division') or ''}"
        if full:
            value += f"   {number(r.get('leaguePoints'))} LP   {number(r.get('wins'))} 胜 {number(r.get('losses'))} 负"
        return value.strip()
    info = [(label, '—' if data.get(key) is None else str(data[key])) for key,label in (
        ('level','等级'),('honor','荣誉等级'),('wallet_ip','蓝色精粹'),('wallet_cosmetic','橙色精粹'),
        ('wallet_mythic','神话精粹'),('wallet_rp','点券'))]
    info += [('升级进度',str(number(data.get('xp_pct')))+'%'),('单双排',rank('solo',True)),('灵活组排',rank('flex',True))]
    name=data.get('game_name') or data.get('name') or '召唤师'
    if data.get('tag_line') and '#' not in name:
        name += ' #'+str(data['tag_line'])
    return dict(name=name,level=data.get('level') or '—',honor=data.get('honor') or '—',
                solo=rank('solo'),flex=rank('flex'),rows=[dict(label=a,value=b) for a,b in info],
                mastery=(data.get('mastery_top') or [])[:3],
                avatar=store_image(root,'avatars',number(data.get('icon_id')),data.get('avatar')))


def detail(data, asset):
    players=[]
    for p in data.get('players') or []:
        spells=[p.get('spell1'), p.get('spell2')]
        players.append(dict(team=number(p.get('team')),me=p.get('pid') is not None and p.get('pid')==data.get('my_pid'),
                            win=bool(p.get('win')),name=p.get('name') or '未知玩家',champion=number(p.get('cid')),
                             items=[asset('item',number(i)) for i in p.get('items') or []],
                             spells=[asset('spell',number(i)) for i in spells],
                             augments=[asset('augment',number(i)) for i in p.get('augments') or [] if number(i)],
                             **award_view(p),**stats(p)))
    return dict(id=str(data.get('game_id','')),loading=False,error='' if players else '客户端未返回这场对局的详情',players=players)


def clean_log(text):
    text=re.sub(r'(?i)(authorization|token|password|puuid|bearer)\s*[:= ]\s*\S+',r'\1 [已隐藏]',str(text))
    return re.sub(r'[\n\r\t]+',' ',text)[:250]
