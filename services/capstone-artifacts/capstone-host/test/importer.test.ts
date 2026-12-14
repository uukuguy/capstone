import assert from 'node:assert/strict';
import { existsSync, mkdirSync, mkdtempSync, readdirSync, readFileSync, rmSync, writeFileSync } from 'node:fs';
import { tmpdir } from 'node:os';
import { join } from 'node:path';
import test from 'node:test';
import { deflateRawSync } from 'node:zlib';
import { ensureArtifactInCatalog, type GatewayHostAdapter } from '../src/gateway.ts';
import { importProductIntoArtifact, parseDelimitedTable, parseXlsxWorkbook, type SheetStoreLike } from '../src/importer.ts';

const CRC_TABLE = (() => {
  const table = new Uint32Array(256);
  for (let i = 0; i < 256; i += 1) {
    let c = i;
    for (let k = 0; k < 8; k += 1) c = c & 1 ? 0xedb88320 ^ (c >>> 1) : c >>> 1;
    table[i] = c >>> 0;
  }
  return table;
})();

function crc32(buf: Uint8Array): number {
  let c = 0xffffffff;
  for (let i = 0; i < buf.length; i += 1) c = CRC_TABLE[(c ^ buf[i]!) & 0xff]! ^ (c >>> 8);
  return (c ^ 0xffffffff) >>> 0;
}

function buildZip(files: Record<string, Uint8Array | string>): Buffer {
  const localChunks: Buffer[] = [];
  const centralChunks: Buffer[] = [];
  let offset = 0;
  for (const [name, content] of Object.entries(files)) {
    const raw = typeof content === 'string' ? Buffer.from(content, 'utf8') : Buffer.from(content);
    const compressed = deflateRawSync(raw);
    const nameBuf = Buffer.from(name, 'utf8');
    const crc = crc32(raw);

    const local = Buffer.alloc(30);
    local.writeUInt32LE(0x04034b50, 0);
    local.writeUInt16LE(20, 4);
    local.writeUInt16LE(0x0800, 6);
    local.writeUInt16LE(8, 8);
    local.writeUInt32LE(crc, 14);
    local.writeUInt32LE(compressed.length, 18);
    local.writeUInt32LE(raw.length, 22);
    local.writeUInt16LE(nameBuf.length, 26);

    const central = Buffer.alloc(46);
    central.writeUInt32LE(0x02014b50, 0);
    central.writeUInt16LE(20, 4);
    central.writeUInt16LE(20, 6);
    central.writeUInt16LE(0x0800, 8);
    central.writeUInt16LE(8, 10);
    central.writeUInt32LE(crc, 16);
    central.writeUInt32LE(compressed.length, 20);
    central.writeUInt32LE(raw.length, 24);
    central.writeUInt16LE(nameBuf.length, 28);
    central.writeUInt32LE(offset, 42);

    localChunks.push(local, nameBuf, compressed);
    centralChunks.push(central, nameBuf);
    offset += local.length + nameBuf.length + compressed.length;
  }
  const centralSize = centralChunks.reduce((sum, b) => sum + b.length, 0);
  const end = Buffer.alloc(22);
  end.writeUInt32LE(0x06054b50, 0);
  end.writeUInt16LE(Object.keys(files).length, 8);
  end.writeUInt16LE(Object.keys(files).length, 10);
  end.writeUInt32LE(centralSize, 12);
  end.writeUInt32LE(offset, 16);
  return Buffer.concat([...localChunks, ...centralChunks, end]);
}

const PNG_1X1 = Buffer.from(
  'iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mP8/x8AAwMCAO+X5pYAAAAASUVORK5CYII=',
  'base64',
);

test('parseDelimitedTable handles BOM, escaped quotes, embedded newlines, numbers, and blank nulls', () => {
  const rows = parseDelimitedTable('\uFEFF"省份,区域",峰值MW,备注\r\n华北,"1234.5","第一行\n第二行"\r\n华东,,""\r\n', ',');
  assert.deepEqual(rows, [
    ['省份,区域', '峰值MW', '备注'],
    ['华北', 1234.5, '第一行\n第二行'],
    ['华东', null, null],
  ]);
});

test('parseXlsxWorkbook parses sharedStrings, inlineStr, and multi-sheet coordinates safely', () => {
  const xlsx = buildZip({
    'xl/sharedStrings.xml': '<sst><si><t>地区</t></si><si><t>负荷</t></si><si><t>华北电网</t></si></sst>',
    'xl/workbook.xml': '<workbook><sheets><sheet name="负荷统计" sheetId="1" r:id="rId1"/><sheet name="备用率" sheetId="2" r:id="rId2"/></sheets></workbook>',
    'xl/_rels/workbook.xml.rels': '<Relationships><Relationship Id="rId1" Target="worksheets/sheet1.xml"/><Relationship Id="rId2" Target="worksheets/sheet2.xml"/></Relationships>',
    'xl/worksheets/sheet1.xml': '<worksheet><sheetData><row r="1"><c r="A1" t="s"><v>0</v></c><c r="B1" t="s"><v>1</v></c></row><row r="2"><c r="A2" t="s"><v>2</v></c><c r="B2"><v>9820.5</v></c></row></sheetData></worksheet>',
    'xl/worksheets/sheet2.xml': '<worksheet><sheetData><row r="1"><c r="A1" t="inlineStr"><is><t>状态</t></is></c><c r="C1" t="b"><v>1</v></c></row></sheetData></worksheet>',
  });

  const sheets = parseXlsxWorkbook(xlsx);
  assert.equal(sheets.length, 2);
  assert.equal(sheets[0]!.name, '负荷统计');
  assert.deepEqual(sheets[0]!.rows, [
    ['地区', '负荷'],
    ['华北电网', 9820.5],
  ]);
  assert.equal(sheets[1]!.name, '备用率');
  assert.deepEqual(sheets[1]!.rows, [['状态', null, true]]);
});

test('importProductIntoArtifact converts multi-slide PPTX with images and tables into Slides project', async () => {
  const pptx = buildZip({
    'ppt/presentation.xml': '<p:presentation><p:sldIdLst><p:sldId id="256" r:id="rId2"/><p:sldId id="257" r:id="rId3"/></p:sldIdLst><p:sldSz cx="12192000" cy="6858000"/></p:presentation>',
    'ppt/_rels/presentation.xml.rels': '<Relationships><Relationship Id="rId2" Target="slides/slide1.xml"/><Relationship Id="rId3" Target="slides/slide2.xml"/></Relationships>',
    'ppt/slides/slide1.xml': '<p:sld><p:cSld><p:spTree><p:sp><p:nvSpPr><p:cNvPr id="2" name="Title 1"/><p:nvPr><p:ph type="ctrTitle"/></p:nvPr></p:nvSpPr><p:spPr><a:xfrm><a:off x="609600" y="914400"/><a:ext cx="10972800" cy="1828800"/></a:xfrm></p:spPr><p:txBody><a:p><a:r><a:rPr sz="3200" b="1"><a:solidFill><a:srgbClr val="13231D"/></a:solidFill></a:rPr><a:t>2026年迎峰度夏电网运行总结</a:t></a:r></a:p></p:txBody></p:sp></p:spTree></p:cSld></p:sld>',
    'ppt/slides/slide2.xml': '<p:sld><p:cSld><p:spTree><p:pic><p:spPr><a:xfrm><a:off x="609600" y="914400"/><a:ext cx="5000000" cy="3000000"/></a:xfrm></p:spPr><p:blipFill><a:blip r:embed="rId1"/></p:blipFill></p:pic><p:graphicFrame><a:xfrm><a:off x="6000000" y="914400"/><a:ext cx="5000000" cy="2000000"/></a:xfrm><a:graphic><a:graphicData><a:tbl><a:tr><a:tc><a:txBody><a:p><a:r><a:t>年份</a:t></a:r></a:p></a:txBody></a:tc><a:tc><a:txBody><a:p><a:r><a:t>峰值(TW)</a:t></a:r></a:p></a:txBody></a:tc></a:tr><a:tr><a:tc><a:txBody><a:p><a:r><a:t>2026</a:t></a:r></a:p></a:txBody></a:tc><a:tc><a:txBody><a:p><a:r><a:t>1.23</a:t></a:r></a:p></a:txBody></a:tc></a:tr></a:tbl></a:graphicData></a:graphic></p:graphicFrame></p:spTree></p:cSld></p:sld>',
    'ppt/slides/_rels/slide2.xml.rels': '<Relationships><Relationship Id="rId1" Target="../media/image1.png"/></Relationships>',
    'ppt/media/image1.png': PNG_1X1,
  });

  const dir = mkdtempSync(join(tmpdir(), 'oa-import-pptx-'));
  try {
    mkdirSync(join(dir, 'project'), { recursive: true });
    writeFileSync(join(dir, 'project/deck.json'), JSON.stringify({ v: 5, order: [] }));

    let compiledCount = 0;
    const res = await importProductIntoArtifact(
      dir,
      {
        id: 'art_pptx1',
        type: 'slides',
        title: '迎峰度夏',
        fileName: 'summary.pptx',
        contentBytes: pptx,
        overwriteIfEmpty: true,
      },
      {
        compileSlide: (html) => {
          compiledCount += 1;
          assert.ok(!html.includes('onerror'));
          return { held: false, diagnostics: [] };
        },
      },
    );
    assert.equal(res.imported, true);
    assert.equal(compiledCount, 2);

    const deck = JSON.parse(readFileSync(join(dir, 'project/deck.json'), 'utf8')) as { order: string[]; size: string };
    assert.deepEqual(deck.order, ['s-01', 's-02']);
    assert.equal(deck.size, '16:9');
    const slide1 = readFileSync(join(dir, 'project/slides/s-01.html'), 'utf8');
    const slide2 = readFileSync(join(dir, 'project/slides/s-02.html'), 'utf8');
    assert.match(slide1, /2026年迎峰度夏电网运行总结/);
    assert.match(slide2, /src="\/_blob\/[0-9a-f]{32}"/);
    assert.match(slide2, /<table/);
    assert.match(slide2, /1\.23/);
    const blobs = readdirSync(join(dir, '_blobs'));
    assert.equal(blobs.length, 1);
    assert.match(blobs[0]!, /^[0-9a-f]{32}\.png$/);

    // Calling again with overwriteIfEmpty preserves existing slides instead of overwriting
    writeFileSync(join(dir, 'project/slides/s-01.html'), '<section id="s-01"><p>User Edited</p></section>');
    const second = await importProductIntoArtifact(dir, {
      id: 'art_pptx1',
      type: 'slides',
      title: '迎峰度夏',
      fileName: 'summary.pptx',
      contentBytes: pptx,
      overwriteIfEmpty: true,
    });
    assert.equal(second.imported, false);
    assert.match(readFileSync(join(dir, 'project/slides/s-01.html'), 'utf8'), /User Edited/);
  } finally {
    rmSync(dir, { recursive: true, force: true });
  }
});

test('importProductIntoArtifact drives SheetStore edits for CSV/XLSX and DocImporter for MD/PDF', async () => {
  const dir = mkdtempSync(join(tmpdir(), 'oa-import-sheet-doc-'));
  try {
    const appliedBatches: Array<{ base: number; edits: unknown[] }> = [];
    let rev = 0;
    let closed = false;
    const fakeStore: SheetStoreLike = {
      get revision() {
        return rev;
      },
      agentUpdate(payload: unknown) {
        const p = payload as { base: number; edits: unknown[] };
        appliedBatches.push(p);
        if (rev === 0) rev = 1;
        rev += 1;
        return { revision: rev };
      },
      close() {
        closed = true;
      },
    };

    const csvRes = await importProductIntoArtifact(
      dir,
      {
        id: 'art_sheet1',
        type: 'sheets',
        title: 'load_national.csv',
        fileName: 'load_national.csv',
        content: '年份,峰值TW\n2025,1.20\n2026,1.23\n',
      },
      { createSheetStore: () => fakeStore },
    );
    assert.equal(csvRes.imported, true);
    assert.equal(closed, true);
    assert.equal(appliedBatches.length, 2);
    assert.deepEqual(appliedBatches[0]!.edits, [{ kind: 'renameSheet', sheet: 'Sheet1', name: 'load_national' }]);
    assert.deepEqual(appliedBatches[1]!.edits, [
      {
        kind: 'writeCells',
        sheet: 'load_national',
        topLeft: 'A1',
        rows: [
          ['年份', '峰值TW'],
          [2025, 1.2],
          [2026, 1.23],
        ],
      },
    ]);

    let docCalled: { fileName: string; size: number; overwriteIfEmpty: boolean } | null = null;
    const pdfRes = await importProductIntoArtifact(
      dir,
      {
        id: 'art_doc1',
        type: 'docs',
        title: '报告',
        fileName: 'report.pdf',
        contentBytes: Buffer.from('%PDF-1.4\n'),
        overwriteIfEmpty: true,
      },
      {
        importDocs: async (args) => {
          docCalled = { fileName: args.fileName, size: args.bytes.byteLength, overwriteIfEmpty: args.overwriteIfEmpty };
          return true;
        },
      },
    );
    assert.equal(pdfRes.imported, true);
    assert.deepEqual(docCalled, { fileName: 'report.pdf', size: 9, overwriteIfEmpty: true });
  } finally {
    rmSync(dir, { recursive: true, force: true });
  }
});

test('ensureArtifactInCatalog closes cached rooms before backfilling empty folder and preserves page starter fallback', async () => {
  const dir = mkdtempSync(join(tmpdir(), 'oa-ensure-backfill-'));
  try {
    const closedIds: string[] = [];
    const catalogRows = new Map<string, Record<string, unknown>>();
    const host: GatewayHostAdapter = {
      catalog: {
        getArtifact: async (id) => catalogRows.get(id) ?? null,
        createArtifact: async (input) => {
          catalogRows.set(input.id!, input);
          return input;
        },
      },
      rooms: {
        rootOf: (id) => join(dir, id),
        internal: async (route, init) => {
          if (route === 'close' && init?.body && typeof (init.body as { id?: string }).id === 'string') {
            closedIds.push((init.body as { id: string }).id);
          }
          return new Response(JSON.stringify({ ok: true }), { status: 200 });
        },
      },
    };

    // Initial blank page creation without payload writes starter HTML
    const pageId = 'art_page000000000001';
    const first = await ensureArtifactInCatalog(host, {
      id: pageId,
      type: 'page',
      title: '测试页面',
      ownerUser: 'usr_1',
    });
    assert.equal(first.imported, false);
    assert.equal(existsSync(join(dir, pageId, 'index.html')), true);
    assert.deepEqual(closedIds, []);

    // Backfill real HTML onto starter page closes cached room first
    const second = await ensureArtifactInCatalog(host, {
      id: pageId,
      type: 'page',
      title: '测试页面',
      ownerUser: 'usr_1',
      fileName: 'dashboard.html',
      contentBase64: Buffer.from('<!doctype html><html><body><h1>Real Chart</h1></body></html>', 'utf8').toString('base64'),
      overwriteIfEmpty: true,
    });
    assert.equal(second.imported, true);
    assert.deepEqual(closedIds, [pageId]);
    assert.match(readFileSync(join(dir, pageId, 'index.html'), 'utf8'), /Real Chart/);
  } finally {
    rmSync(dir, { recursive: true, force: true });
  }
});
