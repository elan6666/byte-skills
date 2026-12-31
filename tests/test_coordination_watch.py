"""A live owner can receive a new scope while their app queue is still busy."""
from pathlib import Path
import json
import runpy
import pytest

watch = runpy.run_path(str(Path(__file__).resolve().parents[1]/'skills/byte-workflow/scripts/zero_token_watch.py'))
def test_new_and_legacy_lease_shapes(tmp_path):
    path = tmp_path/'lease.json'
    def snap(**g):
        path.write_text(json.dumps(dict(gpu0=dict(status='leased',**g))))
        return watch['snapshot_leases'](path)
    assert snap(id='first') == snap(activeLease={'id':'first'})
    assert snap(id='second') != snap(id='first')

@pytest.mark.parametrize('change', ['task', 'pause', 'decision', 'transfer'])
def test_existing_worker_only_gets_a_change_hint(tmp_path,monkeypatch,change):
    root=tmp_path/'.byte-os'
    (root/'coordination').mkdir(parents=True)
    lane={'id':'t9','owner':'a','task':{'id':'T'}}
    program=root/'program.json'
    def save():
        program.write_text(json.dumps({'status':'active','lanes':[lane]}))
    save()
    def transition(_):
        if change == 'pause':
            (root/'coordination/paused.flag').touch()
        if change == 'decision':
            (root/'decisions.tsv').write_text('sensitive text')
        if change == 'transfer':
            lane['owner']='b'
        if change == 'task':
            lane['task']['state']='running'
        save()
    func=watch['watch']
    monkeypatch.setattr(func.__globals__['time'],'sleep',transition)
    monkeypatch.setitem(func.__globals__,'query_codex_queues',lambda *a,**k:
                        dict(threads={'t9':dict(status='queued_waiting_turn_end',queued_count=1,busy=True)}))
    monkeypatch.setitem(func.__globals__,'trigger_self_evolve_auto_tick',lambda *a: pytest.fail('side effect'))
    out=func(tmp_path,max_seconds=1)
    assert out['reasons']==['coordination_changed']
    assert 'sensitive text' not in json.dumps(out) and out['stalled_aliases']==[]
