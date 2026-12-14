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
