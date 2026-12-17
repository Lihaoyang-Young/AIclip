"""Render HUMAN-ANNOTATED reference intervals; never calls a model or signs AI acceptance."""
from __future__ import annotations
import argparse
from dataclasses import asdict
import hashlib
import json
from pathlib import Path
import subprocess
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from scripts.du10_real_acceptance import Manifest, check_units, check_duration, continuous_selections
from core.pipeline import probe_uploads
from core.schemas import Upload, RenderOptions, validate_plan
from core.editor import render_with_options, _segment_lengths

def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--manifest', required=True, type=Path)
    parser.add_argument('--output', required=True, type=Path)
    args = parser.parse_args()
    manifest = Manifest.model_validate_json(args.manifest.read_text(encoding='utf-8'))
    paths = {a.id:(args.manifest.parent/a.path).resolve() for a in manifest.assets}
    if any(not p.is_file() for p in paths.values()): parser.error('素材缺失')
    selected = continuous_selections([
        {'asset_id':u.asset_id,'start_us':u.start_us,'end_us':u.end_us}
        for u in manifest.units if u.required])
    positions = check_units(manifest.units, selected, {a:a for a in paths})
    duration = check_duration(manifest, selected)
    sources = probe_uploads([Upload(a,p) for a,p in paths.items()])
    raw = {'workflow_id':'human-reference','clips':[
        {'source_id':c['asset_id'],'start':c['start_us']/1e6,'end':c['end_us']/1e6,
         'reason':'用户标注参考区间，不是模型选择'} for c in selected]}
    plan = validate_plan(json.dumps(raw), sources, 'human-reference', allow_reorder=True)
    args.output.mkdir(parents=True, exist_ok=False)
    rendered = render_with_options(plan, sources, args.output, RenderOptions())
    # Decode the whole file in addition to the renderer's specification checks.
    subprocess.run(['ffmpeg','-v','error','-i',str(rendered.path),'-f','null','-'],
                   check=True, capture_output=True, timeout=300)
    probe = json.loads(subprocess.check_output(['ffprobe','-v','error','-show_format','-show_streams','-of','json',str(rendered.path)]))
    expected = sum(_segment_lengths(plan.clips))/30
    if abs(float(probe['format']['duration'])-expected) > 2/30:
        raise ValueError('参考成片量化时长不符')
    report = {'kind':'human_annotation_reference_not_model_output','provider_calls':0,
        'human_content_review':'pending','selected':selected,'covered_units':positions,
        'selected_duration_us':duration,'quantized_duration_s':expected,
        'duration_range_us':manifest.duration_range_us,'render_options':asdict(RenderOptions()),
        'full_decode':'passed','probe':probe,
        'source_hashes':{a:hashlib.sha256(p.read_bytes()).hexdigest() for a,p in paths.items()},
        'output_sha256':hashlib.sha256(rendered.path.read_bytes()).hexdigest()}
    (args.output/'reference.json').write_text(json.dumps(report,ensure_ascii=False,indent=2),encoding='utf-8')
    print(json.dumps({'kind':report['kind'],'duration_s':expected,'full_decode':'passed'}))
    return 0

if __name__=='__main__': raise SystemExit(main())
