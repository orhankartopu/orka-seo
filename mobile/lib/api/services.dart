import 'api_client.dart';
import '../config.dart';

/// Local AI Control Center API sözleşmesi (shared/API_CONTRACTS.md).
class LaccApi {
  ApiClient get _c => ApiClient(appConfig.laccBase);
  Future<dynamic> health() => _c.get('/health');
  Future<dynamic> chat(String message, {String? conversationId}) =>
      _c.post('/chat', {'message': message, 'conversation_id': conversationId});
  Future<dynamic> conversations() => _c.get('/conversations');
  Future<dynamic> agents() => _c.get('/agents') ;
  Future<dynamic> tasks() => _c.get('/tasks');
  Future<dynamic> models() => _c.get('/models');
  Future<dynamic> ragAsk(String query, {int k = 6}) => _c.post('/rag/ask', {'query': query, 'k': k});
  Future<dynamic> ragDocuments() => _c.get('/rag/documents');
}

/// AI SEO Analyzer API sözleşmesi.
class SeoApi {
  ApiClient get _c => ApiClient(appConfig.seoBase);
  Future<dynamic> health() => _c.get('/health');
  Future<dynamic> overview() => _c.get('/overview');
  Future<dynamic> operations() => _c.get('/operations');
  Future<dynamic> monitoring() => _c.get('/monitoring');
  Future<dynamic> searchPerformance() => _c.get('/search-performance');
  Future<dynamic> keywordsTop() => _c.get('/queries/top?limit=20');
  Future<dynamic> contentDocs() => _c.get('/content-studio/docs');
  Future<dynamic> tasks() => _c.get('/execution/tasks');
  Future<dynamic> setTaskStatus(String id, String status) =>
      _c.post('/execution/tasks/$id/status', {'status': status});
  // Sprint 02 — AI yanıtını göreve dönüştürme (mevcut /execution/tasks mekanizması; ikinci sistem YOK).
  Future<dynamic> createTask({required String title, String description = '', String? keyword, int impact = 3, int effort = 3}) =>
      _c.post('/execution/tasks', {
        'title': title,
        'description': description,
        if (keyword != null && keyword.isNotEmpty) 'keyword': keyword,
        'impact': impact,
        'effort': effort,
      });
  Future<dynamic> crawlJobs() => _c.get('/crawl-manager/jobs');
  Future<dynamic> experiments() => _c.get('/experiments2/analytics');
  Future<dynamic> reviewQueue() => _c.get('/review/queue');
  Future<dynamic> reviewAct(String type, String refId, String action) =>
      _c.post('/review/act', {'type': type, 'ref_id': refId, 'action': action});
  Future<dynamic> ecosystem() => _c.get('/ecosystem');
  // --- Phase 7: Workflow / Backup / Audit ---
  Future<dynamic> workflows({String? state}) =>
      _c.get('/workflows${state != null && state.isNotEmpty ? '?state=$state' : ''}');
  Future<dynamic> workflow(String id) => _c.get('/workflows/$id');
  Future<dynamic> workflowCreate(String type) => _c.post('/workflows', {'type': type, 'input': {}});
  Future<dynamic> workflowAction(String id, String action) => _c.post('/workflows/$id/$action', {});
  Future<dynamic> backups() => _c.get('/backups');
  Future<dynamic> backupCreate() => _c.post('/backups', {});
  Future<dynamic> audit({String? category}) =>
      _c.get('/audit?limit=100${category != null && category.isNotEmpty ? '&category=$category' : ''}');
  // --- Phase 8: Growth Validation ---
  Future<dynamic> growthValidation() => _c.get('/growth-validation');
  Future<dynamic> growthWeekly() => _c.get('/growth-validation/weekly');
  Future<dynamic> experimentLab() => _c.get('/experiment-lab');
  Future<dynamic> aiQuality() => _c.get('/ai-quality');
  Future<dynamic> aiFeedback(String id, String feedback) =>
      _c.post('/ai-quality/$id/feedback', {'feedback': feedback});
  Future<dynamic> opportunityOutcomes() => _c.get('/opportunity-outcomes');
  // --- Phase 9: Command dashboard / agents / notifications / opportunities ---
  Future<dynamic> command() => _c.get('/mobile/command');
  Future<dynamic> agents() => _c.get('/agents');
  Future<dynamic> agentRuns() => _c.get('/agents/runs');
  Future<dynamic> runAgent(String key, String task) => _c.post('/agents/$key/run', {'task': task});
  Future<dynamic> notifications({bool unread = false}) => _c.get('/notifications${unread ? '?unread=true' : ''}');
  Future<dynamic> markNotifRead(String id) => _c.post('/notifications/$id/read', {});
  Future<dynamic> markAllRead() => _c.post('/notifications/read-all', {});
  Future<dynamic> opportunities({String status = 'inbox'}) => _c.get('/opportunities?status=$status');
  // --- WS2/WS3: Growth Intelligence (V2 shadow + graph signals) ---
  Future<dynamic> opportunityCompare({int limit = 50}) => _c.get('/oracle/opportunities/compare?limit=$limit');
  Future<dynamic> planV2({int limit = 50}) => _c.get('/oracle/plan/v2?limit=$limit');
  Future<dynamic> graphRelated(String url) => _c.get('/oracle/graph/related?url=${Uri.encodeComponent(url)}');
  Future<dynamic> graphTopicAuthority(String topic) => _c.get('/oracle/graph/topic-authority?topic=${Uri.encodeComponent(topic)}');
  Future<dynamic> graphInternalLinks(String url) => _c.get('/oracle/graph/internal-links?url=${Uri.encodeComponent(url)}');
  Future<dynamic> graphKeywordMap(String query) => _c.get('/oracle/graph/keyword-map?query=${Uri.encodeComponent(query)}');
  // --- WS6 Command Center 2.0: recommendations / learning / lessons ---
  Future<dynamic> recommendationsList({String? status}) =>
      _c.get('/oracle/recommendations${status != null && status.isNotEmpty ? '?status=$status' : ''}');
  Future<dynamic> recommendationFeedback(String rid, String feedbackType) =>
      _c.post('/oracle/recommendations/$rid/feedback', {'feedback_type': feedbackType, 'actor_type': 'user'});
  Future<dynamic> recommendationApprove(String rid) => _c.post('/oracle/recommendations/$rid/approve', {});
  Future<dynamic> recommendationReject(String rid) => _c.post('/oracle/recommendations/$rid/reject', {});
  Future<dynamic> recommendationDefer(String rid) => _c.post('/oracle/recommendations/$rid/defer', {});
  Future<dynamic> learningStatus() => _c.get('/oracle/learning/status');
  Future<dynamic> lessons({String? status}) =>
      _c.get('/oracle/lessons${status != null && status.isNotEmpty ? '?status=$status' : ''}');
  Future<dynamic> experienceRecords({int limit = 100}) => _c.get('/oracle/experience/records?limit=$limit');
  Future<dynamic> integrationMetrics() => _c.get('/oracle/metrics/pipeline');
  // --- Operations Center 3.0: recommendation detail + prepare action preview + action history ---
  Future<dynamic> recommendationGet(String rid) => _c.get('/oracle/recommendations/$rid');
  Future<dynamic> prepareActionPreview(String rid) => _c.post('/oracle/recommendations/$rid/prepare-action', {});
  Future<dynamic> recommendationActions(String rid) => _c.get('/oracle/recommendations/$rid/actions');
  // --- ORACLE ONE: Brand Brain ---
  Future<dynamic> brandSummary() => _c.get('/oracle/brand/summary');
  Future<dynamic> brandKnowledge({String? category}) =>
      _c.get('/oracle/brand/knowledge${category != null ? '?category=$category' : ''}');
  Future<dynamic> brandGaps() => _c.get('/oracle/brand/gaps');
  Future<dynamic> brandConflicts() => _c.get('/oracle/brand/conflicts');
  Future<dynamic> brandQuestions() => _c.get('/oracle/brand/questions?limit=50');
  Future<dynamic> brandDiscover() => _c.post('/oracle/brand/discover', {});
  Future<dynamic> brandAnswer(String qid, String answer) => _c.post('/oracle/brand/questions/$qid/answer', {'answer': answer});
  Future<dynamic> brandGoals() => _c.get('/oracle/brand/goals');
  // --- ORACLE ONE: Strategic Brain & Collaborative Intelligence ---
  Future<dynamic> strategyAnalyze(String question, {String? focus}) =>
      _c.post('/oracle/strategy/analyze', {'strategic_question': question, 'focus': ?focus});
  Future<dynamic> strategyBriefs({String? status}) =>
      _c.get('/oracle/strategy/briefs${status != null ? '?status=$status' : ''}');
  Future<dynamic> strategyBrief(String id) => _c.get('/oracle/strategy/briefs/$id');
  Future<dynamic> strategyDecide(String id, String label, String rationale) =>
      _c.post('/oracle/strategy/briefs/$id/decide', {'chosen_label': label, 'rationale': rationale});
  Future<dynamic> debateRun(String briefId, {bool useModel = false}) =>
      _c.post('/oracle/debate/$briefId', {'use_model': useModel});
  Future<dynamic> debateSession(String sid) => _c.get('/oracle/debate/session/$sid');
  Future<dynamic> conversationStart({String mode = 'STRATEGIC', String? briefId}) =>
      _c.post('/oracle/conversation', {'mode': mode, 'brief_id': ?briefId});
  Future<dynamic> conversationList() => _c.get('/oracle/conversation?limit=50');
  Future<dynamic> conversationGet(String cid) => _c.get('/oracle/conversation/$cid');
  Future<dynamic> conversationMessage(String cid, String content, {String? briefId}) =>
      _c.post('/oracle/conversation/$cid/message', {'content': content, 'brief_id': ?briefId});
  Future<dynamic> conversationChallenge(String cid, String argument, {bool? providesEvidence, String? briefId}) =>
      _c.post('/oracle/conversation/$cid/challenge',
          {'argument': argument, 'provides_evidence': ?providesEvidence, 'brief_id': ?briefId});
  Future<dynamic> proactiveScan() => _c.post('/oracle/proactive/scan', {});
  Future<dynamic> proactiveInsights({String status = 'open'}) => _c.get('/oracle/proactive/insights?status=$status');
  Future<dynamic> proactiveDismiss(String iid) => _c.post('/oracle/proactive/insights/$iid/dismiss', {});
  Future<dynamic> proactiveDiscuss(String iid) => _c.post('/oracle/proactive/insights/$iid/discuss', {});
  Future<dynamic> modelsStatus() => _c.get('/oracle/models/status');
  // --- ORACLE ONE: Proactive Scheduler & Event-Driven Intelligence ---
  Future<dynamic> schedulerJobs() => _c.get('/oracle/scheduler/jobs');
  Future<dynamic> schedulerHealth() => _c.get('/oracle/scheduler/health');
  Future<dynamic> schedulerTick() => _c.post('/oracle/scheduler/tick', {});
  Future<dynamic> schedulerRun(String jobType) => _c.post('/oracle/scheduler/jobs/$jobType/run', {});
  Future<dynamic> schedulerRuns({String? jobType}) =>
      _c.get('/oracle/scheduler/runs${jobType != null ? '?job_type=$jobType' : ''}');
  Future<dynamic> schedulerEnable(String jobType, bool enabled) =>
      _c.post('/oracle/scheduler/jobs/$jobType/enable', {'enabled': enabled});
  Future<dynamic> schedulerResetCircuit(String jobType) =>
      _c.post('/oracle/scheduler/jobs/$jobType/reset-circuit', {});
  Future<dynamic> oracleEvents({String? state}) =>
      _c.get('/oracle/events${state != null ? '?state=$state' : ''}');
  Future<dynamic> notifSettings() => _c.get('/oracle/notifications/settings');
  Future<dynamic> notifSettingsUpdate(Map<String, dynamic> body) =>
      _c.post('/oracle/notifications/settings', body);
  Future<dynamic> notifDeliver() => _c.post('/oracle/notifications/deliver', {});
  Future<dynamic> notifDigest() => _c.get('/oracle/notifications/digest');
  Future<dynamic> oppAct(String id, String action) => _c.post('/opportunities/$id/act', {'action': action});
  Future<dynamic> scan() => _c.post('/opportunities/scan', {});
  Future<dynamic> contentIntelligence() => _c.get('/content-intelligence');
  // --- Phase 10: diagnostics / health / incidents ---
  Future<dynamic> diagnostics() => _c.get('/diagnostics', retries: 0);
  Future<dynamic> healthFull() => _c.get('/health/full', retries: 0);
  Future<dynamic> incidents({String? status}) => _c.get('/incidents${status != null ? '?status=$status' : ''}');
  // --- Phase 11: AI Action Engine ---
  Future<dynamic> actions({String? status, String? source, String? priority}) {
    final q = [
      if (status != null) 'status=$status',
      if (source != null) 'source=$source',
      if (priority != null) 'priority=$priority',
    ].join('&');
    return _c.get('/actions${q.isNotEmpty ? '?$q' : ''}');
  }
  Future<dynamic> actionDiscover() => _c.post('/actions/discover', {});
  Future<dynamic> actionGet(String id) => _c.get('/actions/$id');
  Future<dynamic> actionOp(String id, String op) => _c.post('/actions/$id/$op', {});
  // --- Phase 12: Project Oracle ---
  Future<dynamic> oracleOverview() => _c.get('/oracle/overview');
  Future<dynamic> oracleRun() => _c.post('/oracle/intelligence/run', {});
  Future<dynamic> oracleBrief() => _c.get('/oracle/brief');
  Future<dynamic> oracleChanges() => _c.get('/oracle/changes');
  Future<dynamic> oracleMemory({String? type}) => _c.get('/oracle/memory${type != null ? '?type=$type' : ''}');
  // --- Phase 12.1: Radar / Simulator / Missions / Priorities / Learning ---
  Future<dynamic> oracleRadar() => _c.get('/oracle/radar');
  Future<dynamic> oracleRadarRefresh() => _c.post('/oracle/radar/refresh', {});
  Future<dynamic> oracleSimulator(Map<String, dynamic> vars) => _c.post('/oracle/simulator', vars);
  Future<dynamic> oracleMissions({String? status}) => _c.get('/oracle/missions${status != null ? '?status=$status' : ''}');
  Future<dynamic> oracleMissionPropose() => _c.post('/oracle/missions/propose', {});
  Future<dynamic> oracleMission(String id) => _c.get('/oracle/missions/$id');
  Future<dynamic> oracleMissionTransition(String id, String to) => _c.post('/oracle/missions/$id/transition', {'to': to});
  Future<dynamic> oracleMissionTaskComplete(String mid, String taskId) => _c.post('/oracle/missions/$mid/tasks/$taskId/complete', {});
  Future<dynamic> oraclePriorities() => _c.get('/oracle/priorities');
  Future<dynamic> oracleCalibration() => _c.get('/oracle/learning/calibration');
  // --- Phase 13: Cognitive Engine ---
  Future<dynamic> cognitiveAnalyze(String problem, {String? tier}) =>
      _c.post('/oracle/cognitive/analyze', {'problem': problem, 'tier': tier});
  Future<dynamic> cognitiveDecisions() => _c.get('/oracle/cognitive/decisions');
  Future<dynamic> cognitiveDecision(String id) => _c.get('/oracle/cognitive/decisions/$id');
  Future<dynamic> cognitiveMetrics() => _c.get('/oracle/cognitive/metrics');
  // --- Phase 14: Self-Model (Capability Registry) ---
  Future<dynamic> selfModel() => _c.get('/oracle/self-model');
  Future<dynamic> capabilities() => _c.get('/oracle/capabilities');
  Future<dynamic> capability(String id) => _c.get('/oracle/capabilities/$id');
  Future<dynamic> selfModelEvaluate() => _c.post('/oracle/self-model/evaluate', {});
  Future<dynamic> selfModelWeaknesses() => _c.get('/oracle/self-model/weaknesses');
  // --- Phase 17: Autonomy Manager ---
  Future<dynamic> autonomyOverview() => _c.get('/oracle/autonomy/overview');
  Future<dynamic> autonomyPermissions() => _c.get('/oracle/autonomy/permissions');
  Future<dynamic> autonomyAudit() => _c.get('/oracle/autonomy/audit');
  Future<dynamic> autonomySettingsUpdate(Map<String, dynamic> body) => _c.put('/oracle/autonomy/settings', body);
  Future<dynamic> autonomyPermissionUpdate(String id, Map<String, dynamic> body) => _c.put('/oracle/autonomy/permissions/$id', body);
  Future<dynamic> autonomyEmergencyStop() => _c.post('/oracle/autonomy/emergency-stop', {});
  Future<dynamic> autonomyResume() => _c.post('/oracle/autonomy/resume', {});
  Future<dynamic> autonomyPause() => _c.post('/oracle/autonomy/pause', {});
  // --- Phase 15: Experience Engine ---
  Future<dynamic> experienceOverview() => _c.get('/oracle/experience/overview');
  Future<dynamic> experienceEpisodes({int limit = 100}) => _c.get('/oracle/experience/episodes?limit=$limit');
  Future<dynamic> experienceLessons({String? status}) => _c.get('/oracle/experience/lessons${status != null ? '?status=$status' : ''}');
  Future<dynamic> experienceAnalytics() => _c.get('/oracle/experience/analytics');
  Future<dynamic> experienceExtract() => _c.post('/oracle/experience/extract', {});
  Future<dynamic> experienceValidate(String id) => _c.post('/oracle/experience/lessons/$id/validate', {});
  // --- Phase 16: Behavioral Learning ---
  Future<dynamic> behavioralOverview() => _c.get('/oracle/behavioral/overview');
  Future<dynamic> behavioralStrategies() => _c.get('/oracle/behavioral/strategies');
  Future<dynamic> behavioralDecisions() => _c.get('/oracle/behavioral/decisions');
  Future<dynamic> behavioralDecision(String id) => _c.get('/oracle/behavioral/decisions/$id');
  Future<dynamic> behavioralPerformance({String? category}) => _c.get('/oracle/behavioral/performance${category != null ? '?category=$category' : ''}');
  Future<dynamic> behavioralAdaptations() => _c.get('/oracle/behavioral/adaptations');
  Future<dynamic> behavioralAnalytics() => _c.get('/oracle/behavioral/analytics');
  Future<dynamic> behavioralSelect(String problem, {String budget = 'medium'}) =>
      _c.post('/oracle/behavioral/select', {'problem': problem, 'resource_budget': budget});
  Future<dynamic> behavioralSync() => _c.post('/oracle/behavioral/outcomes/sync', {});
  Future<dynamic> behavioralAdapt() => _c.post('/oracle/behavioral/adapt', {});
  // --- Phase 18: Weakness & Opportunity ---
  Future<dynamic> weaknessOverview() => _c.get('/oracle/weakness/overview');
  Future<dynamic> weaknessScan() => _c.post('/oracle/weakness/scan', {});
  Future<dynamic> weaknessList({String? category}) => _c.get('/oracle/weakness/list${category != null ? '?category=$category' : ''}');
  Future<dynamic> weakness(String id) => _c.get('/oracle/weakness/$id');
  Future<dynamic> weaknessStatus(String id, String status) => _c.post('/oracle/weakness/$id/status', {'status': status});
  Future<dynamic> opportunityList({String? status}) => _c.get('/oracle/opportunity/list${status != null ? '?status=$status' : ''}');
  Future<dynamic> opportunity(String id) => _c.get('/oracle/opportunity/$id');
  Future<dynamic> opportunityStatus(String id, String status) => _c.post('/oracle/opportunity/$id/status', {'status': status});
  Future<dynamic> opportunityInvestigate(String id) => _c.post('/oracle/opportunity/$id/investigate', {});

  // Phase 19 — Improvement Lab
  Future<dynamic> labOverview() => _c.get('/oracle/lab/overview');
  Future<dynamic> labAcceptedOpportunities() => _c.get('/oracle/lab/accepted-opportunities');
  Future<dynamic> labSessions({String? status}) => _c.get('/oracle/lab/sessions${status != null ? '?status=$status' : ''}');
  Future<dynamic> labCreateSession(String opportunityId) => _c.post('/oracle/lab/sessions', {'opportunity_id': opportunityId});
  Future<dynamic> labSession(String id) => _c.get('/oracle/lab/sessions/$id');
  Future<dynamic> labEvents(String id) => _c.get('/oracle/lab/sessions/$id/events');
  Future<dynamic> labAnalyze(String id) => _c.post('/oracle/lab/sessions/$id/analyze', {});
  Future<dynamic> labPlan(String id) => _c.post('/oracle/lab/sessions/$id/plan', {});
  Future<dynamic> labGenerate(String id) => _c.post('/oracle/lab/sessions/$id/generate', {});
  Future<dynamic> labStaticReview(String id) => _c.post('/oracle/lab/sessions/$id/static-review', {});
  Future<dynamic> labFileDiff(String sid, String fid) => _c.get('/oracle/lab/sessions/$sid/files/$fid/diff');
  Future<dynamic> labAccept(String id) => _c.post('/oracle/lab/sessions/$id/accept', {});
  Future<dynamic> labReject(String id) => _c.post('/oracle/lab/sessions/$id/reject', {});
  Future<dynamic> labCancel(String id) => _c.post('/oracle/lab/sessions/$id/cancel', {});

  // Phase 20 — Validation & Benchmark
  Future<dynamic> validationOverview() => _c.get('/oracle/validation/overview');
  Future<dynamic> validationSandbox() => _c.get('/oracle/validation/sandbox-assessment');
  Future<dynamic> validationRuns({String? status, String? sessionId}) => _c.get(
      '/oracle/validation/runs${status != null ? '?status=$status' : sessionId != null ? '?session_id=$sessionId' : ''}');
  Future<dynamic> validationCreate(String sessionId) => _c.post('/oracle/validation/runs', {'session_id': sessionId});
  Future<dynamic> validationGet(String vid) => _c.get('/oracle/validation/runs/$vid');
  Future<dynamic> validationRun(String vid) => _c.post('/oracle/validation/runs/$vid/run', {});
  Future<dynamic> validationEvents(String vid) => _c.get('/oracle/validation/runs/$vid/events');
  Future<dynamic> validationCancel(String vid) => _c.post('/oracle/validation/runs/$vid/cancel', {});
  Future<dynamic> validationWaive(String vid, String fid) => _c.post('/oracle/validation/runs/$vid/findings/$fid/waive', {});

  // Phase 21 — Evolution Controller
  Future<dynamic> evolutionOverview() => _c.get('/oracle/evolution/overview');
  Future<dynamic> evolutionCycles({String? status}) => _c.get('/oracle/evolution/cycles${status != null ? '?status=$status' : ''}');
  Future<dynamic> evolutionCreate(String opportunityId, {String? sessionId}) {
    final body = <String, dynamic>{'opportunity_id': opportunityId};
    if (sessionId != null) body['improvement_session_id'] = sessionId;
    return _c.post('/oracle/evolution/cycles', body);
  }
  Future<dynamic> evolutionCycle(String cid) => _c.get('/oracle/evolution/cycles/$cid');
  Future<dynamic> evolutionStep(String cid) => _c.post('/oracle/evolution/cycles/$cid/step', {});
  Future<dynamic> evolutionNextAction(String cid) => _c.get('/oracle/evolution/cycles/$cid/next-action');
  Future<dynamic> evolutionTransitions(String cid) => _c.get('/oracle/evolution/cycles/$cid/transitions');
  Future<dynamic> evolutionBlockers(String cid) => _c.get('/oracle/evolution/cycles/$cid/blockers');
  Future<dynamic> evolutionApprovals(String cid) => _c.get('/oracle/evolution/cycles/$cid/approvals');
  Future<dynamic> evolutionAcceptOpportunity(String cid) => _c.post('/oracle/evolution/cycles/$cid/accept-opportunity', {});
  Future<dynamic> evolutionApprove(String cid, String decisionType, String payloadHash, {String reason = ''}) =>
      _c.post('/oracle/evolution/cycles/$cid/approve', {'decision_type': decisionType, 'payload_hash': payloadHash, 'reason': reason});
  Future<dynamic> evolutionReject(String cid, {String reason = ''}) => _c.post('/oracle/evolution/cycles/$cid/reject', {'reason': reason});
  Future<dynamic> evolutionDefer(String cid, {String reason = ''}) => _c.post('/oracle/evolution/cycles/$cid/defer', {'reason': reason});
  Future<dynamic> evolutionPause(String cid) => _c.post('/oracle/evolution/cycles/$cid/pause', {});
  Future<dynamic> evolutionResume(String cid) => _c.post('/oracle/evolution/cycles/$cid/resume', {});
  Future<dynamic> evolutionCancel(String cid) => _c.post('/oracle/evolution/cycles/$cid/cancel', {});
  Future<dynamic> evolutionReleaseCandidate(String cid) => _c.post('/oracle/evolution/cycles/$cid/release-candidate', {});

  // Phase 22 — Version / Release / Rollback
  Future<dynamic> versionsOverview() => _c.get('/oracle/versions/overview');
  Future<dynamic> versionsList() => _c.get('/oracle/versions');
  Future<dynamic> releasesOverview() => _c.get('/oracle/releases/overview');
  Future<dynamic> releaseCandidates({String? status}) => _c.get('/oracle/releases/candidates${status != null ? '?status=$status' : ''}');
  Future<dynamic> releaseCandidate(String cid) => _c.get('/oracle/releases/candidates/$cid');
  Future<dynamic> releasePrepare(String cycleId, {String releaseType = 'patch'}) =>
      _c.post('/oracle/releases/candidates', {'cycle_id': cycleId, 'release_type': releaseType});
  Future<dynamic> releaseVerify(String cid) => _c.get('/oracle/releases/candidates/$cid/verify');
  Future<dynamic> releaseChangelog(String cid) => _c.get('/oracle/releases/candidates/$cid/changelog');
  Future<dynamic> releaseApprove(String cid, String payloadHash, String manifestHash, {String reason = ''}) =>
      _c.post('/oracle/releases/candidates/$cid/approve', {'payload_hash': payloadHash, 'manifest_hash': manifestHash, 'reason': reason});
  Future<dynamic> releaseReject(String cid, {String reason = ''}) => _c.post('/oracle/releases/candidates/$cid/reject', {'reason': reason});
  Future<dynamic> releaseExecute(String cid) => _c.post('/oracle/releases/candidates/$cid/execute', {});
  Future<dynamic> releaseHistory() => _c.get('/oracle/releases/history');
  Future<dynamic> releaseHealth() => _c.get('/oracle/releases/health');
  Future<dynamic> releaseBackups() => _c.get('/oracle/releases/backups');
  Future<dynamic> releaseBackupCreate({String note = 'manual'}) => _c.post('/oracle/releases/backups', {'note': note});
  Future<dynamic> releaseBackupVerify(String bid) => _c.get('/oracle/releases/backups/$bid/verify');
  Future<dynamic> rollbackOverview() => _c.get('/oracle/rollback/overview');
  Future<dynamic> rollbackPlan(String backupId) => _c.get('/oracle/rollback/plan?backup_id=$backupId');
  Future<dynamic> rollbackVerifyIsolated(String backupId) => _c.post('/oracle/rollback/verify-isolated', {'backup_id': backupId});
  Future<dynamic> rollbackHistory() => _c.get('/oracle/rollback/history');
  Future<dynamic> experimentImplement(String id, String? date) =>
      _c.post('/experiment-lab/$id/implement', {'implemented_date': date});
  Future<dynamic> experimentAction(String id, String action) => _c.post('/experiment-lab/$id/$action', {});
  // Phase 29 Stage 6 — Experimentation Intelligence
  Future<dynamic> experimentsList({String? status}) =>
      _c.get('/oracle/experiments${status != null ? '?status=$status' : ''}');
  Future<dynamic> experimentGet(String id) => _c.get('/oracle/experiments/$id');
  Future<dynamic> experimentHistory(String id) => _c.get('/oracle/experiments/$id/history');
  Future<dynamic> experimentEvaluate(String id) => _c.post('/oracle/experiments/$id/evaluate', {});
}

/// Basit çevrimdışı önbellek: son başarılı yanıtları (dashboard vb.) tutar.
/// Eski veriyi yeni gibi göstermez — tüketici "son güncelleme" zamanını gösterir.
class Cache {
  static final Map<String, (dynamic, DateTime)> _store = {};
  static void put(String key, dynamic data) => _store[key] = (data, DateTime.now());
  static (dynamic, DateTime)? get(String key) => _store[key];
  static void clear() => _store.clear();
}

/// Güvenli bağlantı / cihaz eşleştirme (Phase 9). Tek eşleştirme iki servis için geçerli.
class NetApi {
  ApiClient _seo() => ApiClient(appConfig.seoBase, timeout: const Duration(seconds: 6));
  ApiClient _lacc() => ApiClient(appConfig.laccBase, timeout: const Duration(seconds: 6));

  Future<dynamic> seoStatus() => _seo().get('/net/status', retries: 0);
  Future<dynamic> laccStatus() => _lacc().get('/net/status', retries: 0);

  /// SEO servisine kodla eşleş; dönen token her iki serviste geçerli (paylaşımlı depo).
  Future<dynamic> pair(String code, String deviceName) =>
      _seo().post('/net/pair', {'code': code, 'device_name': deviceName});

  Future<dynamic> devices() => _seo().get('/net/devices');
  Future<dynamic> revoke(String id) => _seo().post('/net/devices/$id/revoke', {});

  /// Self-healing: ağ değişimi/kopma sonrası sınırlı backoff ile yeniden bağlanmayı dener.
  /// Eşzamanlı reconnect döngüsü engellenir; sonsuz retry yok; mutasyon yapılmaz.
  Future<void> reconnect({int maxAttempts = 3}) async {
    if (appConfig.reconnecting) return;
    appConfig.reconnecting = true;
    try {
      for (var i = 0; i < maxAttempts; i++) {
        await testAll();
        if (appConfig.seoStatus == ConnStatus.connected || appConfig.laccStatus == ConnStatus.connected) break;
        if (appConfig.seoStatus == ConnStatus.unauthorized) break; // auth sorunu — retry çözmez
        await Future.delayed(Duration(milliseconds: 600 * (i + 1))); // bounded backoff
      }
    } finally {
      appConfig.reconnecting = false;
      appConfig.touch();
    }
  }

  /// Her iki servisi test et; durum + gecikme ölç ve AppConfig'e yaz.
  Future<void> testAll() async {
    appConfig.setStatus(seo: ConnStatus.connecting, lacc: ConnStatus.connecting);
    final seo = await _seo().ping('/health');
    final lacc = await _lacc().ping('/health');
    final anyOk = seo.status == ConnStatus.connected || lacc.status == ConnStatus.connected;
    appConfig.setStatus(
      seo: seo.status, lacc: lacc.status,
      seoMs: seo.latencyMs, laccMs: lacc.latencyMs,
      connectedNow: anyOk,
      error: anyOk ? null : 'Her iki servise de ulaşılamadı.',
    );
  }
}

final laccApi = LaccApi();
final seoApi = SeoApi();
final netApi = NetApi();
