"""Per shot/Asset semantic cache, atomic CAS and persistent manual bindings."""
from dataclasses import asdict
import json
import uuid
from pydantic import ValidationError
from core.analyzer import ProviderStreamError
from core.scene import load_skills
from server.matching_models import MatchCandidate, MatchRow, MatchResponse
from server.matching_events import EventMatching, PIPELINE, allocate, dependencies_satisfied, fit_campus_duration
from server.shooting import ShootingService, digest
from server.services import ServiceError, _json_dumps, _json_loads, _now_text

class MatchingService:
    def __init__(self, database, projects, assets, shooting, settings):
        self.database, self.projects, self.assets = database, projects, assets
        self.shooting, self.settings = shooting, settings
        self.events = EventMatching(database, assets, settings)

    @staticmethod
    def _flag_reused_intervals(rows):
        """Keep model evidence, but require confirmation of overlapping auto picks."""
        for i, row in enumerate(rows):
            a = row['selected']
            if a is None:
                continue
            for other in rows[i+1:]:
                b = other['selected']
                if b is not None and a['asset_id'] == b['asset_id'] and max(a['start_us'], b['start_us']) < min(a['end_us'], b['end_us']):
                    for item in (row, other):
                        if not item['manual']:
                            item['needs_review'] = True

    def _latest(self, c, owner, pid):
        row = c.execute("SELECT payload_json,payload_hash FROM project_documents WHERE project_id=? AND owner_id=? AND kind='shot_matches' ORDER BY revision DESC LIMIT 1", (pid, owner)).fetchone()
        if row is None:
            return None
        value = _json_loads(row['payload_json'])
        if digest(value) != row['payload_hash']:
            raise ServiceError(500, 'matching_corrupt', '匹配记录校验失败')
        return value

    @staticmethod
    def inputs(c, owner, pid, skill_id, settings):
        project = ShootingService._project(c, owner, pid)
        plan = ShootingService._latest(c, owner, pid)
        if plan is None:
            raise ServiceError(409, 'planning_missing', '请先保存拍摄计划')
        assets = [dict(r) for r in c.execute("SELECT * FROM assets WHERE project_id=? AND owner_id=? AND media_type='video' ORDER BY asset_id", (pid, owner))]
        skill = load_skills()[skill_id]
        material = {'pipeline': PIPELINE, 'plan': plan, 'assets': [{'id': a['asset_id'], 'hash': a['content_hash'], 'range': a['source_range_json']} for a in assets], 'skill': asdict(skill), 'model': settings.analysis_model, 'model_revision': settings.analysis_model_revision, 'endpoint': settings.analysis_api_url}
        return project, plan, assets, skill, digest(material)

    def get(self, owner, pid):
        with self.database.read() as c:
            ShootingService._project(c, owner, pid)
            old = self._latest(c, owner, pid)
            if old is None:
                return MatchResponse(version=0, plan_version=0, input_hash='', stale=True, skill_id='campus', skill_version='', rows=[])
            *_, current = self.inputs(c, owner, pid, old['skill_id'], self.settings)
        # Apply to older saved matches too; inspection must not incur model calls.
        self._flag_reused_intervals(old['rows'])
        return MatchResponse(**(old | {'stale': current != old['input_hash']}))

    def _put(self, c, owner, pid, kind, version, value):
        now = _now_text()
        c.execute('INSERT INTO project_documents(project_id,owner_id,kind,revision,schema_version,payload_json,payload_hash,created_at,updated_at) VALUES(?,?,?,?,1,?,?,?,?)', (pid, owner, kind, version, _json_dumps(value), digest(value), now, now))

    def _analyze_pair(self, owner, pid, shot, asset, skill):
        return self.events.match(owner, pid, shot, asset, skill)

    @staticmethod
    def _valid(selection, assets):
        if selection is None:
            return
        a = next((a for a in assets if a['asset_id'] == selection['asset_id']), None)
        if a is None:
            raise ServiceError(422, 'invalid_reference', '匹配素材不属于当前项目')
        r = _json_loads(a['source_range_json'])
        if not r['start_us'] <= selection['start_us'] < selection['end_us'] <= r['end_us']:
            raise ServiceError(422, 'matching_range_invalid', '匹配区间超出原片范围')
        for dependency in selection.get('dependencies',[]):
            MatchingService._valid(dependency,assets)

    def execute(self, owner, pid, cmd):
        token = uuid.uuid4().hex
        try:
            return self._execute(owner, pid, cmd, token)
        except Exception:
            with self.database.write() as c:
                kind = 'matching_request_' + digest(cmd.idempotency_key)
                row = c.execute('SELECT payload_json,payload_hash FROM project_documents WHERE project_id=? AND owner_id=? AND kind=?', (pid, owner, kind)).fetchone()
                if row:
                    value = _json_loads(row[0])
                    if value.get('token') == token and value['status'] == 'running':
                        value['status'] = 'failed'
                        c.execute('UPDATE project_documents SET payload_json=?,payload_hash=? WHERE project_id=? AND owner_id=? AND kind=?', (_json_dumps(value), digest(value), pid, owner, kind))
            raise

    def _execute(self, owner, pid, cmd, token):
        # A persistent claim prevents concurrent paid refreshes across processes.
        request_hash = digest(cmd.model_dump())
        claim_kind = 'matching_request_' + digest(cmd.idempotency_key)
        with self.database.write() as c:
            project, plan, assets, skill, fingerprint = self.inputs(c, owner, pid, cmd.skill_id, self.settings)
            old = self._latest(c, owner, pid)
            claim = c.execute('SELECT payload_json FROM project_documents WHERE project_id=? AND kind=?', (pid, claim_kind)).fetchone()
            if claim:
                record = _json_loads(claim[0])
                if record['hash'] != request_hash:
                    raise ServiceError(409, 'idempotency_conflict', '请求标识已被使用')
                if record['status'] == 'complete':
                    self._flag_reused_intervals(old['rows'])
                    return MatchResponse(**(old | {'stale': fingerprint != old['input_hash']}))
                raise ServiceError(409, 'matching_request_pending', '上次请求未完成，请核对现状后重新提交')
            if (old['version'] if old else 0) != cmd.expected_revision or plan['version'] != cmd.expected_plan_version:
                raise ServiceError(409, 'matching_revision_conflict', '计划或匹配已更新，请载入最新版本')
            pending = c.execute("SELECT payload_json FROM project_documents WHERE project_id=? AND owner_id=? AND kind LIKE 'matching_request_%'", (pid, owner)).fetchall()
            if any(_json_loads(r[0]).get('status') == 'running' for r in pending):
                raise ServiceError(409, 'matching_busy', '已有匹配请求在处理，避免重复调用；若服务重启中断，请管理员核对请求记录')
            self._put(c, owner, pid, claim_kind, 1, {'hash': request_hash, 'status': 'running', 'token':token})
        calls = hits = video_calls = video_hits = pair_calls = 0
        traces = []
        rows = []
        old_rows = {x['shot_id']: x for x in old['rows']} if old else {}
        if cmd.action == 'manual':
            if old is None or old['input_hash'] != fingerprint or old['skill_id'] != cmd.skill_id:
                raise ServiceError(409, 'matching_stale', '先更新匹配，再人工修正')
            rows = json.loads(_json_dumps(old['rows']))
            row = next((r for r in rows if r['shot_id'] == cmd.shot_id), None)
            if row is None:
                raise ServiceError(422, 'invalid_reference', '分镜不存在')
            row.update(selected=cmd.selection.model_dump() if cmd.selection else None, manual=True, needs_review=False)
            self._valid(row['selected'], assets)
        else:
            for shot in plan['storyboard_shots']:
                candidates = []
                # Progress does not affect semantic matching or cause reanalysis.
                semantic = {k:v for k,v in shot.items() if k not in {'status', 'required'}}
                if skill.skill_id in ('campus','talk') and '已有素材' in plan.get('goal',''):
                    semantic['editing_goal'] = plan['goal']
                for asset in assets:
                    material = {'shot': semantic, 'asset': asset['content_hash'], 'range': asset['source_range_json'], 'asset_id': asset['asset_id'], 'skill': asdict(skill), 'model': self.settings.analysis_model, 'revision': self.settings.analysis_model_revision, 'endpoint': self.settings.analysis_api_url, 'schema': PIPELINE}
                    kind = 'match_pair_' + digest(material)
                    with self.database.read() as c:
                        cached = c.execute('SELECT payload_json,payload_hash FROM project_documents WHERE project_id=? AND owner_id=? AND kind=?', (pid, owner, kind)).fetchone()
                    if cached:
                        result = _json_loads(cached[0]); hits += 1
                        if digest(result) != cached['payload_hash']:
                            raise ServiceError(500, 'matching_corrupt', '配对缓存校验失败')
                    else:
                        try:
                            result = self._analyze_pair(owner, pid, semantic, asset, skill)
                            if isinstance(result, list):
                                result = {'candidates':result, 'trace':{'provider':'injected-test'}}
                            result['candidates'] = [MatchCandidate.model_validate(x).model_dump() for x in result['candidates']]
                            if any(x['asset_id'] != asset['asset_id'] for x in result['candidates']):
                                raise ValueError('模型引用其他素材')
                            for x in result['candidates']: self._valid(x, assets)
                        except ServiceError as exc:
                            if exc.code in {'invalid_reference','matching_range_invalid'}:
                                raise ServiceError(502, 'matching_provider_failed', '素材分析失败，旧匹配已保留') from exc
                            raise
                        except ProviderStreamError as exc:
                            raise ServiceError(502, 'matching_stream_incomplete',
                                               '模型响应传输不完整，旧匹配已保留，未自动重试') from exc
                        except (ValueError, ValidationError, RuntimeError) as exc:
                            raise ServiceError(502, 'matching_provider_failed', '素材分析失败，旧匹配已保留') from exc
                        actual_video = result['trace'].get('video_provider_calls', 0)
                        actual_pair = result['trace'].get('pair_provider_calls', 1)
                        video_calls += actual_video
                        video_hits += int(result['trace'].get('observation_cache_hit', False))
                        pair_calls += actual_pair
                        calls += actual_video + actual_pair
                        with self.database.write() as c:
                            if not c.execute('SELECT 1 FROM project_documents WHERE project_id=? AND kind=?', (pid, kind)).fetchone():
                                self._put(c, owner, pid, kind, 1, result)
                    traces.append({'shot_id':shot['id'], 'asset_id':asset['asset_id'], 'cache_key':kind, **result['trace'], 'pair_cache_hit':bool(cached)})
                    candidates.extend(result['candidates'])
                previous = old_rows.get(shot['id'], {})
                manual = previous.get('manual', False)
                selected = previous.get('selected') if manual else next((x for x in candidates if x['confidence'] == 'supported'), None)
                self._valid(selected, assets)
                semantic_hash = digest({'shot':semantic, 'skill':asdict(skill)})
                needs_review = manual and (previous.get('needs_review', False) or previous.get('semantic_hash') != semantic_hash)
                rows.append(MatchRow(semantic_hash=semantic_hash, needs_review=needs_review, shot_id=shot['id'], purpose=shot['purpose'], required=shot['required'], candidates=candidates, selected=selected, manual=manual).model_dump())
        if cmd.action == 'refresh':
            allocate(rows)
            if skill.skill_id == 'campus':
                fit_campus_duration(rows, traces, plan.get('goal',''))
        self._flag_reused_intervals(rows)
        advice = []
        if any(r['selected'] and r['needs_review'] and not r['manual'] for r in rows):
            advice.append('多个分镜自动采用了重叠原片区间，可能重复使用或描述不一致；请核对动作及结果后逐项保存匹配。')
        for row in rows:
            row['gap'] = '' if row['selected'] else row.get('gap') or '缺少可靠区间：建议补拍' + row['purpose']
            if row['selected']:
                s = row['selected']
                advice.append(f"{s['asset_id']} {s['start_us']/1e6:g}–{s['end_us']/1e6:g}秒：{skill.quality_guidance}（创作建议，内容仍需核对）")
            else:
                advice.append(f"{row['purpose']}：内容不确定，保留缺口，不推断已完成。")
        value = MatchResponse(version=cmd.expected_revision+1, plan_version=plan['version'], input_hash=fingerprint, stale=False, skill_id=skill.skill_id, skill_version=skill.version, skill_snapshot=asdict(skill), model_snapshot={"id":self.settings.analysis_model,"revision":self.settings.analysis_model_revision,"endpoint":self.settings.analysis_api_url,"pipeline":PIPELINE}, rows=rows, analysis_traces=traces if cmd.action == 'refresh' else old.get('analysis_traces',[]), provider_calls=calls, cache_hits=hits, video_provider_calls=video_calls, video_cache_hits=video_hits, pair_provider_calls=pair_calls, pair_cache_hits=hits, advice=advice).model_dump(mode="json")
        with self.database.write() as c:
            project, _, _, _, current = self.inputs(c, owner, pid, cmd.skill_id, self.settings)
            latest = self._latest(c, owner, pid)
            if current != fingerprint or (latest['version'] if latest else 0) != cmd.expected_revision:
                raise ServiceError(409, 'matching_revision_conflict', '分析期间输入已变化，旧匹配保持不变')
            self._put(c, owner, pid, 'shot_matches', value['version'], value)
            complete = {'hash': request_hash, 'status': 'complete'}
            c.execute('UPDATE project_documents SET payload_json=?,payload_hash=? WHERE project_id=? AND kind=?', (_json_dumps(complete), digest(complete), pid, claim_kind))
            self.projects._commit_index_and_state(c, project, name=project['name'], active_stage=project['active_stage'], status=project['status'], now=_now_text(), state_changes={'shot_matches_ref': {'revision':value['version'], 'hash':digest(value)}, 'render_input_hash': None})
        return MatchResponse(**value)

    def queue_render(self, owner, pid, cmd, jobs):
        match = self.get(owner, pid)
        if match.version != cmd.expected_revision or match.stale:
            raise ServiceError(409, 'matching_stale', '匹配已变化，请重新核对后导出')
        if any(r.required and r.selected is None for r in match.rows):
            raise ServiceError(422, 'matching_gaps', '必拍分镜仍有缺口，请补拍或明确修改计划')
        if any(r.selected and r.needs_review for r in match.rows):
            raise ServiceError(409, 'matching_review_required', '匹配区间需要复核：存在自动重复区间或分镜/知识变化，请核对后逐项保存匹配')
        selected = [r.selected.model_dump() for r in match.rows if r.selected]
        if not selected:
            raise ServiceError(422, 'matching_empty', '没有可导出的匹配')
        if not dependencies_satisfied(selected):
            raise ServiceError(422,'matching_dependencies_missing','对白或动作的前置内容缺失，请核对播放顺序与区间')
        data = {'shot_matches': match.model_dump(), 'clips': selected}
        job_id = uuid.uuid4().hex
        # Recheck the match in the JobService transaction, not just before it.
        def verify(c, project):
            old = self._latest(c, owner, pid)
            *_, current = self.inputs(c, owner, pid, match.skill_id, self.settings)
            if old['version'] != match.version or current != match.input_hash:
                raise ServiceError(409, 'matching_stale', '匹配已变化，请重新核对')
            return cmd.expected_project_revision
        job, created = jobs.create(owner_id=owner, project_id=pid, job_type='render', input_data=data,
            expected_revision=cmd.expected_project_revision, idempotency_key=cmd.idempotency_key,
            state_changes={'render_job_id':job_id, 'render_input_hash':jobs.input_digest('render', data), 'workflow_stage':'render'},
            job_id=job_id, before_create=verify)
        from server.models import JobCreateResponse
        return JobCreateResponse(job=job, project=self.projects.get(owner, pid), created=created)
