"""Offline repeatable lifecycle stress and accelerated flow replay."""
import json
import os
import sys
import tempfile
import time
import traceback
from pathlib import Path

os.environ['QT_QPA_PLATFORM']='offscreen'
os.environ['DADAN_OFFLINE']='1'
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
import psutil
from PySide6.QtCore import QTimer,QEvent,QCoreApplication
from main import create_app,create_view,Desktop,Bridge
from dadan.flow import Flow


def offline():
    f=Flow()
    f.start()
    total=0
    now=0
    settings=dict(preferred_champions=[68,81])
    for match in range(48):
        kinds=[]
        for phase,ticks in [('Lobby',15),('Matchmaking',60),('ReadyCheck',24),('ChampSelect',160),
                            ('GameStart',12),('InProgress',3600),('PreEndOfGame',6),('EndOfGame',12)]:
            snapshot=dict(connected=True,session_id=f'{match}-{phase if not phase.endswith("EndOfGame") else "post"}',
                          phase=phase,ready_seconds=6,current=81,locked=True,bench=[68])
            for index in range(ticks):
                now+=.25
                total+=1
                for a in f.tick(snapshot,settings,now):
                    kinds.append(a['kind'])
                    if a['kind']=='swap':
                        snapshot.update(current=68,bench=[81])
                    f.result(a,'ok',now)
        assert kinds==['queue','accept','swap','honor','return'],kinds
    assert not f.stop()
    return dict(sim_seconds=now,snapshots=total,rounds=48)


def run(cycles):
    replay=offline()
    app=create_app()
    process=psutil.Process()
    with tempfile.TemporaryDirectory() as loc:
        b=Bridge(Path(loc),True)
        e=create_view(b)
        desk=Desktop(e.rootObjects()[0],b,app)
        b.begin()
        samples=[]
        begin=last=time.monotonic()
        dt=[]
        i=0
        def tick():
            nonlocal i,last
            try:
                now=time.monotonic()
                dt.append(round(1000*(now-last),2))
                last=now
                page=i%8
                loop=i//8
                if page==0:
                    b.send('page',0)
                    b.send('mini',0)
                    b.change('theme','dark' if loop%2 else 'light')
                if page==1: b.send('page',1)
                if page==2:
                    b.send('page',2)
                    b.send('detail',str(loop%20+1))
                if page==3: b.send('detail','')
                if page==4: b.send('section',loop%7)
                if page==5:
                    b.send('page',4)
                    b.log(f'测试 {loop}')
                if page==6: b.send('closeMini',0)
                if page==7:
                    assert not b.live['running'] and not desk.mini.isVisible()
                    b.send('start',0)
                    assert b.live['running'] and desk.mini.isVisible()
                    if (loop+1)%25==0:
                        e.collectGarbage()
                        samples.append(dict(cycle=loop+1,rss_mb=round(process.memory_info().rss/1048576,1),
                                            handles=process.num_handles(),threads=process.num_threads()))
                i+=1
                if i==cycles*8:
                    print(json.dumps(dict(replay=replay,cycles=cycles,seconds=round(now-begin,2),
                        p99_ms=sorted(dt)[int(len(dt)*.99)],max_ms=max(dt),samples=samples)),flush=True)
                    app.exit(0)
                else:
                    QTimer.singleShot(35,tick)
            except Exception:
                traceback.print_exc()
                app.exit(1)
        QTimer.singleShot(80,tick)
        code=app.exec()
        desk.close()
        b.close()
        e.deleteLater()
        QCoreApplication.sendPostedEvents(None,QEvent.DeferredDelete)
        return code


if __name__=='__main__':
    sys.exit(run(int(sys.argv[1]) if len(sys.argv)>1 else 250))
