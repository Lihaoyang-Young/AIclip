import pytest

from scripts.du10_freeze_inputs import freeze, micros
from scripts.du10_real_acceptance import Manifest, check_units


def test_freeze_basketball_order_and_boundaries(tmp_path, monkeypatch):
    scene = tmp_path / "basketball"
    scene.mkdir()
    rows = []
    for name, times in [('a', ['00.0','05.8','07.0','09.25']),
                        ('b', ['00.0','04.0']), ('c', ['00.0','01.4','02.6','03.8'])]:
        (scene / f'{name}.mp4').write_bytes(b'test')
        policy = '可选' if name == 'b' else '必须保留'
        for a,b in zip(times,times[1:]):
            rows.append(f'| {name}.mp4 | 00:{a} | 00:{b} | 投篮 | {policy} |')
    (scene / '标注.md').write_text('\n'.join(rows), encoding='utf8')
    monkeypatch.setattr('scripts.du10_freeze_inputs.subprocess.check_output',
                        lambda *args: b'{"streams":[{"codec_type":"video","duration":"10"}]}')
    dest = tmp_path / 'snapshot'
    dest.mkdir()
    freeze(tmp_path, dest, 'basketball')
    m = Manifest.model_validate_json((dest / 'basketball.json').read_bytes())
    bindings = {a.id:a.id for a in m.assets}
    a,b,c = [dict(asset_id=k,start_us=0,end_us=t)
             for k,t in zip(bindings,[9250000,4000000,3800000])]
    for clips in ([a,c],[a,b,c]):
        check_units(m.units, clips, bindings)
    for clips in ([a,c,b],[a,b],[a,dict(b,end_us=3000000),c],
                  [dict(a,end_us=8400000),c],[a,b,b,c],[a,dict(c,end_us=3500000)]):
        with pytest.raises(ValueError):
            check_units(m.units, clips, bindings)


def test_timestamp_precision():
    assert micros('02:28.1') == 148100000
    with pytest.raises(ValueError):
        micros('00:60.1')
