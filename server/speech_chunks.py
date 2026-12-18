"""Independent local decoding. Never infer word times from text length."""
import subprocess


def decode_chunks(path, model, windows, stream_id="0:a:0"):
    import numpy as np
    import sherpa_onnx
    recognizer = sherpa_onnx.OfflineRecognizer.from_paraformer(
        paraformer=str(model/'model.int8.onnx'), tokens=str(model/'tokens.txt'),
        num_threads=2, provider='cpu')
    data = subprocess.run(['ffmpeg','-nostdin','-v','error','-i',str(path),'-map',stream_id,
                           '-t','600','-ar','16000','-ac','1','-f','f32le','-'],
                          capture_output=True, check=True, timeout=120).stdout
    samples = np.frombuffer(data, dtype='<f4')
    if abs(len(samples) - round(windows[-1][1]*.016)) > 8000:
        raise ValueError('Audio length differs from the observation timeline')
    texts = []
    time_counts = []

    for start,end in windows:
        stream = recognizer.create_stream()
        stream.accept_waveform(16000, samples[round(start*.016):round(end*.016)])
        recognizer.decode_stream(stream)
        result = stream.result
        texts.append(result.text)

        time_counts.append(len(getattr(result, 'timestamps', None) or []))
    return texts, time_counts



def pause_chunks(path, model, pauses, duration, stream_id="0:a:0"):
    edges = [0] + sorted({(a+b)//2 for a,b in pauses
                          if 0 <= a < b <= duration and b-a >= 400000}) + [duration]
    windows = list(zip(edges, edges[1:]))
    if any(b-a > 15000000 for a,b in windows):
        raise ValueError("Insufficient pauses for bounded ASR")
    texts, _ = decode_chunks(path, model, windows, stream_id)
    return [dict(start_us=a, end_us=b, text=text)
            for (a,b),text in zip(windows, texts)]


def supported_span(events, keys, chunks, words, audit, pauses=()):
    """Use only observed pause boundaries, anchored to the chosen source events."""
    import difflib
    import re

    def clean(text):
        return re.sub(r"[^a-z0-9\u4e00-\u9fff]", "", text.lower()).translate(
            str.maketrans("0123456789", "\u96f6\u4e00\u4e8c\u4e09\u56db\u4e94\u516d\u4e03\u516b\u4e5d"))

    start, end = events[keys[0]]['start_us'], events[keys[-1]]['end_us']
    selected = [c for c in chunks if start-1000000 <= c['start_us'] and c['end_us'] <= end+1000000]
    if not selected:
        return None
    lo, hi = selected[0]['start_us'], selected[-1]['end_us']
    if abs(lo-start) > 1000000 or abs(hi-end) > 1000000:
        return None
    if any(a['end_us'] != b['start_us'] for a,b in zip(selected, selected[1:])):
        return None
    target = ''.join(clean(events[k]['description']) for k in keys)
    decoded = ''.join(clean(c['text']) for c in selected)
    score = difflib.SequenceMatcher(None, target, decoded, autojunk=False)
    blocks = [b for b in score.get_matching_blocks() if b.size >= 2]
    audit['pause_similarity'] = round(score.ratio(), 3)
    if len(target) < 8 or not blocks or score.ratio() < .80:
        return None
    first, last = blocks[0], blocks[-1]
    if max(first.a, first.b, len(target)-last.a-last.size, len(decoded)-last.b-last.size) > 1:
        return None
    # A provider end may land inside a short trailing word across a pause.
    # Preserve that word only with a subsequent verified gap, never clip it.
    tail = [w for w in words if hi <= w['start']*1e6 <= end < w['end']*1e6]
    if tail:
        word = tail[0]
        stop = round(word['end']*1e6)
        following = next((c for c in chunks if c['start_us'] == hi), None)
        if (not following or word['conf'] < .65 or stop-hi > 1000000
                or following['end_us'] < stop+150000
                or len(clean(following['text'])) > 1
                or any(hi <= w['start']*1e6 < stop+150000 and w is not word for w in words)):
            return None
        if not any(a <= stop+150000 <= b for a,b in pauses):
            return None
        hi = stop + 150000
        audit['tail_word_preserved'] = True
    if any(w['start']*1e6 < edge < w['end']*1e6 for edge in (lo, hi) for w in words):
        return None
    inside = [w for w in words if lo <= w['start']*1e6 and w['end']*1e6 <= hi]
    if inside and inside[0]['start']*1e6-lo > 1000000:
        # For long pauses keep the cut inside the original chunk and before speech.
        first_word = round(inside[0]['start']*1e6)
        if first_word-start > 1000000 or first_word-lo > 1500000:
            return None
        proposed = min(start, first_word-150000)
        if not any(a <= lo <= proposed <= b for a,b in pauses):
            return None
        lo = proposed
    if not inside or inside[0]['start']*1e6-lo > 1000000 or hi-inside[-1]['end']*1e6 > 1000000:
        return None
    if sum(w['conf'] for w in inside) < .65*len(inside):
        return None
    audit['timing_source'] = 'paraformer_pauses_vosk'
    return lo, hi
