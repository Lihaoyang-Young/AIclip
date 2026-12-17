"""Freeze the four DU10 Markdown tables and media before any paid call."""
import argparse
from decimal import Decimal
import hashlib
import json
from pathlib import Path
import re
import shutil
import subprocess

import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from scripts.du10_real_acceptance import Manifest, check_duration, check_units, continuous_selections

# Row order and required flags are part of the reviewed material pack.
PACK = {
    'campus-s1': (['s1a']*3 + ['s1b']*2 + ['s1c']*2, '1101010', (15,25),
        '剪辑已有素材，制作15至25秒校园课间蒙太奇。三个分镜依次为四人在楼前朝镜头行走、五人背向镜头朝校园建筑行走、草坪静坐休息。只要求上述可见动作。各镜独立，不推断人物关系，不要求确认身份、队形、机位或道具，不推断出门、到达过程或对白。可缩短持续重复画面。'),
    'campus-s2': (['s2a']*2 + ['pickup']*4 + ['s2b']*4, '1001000110', (20,30),
        '剪辑已有素材，制作20至30秒图书馆主题蒙太奇。三分镜依次是走廊推进、蹲下找书抽书起身、桌前拿笔并持续书写。缺书架取书画面时保留缺口，电脑操作不能替代书写。各镜独立，不推断人物和地点连续性，不虚构连续经历。'),
    'basketball': (['b1']*3 + ['b2'] + ['b3']*3, '1110111', (12,18),
        '剪辑已有素材，制作12至18秒室内篮球集锦。本次采用两回合方案，只生成两个分镜，第一镜为一对一多次运球推进、收球调整后起跳投篮，连续保留球从圈上进入网内的命中结果，不能用快速突破直接上篮替代。第二镜为75号在67号防守下近筐投篮命中，保留至球穿网下落。两镜均从片头准备连续保留至片尾，不增加分镜。无传接球，不虚构比分或声音。'),
    'talk': (['talk']*32, ''.join('1' if i in (2,3,18,19,20,21,29,30,31) else '0' for i in range(1,33)), (50,60),
        '剪辑已有素材，用原声剪成50至60秒栈排列讲解。三个连续语段依次为1到n压栈弹出及禁止模式命题、312解释和1在2下方的原因、栈顶仍有元素导致矛盾的结论。保留整句和停顿，删去程序验证和时间戳细节。'),
}


def micros(value):
    if not re.fullmatch(r'\d+:[0-5]\d\.\d{1,6}', value):
        raise ValueError(f'无效时间 {value}')
    minutes, seconds = value.split(':')
    return int((int(minutes)*60 + Decimal(seconds))*1000000)


def freeze(root, dest, scene):
    ids, flags, limits, goal = PACK[scene]
    folder = root / scene
    note = folder / '标注.md'
    target = dest / scene
    target.mkdir()
    frozen = target / note.name
    shutil.copyfile(note, frozen)
    rows = [[v.strip() for v in line.strip('|').split('|')]
            for line in frozen.read_text(encoding='utf-8-sig').splitlines()
            if line.startswith('|') and '.mp4' in line and re.search(r'\|\s*\d+:', line)]
    if len(rows) != len(ids):
        raise ValueError(f'{scene} 标注行数变化，请复核')
    assets, ends, units, hashes = {}, {}, [], {}
    previous = None
    for i, (row, aid, flag) in enumerate(zip(rows, ids, flags, strict=True), 1):
        uid = f'S{i:02}' if scene == 'talk' else f'{aid}_{i}'
        if scene == 'talk' and row.pop(0) != uid:
            raise ValueError('句号错序')
        name, start, end, description, policy = row
        required = '必须保留' in policy
        if required != (flag == '1') or not description:
            raise ValueError(f'{uid} 保留策略变化或缺少描述')
        src = (folder / name).resolve()
        if not src.is_relative_to(folder.resolve()) or src.suffix != '.mp4':
            raise ValueError(name)
        rel = src.relative_to(root).as_posix()
        if aid not in assets:
            if rel in assets.values() or (aid == 'pickup') != (src.parent.name == 'pickup'):
                raise ValueError(name)
            assets[aid] = rel
            copy = dest / rel
            copy.parent.mkdir(exist_ok=True)
            shutil.copyfile(src, copy)
            hashes[rel] = hashlib.sha256(copy.read_bytes()).hexdigest()
            streams = json.loads(subprocess.check_output(['ffprobe','-v','error','-show_streams','-of','json',str(copy)]))['streams']
            video = next(s for s in streams if s['codec_type']=='video')
            if scene == 'talk' and not any(s['codec_type']=='audio' for s in streams):
                raise ValueError('口播缺原声')
            duration = int(Decimal(video['duration'])*1000000)
        lo, hi = micros(start), micros(end)
        if assets[aid] != rel or not ends.get(aid,0) <= lo < hi <= duration:
            raise ValueError(f'{uid} 文件或区间错误')
        if scene != 'talk' and (aid in ends or scene == 'basketball') and lo != ends.get(aid, 0):
            raise ValueError(f'{uid} 动作时间表存在空隙')
        ends[aid] = hi
        if not required and scene.startswith('campus'):
            continue  # Trimmable handles are not indivisible semantic units.
        dep = previous
        if scene == 'talk':
            refs = re.findall(r'S\d{2}', policy)
            dep = refs[0] if refs and '之后' in policy else None
        units.append(dict(id=uid, asset_id=aid, start_us=lo, end_us=hi,
                          required=required, requires=[dep] if dep else [], sequence=i))
        if required:
            previous = uid
    manifest = Manifest(skill_id=scene.split('-')[0], goal=goal,
        assets=[dict(id=k,path=v) for k,v in assets.items()], units=units,
        pickup_asset_ids=['pickup'] if scene=='campus-s2' else [],
        duration_range_us=tuple(t*1000000 for t in limits))
    for include_optional in ([False,True] if scene=='basketball' else [False]):
        clips = continuous_selections([u.model_dump(include={'asset_id','start_us','end_us'})
                                      for u in manifest.units if u.required or include_optional])
        if scene == 'talk' and len(clips) != 3:
            raise ValueError('口播必保链应组成三个连续语段')
        check_units(manifest.units, clips, {k:k for k in assets})
        print(scene, check_duration(manifest, clips)/1e6, 's')
    (dest/f'{scene}.json').write_text(manifest.model_dump_json(indent=2), encoding='utf8')
    return hashes


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('source', type=Path)
    parser.add_argument('output', type=Path)
    parser.add_argument('scenes', nargs='+', choices=PACK)
    args = parser.parse_args()
    args.output.mkdir(parents=True, exist_ok=False)
    hashes = {}
    for scene in args.scenes:
        hashes.update(freeze(args.source.resolve(), args.output, scene))
    for file in args.output.rglob('*'):
        if file.suffix in ('.md','.json'):
            hashes[file.relative_to(args.output).as_posix()] = hashlib.sha256(file.read_bytes()).hexdigest()
    (args.output/'sha256.json').write_text(json.dumps(hashes, indent=2), encoding='utf8')

