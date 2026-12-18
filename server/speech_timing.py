"""Optional Mandarin word timing. Never supplies semantic evidence."""
import difflib
import json
import os
import re
import subprocess


def model_path():
    return os.getenv("DU10_VOSK_MODEL", "").strip()


def recognize(source):
    import vosk
    stream = "0:a:0" if source.audio_stream_index is None else f"0:{source.audio_stream_index}"
    audio = subprocess.run([
        "ffmpeg", "-nostdin", "-v", "error", "-i", str(source.path), "-map", stream,
        "-t", "600", "-ac", "1", "-ar", "16000", "-f", "s16le", "-"
    ], check=True, capture_output=True, timeout=120).stdout
    recognizer = vosk.KaldiRecognizer(vosk.Model(model_path()), 16000)
    recognizer.SetWords(True)
    words = []
    for i in range(0, len(audio), 8000):
        if recognizer.AcceptWaveform(audio[i:i+8000]):
            words.extend(json.loads(recognizer.Result()).get("result", []))
    return words + json.loads(recognizer.FinalResult()).get("result", [])


def aligned_range(events, keys, words, bounds, pauses=(), audit=None):
    """Map a supported consecutive passage to surrounding pauses in source time."""
    exact = _align(events, keys, words, bounds, pauses, audit, False)
    if exact is not None or audit is None or not words:
        return exact
    # Homophones can suggest a boundary but never establish semantic support.
    hint = {}
    try:
        proposed = _align(events, keys, words, bounds, pauses, hint, True)
    except ImportError:
        audit["phonetic_status"] = "unavailable"
        return None
    if proposed:
        hint["manual_range_us"] = list(proposed)
    audit["phonetic_review"] = hint
    return None


def _align(events, keys, words, bounds, pauses, audit, phonetic):
    if phonetic:
        from pypinyin import lazy_pinyin
        digits = str.maketrans("0123456789", "零一二三四五六七八九")

    def clean(s):
        if phonetic:
            return lazy_pinyin(re.sub(r"[^\u4e00-\u9fff]", "", s.translate(digits)))
        return re.sub(r"[^\u4e00-\u9fff]", "", s)
    offsets = {}
    transcript = []
    for key, event in sorted(events.items(), key=lambda item: item[1]["start_us"]):
        offsets[key] = len(transcript)
        transcript += clean(event["description"])
    start = offsets[keys[0]]
    end = offsets[keys[-1]] + len(clean(events[keys[-1]]["description"]))
    tokens = [clean(w["word"]) for w in words]
    index = [i for i, token in enumerate(tokens) for _ in token]
    matcher = difflib.SequenceMatcher(None, transcript, [unit for token in tokens for unit in token], autojunk=False)
    pairs = [(a+k, index[b+k]) for a,b,n in matcher.get_matching_blocks() if n >= 2
             for k in range(n) if start <= a+k < end]
    count = len(pairs)
    confidence = sum(words[i]["conf"] for _, i in pairs) / count if count else 0
    reasons = []
    if count < max(4, .55*(end-start)):
        reasons.append("coverage")
    if not pairs or pairs[0][0]-start > 1 or end-1-pairs[-1][0] > 1:
        reasons.append("unmatched_edge")
    if confidence < .65:
        reasons.append("confidence")
    if audit is not None:
        audit.update(unmatched_start=pairs[0][0]-start if pairs else end-start,
                     unmatched_end=end-1-pairs[-1][0] if pairs else end-start,
                     matched=count, total=end-start, mean_confidence=round(confidence, 3),
                     review_reasons=reasons)
    if reasons:
        return None
    i, j = pairs[0][1], pairs[-1][1]
    while i and words[i]["start"] - words[i-1]["end"] < .25:
        i -= 1
    while j+1 < len(words) and words[j+1]["start"] - words[j]["end"] < .25:
        j += 1
    lo = max(bounds["start_us"], round((words[i]["start"]-.15)*1e6))
    # ASR can miss a soft first syllable after a pause. Extend only inside
    # a verified gap and never across the previous recognized word.
    onset = round(words[i]["start"]*1e6)
    previous = round(words[i-1]["end"]*1e6) if i else bounds["start_us"]
    gaps = [(a,b) for a,b in pauses if b-a >= 300000 and 0 < onset-b <= 600000]
    if gaps:
        a,b = max(gaps, key=lambda gap: gap[1])
        proposed = max(bounds["start_us"], previous, a, b-150000)
        if proposed < lo and proposed < b:
            lo = proposed
    hi = min(bounds["end_us"], round((words[j]["end"]+.15)*1e6))
    if lo >= hi or lo >= events[keys[-1]]["end_us"] or hi <= events[keys[0]]["start_us"]:
        reasons.append("outside_event")
        return None
    return lo, hi

def interval_risks(events, keys, words, interval):
    """Fail closed for both ASR paths before publishing a supported interval."""
    lo, hi = interval
    risks = []
    if any(k not in keys and e['start_us'] < hi and lo < e['end_us']
           for k, e in events.items()):
        risks.append('neighbor_overlap')
    def protected(text):
        digits = str.maketrans('0123456789', '\u96f6\u4e00\u4e8c\u4e09\u56db\u4e94\u516d\u4e03\u516b\u4e5d')
        return re.findall(r'[\u4e0d\u6ca1\u65e0\u672a\u975e\u522b\u52ff\u5426\u7981\u96f6\u4e00\u4e8c\u4e09\u56db\u4e94\u516d\u4e03\u516b\u4e5d\u5341\u767e\u5343\u4e07]', text.translate(digits))
    target = ''.join(events[k]['description'] for k in keys)
    heard = ''.join(w['word'] for w in words if lo <= round(w['start']*1e6)
                    and round(w['end']*1e6) <= hi)
    if protected(target) != protected(heard):
        risks.append('critical_token_mismatch')
    return risks
