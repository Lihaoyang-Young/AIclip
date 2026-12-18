"""Local ASR benchmark against cached provider transcripts, never an export gate."""
import argparse
import difflib
import json
from pathlib import Path
import re
import subprocess


def normalize(text):
    return re.sub(r"[^a-z0-9\u4e00-\u9fff]", "", text.lower())


def coverage(lines, decoded, indices):
    parts = [normalize(line) for line in lines]
    source = "".join(parts)
    lo = sum(map(len, parts[:indices[0]]))
    hi = sum(map(len, parts[:indices[-1]+1]))
    matcher = difflib.SequenceMatcher(None, source, normalize(decoded), autojunk=False)
    hits = [i for a, _, size in matcher.get_matching_blocks() if size >= 2
            for i in range(a, a+size) if lo <= i < hi]
    return dict(matched=len(hits), total=hi-lo,
                missing_start=hits[0]-lo if hits else hi-lo,
                missing_end=hi-1-hits[-1] if hits else hi-lo)


def split_windows(windows, pauses, limit_us):
    if limit_us <= 0:
        raise ValueError("Invalid ASR window limit")
    result = []
    for start, end in windows:
        while end-start > limit_us:
            options = [(b-a, (a+b)//2) for a,b in pauses
                       if start+limit_us//2 < (a+b)//2 <= start+limit_us and b>a]
            cut = max(options, default=(0, start+limit_us))[1]
            result.append((start, cut))
            start = cut
        result.append((start, end))
    return result


def decode(path, model, windows):
    import numpy as np
    import sherpa_onnx
    recognizer = sherpa_onnx.OfflineRecognizer.from_paraformer(
        paraformer=str(model/'model.int8.onnx'), tokens=str(model/'tokens.txt'),
        num_threads=2, provider='cpu')
    data = subprocess.run(['ffmpeg','-nostdin','-v','error','-i',str(path),'-map','0:a:0',
                           '-t','600','-ar','16000','-ac','1','-f','f32le','-'],
                          capture_output=True, check=True, timeout=120).stdout
    samples = np.frombuffer(data, dtype='<f4')
    if abs(len(samples) - round(windows[-1][1]*.016)) > 8000:
        raise ValueError('Audio length differs from the observation timeline')
    texts = []
    time_counts = []
    lengths = []
    for start,end in windows:
        stream = recognizer.create_stream()
        stream.accept_waveform(16000, samples[round(start*.016):round(end*.016)])
        recognizer.decode_stream(stream)
        result = stream.result
        texts.append(result.text)
        lengths.append(len(normalize(result.text)))
        time_counts.append(len(getattr(result, 'timestamps', None) or []))
    return ''.join(texts), time_counts, lengths


def read(path):
    return json.loads(path.read_bytes())


def report(run, baseline, audio=None, model=None, window_seconds=15):
    traces = read(run/'matches.json')['analysis_traces']
    work = run/'private-data/work'
    windows = traces[0]['speech_windows_us']
    if not windows or any(t['speech_windows_us'] != windows for t in traces):
        raise ValueError('Expected one segmented speech source')
    parts = read(next(work.rglob('analysis_response.txt')))['parts']
    lines = [item['text'] for part in parts for item in part]
    texts = {'vosk': ''.join(w['word'] for w in read(baseline))}
    result = {'mode':'offline_text_only', 'shots':[]}
    if model:
        chunks = split_windows(windows, traces[0].get('quiet_intervals_us', []), window_seconds*1000000)
        result['windows_us'] = chunks
        texts['paraformer'], result['timestamp_counts'], result['text_lengths'] = decode(audio, model, chunks)
    for t in traces:
        choice, = read(work/t['alignment_work_directory']/t['alignment_response'])['candidates']
        ids = choice['preceding_ids'] + [choice['event_id']]
        indices = [int(key[1:])-1 for key in ids]
        if not 0 <= indices[0] <= indices[-1] < len(lines) or indices != list(range(indices[0],indices[-1]+1)):
            raise ValueError('Invalid event span')
        result['shots'].append(dict(events=ids, **{
            name: coverage(lines, text, indices) for name,text in texts.items()}))
    return result


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('run', type=Path)
    parser.add_argument('baseline', type=Path)
    parser.add_argument('--window-seconds', type=int, default=15)
    parser.add_argument('--audio', type=Path)
    parser.add_argument('--model', type=Path)
    args = parser.parse_args()
    if bool(args.audio) != bool(args.model):
        parser.error('Supply both --audio and --model for comparison')
    print(json.dumps(report(**vars(args)), indent=2))
