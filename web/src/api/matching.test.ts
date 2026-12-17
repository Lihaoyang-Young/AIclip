import { expect, it } from 'vitest';
import { isMatches } from './matching';
it('rejects incomplete match payloads and invalid intervals before rendering', () => {
  expect(isMatches({version:1,rows:[null]})).toBe(false);
  const base = {version:1,plan_version:1,input_hash:'hash',stale:false,skill_id:'campus',skill_version:'1.1',skill_snapshot:{},model_snapshot:{},provider_calls:0,cache_hits:0,video_provider_calls:0,video_cache_hits:0,pair_provider_calls:0,pair_cache_hits:0,analysis_traces:[],advice:[],rows:[]};
  expect(isMatches(base)).toBe(true);
  const row = {shot_id:'s',purpose:'开场',required:true,manual:false,needs_review:false,semantic_hash:'h',gap:'',candidates:[],selected:{asset_id:'a',start_us:10,end_us:5,evidence:'x',confidence:'supported'}};
  expect(isMatches({...base,rows:[row]})).toBe(false);
  expect(isMatches({...base,rows:[{...row,selected:{...row.selected,end_us:20}}]})).toBe(true);
});
