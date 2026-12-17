import importlib.util
from pathlib import Path
import pytest

spec=importlib.util.spec_from_file_location('du10_real_acceptance',Path(__file__).resolve().parents[2]/'scripts/du10_real_acceptance.py')
module=importlib.util.module_from_spec(spec)
# Pydantic resolves future annotations through the module registry.
import sys
sys.modules[spec.name]=module
spec.loader.exec_module(module)


def test_offline_diagnosis_reports_truncated_result_missing_round_and_repeat():
    manifest = module.Manifest(skill_id='basketball',goal='two rounds',
        assets=[{'id':'b1','path':'a.mp4'},{'id':'b3','path':'c.mp4'}],
        units=[{'id':'b1_result','asset_id':'b1','start_us':6800000,'end_us':9250000},
               {'id':'b3_result','asset_id':'b3','start_us':2400000,'end_us':3600000}],
        duration_range_us=(12000000,18000000))
    selections=[dict(asset_id='a',start_us=0,end_us=8000000),dict(asset_id='a',start_us=0,end_us=9300958)]
    report=module.diagnose_selection(manifest,selections,{'b1':'a','b3':'c'})
    assert report['cut_units']==['b1_result']
    assert report['missing_required_units']==['b3_result']
    assert report['overlapping_selection_indices']==[[0,1]]
    assert not report['annotation_pass'] and not report['real_provider_retried']
    assert selections[0]['end_us']==8000000


def test_pickup_counts_empty_observations_without_inventing_text_calls():
    before={'rows':[{'required':True,'selected':None},{'required':True,'selected':None}]}
    traces=[dict(asset_id='old',shot_id=s,pair_cache_hit=True) for s in ('s1','s2')]
    traces += [dict(asset_id=a,shot_id=s,pair_cache_hit=False,video_provider_calls=int(s=='s1'),
                   observed_events=int(a=='new'),pair_provider_calls=int(a=='new'))
               for a in ('new','empty') for s in ('s1','s2')]
    after={'rows':[{'required':True,'selected':{'asset_id':'new'}},{'required':True,'selected':{'asset_id':'old'}}],
        'cache_hits':2,'provider_calls':4,'video_provider_calls':2,'pair_provider_calls':2,'analysis_traces':traces}
    original=[{'asset_id':'old','content_hash':'old-hash'}]
    final=original+[{'asset_id':a,'content_hash':a+'-hash'} for a in ('new','empty')]
    assert module.check_pickup(before,after,original,final,2)['provider_calls']==4
    with pytest.raises(ValueError,match='缓存'):
        module.check_pickup(before,after | {'pair_provider_calls':4},original,final,2)

def test_annotation_gate_rejects_cut_sentences_and_missing_dependencies():
    units=[module.Unit(id='topic',asset_id='a',start_us=0,end_us=1000000),module.Unit(id='conclusion',asset_id='a',start_us=1000000,end_us=2000000,requires=['topic'])]
    bindings={'a':'asset1'}
    assert module.check_units(units,[dict(asset_id='asset1',start_us=0,end_us=2000000)],bindings)
    with pytest.raises(ValueError,match='切断'):
        module.check_units(units,[dict(asset_id='asset1',start_us=100000,end_us=2000000)],bindings)
    with pytest.raises(ValueError,match='遗漏'):
        module.check_units(units,[dict(asset_id='asset1',start_us=1000000,end_us=2000000)],bindings)
    with pytest.raises(ValueError,match='倒置'):
        module.check_units(units,[dict(asset_id='asset1',start_us=1000000,end_us=2000000),dict(asset_id='asset1',start_us=0,end_us=1000000)],bindings)

def test_annotation_dependencies_cannot_cycle_or_share_the_same_position():
    with pytest.raises(ValueError,match='成环'):
        module.Manifest(skill_id='talk',goal='验证',assets=[{'id':'a','path':'a.mp4'}],units=[
            {'id':'a','asset_id':'a','start_us':0,'end_us':100,'requires':['b']},
            {'id':'b','asset_id':'a','start_us':0,'end_us':100,'requires':['a']}])
    units=[module.Unit(id='a',asset_id='a',start_us=0,end_us=100),module.Unit(id='b',asset_id='a',start_us=0,end_us=100,requires=['a'])]
    with pytest.raises(ValueError,match='倒置'):
        module.check_units(units,[dict(asset_id='asset1',start_us=0,end_us=100)],{'a':'asset1'})

def test_frozen_duration_gate_rejects_complete_but_overlong_selection():
    manifest = module.Manifest(skill_id='basketball', goal='完整动作',
        assets=[{'id':'a','path':'a.mp4'}],
        units=[{'id':'round','asset_id':'a','start_us':0,'end_us':100}],
        duration_range_us=(100, 200))
    assert module.check_duration(manifest, [{'start_us':0,'end_us':200}]) == 200
    with pytest.raises(ValueError, match='时长'):
        module.check_duration(manifest, [{'start_us':0,'end_us':201}])
    with pytest.raises(ValueError, match='时长'):
        module.Manifest(**(manifest.model_dump() | {'duration_range_us':(200,100)}))

def test_pickup_requires_real_gap_reduction_stable_assets_and_pair_cache():
    before={'rows':[{'required':True,'selected':None},{'required':True,'selected':{'asset_id':'old'}}]}
    after={'rows':[{'required':True,'selected':{'asset_id':'pickup'}},{'required':True,'selected':{'asset_id':'old'}}], 'cache_hits':2,'provider_calls':2}
    original=[{'asset_id':'old','content_hash':'hash'}]
    final=original+[{'asset_id':'pickup','content_hash':'new'}]
    assert module.check_pickup(before,after,original,final,1)['final_required_gaps']==0
    with pytest.raises(ValueError, match='缺口'):
        module.check_pickup(before,after | {'rows':before['rows']},original,final,1)
    with pytest.raises(ValueError, match='哈希'):
        module.check_pickup(before,after,original,[{'asset_id':'old','content_hash':'changed'}],1)
    with pytest.raises(ValueError, match='缓存'):
        module.check_pickup(before,after | {'provider_calls':4},original,final,1)
    with pytest.raises(ValueError, match='初始素材'):
        module.Manifest(skill_id='campus',goal='取书',assets=[{'id':'a','path':'a.mp4'}],
            units=[{'id':'u','asset_id':'a','start_us':0,'end_us':1}],pickup_asset_ids=['a'])

def test_continuous_adjacent_clips_cover_unit_but_gap_or_other_asset_does_not():
    units=[module.Unit(id='sentence',asset_id='a',start_us=0,end_us=200)]
    clips=[dict(asset_id='x',start_us=0,end_us=100),dict(asset_id='x',start_us=100,end_us=200)]
    assert module.check_units(units,clips,{'a':'x'})
    assert clips[0]['end_us']==100  # Check must not change the recorded selections.
    with pytest.raises(ValueError,match='切断'):
        module.check_units(units,[clips[0],clips[1] | {'start_us':101}],{'a':'x'})
    with pytest.raises(ValueError,match='切断'):
        module.check_units(units,[clips[0],dict(asset_id='y',start_us=0,end_us=100),clips[1]],{'a':'x'})


def test_provider_diagnostic_excludes_exception_messages():
    from urllib.error import URLError
    from server.services import ServiceError
    error = ServiceError(502, 'planning_provider_failed', 'secret')
    error.__cause__ = URLError(TimeoutError('private'))
    assert module.provider_failure_info(error) == {
        'provider_error':'planning_provider_failed','cause_types':['URLError','TimeoutError']}


def test_request_monitor_reports_completion_without_retrying_errors():
    records, calls = [], []
    def request():
        calls.append(1)
        raise RuntimeError('private detail')
    with pytest.raises(RuntimeError, match='private detail'):
        module.monitored_request('matching',request,lambda name,data: records.append(data))
    assert calls == [1]
    assert records[0]['state'] == 'waiting' and records[-1]['state'] == 'finished'
    assert 'private detail' not in str(records)
    assert module.monitored_request('planning',lambda: 7,lambda *args: None) == 7
