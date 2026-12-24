// Mechanical enforcement and deterministic projection for National Dispatch Bus
// precomputed daily and monthly features. Bound strictly to one gateway session.
import {
  admitDailyPeriodClaim,
  admitMonthlyTool,
  allowIntegralEnergyClaim,
  dailyExtremaMode,
  evaluateMonthlyClaim,
  featureFailureAction,
} from './national-features-policy-generated.mjs';

const BJ_OFFSET_MS = 8 * 60 * 60 * 1000;
const MONTH_RE = /^\d{4}-(0[1-9]|1[0-2])$/;

const FEATURE_QUERY_TOOLS = new Set([
  'prepare_national_query',
  'read_national_result',
  'query_national_month_features',
]);

const MINUTE_OR_MEASUREMENT_TOOLS = new Set([
  'prepare_national_query',
  'read_national_result',
  'query_national_month_features',
  'query_national_measurement_data',
  'get_national_measurement_data',
  'read_national_measurement_data',
  'query_measurement_data',
]);

const OBJECT_TYPE_MAP = new Map([
  ['电网', 'grid'],
  ['grid', 'grid'],
  ['control_area', 'grid'],
  ['电厂', 'plant'],
  ['plant', 'plant'],
  ['power_plant', 'plant'],
  ['断面', 'section'],
  ['section', 'section'],
  ['transmission_section', 'section'],
  ['交流线路', 'ac_line'],
  ['线路', 'ac_line'],
  ['ac_line', 'ac_line'],
  ['line', 'ac_line'],
  ['发电机', 'generator'],
  ['generator', 'generator'],
  ['变压器绕组', 'transformer_winding'],
  ['transformer_winding', 'transformer_winding'],
  ['母线', 'bus'],
  ['bus', 'bus'],
  ['变电站', 'substation'],
  ['substation', 'substation'],
]);

const gatewayFeatureStates = new WeakMap();

export function logicalGatewayToolName(catalog, name) {
  if (typeof name !== 'string' || !name) return '';
  const declared = catalog?.tools?.[name]?.name;
  if (typeof declared === 'string' && declared) return declared;
  return name.startsWith('data_gateway_') ? name.slice('data_gateway_'.length) : name;
}

export function catalogHasMonthlyFeatureTool(catalog) {
  const tools = catalog?.tools;
  if (!tools || typeof tools !== 'object') return false;
  return Object.entries(tools).some(
    ([key, spec]) =>
      key === 'data_gateway_query_national_month_features' ||
      key === 'query_national_month_features' ||
      spec?.name === 'query_national_month_features',
  );
}

export function normalizeFeatureObjectType(raw) {
  if (typeof raw !== 'string') return 'other';
  const trimmed = raw.trim();
  return OBJECT_TYPE_MAP.get(trimmed) ?? OBJECT_TYPE_MAP.get(trimmed.toLowerCase()) ?? 'other';
}

export function formatBeijingMs(value) {
  const numeric = typeof value === 'number' ? value : typeof value === 'string' && /^\d{11,16}$/.test(value.trim()) ? Number(value.trim()) : NaN;
  if (!Number.isFinite(numeric)) return null;
  const isoUtc = new Date(numeric + BJ_OFFSET_MS).toISOString();
  const base = isoUtc.slice(0, 19);
  return {
    epoch_ms: numeric,
    beijing_iso: `${base}+08:00`,
    beijing_display: `${base.slice(0, 10)} ${base.slice(11, 16)} (北京时间)`,
  };
}

export function currentBeijingYearMonth(nowMs = Date.now()) {
  const isoUtc = new Date(nowMs + BJ_OFFSET_MS).toISOString();
  return isoUtc.slice(0, 7);
}

function sessionScopeKey(gateway) {
  return JSON.stringify([
    gateway?.grant ?? null,
    gateway?.catalog?.revision ?? null,
    gateway?.catalog?.instance?.instance_id ?? null,
  ]);
}

export function getNationalFeatureState(gateway) {
  const scopeKey = sessionScopeKey(gateway);
  const existing = gatewayFeatureStates.get(gateway);
  if (existing && existing.scopeKey === scopeKey) return existing;
  const fresh = {
    scopeKey,
    batchStopped: null,
    emptyWindows: [],
    pendingChoices: [],
    dailyFeatureRefs: new Map(),
    nonLineObjects: new Set(),
  };
  gatewayFeatureStates.set(gateway, fresh);
  return fresh;
}

function extractCodes(source) {
  const codes = [];
  if (!source || typeof source !== 'object') return codes;
  const push = val => {
    if (typeof val === 'string' && val.trim()) codes.push(val.trim());
  };
  push(source.error?.code);
  push(source.error_code);
  push(source.data?.error_code);
  push(source.data?.error?.code);
  push(source.data?.reason);
  if (Array.isArray(source.gaps)) {
    for (const gap of source.gaps) {
      push(gap?.reason);
      push(gap?.code);
    }
  }
  const df = source.data?.daily_features ?? source.data?.result?.daily_features;
  if (Array.isArray(df?.issues)) {
    for (const issue of df.issues) {
      push(issue?.code);
      push(issue?.reason);
      if (typeof issue === 'string') push(issue);
    }
  }
  if (Array.isArray(source.data?.issues)) {
    for (const issue of source.data.issues) {
      push(issue?.code);
      push(issue?.reason);
      if (typeof issue === 'string') push(issue);
    }
  }
  return codes;
}

export function classifyFeatureFailure(source, transportCode = null) {
  const allCodes = [...extractCodes(source)];
  if (typeof transportCode === 'string' && transportCode.trim()) allCodes.push(transportCode.trim());
  for (const raw of allCodes) {
    const code = raw.toLowerCase();
    if (code === 'source_feature_proxy_error') return { kind: 'proxy_error', code: raw };
    if (code === 'source_feature_service_error') return { kind: 'service_error', code: raw };
    if (code === 'source_feature_invalid_response') return { kind: 'invalid_response', code: raw };
    if (code.includes('rate_limit') || code.includes('too_many_requests') || code === '429' || code.includes('throttl')) {
      return { kind: 'rate_limit', code: raw };
    }
    if (code.includes('timeout')) return { kind: 'timeout', code: raw };
  }
  for (const raw of allCodes) {
    if (raw.toLowerCase() === 'feature_window_empty') {
      return { kind: 'feature_window_empty', code: raw };
    }
  }
  return { kind: 'none', code: null };
}

function isFeatureOrMeasurementTool(logicalName) {
  return (
    FEATURE_QUERY_TOOLS.has(logicalName) ||
    MINUTE_OR_MEASUREMENT_TOOLS.has(logicalName) ||
    logicalName.includes('feature') ||
    logicalName.includes('measurement')
  );
}

function isMinuteFallbackCall(logicalName, args) {
  if (logicalName === 'query_national_measurement_data' || logicalName === 'get_national_measurement_data' || logicalName === 'read_national_measurement_data' || logicalName === 'query_measurement_data') {
    return true;
  }
  if (logicalName === 'prepare_national_query' && args && typeof args === 'object') {
    const mode = String(args.query_type ?? args.intent ?? args.mode ?? args.resolution ?? '').toLowerCase();
    if (mode.includes('minute') || mode.includes('timeseries') || mode.includes('curve') || mode.includes('raw')) {
      return true;
    }
  }
  return false;
}

function argsMatchEmptyWindow(args, entry) {
  if (!args || typeof args !== 'object') return false;
  const objId = args.object_id ?? args.object_ref ?? args.device_id;
  const objName = args.object_name;
  const dsId = args.data_source_id;
  const metricId = args.metric_id ?? args.measurement_id;
  const objMatch =
    (entry.objectId && objId != null && String(objId) === String(entry.objectId)) ||
    (entry.objectName && objName != null && String(objName) === String(entry.objectName));
  if (!objMatch) return false;
  if (entry.metricId && metricId != null && String(metricId) !== String(entry.metricId)) return false;
  if (entry.dataSourceId && dsId != null && String(dsId) !== String(entry.dataSourceId)) return false;
  return true;
}

export function checkNationalFeatureCall(gateway, name, args, { nowMs } = {}) {
  const state = getNationalFeatureState(gateway);
  const logicalName = logicalGatewayToolName(gateway?.catalog, name);

  if (state.batchStopped && isFeatureOrMeasurementTool(logicalName)) {
    const stop = state.batchStopped;
    throw new Error(
      `National feature batch stopped after ${stop.code}` +
        (stop.requestId ? ` (request_id=${stop.requestId})` : '') +
        '. Do not retry, switch data_source_id, probe concurrently, or fall back to minute scans in this batch.',
    );
  }

  if (state.emptyWindows.length && isMinuteFallbackCall(logicalName, args)) {
    const hit = state.emptyWindows.find(entry => argsMatchEmptyWindow(args, entry));
    if (hit) {
      throw new Error(
        `Minute-level fallback blocked after feature_window_empty (observation_ref=${hit.ref ?? 'recorded'}). ` +
          'Preserve the empty window object, data_source_id, date, and metric; do not zero-fill or scan minute curves.',
      );
    }
  }

  if (logicalName === 'discover_national_bus' && args && typeof args === 'object') {
    if (args.business_scope !== undefined && args.business_scope !== null && args.business_scope !== '') {
      const objType = normalizeFeatureObjectType(args.object_type);
      if (objType !== 'grid' && objType !== 'other') {
        throw new Error(
          'business_scope is only allowed when object_type is 电网. Omit business_scope for non-grid objects.',
        );
      }
    }
  }

  if (logicalName === 'query_national_month_features') {
    const hasMonth = catalogHasMonthlyFeatureTool(gateway?.catalog);
    if (!admitMonthlyTool(hasMonth)) {
      throw new Error(
        'query_national_month_features is not published in the active session gateway catalog.',
      );
    }
    if (args && typeof args === 'object') {
      if (Object.hasOwn(args, 'interval') || Object.hasOwn(args, 'timeSpace')) {
        throw new Error(
          'query_national_month_features forbids interval and timeSpace parameters; remove them and retry with exact contract fields only.',
        );
      }
      if (typeof args.month === 'string') {
        const month = args.month.trim();
        if (!MONTH_RE.test(month)) {
          throw new Error('query_national_month_features requires month in YYYY-MM format.');
        }
        const currentBjMonth = currentBeijingYearMonth(nowMs);
        if (month >= currentBjMonth) {
          throw new Error(
            `query_national_month_features requires a completed Beijing calendar month (< ${currentBjMonth}), got ${month}.`,
          );
        }
      }
      if (args.station_id !== undefined && args.station_id !== null) {
        if (typeof args.station_id !== 'string' || !args.station_id.trim()) {
          throw new Error('station_id must be a non-empty Atlas-verified station identifier for AC lines only.');
        }
        if (args.object_id != null && state.nonLineObjects.has(String(args.object_id))) {
          throw new Error('Omit station_id for non-AC-line objects in query_national_month_features.');
        }
      }
    }
  }
}

export function checkNationalFeatureBatch(gateway, calls) {
  if (!Array.isArray(calls) || !calls.length) return;
  const state = getNationalFeatureState(gateway);
  const logicalNames = calls.map(call => logicalGatewayToolName(gateway?.catalog, call?.name));
  if (state.batchStopped && logicalNames.some(isFeatureOrMeasurementTool)) {
    throw new Error(
      `Batch preflight rejected; no calls executed; national feature batch stopped after ${state.batchStopped.code}.`,
    );
  }
  if (calls.length > 1 && logicalNames.some(n => FEATURE_QUERY_TOOLS.has(n))) {
    throw new Error(
      'Batch preflight rejected; no calls executed; precomputed feature queries must execute serially one step at a time without concurrent probing.',
    );
  }
  for (const call of calls) {
    checkNationalFeatureCall(gateway, call?.name, call?.arguments);
  }
}

export function recordNationalFeatureFailure(gateway, name, args, { source, errorCode, requestId, ref } = {}) {
  const logicalName = logicalGatewayToolName(gateway?.catalog, name);
  const { kind, code } = classifyFeatureFailure(source, errorCode);
  if (kind === 'none') return null;
  const action = featureFailureAction(kind);
  const state = getNationalFeatureState(gateway);
  const correlationId =
    requestId ??
    source?.provenance?.request_id ??
    source?.provenance?.correlation_id ??
    source?.error?.request_id ??
    null;

  if (action === 'stop_batch_immediately') {
    if (isFeatureOrMeasurementTool(logicalName) || code?.startsWith('source_feature_')) {
      state.batchStopped = {
        kind,
        code: code ?? errorCode ?? kind,
        requestId: correlationId,
        tool: logicalName,
        ref: ref ?? null,
      };
    }
    return {
      failure_kind: kind,
      error_code: code ?? errorCode ?? kind,
      request_id: correlationId,
      policy_action: action,
      batch_stopped: true,
      stop_rule:
        '预计算特征源端或传输异常，已立即熔断当前批次。保留错误类型与关联编号，禁止自动重试、切换数据源、并发试探或回退分钟扫描。',
    };
  }

  if (action === 'preserve_empty_no_minute_fallback') {
    const df = source?.data?.daily_features ?? source?.data?.result?.daily_features ?? source?.data ?? {};
    const entry = {
      objectId: df.object_id ?? args?.object_id ?? null,
      objectName: df.object_name ?? args?.object_name ?? null,
      dataSourceId: df.data_source_id ?? args?.data_source_id ?? null,
      metricId: df.metric_id ?? args?.metric_id ?? null,
      startTime: args?.start_time ?? df.start_time ?? null,
      endTime: args?.end_time ?? df.end_time ?? null,
      ref: ref ?? null,
    };
    const dup = state.emptyWindows.some(
      item =>
        item.ref === entry.ref &&
        item.objectId === entry.objectId &&
        item.metricId === entry.metricId &&
        item.dataSourceId === entry.dataSourceId,
    );
    if (!dup) state.emptyWindows.push(entry);
    if (state.emptyWindows.length > 32) state.emptyWindows.shift();
    return {
      failure_kind: kind,
      error_code: code ?? 'feature_window_empty',
      request_id: correlationId,
      policy_action: action,
      batch_stopped: false,
      empty_window: entry,
      stop_rule:
        '返回 feature_window_empty。保留对象、数据源、日期与指标原样报告，禁止补零、禁止宣称设备无量测，禁止触发分钟级遍历回退。',
    };
  }
  return null;
}

function projectDailyExtrema(df, objectType) {
  const rawSem = df?.extrema_semantics;
  const sem =
    rawSem === 'source_reported_only'
      ? 'source_reported_only'
      : objectType === 'grid' && !rawSem
        ? 'verified_top_level'
        : rawSem === 'verified_top_level'
          ? 'verified_top_level'
          : 'unknown';
  const mode = dailyExtremaMode(objectType, sem);
  const days = Array.isArray(df?.days) ? df.days : Array.isArray(df?.rows) ? df.rows : [];
  const isSingleDay = days.length === 1;
  const integralAllowed = allowIntegralEnergyClaim(objectType, isSingleDay);

  const formatted = {
    object_type: objectType,
    extrema_mode: mode,
    extrema_label: mode === 'top_level_verified' ? '已核实调度负荷峰谷' : '源报最大值/最小值',
    is_single_day: isSingleDay,
    single_day_integral_allowed: integralAllowed,
    multi_day_naive_average_forbidden: days.length > 1,
    line_ends_independent: objectType === 'ac_line',
    energy_claim_allowed: objectType !== 'bus',
    underlying_minutes_not_guaranteed: true,
  };

  const peakTimestamps = [];
  const valleyTimestamps = [];

  if (mode === 'top_level_verified') {
    const maxTimes = (Array.isArray(df?.maximum_times) ? df.maximum_times : df?.maximum_time != null ? [df.maximum_time] : [])
      .map(formatBeijingMs)
      .filter(Boolean);
    const minTimes = (Array.isArray(df?.minimum_times) ? df.minimum_times : df?.minimum_time != null ? [df.minimum_time] : [])
      .map(formatBeijingMs)
      .filter(Boolean);
    formatted.top_level = {
      maximum: df?.maximum ?? null,
      maximum_times: maxTimes,
      minimum: df?.minimum ?? null,
      minimum_times: minTimes,
      ...(isSingleDay && df?.average !== undefined ? { average: df.average } : {}),
      ...(integralAllowed && df?.integral_power !== undefined
        ? { integral_power: df.integral_power, integral_power_note: '源报积分电量，禁止标作结算电量' }
        : {}),
    };
    peakTimestamps.push(...maxTimes.map(item => item.beijing_iso));
    valleyTimestamps.push(...minTimes.map(item => item.beijing_iso));
  } else {
    formatted.source_reported_days = days.slice(0, 31).map(day => {
      const se = day?.source_extrema ?? day;
      const maxTime = formatBeijingMs(se?.max_time ?? se?.maximum_time ?? se?.max_value_time);
      const minTime = formatBeijingMs(se?.min_time ?? se?.minimum_time ?? se?.min_value_time);
      if (maxTime) peakTimestamps.push(maxTime.beijing_iso);
      if (minTime) valleyTimestamps.push(minTime.beijing_iso);
      return {
        date: day?.date ?? day?.day ?? null,
        end_label: day?.end_label ?? day?.terminal ?? day?.station_name ?? undefined,
        source_reported_max: se?.max ?? se?.maximum ?? se?.max_value ?? null,
        source_reported_max_time: maxTime,
        source_reported_min: se?.min ?? se?.minimum ?? se?.min_value ?? null,
        source_reported_min_time: minTime,
        ...(isSingleDay && day?.average !== undefined ? { average: day.average } : {}),
        ...(integralAllowed && day?.integral_power !== undefined
          ? { integral_power: day.integral_power, integral_power_note: '源报积分电量，禁止标作结算电量' }
          : {}),
      };
    });
    formatted.extrema_warning =
      '非电网对象或 source_reported_only 语义：仅展示逐日源报最大值/最小值，未核实分钟序列前禁止推断双向带符号反向峰谷或过载。';
  }

  return { formatted, peakTimestamps, valleyTimestamps };
}

export function inspectNationalFeatureReceipt(gateway, name, args, source, ref) {
  if (!source || typeof source !== 'object') return null;
  const state = getNationalFeatureState(gateway);
  const logicalName = logicalGatewayToolName(gateway?.catalog, name);
  const data = source.data;
  const failure = recordNationalFeatureFailure(gateway, name, args, { source, ref });
  const projection = {};

  if (failure) {
    projection.failure = failure;
  }

  // 1. Track object type bindings from discovery receipts.
  if (logicalName === 'discover_national_bus' && data && typeof data === 'object') {
    const resolutions = Array.isArray(data.business_resolutions)
      ? data.business_resolutions
      : data.business_resolution
        ? [data.business_resolution]
        : [];
    const hasDailyReady = resolutions.some(r => r?.state === 'ready_for_daily_features');
    const hasMissing = resolutions.some(r => Array.isArray(r?.missing_inputs) && r.missing_inputs.length > 0);
    const hasChoicePoints = Array.isArray(data.choice_points) && data.choice_points.length > 0;
    for (const r of resolutions) {
      const objType = normalizeFeatureObjectType(r?.object?.object_type ?? args?.object_type);
      const objId = r?.object?.object_id ?? r?.object?.id;
      if (objId != null && objType !== 'ac_line' && objType !== 'other') {
        state.nonLineObjects.add(String(objId));
      }
    }
    if (hasDailyReady || hasChoicePoints || hasMissing) {
      projection.discovery = {
        ready_for_daily_features: hasDailyReady,
        disambiguation_required: hasMissing || hasChoicePoints,
        missing_inputs: resolutions.flatMap(r => (Array.isArray(r?.missing_inputs) ? r.missing_inputs : [])).slice(0, 16),
        choice_point_count: hasChoicePoints ? data.choice_points.length : 0,
        serial_execution_required: hasDailyReady,
        guidance: hasMissing || hasChoicePoints
          ? '存在未解决的 missing_inputs 或 choice_points：先按原口径消歧确认，禁止默认选择第一个候选。'
          : '已命中 ready_for_daily_features：优先复用同条件已读结果，否则按 next_actions 严格串行执行 prepare_national_query -> read_national_result。',
      };
      if (admitMonthlyTool(catalogHasMonthlyFeatureTool(gateway?.catalog))) {
        projection.discovery.monthly_tool_available = true;
      }
    }
  }

  // 2. Daily precomputed features result.
  const df = data?.daily_features ?? data?.result?.daily_features;
  if (df && typeof df === 'object') {
    const rawCoverage = typeof df.coverage === 'string' ? df.coverage : 'unknown';
    const coverage = ['complete', 'incomplete', 'incomplete_result'].includes(rawCoverage) ? rawCoverage : 'unknown';
    const periodAdmitted = admitDailyPeriodClaim(coverage);
    const objectType = normalizeFeatureObjectType(
      df.object_type ?? data?.object_type ?? data?.object?.object_type ?? args?.object_type,
    );
    const { formatted, peakTimestamps, valleyTimestamps } = projectDailyExtrema(df, objectType);
    const warnings = [
      ...(Array.isArray(df.warnings) ? df.warnings : []),
      ...(Array.isArray(data?.warnings) ? data.warnings : []),
      ...(Array.isArray(source.provenance?.warnings) ? source.provenance.warnings : []),
    ].slice(0, 16);
    const missingDays = Array.isArray(df.missing_days) ? df.missing_days.slice(0, 64) : [];
    const issues = Array.isArray(df.issues) ? df.issues.slice(0, 32) : [];

    projection.daily_features = {
      coverage,
      period_claim_admitted: periodAdmitted,
      coverage_notice:
        coverage === 'complete'
          ? '日特征覆盖完整（仍不代表底层分钟曲线必然完整）。'
          : coverage === 'incomplete_result'
            ? '结果读取未完成（incomplete_result），禁止给出完整周期结论。'
            : '日特征覆盖不完整，必须列出 missing_days 与 issues，禁止给出完整周期结论。',
      missing_days: missingDays,
      issues,
      warnings,
      ...formatted,
    };

    if (periodAdmitted && (peakTimestamps.length || valleyTimestamps.length)) {
      projection.sgai_case_linkage = {
        exact_peak_timestamps: [...new Set(peakTimestamps)].slice(0, 8),
        exact_valley_timestamps: [...new Set(valleyTimestamps)].slice(0, 8),
        policy:
          '如需联动 SGAI 历史算例，仅将已核实的精确峰谷时刻传入 list_national_grid_cases / get_national_grid_case；仅在 real_power_flow_ready=true 时调用 read_national_grid_case，展示 injection_verified 与 thermal_rating_verified，无精确匹配时只展示候选时刻与时间差，禁止静默替换或补齐演示参数。',
      };
    }
  }

  // 3. Monthly precomputed features result.
  if (logicalName === 'query_national_month_features' && data && typeof data === 'object') {
    const hasMonth = catalogHasMonthlyFeatureTool(gateway?.catalog);
    const rows = Array.isArray(data.rows) ? data.rows : [];
    const bucketDurationVerified = data.bucket_duration_verified === true;
    const monthCoverageVerified = data.month_coverage_verified === true;
    const bindingVerified =
      Boolean(data.binding && typeof data.binding === 'object') &&
      data.binding.verified !== false &&
      data.binding_verified !== false;
    const hasCompleteRows = rows.length > 0 && data.sparse !== true;
    const verdict = evaluateMonthlyClaim({
      catalogHasMonthTool: hasMonth,
      bindingVerified,
      bucketDurationVerified,
      monthCoverageVerified,
      hasCompleteRows,
    });
    projection.monthly_features = {
      verdict,
      timestamp_format: 'local_string_verbatim',
      ms_conversion_forbidden: true,
      binding: data.binding ?? null,
      method: data.method ?? null,
      timezone: data.timezone ?? null,
      row_count: rows.length,
      bucket_duration_verified: bucketDurationVerified,
      month_coverage_verified: monthCoverageVerified,
      full_month_claim_allowed: verdict === 'admit_full_month',
      ...(verdict === 'require_unverified_notice'
        ? { verification_notice: '统计周期或整月覆盖未核实' }
        : {}),
      ...(verdict === 'deny_unverified_or_sparse'
        ? { sparse_or_unbound_notice: '请求绑定未核实或记录稀疏，禁止宣称整月极值、均值或电量。' }
        : {}),
    };
  }

  return Object.keys(projection).length ? projection : null;
}
