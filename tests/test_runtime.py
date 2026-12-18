from PySide6.QtCore import QObject

from dadan.runtime import Runtime


class Backend(QObject):
    def __init__(self):
        super().__init__()
        self.snapshot={
            'connected':True,
            'phase':'ChampSelect',
            'queue_id':3270,
            'my_side':'红方',
        }
        self.score=[0,0]
        self.published={}

    def publish(self,**values):
        self.published.update(values)


def test_runtime_publishes_side_only_during_champ_select():
    backend=Backend()
    runtime=Runtime(backend)
    runtime.present()
    assert backend.published['live']['side']=='红方'
    backend.snapshot['phase']='ReadyCheck'
    runtime.present()
    assert backend.published['live']['side']==''
