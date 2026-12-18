"""Opt-in deterministic offline fixture. Does not import any client or licensing API."""
from time import time

IDS = [68,81,111,222,103,99,245,40,157,64,67,1,110,89,25,96,24,10,412,21]


def data():
    snapshot=dict(connected=True,phase='ChampSelect',session_id='preview',current=68,bench=IDS[1:9],locked=True,
                  my_side='蓝方',
                  queue_id=3270,ready_response='',ready_seconds=10,account_id='demo',allow_subset=True)
    profile=dict(game_name='雾港来信',tag_line='DEMO',level=172,icon_id=0,xp_pct=63,honor=5,wallet_ip=28040,
                 wallet_cosmetic=1450,wallet_mythic=120,wallet_rp=0,solo=dict(tier='DIAMOND',division='II',leaguePoints=61,wins=54,losses=40),
                 flex=dict(tier='EMERALD',division='I',wins=38,losses=36,leaguePoints=72),
                 mastery_top=[dict(champion_id=c,level=10-i) for i,c in enumerate(IDS[:3])])
    matches=[dict(game_id=str(i+1),win=i%5 not in (1,3),champion_id=c,mode='海克斯大乱斗' if i%3!=2 else '极地大乱斗',
                  duration_s=1135+i*13,created_ms=int(time()*1000)-i*2920000,kills=14-i%8,deaths=4+i%6,assists=21-i%11,
                  gold=14302-i*70,cs=68+i,dmg=32810-i*597,lane='') for i,c in enumerate(IDS)]
    team=[dict(title=t,score=str(3017-i*214),win=f'{70-i*5}%',kda=f'{5.24-i*.41:.2f}',me=i==1,fetch='ok',floor=i+1,
               win_label='海斗胜率',score_label='海斗战力') for i,t in enumerate(['千里马','上等马','中等马','下等马','纯牛马'])]
    return snapshot,profile,matches,team


def match_detail(gid, matches):
    m=next(g for g in matches if g['game_id']==gid)
    return dict(game_id=gid,my_pid=1,players=[dict(g,pid=i+1,team=100 if i<5 else 200,cid=g['champion_id'],
                win=m['win'] if i<5 else not m['win'],level=18,name='雾港来信' if i==0 else f'演示玩家 {i+1}',
                items=[],augments=[],taken=16234-i*127) for i,g in enumerate([m]+[r for r in matches if r!=m][:9])])
