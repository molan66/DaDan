"""History labels and local award estimates use synthetic native LCU records only."""
from copy import deepcopy

import pytest

from dadan import presentation
from dadan.game import records
from dadan.rating.strength_score import calculate_hex_mayhem_game_score


@pytest.mark.parametrize('mode,queue,label', [
    ('KIWI',3270,'海克斯大乱斗'), ('KIWI',0,'海克斯大乱斗'),
    ('CLASSIC',420,'单双排位'), ('CLASSIC',440,'灵活排位'),
    ('ARAM',450,'极地大乱斗'), ('CHERRY',1700,'斗魂竞技场'),
    ('海克斯大乱斗',0,'海克斯大乱斗'), ('UNKNOWN_MODE',99999,'未知模式'),
])
def test_modes_are_chinese(mode,queue,label):
    assert presentation.summary(dict(mode=mode,queue_id=queue))['mode']==label


@pytest.mark.parametrize('mode,queue', [('KIWI',3270),('KIWI',0),('ARAM',450),
                                      ('CHERRY',1700),('STRAWBERRY',0),('NEXUSBLITZ',1300)])
def test_modes_without_lanes_hide_spurious_top(mode,queue):
    assert presentation.summary(dict(mode=mode,queue_id=queue,lane='TOP'))['position']==''


@pytest.mark.parametrize('lane,label', [('TOP','上单'),('JUNGLE','打野'),('MIDDLE','中单'),
                                       ('BOTTOM','下路'),('UTILITY','辅助'),('INVALID','')])
def test_rift_lanes_are_chinese(lane,label):
    assert presentation.summary(dict(mode='CLASSIC',queue_id=420,lane=lane))['position']==label


def game():
    participants=[]
    identities=[]
    for index in range(10):
        pid=index+1
        carry=index in (0,5)
        stats=dict(kills=16 if carry else 3,deaths=2 if carry else 9,assists=30 if carry else 5,
                   totalDamageDealtToChampions=70000 if carry else 10000,
                   totalDamageTaken=35000,damageSelfMitigated=20000,totalHealsOnTeammates=0,
                   totalDamageShieldedOnTeammates=0,timeCCingOthers=30,damageDealtToTurrets=2000,
                   goldEarned=16000,totalMinionsKilled=60,neutralMinionsKilled=0,win=index<5)
        participants.append(dict(participantId=pid,teamId=100 if index<5 else 200,
                                 championId=pid,stats=stats,timeline={'lane':'TOP'}))
        identities.append(dict(participantId=pid,player={'puuid':f'player-{pid}'}))
    return dict(gameId=1,gameMode='KIWI',queueId=3270,gameDuration=1200,
                participants=participants,participantIdentities=identities)


def test_native_role_prefers_detected_support_over_timeline_bottom():
    raw=game()
    raw.update(gameMode='CLASSIC',queueId=420)
    raw['participants'][0].update(detectedTeamPosition='UTILITY',timeline={'lane':'BOTTOM'})
    normalized=records.summary(raw,'player-1')
    assert presentation.summary(normalized)['position']=='辅助'


def test_complete_game_uses_existing_5x_score_for_estimated_mvp_svp():
    raw=game()
    winner=records.summary(raw,'player-1')
    loser=records.summary(raw,'player-6')
    assert winner['award']=='MVP' and loser['award']=='SVP'
    assert winner['award_source']=='local-5.1.31-hex'
    adapted=[dict(p['stats'],puuid=str(p['participantId']),teamId=p['teamId'],
                  championId=p['championId'],timePlayed=1200) for p in raw['participants']]
    expected=calculate_hex_mayhem_game_score({'json':dict(gameMode='KIWI',gameId=1,
                         gameDuration=1200,participants=adapted)},'1')
    assert winner['award_score']==pytest.approx(expected['score'])
    view=presentation.summary(winner)
    assert view['mode']=='海克斯大乱斗' and view['position']==''
    assert view['award_label']=='MVP · 估算' and '并非客户端官方奖项' in view['award_hint']
    data=records.detail(raw,'player-1')
    detail=presentation.detail(data,lambda kind,cid:dict(id=cid,icon='',name=''))
    assert next(p for p in detail['players'] if p['me'])['award']=='MVP'
    assert sum(bool(p['award']) for p in detail['players'])==2
    assert 'award' not in records.summary(raw,'player-2')


@pytest.mark.parametrize('problem', ['self-only','missing-stat','duplicate-id','wrong-team',
                                    'same-result','early-surrender','afk','nan','too-short','unknown-mode'])
def test_incomplete_or_distorted_data_never_receives_awards(problem):
    raw=game()
    first=raw['participants'][0]
    if problem=='self-only': raw['participants']=raw['participants'][:1]
    elif problem=='missing-stat': raw['participants'][2]['stats'].pop('timeCCingOthers')
    elif problem=='duplicate-id': raw['participants'][2]['participantId']=1
    elif problem=='wrong-team': raw['participants'][2]['teamId']=0
    elif problem=='same-result':
        for part in raw['participants']: part['stats']['win']=True
    elif problem=='early-surrender': first['stats']['teamEarlySurrendered']=True
    elif problem=='afk': raw['participants'][2]['stats']['challenges']={'hadAfkTeammate':True}
    elif problem=='nan': first['stats']['timeCCingOthers']=float('nan')
    elif problem=='too-short': raw['gameDuration']=200
    elif problem=='unknown-mode': raw['gameMode']='NEW_MODE'
    assert all(not p.get('award') for p in records.detail(raw,'player-1')['players'])
    summary=records.summary(raw,'player-1')
    assert not summary or not presentation.summary(summary)['award']


def test_tied_scores_and_unverified_badges_are_not_published():
    raw=game()
    for part in raw['participants']:
        win=part['stats']['win']
        part['stats']=deepcopy(raw['participants'][0]['stats'])
        part['stats']['win']=win
    assert all(not p.get('award') for p in records.detail(raw,'player-1')['players'])
    assert not presentation.summary(dict(win=True,award='MVP',award_score=15))['award']


def test_classic_uses_composite_score_only_when_all_required_metrics_are_present():
    raw=game()
    raw.update(gameMode='CLASSIC',queueId=420)
    assert not records.summary(raw,'player-1').get('award')
    for part in raw['participants']:
        part['stats'].update(damageDealtToObjectives=5000,totalHeal=1000,visionScore=20,
                             wardsPlaced=10,wardsKilled=3,detectorWardsPlaced=1,turretTakedowns=1,
                             challenges=dict(dragonTakedowns=0,baronTakedowns=0,
                                             wardTakedowns=0,wardsGuarded=0))
    result=records.summary(raw,'player-1')
    assert result['award']=='MVP' and result['award_source']=='local-5.1.31-strength'
    assert '综合单局评分' in result['award_hint']
