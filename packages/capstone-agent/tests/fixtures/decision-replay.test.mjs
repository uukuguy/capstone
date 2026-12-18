// Sanitized structural replay. Only the source is simulated. The program is a
// fixed experimental choice, not a production policy or a model adoption test.
import test from 'node:test';
import assert from 'node:assert/strict';
import {mkdtemp, rm} from 'node:fs/promises';
import {tmpdir} from 'node:os';
import {join} from 'node:path';
import {createToolCompositionTool} from '../../src/capstone_agent/resources/tool-composition.mjs';

const request = {
  table: 'inventory', columns: ['t.kind'], filters: [{op: 'eq', field: 't.site', value: '001'}],
  group_by: ['t.kind'], aggregates: [{as: 'n', op: 'count', field: '*'}], limit: 100,
};
const names = ['preview', 'fetch', 'definition'];
const catalog = {revision: 'fixture-1', tools: Object.fromEntries(names.map(name => [
  'data_gateway_' + name, {name, description: name, inputSchema: {type: 'object'},
    annotations: {readOnlyHint: true, destructiveHint: false, idempotentHint: false}},
]))};
const prepared = {status: 'ok', data: {query_ref: 'fixture-ref', tables: [
  {table_ref: request.table, estimated_rows: 20, row_count_is_exact: true},
]}};
const result = {status: 'ok', data: {rows: [{kind: 'sample', n: 3}]}};

// This bounded example assumes a fixture contract in which a ref binds the
// exact query. An estimated count cannot justify a hard scan limit.
const program = (execute, cap) => `
  const request = ${JSON.stringify(request)};
  const [preview, definition] = await tools.batch([
    {tool:'preview', arguments:{request}},
    {tool:'definition', arguments:{key:'kind'}}
  ]);
  const base = {definition:definition.data?.label, preview:preview.ref};
  if (!${execute}) return {...base, state:'preview'};
  const data = preview.data;
  if (!preview.ok || preview.status !== 'ok' || preview.gaps?.length ||
      typeof data?.query_ref !== 'string' || !data.query_ref.trim() ||
      !Array.isArray(data.tables) || data.tables.length !== 1)
    return {...base, state:'unverified'};
  const table = data.tables[0];
  if (table?.table_ref !== request.table || table.row_count_is_exact !== true ||
      !Number.isSafeInteger(table.estimated_rows) || table.estimated_rows < 0 ||
      table.estimated_rows > ${cap}) return {...base, state:'review'};
  const [answer] = await tools.batch([{tool:'fetch',
    arguments:{request,expected_query_ref:data.query_ref}}]);
  return {...base, state:answer.ok && answer.status === 'ok' ? 'complete' : 'failed',
    evidence:answer.ref};
`;

// Map the experimental tool's closed choice to a trusted program. The tool
// arguments cannot set the request, authorization or scan limit.
function selectDelivery(args, mayRead) {
  if (!args || Object.keys(args).length !== 1 || !Object.hasOwn(args, 'deliverable') ||
      !['plan_only', 'counts'].includes(args.deliverable)) throw Error('Invalid deliverable');
  const execute = args.deliverable === 'counts';
  if (execute && mayRead !== true) throw Error('Read not granted');
  return {tools: names, program: program(execute, 1000), max_calls: 3};
}

test('delivery selection cannot override the grant, query or scan budget', () => {
  assert.throws(() => selectDelivery({deliverable: 'counts'}, false), /not granted/);
  for (const args of [{}, {deliverable: 'other'}, {deliverable: 'counts', cap: 2000},
    {deliverable: 'counts', request}]) {
    assert.throws(() => selectDelivery(args, true), /Invalid deliverable/);
  }
});

async function replay(options, verify) {
  const cwd = await mkdtemp(join(tmpdir(), 'decision-replay-'));
  const issued = [];
  try {
    const tool = createToolCompositionTool({catalog, cwd, deadlineAt: Date.now() + 10000,
      programAdmittedNames: options.scope,
      async validateCalls(calls) {
        if (options.revoked && calls.some(c => c.name === 'data_gateway_fetch'))
          throw Error('Grant revoked');
      },
      async invoke(name, args) {
        issued.push({name, args});
        const value = {
          data_gateway_preview: options.preview ?? prepared,
          data_gateway_definition: {status: 'ok', data: {label: 'Category'}},
          data_gateway_fetch: options.fetch ?? result,
        }[name];
        return {isError: value.status === 'error', content: [{type: 'text', text: JSON.stringify(value)}]};
      },
    });
    const input = options.input ?? selectDelivery({
      deliverable: options.execute === false ? 'plan_only' : 'counts',
    }, options.execute !== false);
    const response = await tool.execute('decision', options.limit ? {...input, max_calls: options.limit} : input);
    return await verify({issued, response, tool});
  } finally {
    await rm(cwd, {recursive: true, force: true});
  }
}

const first = {calls: [
  {id: 'plan', tool: 'preview', arguments: {request}},
  {id: 'label', tool: 'definition', arguments: {key: 'kind'}},
]};
const second = ref => ({calls: [
  {id: 'retrieve', tool: 'fetch', arguments: {request, expected_query_ref: ref}},
]});

test('two separate selections and one program issue equivalent source calls', async () => {
  const direct = await replay({input: first}, async ({response, issued, tool}) => {
    const [preview] = JSON.parse(response.content[0].text).result;
    const fetch = await tool.execute('next', second(preview.data.query_ref));
    assert.deepEqual(JSON.parse(fetch.content[0].text).result[0].data, result.data);
    return issued;
  });
  const ordered = calls => [...calls].sort((a, b) => a.name.localeCompare(b.name));
  await replay({}, ({issued}) => assert.deepEqual(ordered(issued), ordered(direct)));
});

test('one selection preserves both query receipts, the input and an independent lookup', () =>
  replay({}, async ({issued, response, tool}) => {
    assert.equal(response.isError, false, JSON.stringify(response));
    const body = JSON.parse(response.content[0].text);
    assert.equal(body.result.state, 'complete');
    assert.equal(body.result.definition, 'Category');
    assert.equal(body.calls, 3);
    assert.equal(body.completed_calls.length, 3);
    assert.deepEqual(issued.find(c => c.name === 'data_gateway_preview').args, {request});
    assert.deepEqual(issued.at(-1), {name: 'data_gateway_fetch',
      args: {request, expected_query_ref: prepared.data.query_ref}});
    const refs = [body.result.preview, body.result.evidence];
    assert.equal(new Set(refs).size, 2);
    const read = await tool.execute('verify', {tools: [], program:
      `return Promise.all(${JSON.stringify(refs)}.map(ref=>tools.read(ref,'')));`});
    assert.deepEqual(JSON.parse(read.content[0].text).result, [prepared, result]);
    assert.equal(issued.length, 3);
  }));

const withTable = changes => ({...prepared, data: {...prepared.data,
  tables: [{...prepared.data.tables[0], ...changes}]}});
for (const [label, options, state] of [
  ['preview only', {execute: false}, 'preview'],
  ['rejected', {preview: {status: 'error'}}, 'unverified'],
  ['partial with a ref', {preview: {...prepared, status: 'partial'}}, 'unverified'],
  ['missing ref', {preview: {status: 'ok', data: {}}}, 'unverified'],
  ['different scope', {preview: withTable({table_ref: 'other'})}, 'review'],
  ['inexact small estimate', {preview: withTable({row_count_is_exact: false})}, 'review'],
  ['scan exceeds budget', {preview: withTable({estimated_rows: 1001})}, 'review'],
  ['recorded scan shape', {preview: withTable({estimated_rows: 31844632, row_count_is_exact: false})}, 'review'],
]) {
  test(label + ' retains independent work without dispatching fetch', () =>
    replay(options, ({issued, response}) => {
      assert.equal(response.isError, false, JSON.stringify(response));
      const body = JSON.parse(response.content[0].text);
      assert.equal(body.result.state, state);
      assert.equal(body.result.definition, 'Category');
      assert.deepEqual(issued.map(c => c.name).sort(), ['data_gateway_definition', 'data_gateway_preview']);
    }));
}

for (const [label, options, count] of [
  ['budget exhausted', {limit: 2}, 2],
  ['grant revoked at second preflight', {revoked: true}, 2],
  ['outside program scope', {scope: ['data_gateway_preview', 'data_gateway_definition']}, 0],
]) {
  test(label + ' prevents downstream dispatch', () => replay(options, ({issued, response}) => {
    assert.equal(response.isError, true);
    assert.equal(issued.length, count);
    assert.ok(!issued.some(c => c.name === 'data_gateway_fetch'));
    if (count) assert.equal(JSON.parse(response.content[0].text).completed_calls.length, count);
  }));
}

test('failed execution keeps its receipt and does not repeat preparation', () =>
  replay({fetch: {status: 'error'}}, ({issued, response}) => {
    const body = JSON.parse(response.content[0].text);
    assert.equal(body.result.state, 'failed');
    assert.equal(issued.length, 3);
    assert.ok(body.completed_calls.some(c => c.ref === body.result.evidence && !c.ok));
  }));
