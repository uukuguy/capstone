import assert from 'node:assert/strict';
import { mkdtempSync } from 'node:fs';
import { tmpdir } from 'node:os';
import { join } from 'node:path';
import test from 'node:test';

import {
  createDataGatewayTools,
  validateGatewayBatch,
} from '../src/capstone_agent/resources/general-data-gateway.mjs';
import {
  checkNationalFeatureCall,
  formatBeijingMs,
  inspectNationalFeatureReceipt,
} from '../src/capstone_agent/resources/national-features-adapter.mjs';

function makeGateway({
  grant = 'grant-a',
  revision = 'rev-1',
  instanceId = 'dky3-trial',
  includeMonthTool = false,
} = {}) {
  const tools = {
    data_gateway_discover_national_bus: {
      name: 'discover_national_bus',
      description: 'Discover national bus business resolution',
      inputSchema: { type: 'object', properties: {} },
      annotations: { readOnlyHint: true, idempotentHint: true, destructiveHint: false },
    },
    data_gateway_prepare_national_query: {
      name: 'prepare_national_query',
      description: 'Prepare national query',
      inputSchema: { type: 'object', properties: {} },
      annotations: { readOnlyHint: false, idempotentHint: false, destructiveHint: false },
    },
    data_gateway_read_national_result: {
      name: 'read_national_result',
      description: 'Read national query result',
      inputSchema: { type: 'object', properties: {} },
      annotations: { readOnlyHint: true, idempotentHint: true, destructiveHint: false },
    },
    data_gateway_query_national_measurement_data: {
      name: 'query_national_measurement_data',
      description: 'Query minute measurement data',
      inputSchema: { type: 'object', properties: {} },
      annotations: { readOnlyHint: true, idempotentHint: true, destructiveHint: false },
    },
  };
  if (includeMonthTool) {
    tools.data_gateway_query_national_month_features = {
      name: 'query_national_month_features',
      description: 'Query monthly precomputed features',
      inputSchema: { type: 'object', properties: {} },
      annotations: { readOnlyHint: true, idempotentHint: true, destructiveHint: false },
    };
  }
  const tool_hashes = Object.fromEntries(Object.keys(tools).map(k => [k, `hash-${k}`]));
  return {
    url: 'http://127.0.0.1:9999/gateway',
    grant,
    taskId: 'task-nf-1',
    catalog: {
      revision,
      instance: { instance_id: instanceId },
      tools,
      tool_hashes,
    },
  };
}

function makeConfig(gateway, cwd) {
  return {
    dataGateway: gateway,
    deadlineAt: Date.now() + 60_000,
    toolResultCwd: cwd,
    runtimeLimits: { tool_result_inline_chars: 24_000 },
  };
}

function mockFetchSequence(gateway, responses) {
  let idx = 0;
  return async (_url, init) => {
    const body = JSON.parse(init.body);
    const next = responses[idx++];
    assert.ok(next, `Unexpected fetch #${idx} for ${body.name}`);
    if (next.httpStatus && next.httpStatus >= 400) {
      return {
        ok: false,
        status: next.httpStatus,
        async json() {
          return next.body;
        },
      };
    }
    return {
      ok: true,
      status: 200,
      async json() {
        return {
          is_error: Boolean(next.isError),
          result_json: JSON.stringify(next.payload),
          observation: {
            kind: 'external_gateway_observation',
            task_id: gateway.taskId,
            tool_call_id: body.call_id,
            tool: body.name,
            catalog_revision: gateway.catalog.revision,
            tool_schema_sha256: gateway.catalog.tool_hashes[body.name],
            observed_at: '2026-12-24T12:00:00Z',
          },
        };
      },
    };
  };
}

test('Scenario 1: Anhui Grid 2026-12-18 daily dispatch load peak/valley projection', async () => {
  const cwd = mkdtempSync(join(tmpdir(), 'nf-s1-'));
  const gateway = makeGateway({ includeMonthTool: false });
  const peakMs = Date.parse('2026-12-18T12:38:00+08:00');
  const valleyMs = Date.parse('2026-12-18T06:03:00+08:00');

  const fetchImpl = mockFetchSequence(gateway, [
    {
      payload: {
        status: 'ok',
        data: {
          business_resolution: {
            business_goal: '日峰谷负荷',
            state: 'ready_for_daily_features',
            object: { object_type: '电网', object_id: '0021990100', object_name: '安徽电网' },
            missing_inputs: [],
          },
        },
        provenance: {
          next_actions: [
            { tool: 'prepare_national_query', arguments: { object_id: '0021990100', metric_id: '11032001' } },
          ],
        },
      },
    },
    {
      payload: {
        status: 'ok',
        data: {
          object_type: '电网',
          daily_features: {
            coverage: 'complete',
            extrema_semantics: 'verified_top_level',
            maximum: 59559.062,
            maximum_times: [peakMs],
            minimum: 41980.37,
            minimum_times: [valleyMs],
            average: 50695.7182,
            integral_power: 1216697.2372,
            days: [{ date: '2026-12-18', maximum: 59559.062, minimum: 41980.37 }],
            warnings: ['row_identity_unverified'],
          },
        },
      },
    },
  ]);

  const tools = Object.fromEntries(
    createDataGatewayTools(makeConfig(gateway, cwd), { fetchImpl, cwd }).map(t => [t.name, t]),
  );

  // Old gateway MUST NOT expose monthly tool.
  assert.equal(tools.data_gateway_query_national_month_features, undefined);

  const discRes = await tools.data_gateway_discover_national_bus.execute('call-1', {
    business_goal: '日峰谷负荷',
    object_type: '电网',
    object_name: '安徽电网',
    business_scope: '调度负荷',
    start_time: '2026-12-18T00:00:00+08:00',
    end_time: '2026-12-18T23:59:59+08:00',
  });
  const discMeta = JSON.parse(discRes.content.at(-1).text);
  assert.equal(discMeta.national_features_projection.discovery.ready_for_daily_features, true);
  assert.equal(discMeta.national_features_projection.discovery.monthly_tool_available, undefined);

  const readRes = await tools.data_gateway_read_national_result.execute('call-2', { job_ref: 'job-1' });
  const readMeta = JSON.parse(readRes.content.at(-1).text);
  const df = readMeta.national_features_projection.daily_features;
  assert.equal(df.coverage, 'complete');
  assert.equal(df.period_claim_admitted, true);
  assert.equal(df.extrema_mode, 'top_level_verified');
  assert.equal(df.top_level.maximum, 59559.062);
  assert.equal(df.top_level.maximum_times[0].beijing_iso, '2026-12-18T12:38:00+08:00');
  assert.equal(df.top_level.minimum, 41980.37);
  assert.equal(df.top_level.minimum_times[0].beijing_iso, '2026-12-18T06:03:00+08:00');
  assert.equal(df.top_level.average, 50695.7182);
  assert.equal(df.top_level.integral_power, 1216697.2372);
  assert.deepEqual(df.warnings, ['row_identity_unverified']);
  assert.deepEqual(readMeta.national_features_projection.sgai_case_linkage.exact_peak_timestamps, [
    '2026-12-18T12:38:00+08:00',
  ]);
});

test('Scenario 2: Non-grid source_reported_only, AC line independent ends, bus forbids integral energy', () => {
  const gateway = makeGateway();
  const minMs = Date.parse('2026-12-18T00:06:00+08:00');
  const maxMs = Date.parse('2026-12-18T14:20:00+08:00');

  // Non-grid transmission section
  const secProj = inspectNationalFeatureReceipt(
    gateway,
    'data_gateway_read_national_result',
    { object_type: '断面' },
    {
      status: 'ok',
      data: {
        object_type: '断面',
        daily_features: {
          coverage: 'complete',
          extrema_semantics: 'source_reported_only',
          days: [
            {
              date: '2026-12-18',
              source_extrema: { max: 320.5, max_time: maxMs, min: -16.17, min_time: minMs },
            },
          ],
        },
      },
    },
    'call-sec',
  );
  assert.equal(secProj.daily_features.extrema_mode, 'source_reported_only');
  assert.equal(secProj.daily_features.extrema_label, '源报最大值/最小值');
  assert.equal(secProj.daily_features.source_reported_days[0].source_reported_min, -16.17);
  assert.equal(
    secProj.daily_features.source_reported_days[0].source_reported_min_time.beijing_iso,
    '2026-12-18T00:06:00+08:00',
  );

  // AC line must keep ends independent; business_scope rejected for non-grid discover
  assert.throws(
    () =>
      checkNationalFeatureCall(gateway, 'data_gateway_discover_national_bus', {
        object_type: '交流线路',
        business_scope: '调度负荷',
      }),
    /business_scope is only allowed when object_type is 电网/,
  );
  const lineProj = inspectNationalFeatureReceipt(
    gateway,
    'data_gateway_read_national_result',
    { object_type: '交流线路' },
    {
      status: 'ok',
      data: {
        object_type: '交流线路',
        daily_features: {
          coverage: 'complete',
          extrema_semantics: 'source_reported_only',
          days: [{ date: '2026-12-18', end_label: 'A端', source_extrema: { max: 120, max_time: maxMs } }],
        },
      },
    },
    'call-line',
  );
  assert.equal(lineProj.daily_features.line_ends_independent, true);

  // Bus forbids integral energy
  const busProj = inspectNationalFeatureReceipt(
    gateway,
    'data_gateway_read_national_result',
    { object_type: '母线' },
    {
      status: 'ok',
      data: {
        object_type: '母线',
        daily_features: {
          coverage: 'complete',
          extrema_semantics: 'source_reported_only',
          days: [{ date: '2026-12-18', integral_power: 999, source_extrema: { max: 525.1, max_time: maxMs } }],
        },
      },
    },
    'call-bus',
  );
  assert.equal(busProj.daily_features.energy_claim_allowed, false);
  assert.equal(busProj.daily_features.single_day_integral_allowed, false);
  assert.equal(busProj.daily_features.source_reported_days[0].integral_power, undefined);
});

test('Scenario 3: feature_window_empty preserves window and blocks minute fallback', async () => {
  const cwd = mkdtempSync(join(tmpdir(), 'nf-s3-'));
  const gateway = makeGateway();
  const fetchImpl = mockFetchSequence(gateway, [
    {
      payload: {
        status: 'partial',
        gaps: [{ reason: 'feature_window_empty' }],
        data: {
          daily_features: {
            coverage: 'incomplete',
            object_id: 'obj-100',
            data_source_id: 'ds-1',
            metric_id: '00002001',
            missing_days: ['2026-12-18'],
            issues: [{ code: 'feature_window_empty' }],
          },
        },
      },
    },
  ]);

  const tools = Object.fromEntries(
    createDataGatewayTools(makeConfig(gateway, cwd), { fetchImpl, cwd }).map(t => [t.name, t]),
  );
  const res = await tools.data_gateway_read_national_result.execute('call-empty', {
    object_id: 'obj-100',
    data_source_id: 'ds-1',
    metric_id: '00002001',
  });
  const meta = JSON.parse(res.content.at(-1).text);
  assert.equal(meta.national_features_projection.failure.policy_action, 'preserve_empty_no_minute_fallback');
  assert.equal(meta.national_features_projection.daily_features.period_claim_admitted, false);

  await assert.rejects(
    () =>
      tools.data_gateway_query_national_measurement_data.execute('call-min-fallback', {
        object_id: 'obj-100',
        data_source_id: 'ds-1',
        metric_id: '00002001',
      }),
    /Minute-level fallback blocked after feature_window_empty/,
  );
});

test('Scenario 4: source_feature_proxy_error stops batch immediately across all wrappers and blocks batch probing', async () => {
  const cwd = mkdtempSync(join(tmpdir(), 'nf-s4-'));
  const gateway = makeGateway();
  const fetchImpl = mockFetchSequence(gateway, [
    {
      payload: {
        status: 'error',
        error: { code: 'source_feature_proxy_error' },
        provenance: { request_id: 'req-proxy-99' },
      },
    },
  ]);

  const config = makeConfig(gateway, cwd);
  const toolsA = Object.fromEntries(createDataGatewayTools(config, { fetchImpl, cwd }).map(t => [t.name, t]));
  const toolsB = Object.fromEntries(createDataGatewayTools(config, { fetchImpl, cwd }).map(t => [t.name, t]));

  // Concurrent batch probing of feature tools is blocked even before any error.
  await assert.rejects(
    () =>
      validateGatewayBatch(config, [
        { name: 'data_gateway_prepare_national_query', arguments: { object_id: '1' } },
        { name: 'data_gateway_prepare_national_query', arguments: { object_id: '2' } },
      ]),
    /must execute serially/,
  );

  await toolsA.data_gateway_read_national_result.execute('call-err', { job_ref: 'job-err' });

  // Second wrapper (simulating code-mode or follow) MUST also see batchStopped via WeakMap(gateway).
  await assert.rejects(
    () => toolsB.data_gateway_prepare_national_query.execute('call-retry', { data_source_id: 'ds-2' }),
    /National feature batch stopped after source_feature_proxy_error \(request_id=req-proxy-99\)/,
  );
  await assert.rejects(
    () => toolsB.data_gateway_query_national_measurement_data.execute('call-min', { object_id: '1' }),
    /National feature batch stopped/,
  );
});

test('Scenario 5: Monthly tool hidden on old gateway, validated on new gateway with unverified notice and local time preserved', async () => {
  const cwd = mkdtempSync(join(tmpdir(), 'nf-s5-'));
  const oldGw = makeGateway({ includeMonthTool: false });
  assert.throws(
    () =>
      checkNationalFeatureCall(oldGw, 'data_gateway_query_national_month_features', {
        object_id: '0021990100',
        metric_id: '11032001',
        data_source_id: 'ds-1',
        month: '2026-11',
      }),
    /not published in the active session gateway catalog/,
  );

  const newGw = makeGateway({ includeMonthTool: true, grant: 'grant-new', instanceId: 'local-new' });
  // Reject forbidden interval / timeSpace and incomplete current Beijing month
  assert.throws(
    () =>
      checkNationalFeatureCall(
        newGw,
        'data_gateway_query_national_month_features',
        { object_id: '1', metric_id: '11032001', data_source_id: 'ds-1', month: '2026-11', interval: 60 },
        { nowMs: Date.parse('2026-12-24T12:00:00+08:00') },
      ),
    /forbids interval and timeSpace/,
  );
  assert.throws(
    () =>
      checkNationalFeatureCall(
        newGw,
        'data_gateway_query_national_month_features',
        { object_id: '1', metric_id: '11032001', data_source_id: 'ds-1', month: '2026-12' },
        { nowMs: Date.parse('2026-12-24T12:00:00+08:00') },
      ),
    /completed Beijing calendar month/,
  );

  const fetchImpl = mockFetchSequence(newGw, [
    {
      payload: {
        status: 'ok',
        data: {
          binding: { object_id: '0021990100', metric_id: '11032001', verified: true },
          method: 'precomputed_month',
          timezone: 'Asia/Shanghai',
          bucket_duration_verified: false,
          month_coverage_verified: true,
          rows: [
            {
              create_time: '2026-11-01 00:00:00',
              average: 48000,
              max_value: 58000,
              max_value_time: '2026-11-15 19:30:00',
              min_value: 39000,
              min_value_time: '2026-11-03 04:15:00',
            },
          ],
        },
      },
    },
  ]);

  const tools = Object.fromEntries(
    createDataGatewayTools(makeConfig(newGw, cwd), { fetchImpl, cwd }).map(t => [t.name, t]),
  );
  const res = await tools.data_gateway_query_national_month_features.execute('call-month', {
    object_id: '0021990100',
    metric_id: '11032001',
    data_source_id: 'ds-1',
    month: '2026-11',
  });
  const meta = JSON.parse(res.content.at(-1).text);
  const mf = meta.national_features_projection.monthly_features;
  assert.equal(mf.verdict, 'require_unverified_notice');
  assert.equal(mf.verification_notice, '统计周期或整月覆盖未核实');
  assert.equal(mf.ms_conversion_forbidden, true);
  assert.equal(mf.timestamp_format, 'local_string_verbatim');
  assert.equal(mf.full_month_claim_allowed, false);
});

test('Session and gateway isolation resets stopped batch state when gateway grant or instance changes', () => {
  const gateway = makeGateway({ grant: 'g1', instanceId: 'inst-1' });
  inspectNationalFeatureReceipt(
    gateway,
    'data_gateway_read_national_result',
    {},
    { status: 'error', error: { code: 'source_feature_service_error' } },
    'call-1',
  );
  assert.throws(
    () => checkNationalFeatureCall(gateway, 'data_gateway_prepare_national_query', {}),
    /National feature batch stopped/,
  );

  // Switch gateway instance / grant
  gateway.grant = 'g2';
  gateway.catalog.instance.instance_id = 'inst-2';
  assert.doesNotThrow(() => checkNationalFeatureCall(gateway, 'data_gateway_prepare_national_query', {}));
  assert.equal(formatBeijingMs(Date.parse('2026-12-18T12:38:00+08:00')).beijing_iso, '2026-12-18T12:38:00+08:00');
});
