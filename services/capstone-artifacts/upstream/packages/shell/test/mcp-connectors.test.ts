/**
 * The Shell's connector helpers (shell/mcp-connectors.ts): where connectors are served at all, the words of the models
 * panel, and which events say an artifact has connectors.
 */
import assert from 'node:assert/strict';
import { describe, it } from 'node:test';
import { connectorsSeen, connectorsServed, panelWords } from '../src/shell/mcp-connectors.ts';
import { translate } from '../src/lib/i18n.ts';

describe('mcp-connectors', () => {
  it('connectors are served only against the daemon on this computer, never on a hosted site', () => {
    assert.equal(connectorsServed({}, null), true);
    assert.equal(connectorsServed({ cloud: { api: 'https://site.test' } }, null), false, 'a cloud boot asks no connector route');
    assert.equal(connectorsServed({}, { origin: 'https://site.test' }), false, 'a site whose models this browser answers');
    assert.equal(connectorsServed(null, null), false, 'no boot yet');
  });

  it('the panel and its menu entry name connectors only when the artifact has them', () => {
    assert.deepEqual(panelWords(false), { menu: 'aiModelsMenu', title: 'aiModelsTitle' });
    assert.deepEqual(panelWords(true), { menu: 'aiModelsConnectorsMenu', title: 'aiModelsConnectorsTitle' });
    assert.equal(translate('en', 'aiModelsConnectorsTitle'), 'AI models and connectors');
    assert.equal(translate('en', 'aiModelsConnectorsMenu'), 'AI models and connectors…');
    assert.equal(translate('zh-CN', 'aiModelsConnectorsTitle'), 'AI 模型和连接器');
    assert.equal(translate('zh-CN', 'aiModelsConnectorsMenu'), 'AI 模型和连接器…');
  });

  it('a connector question or call of this artifact says it has connectors; other events do not', () => {
    assert.equal(connectorsSeen({ type: 'mcp/ask', artifactId: 'a1' }, 'a1'), true);
    assert.equal(connectorsSeen({ type: 'mcp/used', artifactId: 'a1' }, 'a1'), true);
    assert.equal(connectorsSeen({ type: 'mcp/answered', artifactId: 'a1' }, 'a1'), false);
    assert.equal(connectorsSeen({ type: 'mcp/ask', artifactId: 'a2' }, 'a1'), false);
  });
});
