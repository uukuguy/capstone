// Diagnostic retrieval only. These examples never select an execution path.
import assert from 'node:assert/strict';
import {readFileSync} from 'node:fs';
import {createToolDiscovery} from '../../packages/capstone-agent/src/capstone_agent/resources/general-tool-discovery.mjs';

const groups = JSON.parse(readFileSync(new URL('./gateway_queries.json', import.meta.url)));
const publications = JSON.parse(readFileSync(0, 'utf8'));
const tools = Object.entries(publications).map(([name, p]) => ({
  name, label:name, description:p.description, parameters:p.inputSchema,
  execute() { throw Error('Search must not invoke business tools'); },
}));
const admittedNames = Object.keys(publications);
const expectedNames = new Set(Object.values(publications).map(p => p.name));
const controller = createToolDiscovery({tools, publications, admittedNames, pageSize:4, appendLoads:true, maxSummaryChars:240});
const report = {contracts:tools.length};
for (const [group, examples] of Object.entries(groups)) {
  let first = 0, page = 0, suggested = 0;
  for (const [query, expected] of examples) {
    const response = await controller.tools[0].execute('search', {query});
    const matches = JSON.parse(response.content[0].text).tools;
    if (matches.length) suggested++;
    if (!expected) continue;
    assert(expectedNames.has(expected), 'Missing fixture publication ' + expected);
    const rank = matches.findIndex(t => publications[t.name].name === expected);
    if (rank === 0) first++;
    if (rank < 0) continue;
    page++;
    const conditions = matches[rank].published_selection;
    assert.equal(conditions.basis, 'provider_declared');
    assert.deepEqual(conditions.omitted_fields, []);
    for (const key of ['prerequisites', 'applicable_questions', 'out_of_scope'])
      assert(conditions.fields[key]?.length, expected + ' missing ' + key);
  }
  if (group === 'no_action') {
    report[group] = {count:examples.length, suggested};
    continue;
  }
  report[group] = {count:examples.length, first, page};
  // Recall is a regression signal. Ranks are not evidence of intent, correctness
  // or authority. Keep the original, paraphrase and follow-up probes separate.
  const minimum = {initial:15, transfer:16, paraphrase:24, followup:12};
  assert(page >= minimum[group], JSON.stringify(report));
}
console.log('Offline tool discovery', JSON.stringify(report));
