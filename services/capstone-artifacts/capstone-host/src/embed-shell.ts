export const ALL_ARTIFACT_TYPES = [
  'slides',
  'design',
  'design-system',
  'whiteboard',
  'sheets',
  'data',
  'docs',
  'motion',
  'page',
] as const;

export type ArtifactType = (typeof ALL_ARTIFACT_TYPES)[number];

export const CAPSTONE_EMBED_SCHEMA = 'capstone-artifact-embed/1';

export type EmbedChildMessageType = 'artifact:selection' | 'artifact:comment-dispatch' | 'artifact:saved';
export type EmbedHostCommandType = 'artifact:refresh' | 'artifact:locate' | 'artifact:undo';

export interface ParsedEmbedMessage {
  schema: typeof CAPSTONE_EMBED_SCHEMA;
  type: EmbedChildMessageType;
  artifactId: string;
  anchorLabel?: string;
  selectionText?: string;
  workingRevision?: number;
}

const ALLOWED_CHILD_TYPES = new Set<string>(['artifact:selection', 'artifact:comment-dispatch', 'artifact:saved']);

const CAPSTONE_EMBED_STYLE = `<style id="capstone-embed-style">
:root {
  --sg-bg-canvas: #f5f6f3;
  --sg-bg-surface: #ffffff;
  --sg-accent: #1f6b54;
  --sg-accent-soft: #eaf4f0;
  --background: #ffffff;
  --surface: #f5f6f3;
  --accent: #1f6b54;
}
header[aria-label="顶栏"],
header[aria-label="Top bar"],
[data-testid="shell-home-link"],
[data-testid="shell-account-menu"],
[data-testid="shell-share-button"],
[data-testid="shell-ask-button"],
[data-testid="shell-ask-pane"],
[data-testid="shell-ai-badge"] {
  display: none !important;
}
</style>`;

export function injectCapstoneEmbed(
  html: string,
  options: { embed: boolean; appOrigin: string },
): string {
  if (!options.embed) return html;
  const metaTag = `<meta name="capstone-embed-origin" content="${options.appOrigin}" data-capstone-embed="true">`;
  const injection = `${metaTag}\n${CAPSTONE_EMBED_STYLE}\n</head>`;
  return html.includes('</head>') ? html.replace('</head>', injection) : `${metaTag}${CAPSTONE_EMBED_STYLE}${html}`;
}

export function parseEmbedMessage(
  raw: unknown,
  origin: string,
  expectedOrigin: string,
): ParsedEmbedMessage | null {
  if (!expectedOrigin || origin !== expectedOrigin) return null;
  if (!raw || typeof raw !== 'object') return null;
  const record = raw as Record<string, unknown>;
  if (record.schema !== CAPSTONE_EMBED_SCHEMA) return null;
  if (record.action === 'ask' || typeof record.externalUrl === 'string') return null;
  if (typeof record.type !== 'string' || !ALLOWED_CHILD_TYPES.has(record.type)) return null;
  if (typeof record.artifactId !== 'string' || !record.artifactId.trim()) return null;

  return {
    schema: CAPSTONE_EMBED_SCHEMA,
    type: record.type as EmbedChildMessageType,
    artifactId: record.artifactId.trim(),
    anchorLabel: typeof record.anchorLabel === 'string' ? record.anchorLabel.slice(0, 200) : undefined,
    selectionText: typeof record.selectionText === 'string' ? record.selectionText.slice(0, 4000) : undefined,
    workingRevision: typeof record.workingRevision === 'number' && Number.isInteger(record.workingRevision)
      ? record.workingRevision
      : undefined,
  };
}

export function createHostCommand(
  type: EmbedHostCommandType,
  payload: { artifactId: string; anchorLabel?: string; workingRevision?: number },
) {
  return {
    schema: CAPSTONE_EMBED_SCHEMA,
    type,
    artifactId: payload.artifactId,
    ...(payload.anchorLabel ? { anchorLabel: payload.anchorLabel } : {}),
    ...(payload.workingRevision !== undefined ? { workingRevision: payload.workingRevision } : {}),
  };
}
