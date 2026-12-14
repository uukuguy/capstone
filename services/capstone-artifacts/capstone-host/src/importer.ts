import { createHash } from 'node:crypto';
import { existsSync, readFileSync } from 'node:fs';
import { mkdir, readFile, writeFile } from 'node:fs/promises';
import { dirname, extname, join, posix } from 'node:path';
import { readZip } from '../../upstream/packages/server-sdk/src/zip.ts';

export interface ImportProductInput {
  id: string;
  type: string;
  title: string;
  fileName?: string;
  content?: string;
  contentBytes?: Uint8Array;
  overwriteIfEmpty?: boolean;
}

export interface ImportProductResult {
  imported: boolean;
  kind: string;
}

export interface SheetStoreLike {
  readonly revision: number;
  agentUpdate(payload: unknown): unknown;
  close(): void;
}

export interface DocStoreLike {
  tabIds(): string[];
  doc(tabId: string): { blocks: Array<{ type: string; inline?: unknown[]; attrs?: Record<string, unknown> }> };
}

export interface CompileSlideLike {
  (html: string, options?: { id?: string; lints?: boolean }): {
    held: boolean;
    diagnostics: Array<{ level: string; message: string }>;
  };
}

export interface ImporterDeps {
  createSheetStore?: (options: { root: string; title: string }) => Promise<SheetStoreLike> | SheetStoreLike;
  importDocs?: (input: {
    root: string;
    title: string;
    fileName: string;
    bytes: Uint8Array;
    overwriteIfEmpty: boolean;
  }) => Promise<boolean>;
  compileSlide?: CompileSlideLike;
}

export interface XmlNode {
  tag: string;
  attrs: Record<string, string>;
  children: XmlNode[];
  text: string;
}

const MAX_SHEET_ROWS = 5000;
const MAX_SHEET_COLS = 100;
const SHEET_BATCH_ROWS = 500;
const MAX_PINNED_PER_HOST = 20;
const MAX_ZIP_ENTRY_BYTES = 32 * 1024 * 1024;
const STARTER_PAGE_MARKER = '空白 HTML 交互页已就绪';

function decodeXmlEntities(text: string): string {
  return text.replace(/&(?:#(\d+)|#x([0-9a-fA-F]+)|(amp|lt|gt|quot|apos));/g, (whole, dec?: string, hex?: string, named?: string) => {
    if (named === 'amp') return '&';
    if (named === 'lt') return '<';
    if (named === 'gt') return '>';
    if (named === 'quot') return '"';
    if (named === 'apos') return "'";
    const code = dec ? Number.parseInt(dec, 10) : hex ? Number.parseInt(hex, 16) : 0;
    return code > 0 && code <= 0x10ffff ? String.fromCodePoint(code) : whole;
  });
}

function escapeHtml(text: string): string {
  return text
    .replace(/&/g, '&amp;')
    .replace(/</g, '&lt;')
    .replace(/>/g, '&gt;')
    .replace(/"/g, '&quot;')
    .replace(/'/g, '&#39;');
}

function localName(raw: string): string {
  const idx = raw.indexOf(':');
  return idx >= 0 ? raw.slice(idx + 1) : raw;
}

function parseXmlAttrs(rawAttrs: string): Record<string, string> {
  const attrs: Record<string, string> = {};
  const attrRe = /([^\s=/>]+)\s*=\s*(?:"([^"]*)"|'([^']*)')/g;
  let match: RegExpExecArray | null;
  while ((match = attrRe.exec(rawAttrs)) !== null) {
    attrs[match[1]] = decodeXmlEntities(match[2] ?? match[3] ?? '');
  }
  return attrs;
}

/** Parse lightweight XML into an element tree with namespace-stripped tag names. */
export function parseXml(xml: string): XmlNode {
  const root: XmlNode = { tag: '__root__', attrs: {}, children: [], text: '' };
  const stack: XmlNode[] = [root];
  const tokenRe = /<!--[\s\S]*?-->|<!\[CDATA\[([\s\S]*?)\]\]>|<\?[\s\S]*?\?>|<!DOCTYPE[\s\S]*?>|<\/([^\s>]+)\s*>|<([^\s/>]+)([^>]*?)(\/?)>|([^<]+)/gi;
  let match: RegExpExecArray | null;
  while ((match = tokenRe.exec(xml)) !== null) {
    const cdata = match[1];
    const closeTag = match[2];
    const openTag = match[3];
    const rawAttrs = match[4] ?? '';
    const selfClose = match[5] === '/';
    const textChunk = match[6];
    const top = stack[stack.length - 1]!;
    if (cdata !== undefined) {
      top.text += cdata;
    } else if (textChunk !== undefined) {
      top.text += decodeXmlEntities(textChunk);
    } else if (closeTag !== undefined) {
      const target = localName(closeTag);
      for (let i = stack.length - 1; i >= 1; i -= 1) {
        if (stack[i]!.tag === target) {
          stack.length = i;
          break;
        }
      }
    } else if (openTag !== undefined) {
      const node: XmlNode = {
        tag: localName(openTag),
        attrs: rawAttrs ? parseXmlAttrs(rawAttrs) : {},
        children: [],
        text: '',
      };
      top.children.push(node);
      if (!selfClose) {
        stack.push(node);
      }
    }
  }
  return root;
}

function findChild(node: XmlNode | undefined, tag: string): XmlNode | undefined {
  return node?.children.find((child) => child.tag === tag);
}

function findChildren(node: XmlNode | undefined, tag: string): XmlNode[] {
  return node ? node.children.filter((child) => child.tag === tag) : [];
}

function collectByTag(node: XmlNode | undefined, tag: string, out: XmlNode[] = []): XmlNode[] {
  if (!node) return out;
  for (const child of node.children) {
    if (child.tag === tag) out.push(child);
    collectByTag(child, tag, out);
  }
  return out;
}

function normalizeZipPath(name: string): string {
  return posix.normalize(name.replace(/\\/g, '/').replace(/^\/+/, ''));
}

function resolveRelTarget(relsDir: string, target: string): string {
  if (target.startsWith('/')) return normalizeZipPath(target);
  return normalizeZipPath(posix.join(relsDir, target));
}

interface ZipReadersIndex {
  exact: Map<string, () => Buffer>;
  lower: Map<string, () => Buffer>;
}

function indexZipEntries(bytes: Uint8Array): { map: ZipReadersIndex } {
  const rawMap = readZip(bytes, MAX_ZIP_ENTRY_BYTES);
  const exact = new Map<string, () => Buffer>();
  const lower = new Map<string, () => Buffer>();
  for (const [name, reader] of rawMap.entries()) {
    const norm = normalizeZipPath(name);
    exact.set(norm, reader);
    lower.set(norm.toLowerCase(), reader);
  }
  return { map: { exact, lower } };
}

function hasZipEntry(map: ZipReadersIndex, path: string): boolean {
  const norm = normalizeZipPath(path);
  return map.exact.has(norm) || map.lower.has(norm.toLowerCase());
}

function listZipPaths(map: ZipReadersIndex): string[] {
  return [...map.exact.keys()];
}

function readZipEntryBytes(_bytes: Uint8Array, map: ZipReadersIndex, path: string): Uint8Array | null {
  const norm = normalizeZipPath(path);
  const reader = map.exact.get(norm) ?? map.lower.get(norm.toLowerCase());
  return reader ? reader() : null;
}

function readZipEntryText(bytes: Uint8Array, map: ZipReadersIndex, path: string): string | null {
  const buf = readZipEntryBytes(bytes, map, path);
  return buf ? Buffer.from(buf).toString('utf8') : null;
}

function parseRelsMap(bytes: Uint8Array, map: ZipReadersIndex, relsPath: string, baseDir: string): Map<string, string> {
  const relsXml = readZipEntryText(bytes, map, relsPath);
  const rels = new Map<string, string>();
  if (!relsXml) return rels;
  const tree = parseXml(relsXml);
  for (const rel of collectByTag(tree, 'Relationship')) {
    const id = rel.attrs.Id;
    const target = rel.attrs.Target;
    if (id && target && !/^https?:/i.test(target)) {
      rels.set(id, resolveRelTarget(baseDir, target));
    }
  }
  return rels;
}

function coerceCellValue(raw: string): string | number | null {
  const trimmed = raw;
  if (trimmed === '') return null;
  if (/^-?(?:0|[1-9]\d*)(?:\.\d+)?$/.test(trimmed.trim())) {
    const num = Number(trimmed.trim());
    if (Number.isFinite(num)) return num;
  }
  return trimmed;
}

function sanitizeSheetTabName(raw: string, fallback = 'Data'): string {
  const cleaned = raw.replace(/[\\/*?:[\]]/g, '_').trim().slice(0, 31);
  return cleaned || fallback;
}

function normalizeRectRows(rawRows: Array<Array<string | number | boolean | null>>): Array<Array<string | number | boolean | null>> {
  const clipped = rawRows.slice(0, MAX_SHEET_ROWS);
  if (clipped.length === 0) return [['(空)']];
  let maxCols = 0;
  for (const row of clipped) {
    maxCols = Math.max(maxCols, Math.min(row.length, MAX_SHEET_COLS));
  }
  if (maxCols === 0) return [['(空)']];
  return clipped.map((row) => {
    const normalized: Array<string | number | boolean | null> = [];
    for (let c = 0; c < maxCols; c += 1) {
      const cell = c < row.length ? row[c] : null;
      if (cell === '' || cell === undefined) normalized.push(null);
      else normalized.push(cell);
    }
    return normalized;
  });
}

/** Parse RFC-4180 CSV or TSV text into uniform non-empty Sheet rows (`null` for blank cells). */
export function parseDelimitedTable(text: string, delimiter: ',' | '\t'): Array<Array<string | number | boolean | null>> {
  const clean = text.replace(/^\uFEFF/, '');
  const rows: Array<Array<string | number | boolean | null>> = [];
  let row: Array<string | number | boolean | null> = [];
  let field = '';
  let inQuotes = false;

  for (let i = 0; i < clean.length; i += 1) {
    const ch = clean[i]!;
    if (inQuotes) {
      if (ch === '"') {
        if (clean[i + 1] === '"') {
          field += '"';
          i += 1;
        } else {
          inQuotes = false;
        }
      } else {
        field += ch;
      }
      continue;
    }
    if (ch === '"') {
      inQuotes = true;
    } else if (ch === delimiter) {
      row.push(coerceCellValue(field));
      field = '';
    } else if (ch === '\r' || ch === '\n') {
      if (ch === '\r' && clean[i + 1] === '\n') i += 1;
      row.push(coerceCellValue(field));
      rows.push(row);
      row = [];
      field = '';
      if (rows.length >= MAX_SHEET_ROWS) break;
    } else {
      field += ch;
    }
  }
  if (rows.length < MAX_SHEET_ROWS && (field.length > 0 || row.length > 0)) {
    row.push(coerceCellValue(field));
    rows.push(row);
  }
  while (rows.length > 0 && rows[rows.length - 1]!.every((cell) => cell === null)) {
    rows.pop();
  }
  return normalizeRectRows(rows);
}

function colRefToIndex(ref: string): { row: number; col: number } | null {
  const match = /^([A-Z]+)(\d+)$/i.exec(ref.trim());
  if (!match) return null;
  let col = 0;
  for (const ch of match[1]!.toUpperCase()) {
    col = col * 26 + (ch.charCodeAt(0) - 64);
  }
  const row = Number.parseInt(match[2]!, 10);
  if (!Number.isFinite(row) || row < 1 || col < 1) return null;
  return { row: row - 1, col: col - 1 };
}

/** Parse `.xlsx` archive into named worksheets with shared strings and dense bounded rows. */
export function parseXlsxWorkbook(bytes: Uint8Array): Array<{ name: string; rows: Array<Array<string | number | boolean | null>> }> {
  const { map } = indexZipEntries(bytes);
  const sharedStrings: string[] = [];
  const sstXml = readZipEntryText(bytes, map, 'xl/sharedStrings.xml');
  if (sstXml) {
    const sstTree = parseXml(sstXml);
    for (const si of collectByTag(sstTree, 'si')) {
      const texts = collectByTag(si, 't').map((node) => node.text).join('');
      sharedStrings.push(texts);
    }
  }

  const rels = parseRelsMap(bytes, map, 'xl/_rels/workbook.xml.rels', 'xl');
  const wbXml = readZipEntryText(bytes, map, 'xl/workbook.xml');
  const sheetTargets: Array<{ name: string; path: string }> = [];
  if (wbXml) {
    const wbTree = parseXml(wbXml);
    for (const sh of collectByTag(wbTree, 'sheet').slice(0, 20)) {
      const name = sanitizeSheetTabName(sh.attrs.name || 'Sheet');
      const rid = sh.attrs['r:id'] || sh.attrs.id;
      const target = rid ? rels.get(rid) : undefined;
      if (target) sheetTargets.push({ name, path: target });
    }
  }
  if (sheetTargets.length === 0) {
    const fallbackSheets = listZipPaths(map)
      .filter((key) => /^xl\/worksheets\/sheet\d+\.xml$/i.test(key))
      .sort((a, b) => a.localeCompare(b, undefined, { numeric: true }));
    fallbackSheets.forEach((path, idx) => sheetTargets.push({ name: `Sheet${idx + 1}`, path }));
  }

  const parsedSheets: Array<{ name: string; rows: Array<Array<string | number | boolean | null>> }> = [];
  for (const sheet of sheetTargets) {
    const xml = readZipEntryText(bytes, map, sheet.path);
    if (!xml) continue;
    const tree = parseXml(xml);
    const rows: Array<Array<string | number | boolean | null>> = [];
    for (const rowNode of collectByTag(tree, 'row')) {
      const explicitRow = Number.parseInt(rowNode.attrs.r || '', 10);
      const fallbackRowIdx = Number.isFinite(explicitRow) && explicitRow >= 1 ? explicitRow - 1 : rows.length;
      if (fallbackRowIdx >= MAX_SHEET_ROWS) continue;
      let nextCol = 0;
      for (const cellNode of findChildren(rowNode, 'c')) {
        const pos = cellNode.attrs.r ? colRefToIndex(cellNode.attrs.r) : { row: fallbackRowIdx, col: nextCol };
        if (!pos || pos.row >= MAX_SHEET_ROWS || pos.col >= MAX_SHEET_COLS) {
          nextCol += 1;
          continue;
        }
        nextCol = pos.col + 1;
        const type = cellNode.attrs.t || '';
        const vText = findChild(cellNode, 'v')?.text ?? '';
        let val: string | number | boolean | null = null;
        if (type === 's') {
          const idx = Number.parseInt(vText, 10);
          const str = Number.isFinite(idx) && idx >= 0 && idx < sharedStrings.length ? sharedStrings[idx]! : '';
          val = str === '' ? null : coerceCellValue(str);
        } else if (type === 'inlineStr') {
          const isNode = findChild(cellNode, 'is');
          const txt = collectByTag(isNode, 't').map((t) => t.text).join('');
          val = txt === '' ? null : txt;
        } else if (type === 'b') {
          val = vText === '1' || vText.toLowerCase() === 'true';
        } else if (type === 'str' || type === 'e') {
          val = vText === '' ? null : vText;
        } else {
          val = coerceCellValue(vText);
        }
        while (rows.length <= pos.row) rows.push([]);
        const targetRow = rows[pos.row]!;
        while (targetRow.length <= pos.col) targetRow.push(null);
        targetRow[pos.col] = val;
      }
    }
    while (rows.length > 0 && rows[rows.length - 1]!.every((cell) => cell === null)) {
      rows.pop();
    }
    parsedSheets.push({ name: sheet.name, rows: normalizeRectRows(rows) });
  }
  return parsedSheets.length > 0 ? parsedSheets : [{ name: 'Sheet1', rows: [['(空)']] }];
}

const PPTX_IMPORTER_VERSION = 2;

interface SlideBox {
  left: number;
  top: number;
  width: number;
  height: number;
}

interface TransformCtx {
  offX: number;
  offY: number;
  scaleX: number;
  scaleY: number;
}

interface PptxSlideRender {
  id: string;
  titleText: string;
  bgHex: string;
  positionedBlocks: string[];
  flowFallbackBlocks: string[];
}

type ThemeColors = Record<string, string>;

const SLIDE_BLOB_EXT: Record<string, string> = {
  '.png': 'png',
  '.jpg': 'jpg',
  '.jpeg': 'jpg',
  '.gif': 'gif',
  '.webp': 'webp',
  '.svg': 'svg',
};

const PRESET_COLOR_HEX: Record<string, string> = {
  white: '#ffffff',
  black: '#000000',
  red: '#ff0000',
  green: '#008000',
  blue: '#0000ff',
  yellow: '#ffff00',
  gray: '#808080',
  grey: '#808080',
  silver: '#c0c0c0',
  navy: '#000080',
  teal: '#008080',
};

function clampByte(v: number): number {
  return Math.max(0, Math.min(255, Math.round(v)));
}

function rgbToHex(r: number, g: number, b: number): string {
  return `#${[clampByte(r), clampByte(g), clampByte(b)].map((v) => v.toString(16).padStart(2, '0')).join('')}`;
}

function applyColorTransforms(hex: string, colorNode: XmlNode): string {
  let r = Number.parseInt(hex.slice(1, 3), 16);
  let g = Number.parseInt(hex.slice(3, 5), 16);
  let b = Number.parseInt(hex.slice(5, 7), 16);
  for (const mod of colorNode.children) {
    const val = Number.parseFloat(mod.attrs.val || '');
    if (!Number.isFinite(val)) continue;
    const f = val / 100000;
    if (mod.tag === 'lumMod') {
      r *= f;
      g *= f;
      b *= f;
    } else if (mod.tag === 'lumOff') {
      r += 255 * f;
      g += 255 * f;
      b += 255 * f;
    } else if (mod.tag === 'tint') {
      r = r * f + 255 * (1 - f);
      g = g * f + 255 * (1 - f);
      b = b * f + 255 * (1 - f);
    } else if (mod.tag === 'shade') {
      r *= f;
      g *= f;
      b *= f;
    }
  }
  return rgbToHex(r, g, b);
}

function parseColorSpec(node: XmlNode | undefined, theme: ThemeColors): string | null {
  if (!node) return null;
  for (const child of node.children) {
    let base: string | null = null;
    if (child.tag === 'srgbClr' && child.attrs.val && /^[0-9a-f]{6}$/i.test(child.attrs.val)) {
      base = `#${child.attrs.val.toLowerCase()}`;
    } else if (child.tag === 'sysClr' && child.attrs.lastClr && /^[0-9a-f]{6}$/i.test(child.attrs.lastClr)) {
      base = `#${child.attrs.lastClr.toLowerCase()}`;
    } else if (child.tag === 'prstClr' && child.attrs.val) {
      base = PRESET_COLOR_HEX[child.attrs.val.toLowerCase()] ?? null;
    } else if (child.tag === 'schemeClr' && child.attrs.val) {
      base = theme[child.attrs.val] ?? theme[child.attrs.val.toLowerCase()] ?? null;
    }
    if (base) {
      return child.children.length > 0 ? applyColorTransforms(base, child) : base;
    }
  }
  return null;
}

/** Resolve direct `<a:solidFill>` color (never reads `<a:effectLst>` / `<a:outerShdw>` descendants). */
function resolveSolidFillColor(parentNode: XmlNode | undefined, theme: ThemeColors): string | null {
  const solid = findChild(parentNode, 'solidFill');
  return solid ? parseColorSpec(solid, theme) : null;
}

function parseThemeColors(bytes: Uint8Array, map: ZipReadersIndex): ThemeColors {
  const theme: ThemeColors = {
    dk1: '#000000',
    lt1: '#ffffff',
    dk2: '#44546a',
    lt2: '#e7e6e6',
    bg1: '#ffffff',
    tx1: '#000000',
    bg2: '#e7e6e6',
    tx2: '#44546a',
    accent1: '#4472c4',
    accent2: '#ed7d31',
    accent3: '#a5a5a5',
    accent4: '#ffc000',
    accent5: '#5b9bd5',
    accent6: '#70ad47',
    hlink: '#0563c1',
    folHlink: '#954f72',
  };
  const themePath = listZipPaths(map).find((k) => /^ppt\/theme\/theme\d+\.xml$/i.test(k));
  const themeXml = themePath ? readZipEntryText(bytes, map, themePath) : null;
  if (themeXml) {
    const clrScheme = collectByTag(parseXml(themeXml), 'clrScheme')[0];
    if (clrScheme) {
      for (const slot of clrScheme.children) {
        const resolved = parseColorSpec(slot, theme);
        if (resolved) theme[slot.tag] = resolved;
      }
      theme.bg1 = theme.lt1;
      theme.tx1 = theme.dk1;
      theme.bg2 = theme.lt2;
      theme.tx2 = theme.dk2;
    }
  }
  const masterPath = listZipPaths(map).find((k) => /^ppt\/slideMasters\/slideMaster\d+\.xml$/i.test(k));
  const masterXml = masterPath ? readZipEntryText(bytes, map, masterPath) : null;
  if (masterXml) {
    const clrMap = collectByTag(parseXml(masterXml), 'clrMap')[0];
    if (clrMap) {
      for (const logical of ['bg1', 'tx1', 'bg2', 'tx2', 'accent1', 'accent2', 'accent3', 'accent4', 'accent5', 'accent6', 'hlink', 'folHlink']) {
        const mapped = clrMap.attrs[logical];
        if (mapped && theme[mapped]) theme[logical] = theme[mapped]!;
      }
    }
  }
  return theme;
}

function readLocalTransform(xfrmParent: XmlNode | undefined): {
  x: number;
  y: number;
  cx: number;
  cy: number;
  chX: number;
  chY: number;
  chCx: number;
  chCy: number;
  rot: number;
  flipH: boolean;
  flipV: boolean;
} | null {
  const xfrm = collectByTag(xfrmParent, 'xfrm')[0];
  if (!xfrm) return null;
  const off = findChild(xfrm, 'off');
  const ext = findChild(xfrm, 'ext');
  if (!off || !ext) return null;
  const x = Number.parseFloat(off.attrs.x || '0') || 0;
  const y = Number.parseFloat(off.attrs.y || '0') || 0;
  const cx = Number.parseFloat(ext.attrs.cx || '0') || 0;
  const cy = Number.parseFloat(ext.attrs.cy || '0') || 0;
  const chOff = findChild(xfrm, 'chOff');
  const chExt = findChild(xfrm, 'chExt');
  const chX = chOff ? Number.parseFloat(chOff.attrs.x || String(x)) || 0 : x;
  const chY = chOff ? Number.parseFloat(chOff.attrs.y || String(y)) || 0 : y;
  const chCx = chExt ? Number.parseFloat(chExt.attrs.cx || String(cx)) || cx : cx;
  const chCy = chExt ? Number.parseFloat(chExt.attrs.cy || String(cy)) || cy : cy;
  const rot = Number.parseInt(xfrm.attrs.rot || '0', 10) || 0;
  const flipH = xfrm.attrs.flipH === '1' || xfrm.attrs.flipH === 'true';
  const flipV = xfrm.attrs.flipV === '1' || xfrm.attrs.flipV === 'true';
  return { x, y, cx, cy, chX, chY, chCx, chCy, rot, flipH, flipV };
}

function mapBoxToCanvas(
  raw: { x: number; y: number; cx: number; cy: number },
  ctx: TransformCtx,
  canvasW: number,
  canvasH: number,
): SlideBox | null {
  if (raw.cx <= 0 || raw.cy <= 0) return null;
  const rawLeft = Math.round(ctx.offX + raw.x * ctx.scaleX);
  const rawTop = Math.round(ctx.offY + raw.y * ctx.scaleY);
  const rawWidth = Math.round(raw.cx * ctx.scaleX);
  const rawHeight = Math.round(raw.cy * ctx.scaleY);
  if (rawWidth < 2 || rawHeight < 2) return null;
  const left = Math.max(0, Math.min(canvasW - 16, rawLeft));
  const top = Math.max(0, Math.min(canvasH - 16, rawTop));
  const width = Math.max(8, Math.min(canvasW - left, rawWidth));
  const height = Math.max(8, Math.min(canvasH - top, rawHeight));
  return { left, top, width, height };
}

interface TextStyleSpec {
  sizePx?: number;
  bold?: boolean;
  italic?: boolean;
  color?: string;
}

function readRPrSpec(node: XmlNode | undefined, scaleY: number, theme: ThemeColors): TextStyleSpec {
  if (!node) return {};
  const sz = Number.parseInt(node.attrs.sz || '', 10);
  const sizePx = Number.isFinite(sz) && sz > 0
    ? Math.max(12, Math.min(144, Math.round((sz / 100) * scaleY * 12700)))
    : undefined;
  const bold = node.attrs.b === '1' || node.attrs.b === 'true' ? true : node.attrs.b === '0' ? false : undefined;
  const italic = node.attrs.i === '1' || node.attrs.i === 'true' ? true : node.attrs.i === '0' ? false : undefined;
  const color = resolveSolidFillColor(node, theme) ?? undefined;
  return { sizePx, bold, italic, color };
}

function mergeStyleSpecs(...specs: TextStyleSpec[]): TextStyleSpec {
  const out: TextStyleSpec = {};
  for (const s of specs) {
    if (s.sizePx !== undefined) out.sizePx = s.sizePx;
    if (s.bold !== undefined) out.bold = s.bold;
    if (s.italic !== undefined) out.italic = s.italic;
    if (s.color !== undefined) out.color = s.color;
  }
  return out;
}

function listStyleDefRPr(lstStyle: XmlNode | undefined, levelIdx: number): XmlNode | undefined {
  if (!lstStyle) return undefined;
  const lvlTag = `lvl${levelIdx + 1}pPr`;
  const lvlNode = findChild(lstStyle, lvlTag);
  const defNode = findChild(lstStyle, 'defPPr');
  return findChild(lvlNode, 'defRPr') ?? findChild(defNode, 'defRPr');
}

function extractParagraphsHtml(
  txBody: XmlNode,
  scaleY: number,
  phType: string | undefined,
  theme: ThemeColors,
): { html: string; plainLines: string[] } {
  const parts: string[] = [];
  const plainLines: string[] = [];
  const lstStyle = findChild(txBody, 'lstStyle');
  let inList = false;

  const closeList = () => {
    if (inList) {
      parts.push('</ul>');
      inList = false;
    }
  };

  for (const p of findChildren(txBody, 'p')) {
    const pPr = findChild(p, 'pPr');
    const lvl = Number.parseInt(pPr?.attrs.lvl || '0', 10) || 0;
    const isBullet = Boolean(findChild(pPr, 'buChar') || findChild(pPr, 'buAutoNum'));
    const algn = pPr?.attrs.algn;
    const alignCss = algn === 'ctr' ? 'text-align:center;' : algn === 'r' ? 'text-align:right;' : '';
    const spcPctVal = Number.parseInt(findChild(findChild(pPr, 'lnSpc'), 'spcPct')?.attrs.val || '', 10);
    const lineHeight = Number.isFinite(spcPctVal) && spcPctVal > 50000 && spcPctVal <= 300000
      ? +(spcPctVal / 100000).toFixed(2)
      : 1.2;
    const spcAftPts = Number.parseInt(findChild(findChild(pPr, 'spcAft'), 'spcPts')?.attrs.val || '', 10);
    const marginBottomPx = Number.isFinite(spcAftPts) && spcAftPts > 0
      ? Math.max(0, Math.round((spcAftPts / 100) * scaleY * 12700))
      : 0;
    const spcBefPts = Number.parseInt(findChild(findChild(pPr, 'spcBef'), 'spcPts')?.attrs.val || '', 10);
    const marginTopPx = Number.isFinite(spcBefPts) && spcBefPts > 0
      ? Math.max(0, Math.round((spcBefPts / 100) * scaleY * 12700))
      : 0;

    const lstSpec = readRPrSpec(listStyleDefRPr(lstStyle, lvl), scaleY, theme);
    const defSpec = readRPrSpec(findChild(pPr, 'defRPr'), scaleY, theme);
    const endSpec = readRPrSpec(findChild(p, 'endParaRPr'), scaleY, theme);
    const pBaseSpec = mergeStyleSpecs(lstSpec, defSpec, endSpec);

    const parsedRuns: Array<{ text: string; spec: TextStyleSpec }> = [];
    const plainRuns: string[] = [];

    for (const child of p.children) {
      if (child.tag === 'br') {
        parsedRuns.push({ text: ' ', spec: pBaseSpec });
        plainRuns.push(' ');
        continue;
      }
      if (child.tag !== 'r' && child.tag !== 'fld') continue;
      const text = findChild(child, 't')?.text ?? '';
      if (!text) continue;
      plainRuns.push(text);
      const runSpec = mergeStyleSpecs(pBaseSpec, readRPrSpec(findChild(child, 'rPr'), scaleY, theme));
      parsedRuns.push({ text, spec: runSpec });
    }

    const lineText = plainRuns.join('').trim();
    if (!lineText) continue;
    plainLines.push(lineText);

    const firstSpec = parsedRuns[0]?.spec ?? pBaseSpec;
    const defFontPx = phType === 'ctrTitle' || phType === 'title' ? 54 : phType === 'subTitle' ? 34 : 28;
    const blockSizePx = firstSpec.sizePx ?? pBaseSpec.sizePx ?? defFontPx;
    const blockColor = firstSpec.color ?? pBaseSpec.color;
    const blockBold = firstSpec.bold ?? pBaseSpec.bold;
    const blockItalic = firstSpec.italic ?? pBaseSpec.italic;

    // Emit allowed inline marks only when a run differs from the block style (never emit font-size on <span>).
    const runsHtml = parsedRuns.map(({ text, spec }) => {
      let inner = escapeHtml(text);
      if (spec.color && spec.color !== blockColor) {
        inner = `<span style="color:${spec.color}">${inner}</span>`;
      }
      if (spec.bold && !blockBold) {
        inner = `<b>${inner}</b>`;
      }
      if (spec.italic && !blockItalic) {
        inner = `<i>${inner}</i>`;
      }
      return inner;
    });

    const blockStyles = [
      `margin:${marginTopPx}px 0 ${marginBottomPx}px 0`,
      `font-size:${blockSizePx}px`,
      `line-height:${lineHeight}`,
    ];
    if (blockColor) blockStyles.push(`color:${blockColor}`);
    if (blockBold) blockStyles.push('font-weight:700');
    if (blockItalic) blockStyles.push('font-style:italic');
    if (alignCss) blockStyles.push(alignCss.replace(/;$/, ''));

    if (isBullet) {
      if (!inList) {
        parts.push(`<ul style="margin:0;padding-left:32px;font-size:${blockSizePx}px;line-height:${lineHeight}${blockColor ? `;color:${blockColor}` : ''}">`);
        inList = true;
      }
      parts.push(`<li style="${alignCss}">${runsHtml.join('')}</li>`);
    } else {
      closeList();
      const tag = phType === 'ctrTitle' || phType === 'title' ? 'h2' : 'p';
      parts.push(`<${tag} style="${blockStyles.join(';')}">${runsHtml.join('')}</${tag}>`);
    }
  }
  closeList();
  return { html: parts.join('\n'), plainLines };
}

function buildTableHtml(tblNode: XmlNode, scaleY: number, theme: ThemeColors): { html: string; rowsCount: number } {
  const trNodes = findChildren(tblNode, 'tr').slice(0, 100);
  if (trNodes.length === 0) return { html: '', rowsCount: 0 };

  let tableFontPx = 26;
  const rowsHtml: string[] = [];
  trNodes.forEach((tr, rIdx) => {
    const cells = findChildren(tr, 'tc').slice(0, 64);
    if (cells.length === 0) return;
    const tag = rIdx === 0 ? 'th' : 'td';
    const cellsHtml = cells.map((tc) => {
      const tcPr = findChild(tc, 'tcPr');
      const cellFill = resolveSolidFillColor(tcPr, theme) ?? (rIdx === 0 ? '#eef3f0' : '#ffffff');
      const txBody = findChild(tc, 'txBody');
      const firstP = findChild(txBody, 'p');
      const pPr = findChild(firstP, 'pPr');
      const algn = pPr?.attrs.algn;
      const align = algn === 'ctr' ? 'center' : algn === 'r' ? 'right' : 'left';
      const firstRun = findChild(firstP, 'r');
      const spec = mergeStyleSpecs(
        readRPrSpec(findChild(pPr, 'defRPr'), scaleY, theme),
        readRPrSpec(findChild(firstRun, 'rPr'), scaleY, theme),
      );
      if (rIdx === 0 && spec.sizePx) {
        tableFontPx = Math.max(16, Math.min(34, spec.sizePx));
      }
      const textColor = spec.color ?? (rIdx === 0 && cellFill !== '#eef3f0' ? '#ffffff' : '#172b3b');
      const weightCss = spec.bold || rIdx === 0 ? ';font-weight:700' : '';
      const txt = collectByTag(tc, 't').map((t) => t.text).join(' ').trim();
      const cellStyle = `padding:10px 14px;background:${cellFill};color:${textColor};text-align:${align}${weightCss}`;
      return `<${tag} style="${cellStyle}">${escapeHtml(txt || ' ')}</${tag}>`;
    });
    rowsHtml.push(`<tr>${cellsHtml.join('')}</tr>`);
  });
  if (rowsHtml.length === 0) return { html: '', rowsCount: 0 };
  return {
    html: `<table style="width:100%;font-size:${tableFontPx}px;border:1px solid #d5ded8">\n${rowsHtml.join('\n')}\n</table>`,
    rowsCount: rowsHtml.length,
  };
}

function buildClipPolygonCss(
  spPr: XmlNode | undefined,
  local: { rot: number; flipH: boolean; flipV: boolean },
): string | null {
  const custGeom = findChild(spPr, 'custGeom');
  const pathNode = collectByTag(custGeom, 'path')[0];
  if (!pathNode) return null;
  const w = Number.parseFloat(pathNode.attrs.w || '0');
  const h = Number.parseFloat(pathNode.attrs.h || '0');
  if (!Number.isFinite(w) || w <= 0 || !Number.isFinite(h) || h <= 0) return null;

  const rawPts: Array<{ x: number; y: number }> = [];
  for (const cmd of pathNode.children) {
    if (cmd.tag === 'moveTo' || cmd.tag === 'lnTo') {
      const pt = findChild(cmd, 'pt');
      if (pt) {
        const x = Number.parseFloat(pt.attrs.x || '');
        const y = Number.parseFloat(pt.attrs.y || '');
        if (Number.isFinite(x) && Number.isFinite(y)) {
          rawPts.push({ x, y });
        }
      }
    }
  }
  if (rawPts.length < 3 || rawPts.length > 64) return null;
  // Deduplicate closing vertex when identical to first point.
  const pts = rawPts.length > 3 && rawPts[rawPts.length - 1]!.x === rawPts[0]!.x && rawPts[rawPts.length - 1]!.y === rawPts[0]!.y
    ? rawPts.slice(0, -1)
    : rawPts;
  if (pts.length < 3) return null;

  const rotSteps = Math.round(local.rot / 5400000) % 4;
  const formatted = pts.map(({ x, y }) => {
    let nx = x / w;
    let ny = y / h;
    if (local.flipH) nx = 1 - nx;
    if (local.flipV) ny = 1 - ny;
    if (rotSteps === 1) {
      const ox = nx;
      nx = 1 - ny;
      ny = ox;
    } else if (rotSteps === 2) {
      nx = 1 - nx;
      ny = 1 - ny;
    } else if (rotSteps === 3) {
      const ox = nx;
      nx = ny;
      ny = 1 - ox;
    }
    return `${+(nx * 100).toFixed(2)}% ${+(ny * 100).toFixed(2)}%`;
  });
  return `polygon(${formatted.join(', ')})`;
}

function readBorderCss(spPr: XmlNode | undefined, scaleY: number, theme: ThemeColors): string | null {
  const ln = findChild(spPr, 'ln');
  if (!ln || findChild(ln, 'noFill')) return null;
  const color = resolveSolidFillColor(ln, theme);
  if (!color) return null;
  const wEmu = Number.parseInt(ln.attrs.w || '12700', 10) || 12700;
  const px = Math.max(1, Math.min(12, Math.round(wEmu * scaleY)));
  return `${px}px solid ${color}`;
}

function readRadiusCss(spPr: XmlNode | undefined, box: SlideBox): string | null {
  const prstGeom = findChild(spPr, 'prstGeom');
  const prst = prstGeom?.attrs.prst;
  if (prst === 'ellipse') return '50%';
  if (prst === 'roundRect') {
    const gd = collectByTag(prstGeom, 'gd').find((node) => node.attrs.name === 'adj');
    const match = /val\s+(\d+)/i.exec(gd?.attrs.fmla || '');
    if (match) {
      const val = Number.parseInt(match[1]!, 10);
      if (val === 0) return null;
      const radiusPx = Math.max(2, Math.round(Math.min(box.width, box.height) * (val / 100000)));
      return `${radiusPx}px`;
    }
    return '10px';
  }
  return null;
}

function readPaddingAndAnchorCss(
  txBody: XmlNode | undefined,
  hasBoxPaint: boolean,
  isEllipse: boolean,
  scaleX: number,
  scaleY: number,
): { paddingCss: string; flexCss: string; anchor: 't' | 'ctr' | 'b' } {
  const bodyPr = findChild(txBody, 'bodyPr');
  const anchorRaw = bodyPr?.attrs.anchor;
  const anchor: 't' | 'ctr' | 'b' = anchorRaw === 'ctr' ? 'ctr' : anchorRaw === 'b' ? 'b' : 't';
  let flexCss = '';
  if (anchor === 'ctr') flexCss = ';display:flex;flex-direction:column;justify-content:center';
  else if (anchor === 'b') flexCss = ';display:flex;flex-direction:column;justify-content:end';

  if (isEllipse) {
    return { paddingCss: '', flexCss, anchor };
  }
  const hasExplicitIns = Boolean(
    bodyPr && (bodyPr.attrs.lIns !== undefined || bodyPr.attrs.rIns !== undefined || bodyPr.attrs.tIns !== undefined || bodyPr.attrs.bIns !== undefined),
  );
  if (!hasExplicitIns && !hasBoxPaint) {
    return { paddingCss: '', flexCss, anchor };
  }
  const defH = hasBoxPaint ? 91440 : 0;
  const defV = hasBoxPaint ? 45720 : 0;
  const readIns = (raw: string | undefined, def: number, scale: number) => {
    const val = raw !== undefined ? Number.parseInt(raw, 10) : def;
    return Number.isFinite(val) && val > 0 ? Math.min(48, Math.round(val * scale)) : 0;
  };
  const l = readIns(bodyPr?.attrs.lIns, defH, scaleX);
  const r = readIns(bodyPr?.attrs.rIns, defH, scaleX);
  const t = readIns(bodyPr?.attrs.tIns, defV, scaleY);
  const b = readIns(bodyPr?.attrs.bIns, defV, scaleY);
  const paddingCss = l || r || t || b ? `;padding:${t}px ${r}px ${b}px ${l}px` : '';
  return { paddingCss, flexCss, anchor };
}

function chunkPinnedChildren(elements: string[], canvasW: number, canvasH: number): string[] {
  if (elements.length <= MAX_PINNED_PER_HOST) return elements;
  const out: string[] = elements.slice(0, MAX_PINNED_PER_HOST - 1);
  for (let i = MAX_PINNED_PER_HOST - 1; i < elements.length; i += MAX_PINNED_PER_HOST) {
    const group = elements.slice(i, i + MAX_PINNED_PER_HOST);
    out.push(
      `<div style="position:absolute;left:0px;top:0px;width:${canvasW}px;height:${canvasH}px">\n${group.join('\n')}\n</div>`,
    );
  }
  return out;
}

/** Extract slides, theme colors, layout chrome, images, tables, and styled text from a `.pptx` buffer. */
export async function importPptxIntoSlides(
  root: string,
  title: string,
  bytes: Uint8Array,
  deps: ImporterDeps = {},
): Promise<{ slideCount: number; size: '16:9' | '4:3'; blobCount: number }> {
  const { map } = indexZipEntries(bytes);
  const theme = parseThemeColors(bytes, map);
  const presXml = readZipEntryText(bytes, map, 'ppt/presentation.xml');
  let deckCx = 12192000;
  let deckCy = 6858000;
  const slidePaths: string[] = [];

  if (presXml) {
    const presTree = parseXml(presXml);
    const sldSz = collectByTag(presTree, 'sldSz')[0];
    const cx = Number.parseInt(sldSz?.attrs.cx || '', 10);
    const cy = Number.parseInt(sldSz?.attrs.cy || '', 10);
    if (Number.isFinite(cx) && cx > 0 && Number.isFinite(cy) && cy > 0) {
      deckCx = cx;
      deckCy = cy;
    }
    const rels = parseRelsMap(bytes, map, 'ppt/_rels/presentation.xml.rels', 'ppt');
    for (const sldId of collectByTag(presTree, 'sldId')) {
      const rid = sldId.attrs['r:id'];
      const target = rid ? rels.get(rid) : undefined;
      if (target && hasZipEntry(map, target)) slidePaths.push(target);
    }
  }
  if (slidePaths.length === 0) {
    const found = listZipPaths(map)
      .filter((key) => /^ppt\/slides\/slide\d+\.xml$/i.test(key))
      .sort((a, b) => a.localeCompare(b, undefined, { numeric: true }));
    slidePaths.push(...found);
  }

  const size: '16:9' | '4:3' = deckCx / deckCy <= 1.5 ? '4:3' : '16:9';
  const canvasW = size === '4:3' ? 1440 : 1920;
  const canvasH = 1080;
  const baseScaleX = canvasW / deckCx;
  const baseScaleY = canvasH / deckCy;

  const projectDir = join(root, 'project');
  const slidesDir = join(projectDir, 'slides');
  const blobsDir = join(root, '_blobs');
  await mkdir(slidesDir, { recursive: true });
  await mkdir(blobsDir, { recursive: true });

  const writtenBlobs = new Set<string>();
  const storeBlob = async (blobBytes: Uint8Array, sourceExt: string): Promise<string | null> => {
    const webExt = SLIDE_BLOB_EXT[sourceExt.toLowerCase()];
    if (!webExt) return null;
    const id = createHash('sha256').update(blobBytes).digest('hex').slice(0, 32);
    if (!writtenBlobs.has(id)) {
      await writeFile(join(blobsDir, `${id}.${webExt}`), blobBytes);
      writtenBlobs.add(id);
    }
    return `/_blob/${id}`;
  };

  const compileSlide = deps.compileSlide ?? (await loadUpstreamCompileSlide());
  const slideIds: string[] = [];

  for (let i = 0; i < slidePaths.length; i += 1) {
    const slidePath = slidePaths[i]!;
    const slideXml = readZipEntryText(bytes, map, slidePath);
    if (!slideXml) continue;
    const slideId = `s-${String(slideIds.length + 1).padStart(2, '0')}`;
    const slideTree = parseXml(slideXml);
    const slideDir = posix.dirname(slidePath);
    const slideBase = posix.basename(slidePath);
    const rels = parseRelsMap(bytes, map, `${slideDir}/_rels/${slideBase}.rels`, slideDir);

    const sldRoot = findChild(slideTree, 'sld') ?? slideTree.children[0];
    const cSld = findChild(sldRoot, 'cSld');
    const bgHex = resolveSolidFillColor(findChild(findChild(cSld, 'bg'), 'bgPr'), theme) ?? '#ffffff';

    const renderData: PptxSlideRender = {
      id: slideId,
      titleText: '',
      bgHex,
      positionedBlocks: [],
      flowFallbackBlocks: [],
    };

    const walkTree = async (
      container: XmlNode | undefined,
      ctx: TransformCtx,
      activeRels: Map<string, string>,
      layoutOnly: boolean,
    ): Promise<void> => {
      if (!container) return;
      for (const child of container.children) {
        if (child.tag === 'grpSp') {
          const spPr = findChild(child, 'grpSpPr');
          const local = readLocalTransform(spPr);
          if (local && local.cx > 0 && local.cy > 0 && local.chCx > 0 && local.chCy > 0) {
            const grpScaleX = (local.cx * ctx.scaleX) / local.chCx;
            const grpScaleY = (local.cy * ctx.scaleY) / local.chCy;
            const nextCtx: TransformCtx = {
              offX: ctx.offX + local.x * ctx.scaleX - local.chX * grpScaleX,
              offY: ctx.offY + local.y * ctx.scaleY - local.chY * grpScaleY,
              scaleX: grpScaleX,
              scaleY: grpScaleY,
            };
            await walkTree(child, nextCtx, activeRels, layoutOnly);
          } else {
            await walkTree(child, ctx, activeRels, layoutOnly);
          }
          continue;
        }

        if (child.tag === 'cxnSp') {
          const nvPr = findChild(findChild(child, 'nvCxnSpPr'), 'nvPr');
          if (layoutOnly && collectByTag(nvPr, 'ph').length > 0) continue;
          const spPr = findChild(child, 'spPr');
          const local = readLocalTransform(spPr);
          const ln = findChild(spPr, 'ln');
          const lnColor = ln && !findChild(ln, 'noFill') ? resolveSolidFillColor(ln, theme) : null;
          if (local && lnColor && (local.cx > 0 || local.cy > 0)) {
            const wEmu = Number.parseInt(ln?.attrs.w || '12700', 10) || 12700;
            const thickPx = Math.max(2, Math.min(16, Math.round(wEmu * ctx.scaleY)));
            const left = Math.max(0, Math.round(ctx.offX + local.x * ctx.scaleX));
            const top = Math.max(0, Math.round(ctx.offY + local.y * ctx.scaleY));
            const width = Math.max(thickPx, Math.min(canvasW - left, Math.round(local.cx * ctx.scaleX) || thickPx));
            const height = Math.max(thickPx, Math.min(canvasH - top, Math.round(local.cy * ctx.scaleY) || thickPx));
            renderData.positionedBlocks.push(
              `<div style="position:absolute;left:${left}px;top:${top}px;width:${width}px;height:${height}px;background:${lnColor}"></div>`,
            );
          }
          continue;
        }

        if (child.tag === 'pic') {
          const nvPr = findChild(findChild(child, 'nvPicPr'), 'nvPr');
          if (layoutOnly && collectByTag(nvPr, 'ph').length > 0) continue;
          const spPr = findChild(child, 'spPr');
          const local = readLocalTransform(spPr);
          const box = local ? mapBoxToCanvas(local, ctx, canvasW, canvasH) : null;
          const blipFill = findChild(child, 'blipFill');
          const blip = findChild(blipFill, 'blip') ?? collectByTag(child, 'blip')[0];
          const rid = blip?.attrs['r:embed'] || blip?.attrs['r:link'];
          const mediaPath = rid ? activeRels.get(rid) : undefined;
          const mediaBytes = mediaPath ? readZipEntryBytes(bytes, map, mediaPath) : null;
          if (box && mediaBytes && mediaPath) {
            const blobRef = await storeBlob(mediaBytes, extname(mediaPath));
            if (blobRef) {
              const alphaAmt = Number.parseInt(collectByTag(blip, 'alphaModFix')[0]?.attrs.amt || '', 10);
              const opacityCss = Number.isFinite(alphaAmt) && alphaAmt > 0 && alphaAmt < 100000
                ? `;opacity:${+(alphaAmt / 100000).toFixed(3)}`
                : '';
              const srcRect = findChild(blipFill, 'srcRect');
              const hasCrop = Boolean(srcRect && Object.keys(srcRect.attrs).length > 0);
              const fitMode = hasCrop || box.width >= canvasW * 0.95 ? 'cover' : 'contain';
              renderData.positionedBlocks.push(
                `<div style="position:absolute;left:${box.left}px;top:${box.top}px;width:${box.width}px;height:${box.height}px${opacityCss}"><img src="${blobRef}" alt="" style="width:${box.width}px;height:${box.height}px;object-fit:${fitMode}"></div>`,
              );
              if (!layoutOnly) {
                renderData.flowFallbackBlocks.push(
                  `<img src="${blobRef}" alt="" style="width:640px;height:360px;object-fit:contain">`,
                );
              }
            }
          }
          continue;
        }

        if (child.tag === 'graphicFrame') {
          const nvPr = findChild(findChild(child, 'nvGraphicFramePr'), 'nvPr');
          if (layoutOnly && collectByTag(nvPr, 'ph').length > 0) continue;
          const local = readLocalTransform(child);
          const box = local ? mapBoxToCanvas(local, ctx, canvasW, canvasH) : null;
          const tblNode = collectByTag(child, 'tbl')[0];
          if (tblNode) {
            const { html } = buildTableHtml(tblNode, ctx.scaleY, theme);
            if (html) {
              if (box) {
                renderData.positionedBlocks.push(
                  `<div style="position:absolute;left:${box.left}px;top:${box.top}px;width:${box.width}px">${html}</div>`,
                );
              }
              renderData.flowFallbackBlocks.push(html);
            }
          }
          continue;
        }

        if (child.tag === 'sp') {
          const nvSpPr = findChild(child, 'nvSpPr');
          const phNode = collectByTag(findChild(nvSpPr, 'nvPr'), 'ph')[0];
          if (layoutOnly && phNode) continue;
          const phType = phNode?.attrs.type;
          const spPr = findChild(child, 'spPr');
          const local = readLocalTransform(spPr);
          const box = local ? mapBoxToCanvas(local, ctx, canvasW, canvasH) : null;
          const fillHex = resolveSolidFillColor(spPr, theme);
          const borderCss = readBorderCss(spPr, ctx.scaleY, theme);
          const radiusCss = box ? readRadiusCss(spPr, box) : null;
          const clipCss = local ? buildClipPolygonCss(spPr, local) : null;
          const isEllipse = findChild(spPr, 'prstGeom')?.attrs.prst === 'ellipse';
          const txBody = findChild(child, 'txBody');
          const extracted = txBody
            ? extractParagraphsHtml(txBody, ctx.scaleY, phType, theme)
            : { html: '', plainLines: [] };

          if (!layoutOnly && !renderData.titleText && extracted.plainLines.length > 0 && (phType === 'ctrTitle' || phType === 'title' || renderData.flowFallbackBlocks.length === 0)) {
            renderData.titleText = extracted.plainLines[0]!;
          }

          if (extracted.html && box) {
            const hasPaint = Boolean(fillHex || borderCss);
            const { paddingCss, flexCss, anchor } = readPaddingAndAnchorCss(txBody, hasPaint, isEllipse, ctx.scaleX, ctx.scaleY);
            const useFixedHeight = hasPaint || anchor !== 't';
            const styleParts = [
              'position:absolute',
              `left:${box.left}px`,
              `top:${box.top}px`,
              `width:${box.width}px`,
            ];
            if (useFixedHeight) styleParts.push(`height:${box.height}px`);
            if (fillHex) styleParts.push(`background:${fillHex}`);
            if (borderCss) styleParts.push(`border:${borderCss}`);
            if (radiusCss) styleParts.push(`border-radius:${radiusCss}`);
            if (clipCss) styleParts.push(`clip-path:${clipCss}`);
            renderData.positionedBlocks.push(
              `<div style="${styleParts.join(';')}${paddingCss}${flexCss}">\n${extracted.html}\n</div>`,
            );
            if (!layoutOnly) {
              renderData.flowFallbackBlocks.push(extracted.html);
            }
          } else if (extracted.html && !layoutOnly) {
            renderData.flowFallbackBlocks.push(extracted.html);
          } else if ((fillHex || borderCss) && box && (box.width * box.height < canvasW * canvasH * 0.9 || Boolean(clipCss))) {
            const styleParts = [
              'position:absolute',
              `left:${box.left}px`,
              `top:${box.top}px`,
              `width:${box.width}px`,
              `height:${box.height}px`,
            ];
            if (fillHex) styleParts.push(`background:${fillHex}`);
            if (borderCss) styleParts.push(`border:${borderCss}`);
            if (radiusCss) styleParts.push(`border-radius:${radiusCss}`);
            if (clipCss) styleParts.push(`clip-path:${clipCss}`);
            renderData.positionedBlocks.push(`<div style="${styleParts.join(';')}"></div>`);
          }
        }
      }
    };

    const identityCtx: TransformCtx = { offX: 0, offY: 0, scaleX: baseScaleX, scaleY: baseScaleY };

    // 1. Render non-placeholder decorative chrome from linked slideLayout behind slide shapes.
    const layoutPath = [...rels.values()].find((target) => /^ppt\/slideLayouts\/slideLayout\d+\.xml$/i.test(target));
    if (layoutPath) {
      const layoutXml = readZipEntryText(bytes, map, layoutPath);
      if (layoutXml) {
        const layoutTree = parseXml(layoutXml);
        const layoutDir = posix.dirname(layoutPath);
        const layoutBase = posix.basename(layoutPath);
        const layoutRels = parseRelsMap(bytes, map, `${layoutDir}/_rels/${layoutBase}.rels`, layoutDir);
        const layoutSpTree = collectByTag(layoutTree, 'spTree')[0];
        await walkTree(layoutSpTree, identityCtx, layoutRels, true);
      }
    }

    // 2. Render the slide's own shapes, charts, tables, and text boxes on top.
    const spTree = collectByTag(slideTree, 'spTree')[0];
    await walkTree(spTree, identityCtx, rels, false);

    const sectionChildren = chunkPinnedChildren(renderData.positionedBlocks, canvasW, canvasH);
    let finalHtml = `<section id="${slideId}" style="background:${bgHex};color:#1a1a1a">\n${sectionChildren.join('\n')}\n</section>\n`;

    if (sectionChildren.length === 0) {
      const fallbackHeading = escapeHtml(renderData.titleText || `${title} (${slideId})`);
      finalHtml = `<section id="${slideId}" style="background:${bgHex};color:#1a1a1a;padding:96px;display:flex;flex-direction:column;gap:24px">\n<h2>${fallbackHeading}</h2>\n</section>\n`;
    } else if (compileSlide) {
      const check = compileSlide(finalHtml, { id: slideId, lints: false });
      const hasError = check.held || check.diagnostics.some((d) => d.level === 'error');
      if (hasError) {
        const flowParts = renderData.flowFallbackBlocks.length > 0
          ? renderData.flowFallbackBlocks
          : [`<h2>${escapeHtml(renderData.titleText || title)}</h2>`];
        finalHtml = `<section id="${slideId}" style="background:${bgHex};color:#1a1a1a;padding:72px;display:flex;flex-direction:column;gap:20px">\n${flowParts.join('\n')}\n</section>\n`;
      }
    }

    await writeFile(join(slidesDir, `${slideId}.html`), finalHtml, 'utf8');
    slideIds.push(slideId);
  }

  const deckCssPath = join(projectDir, 'deck.css');
  if (!existsSync(deckCssPath)) {
    await writeFile(deckCssPath, 'section {\n  background: #ffffff;\n  color: #1a1a1a;\n}\n', 'utf8');
  }
  const deckJson = {
    v: 5,
    capstoneImporterVersion: PPTX_IMPORTER_VERSION,
    createdOnFiles: { v: 1, at: new Date().toISOString() },
    lists: 'css',
    format: { v: 1, shared: ['project/deck.css'] },
    size,
    title: title || '演示文稿',
    order: slideIds,
    sections: {},
    faces: {},
    designSystems: [],
    attachments: {},
  };
  await writeFile(join(projectDir, 'deck.json'), `${JSON.stringify(deckJson, null, 2)}\n`, 'utf8');
  return { slideCount: slideIds.length, size, blobCount: writtenBlobs.size };
}

async function loadUpstreamCompileSlide(): Promise<CompileSlideLike | undefined> {
  try {
    const mod = await import('../../upstream/packages/slides-core/src/compile.ts');
    return typeof mod.compileSlide === 'function' ? (mod.compileSlide as CompileSlideLike) : undefined;
  } catch {
    return undefined;
  }
}

async function defaultCreateSheetStore(options: { root: string; title: string }): Promise<SheetStoreLike> {
  const mod = await import('../../upstream/packages/type-server/src/sheets/store.ts');
  return new mod.SheetStore({ root: options.root, title: options.title, watch: 'none' }) as SheetStoreLike;
}

async function defaultImportDocs(input: {
  root: string;
  title: string;
  fileName: string;
  bytes: Uint8Array;
  overwriteIfEmpty: boolean;
}): Promise<boolean> {
  const { DocStore } = await import('../../upstream/packages/type-server/src/docs/store.ts');
  const { readImport, importIntoDoc } = await import('../../upstream/packages/type-server/src/docs/import.ts');
  const docDir = join(input.root, 'doc');
  const store = DocStore.open(docDir);
  if (input.overwriteIfEmpty) {
    const tabIds = store.tabIds();
    const first = tabIds.length === 1 ? store.doc(tabIds[0]!) : null;
    const isBlank = Boolean(
      first &&
        first.blocks.length === 1 &&
        first.blocks[0]!.type === 'paragraph' &&
        !first.blocks[0]!.inline?.length &&
        !first.blocks[0]!.attrs?.heading,
    );
    if (!isBlank) return false;
  }
  const imported = await readImport(input.fileName, input.bytes);
  importIntoDoc(store, imported, { tabName: imported.name, bytes: input.bytes.byteLength });
  return true;
}

function buildSheetEditsFromTables(
  tables: Array<{ name: string; rows: Array<Array<string | number | boolean | null>> }>,
  existingRevision: number,
  onRunBatch: (base: number, edits: unknown[]) => number,
): void {
  let rev = existingRevision;
  const usedNames = new Set<string>();
  tables.forEach((sheet, idx) => {
    let targetName = sanitizeSheetTabName(sheet.name, `Sheet${idx + 1}`);
    if (usedNames.has(targetName.toLowerCase())) {
      targetName = sanitizeSheetTabName(`${targetName.slice(0, 26)}_${idx + 1}`);
    }
    usedNames.add(targetName.toLowerCase());

    const initEdits: unknown[] = [];
    if (idx === 0) {
      if (targetName !== 'Sheet1') {
        initEdits.push({ kind: 'renameSheet', sheet: 'Sheet1', name: targetName });
      }
    } else {
      initEdits.push({ kind: 'addSheet', name: targetName });
    }
    if (initEdits.length > 0) {
      rev = onRunBatch(rev, initEdits);
    }

    for (let offset = 0; offset < sheet.rows.length; offset += SHEET_BATCH_ROWS) {
      const slice = sheet.rows.slice(offset, offset + SHEET_BATCH_ROWS);
      rev = onRunBatch(rev, [
        {
          kind: 'writeCells',
          sheet: targetName,
          topLeft: `A${offset + 1}`,
          rows: slice,
        },
      ]);
    }
  });
}

/** Populate an Open Artifacts workspace folder with real product content (`page`, `docs`, `sheets`, `slides`). */
export async function importProductIntoArtifact(
  root: string,
  input: ImportProductInput,
  deps: ImporterDeps = {},
): Promise<ImportProductResult> {
  const bytes = input.contentBytes
    ?? (typeof input.content === 'string' && input.content.length > 0 ? Buffer.from(input.content, 'utf8') : undefined);
  const overwriteIfEmpty = Boolean(input.overwriteIfEmpty);

  if (input.type === 'page') {
    const htmlPath = join(root, 'index.html');
    const htmlText = bytes ? Buffer.from(bytes).toString('utf8') : undefined;
    if (!htmlText || !htmlText.trim()) return { imported: false, kind: 'page' };
    if (overwriteIfEmpty && existsSync(htmlPath)) {
      const existing = await readFile(htmlPath, 'utf8').catch(() => '');
      if (existing.trim().length > 0 && !existing.includes(STARTER_PAGE_MARKER)) {
        return { imported: false, kind: 'page' };
      }
    }
    await mkdir(root, { recursive: true, mode: 0o700 });
    await writeFile(htmlPath, htmlText, 'utf8');
    return { imported: true, kind: 'page' };
  }

  if (!bytes || bytes.byteLength === 0) {
    return { imported: false, kind: input.type };
  }

  const fileName = (input.fileName || '').trim();
  const ext = extname(fileName).toLowerCase();

  if (input.type === 'slides' && (ext === '.pptx' || !ext)) {
    const deckJsonPath = join(root, 'project/deck.json');
    if (overwriteIfEmpty && existsSync(deckJsonPath)) {
      try {
        const parsed = JSON.parse(readFileSync(deckJsonPath, 'utf8')) as {
          order?: unknown[];
          capstoneImporterVersion?: number;
        };
        const hasSlides = Array.isArray(parsed.order) && parsed.order.length > 0;
        const version = typeof parsed.capstoneImporterVersion === 'number' ? parsed.capstoneImporterVersion : 0;
        let userEdited = false;
        const historyPath = join(root, 'history/index.json');
        if (existsSync(historyPath)) {
          try {
            const hist = JSON.parse(readFileSync(historyPath, 'utf8')) as {
              versions?: Array<{ author?: { kind?: string } }>;
            } | unknown[];
            const versions = Array.isArray(hist)
              ? hist
              : Array.isArray(hist?.versions)
                ? hist.versions
                : [];
            userEdited = versions.some(
              (entry) => Boolean(entry && typeof entry === 'object' && (entry as { author?: { kind?: string } }).author?.kind === 'person'),
            );
          } catch {
            userEdited = false;
          }
        }
        if (hasSlides && (version >= PPTX_IMPORTER_VERSION || userEdited)) {
          return { imported: false, kind: 'slides' };
        }
      } catch {
        // Proceed with backfill if existing deck.json is corrupt or incomplete.
      }
    }
    await importPptxIntoSlides(root, input.title, bytes, deps);
    return { imported: true, kind: 'slides' };
  }

  if (input.type === 'docs') {
    const effectiveName = fileName || `${input.title || 'document'}.md`;
    const runDocs = deps.importDocs ?? defaultImportDocs;
    const imported = await runDocs({
      root,
      title: input.title,
      fileName: effectiveName,
      bytes,
      overwriteIfEmpty,
    });
    return { imported, kind: 'docs' };
  }

  if (input.type === 'sheets') {
    const tables = ext === '.xlsx'
      ? parseXlsxWorkbook(bytes)
      : [
          {
            name: sanitizeSheetTabName(fileName ? fileName.slice(0, fileName.length - ext.length) : input.title, 'Data'),
            rows: parseDelimitedTable(Buffer.from(bytes).toString('utf8'), ext === '.tsv' ? '\t' : ','),
          },
        ];
    const createStore = deps.createSheetStore ?? defaultCreateSheetStore;
    const store = await createStore({ root, title: input.title });
    try {
      if (overwriteIfEmpty && store.revision > 0) {
        return { imported: false, kind: 'sheets' };
      }
      buildSheetEditsFromTables(tables, store.revision, (base, edits) => {
        const answer = store.agentUpdate({ kind: 'applyEdits', base, edits }) as { revision?: number; refusal?: string } | undefined;
        if (answer && typeof answer.revision === 'number') return answer.revision;
        return base + 1;
      });
      return { imported: true, kind: 'sheets' };
    } finally {
      store.close();
    }
  }

  return { imported: false, kind: input.type };
}
