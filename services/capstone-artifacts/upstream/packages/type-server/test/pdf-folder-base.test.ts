import assert from 'node:assert/strict';
import { describe, it } from 'node:test';
import { pdfFolderBase } from '../src/docs/import-pdf.ts';

// 2026-12-01: on Windows the character-map folder ended in `\`, and PDF.js refused it ("must include trailing slash")
// for every PDF a doc imported.
describe('the folder PDF.js reads character maps from', () => {
  it('ends in `/` whatever separator the path ends in', () => {
    assert.equal(pdfFolderBase('C:\\Users\\someone\\app\\pdf-cmaps\\'), 'C:\\Users\\someone\\app\\pdf-cmaps/');
    assert.equal(pdfFolderBase('C:\\Users\\someone\\node_modules\\pdfjs-dist\\cmaps'), 'C:\\Users\\someone\\node_modules\\pdfjs-dist\\cmaps/');
    assert.equal(pdfFolderBase('/opt/app/pdf-cmaps/'), '/opt/app/pdf-cmaps/');
    assert.equal(pdfFolderBase('/opt/app/cmaps'), '/opt/app/cmaps/');
  });
});
