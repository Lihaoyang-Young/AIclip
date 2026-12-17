import type { components } from './generated';
export type Matches = components['schemas']['MatchResponse'];
export type MatchCandidate = components['schemas']['MatchCandidate'];
const record = (v: unknown): v is Record<string, unknown> => !!v && typeof v === 'object' && !Array.isArray(v);
const integer = (v: unknown, min = 0): v is number => typeof v === 'number' && Number.isSafeInteger(v) && v >= min;
const text = (v: unknown): v is string => typeof v === 'string';
function candidate(v: unknown): v is MatchCandidate {
  return record(v) && text(v.asset_id) && !!v.asset_id && integer(v.start_us) && integer(v.end_us,1) && v.end_us > v.start_us
    && text(v.evidence) && !!v.evidence.trim() && ['supported','uncertain'].includes(String(v.confidence));
}
export function isMatches(v: unknown): v is Matches {
  return record(v) && integer(v.version) && integer(v.plan_version) && text(v.input_hash) && typeof v.stale === 'boolean'
    && ['campus','talk','basketball'].includes(String(v.skill_id)) && text(v.skill_version)
    && record(v.skill_snapshot) && record(v.model_snapshot) && integer(v.provider_calls) && integer(v.cache_hits)
    && integer(v.video_provider_calls) && integer(v.video_cache_hits) && integer(v.pair_provider_calls) && integer(v.pair_cache_hits)
    && Array.isArray(v.analysis_traces) && v.analysis_traces.every(record)
    && Array.isArray(v.advice) && v.advice.every(text) && Array.isArray(v.rows) && v.rows.every(r => record(r)
      && text(r.shot_id) && text(r.purpose) && typeof r.required === 'boolean' && typeof r.manual === 'boolean'
      && typeof r.needs_review === 'boolean' && text(r.semantic_hash) && text(r.gap)
      && Array.isArray(r.candidates) && r.candidates.every(candidate) && (r.selected === null || candidate(r.selected)));
}
