"""Tests for deterministic product format conversion, PPTX lossless editing, and derived delivery routes."""
from __future__ import annotations

import io
import json

from docx import Document
from fastapi.testclient import TestClient
from openpyxl import load_workbook
from pptx import Presentation
import pytest

from capstone_agent.artifacts import MemoryObjectStore
from capstone_agent.product_converter import (
    apply_pptx_patch,
    convert_product_bytes,
    detect_source_format,
    extract_pptx_outline,
    supported_target_formats,
)
from capstone_agent.thread_products import product_index, resolve_product
from test_thread_deliveries import delivery_app, native_file
from test_thread_http_api import _auth, _service


SAMPLE_MD = """# 安徽电网新能源渗透率分析

本报告汇总 2026 年 12 月 1 日安徽电网调度口径新能源总出力与渗透率分析。

## 核心结论

- 渗透率最大值 **64.79%**，发生时刻 12:53
- 最大值时刻新能源总出力 `28845.16 MW`

## 指标明细

| 指标名称 | 数值 | 单位 |
| --- | --- | --- |
| 渗透率最大值 | 64.79 | % |
| 新能源总出力 | 28845.16 | MW |
| 发受电电力 | 44520.38 | MW |
"""

SAMPLE_HTML = """<!doctype html>
<html lang="zh-CN">
<head><meta charset="utf-8"><title>电网运行快报</title></head>
<body>
  <h1>电网运行快报</h1>
  <p>本日系统运行平稳，最大负荷出现在午间。</p>
  <h2>关键指标</h2>
  <ul>
    <li>最高渗透率：64.79%</li>
    <li>新能源峰值：28845.16 MW</li>
  </ul>
  <table>
    <thead><tr><th>区域</th><th>出力(MW)</th></tr></thead>
    <tbody>
      <tr><td>安徽电网</td><td>28845.16</td></tr>
      <tr><td>华东主网</td><td>102400.00</td></tr>
    </tbody>
  </table>
</body>
</html>
"""

SAMPLE_CSV = "区域,最大渗透率(%),总出力(MW)\n安徽电网,64.79,28845.16\n江苏电网,52.10,41200.50\n"


def test_detect_and_matrix():
    assert detect_source_format('report.md') == 'md'
    assert detect_source_format('deck.pptx') == 'pptx'
    assert detect_source_format('data.CSV') == 'csv'
    assert set(supported_target_formats('report.md')) == {'docx', 'html', 'pptx'}
    assert set(supported_target_formats('deck.pptx')) == {'docx', 'md'}
    assert set(supported_target_formats('data.csv')) == {'xlsx', 'md', 'json'}


def test_markdown_to_docx_html_pptx():
    docx_res = convert_product_bytes(SAMPLE_MD.encode('utf-8'), file_name='安徽分析.md', target_format='docx')
    assert docx_res.file_name == '安徽分析.docx'
    doc = Document(io.BytesIO(docx_res.content))
    full_text = '\n'.join(p.text for p in doc.paragraphs)
    assert '安徽电网新能源渗透率分析' in full_text
    assert '渗透率最大值 64.79%' in full_text
    assert len(doc.tables) == 1
    assert doc.tables[0].rows[1].cells[0].text == '渗透率最大值'

    html_res = convert_product_bytes(SAMPLE_MD.encode('utf-8'), file_name='安徽分析.md', target_format='html')
    assert html_res.file_name == '安徽分析.html'
    html_text = html_res.content.decode('utf-8')
    assert '<h1>安徽电网新能源渗透率分析</h1>' in html_text
    assert '<table>' in html_text

    pptx_res = convert_product_bytes(SAMPLE_MD.encode('utf-8'), file_name='安徽分析.md', target_format='pptx')
    assert pptx_res.file_name == '安徽分析.pptx'
    prs = Presentation(io.BytesIO(pptx_res.content))
    assert len(prs.slides) >= 2
    outline = extract_pptx_outline(pptx_res.content)
    all_titles = [s['title'] for s in outline['slides']]
    assert any('安徽电网新能源渗透率分析' in t for t in all_titles)
    assert any(s['tables'] for s in outline['slides'])


def test_html_to_docx_pptx_md():
    for fmt in ('docx', 'pptx', 'md'):
        res = convert_product_bytes(SAMPLE_HTML.encode('utf-8'), file_name='快报.html', target_format=fmt)
        assert res.file_name == f'快报.{fmt}'
        assert len(res.content) > 40
    md_text = convert_product_bytes(SAMPLE_HTML.encode('utf-8'), file_name='快报.html', target_format='md').content.decode('utf-8')
    assert '# 电网运行快报' in md_text
    assert '| 安徽电网 | 28845.16 |' in md_text


def test_tabular_roundtrip_csv_xlsx_json_md():
    xlsx_res = convert_product_bytes(SAMPLE_CSV.encode('utf-8'), file_name='metrics.csv', target_format='xlsx')
    assert xlsx_res.file_name == 'metrics.xlsx'
    wb = load_workbook(io.BytesIO(xlsx_res.content))
    ws = wb.active
    assert ws.cell(1, 1).value == '区域'
    assert ws.cell(2, 1).value == '安徽电网'
    assert ws.cell(2, 2).value == pytest.approx(64.79)

    csv_back = convert_product_bytes(xlsx_res.content, file_name='metrics.xlsx', target_format='csv')
    assert '安徽电网,64.79,28845.16' in csv_back.content.decode('utf-8')

    json_res = convert_product_bytes(xlsx_res.content, file_name='metrics.xlsx', target_format='json')
    rows = json.loads(json_res.content.decode('utf-8'))
    assert len(rows) == 2
    assert rows[0]['区域'] == '安徽电网'

    xlsx_from_json = convert_product_bytes(json_res.content, file_name='metrics.json', target_format='xlsx')
    wb2 = load_workbook(io.BytesIO(xlsx_from_json.content))
    assert wb2.active.cell(2, 1).value == '安徽电网'


def test_pptx_to_docx_md_and_lossless_patch():
    pptx_res = convert_product_bytes(SAMPLE_MD.encode('utf-8'), file_name='汇报.md', target_format='pptx')
    pptx_bytes = pptx_res.content

    md_out = convert_product_bytes(pptx_bytes, file_name='汇报.pptx', target_format='md').content.decode('utf-8')
    assert '安徽电网新能源渗透率分析' in md_out
    assert '渗透率最大值' in md_out

    docx_out = convert_product_bytes(pptx_bytes, file_name='汇报.pptx', target_format='docx')
    doc = Document(io.BytesIO(docx_out.content))
    assert any('核心结论' in p.text for p in doc.paragraphs)

    outline = extract_pptx_outline(pptx_bytes)
    assert outline['slide_count'] >= 3
    table_slide = next(s for s in outline['slides'] if s['tables'])
    table_shape = table_slide['tables'][0]
    first_slide = outline['slides'][0]
    last_slide = outline['slides'][-1]

    patched = apply_pptx_patch(
        pptx_bytes,
        {
            'slides': [
                {
                    'index': first_slide['index'],
                    'title_shape_idx': first_slide['title_shape_idx'],
                    'title': '安徽电网新能源专题汇报（修订版）',
                    'notes': '口头强调 12:53 午间光伏出力峰值。',
                },
                {
                    'index': table_slide['index'],
                    'tables': [
                        {
                            'shape_idx': table_shape['shape_idx'],
                            'rows': [
                                table_shape['rows'][0],
                                ['渗透率最大值（核验）', '64.79%', '%'],
                                *table_shape['rows'][2:],
                            ],
                        }
                    ],
                },
            ],
            'slide_order': [
                s['index']
                for s in outline['slides']
                if s['index'] != last_slide['index'] or last_slide['index'] == table_slide['index']
            ],
        },
    )
    after = extract_pptx_outline(patched)
    assert after['slides'][0]['title'] == '安徽电网新能源专题汇报（修订版）'
    assert '12:53' in after['slides'][0]['notes']
    updated_table_slide = next(s for s in after['slides'] if s['tables'])
    assert updated_table_slide['tables'][0]['rows'][1][0] == '渗透率最大值（核验）'
    if last_slide['index'] != table_slide['index']:
        assert after['slide_count'] == outline['slide_count'] - 1


def test_http_convert_edit_and_pptx_routes_version_immutably():
    store, objects = _service(), MemoryObjectStore()
    _, executor = native_file(store, 'thr_demo_39', SAMPLE_MD.encode('utf-8'), name='安徽分析.md')
    with TestClient(delivery_app(store, objects, executor), base_url='http://localhost') as client:
        index_res = client.get('/api/v1/threads/thr_demo_39/product-index', headers=_auth())
        assert index_res.status_code == 200
        orig_entry = next(item for item in index_res.json()['products'] if item['ref']['origin'] == 'native_file')
        orig_ref = orig_entry['ref']

        # 1. Direct download conversion (.md -> .docx) with Chinese filename RFC 5987 header
        dl = client.post(
            '/api/v1/threads/thr_demo_39/products/convert',
            json={'ref': orig_ref, 'target_format': 'docx', 'save_as_product': False},
            headers=_auth(),
        )
        assert dl.status_code == 200
        assert 'filename*=UTF-8' in dl.headers['content-disposition']
        assert Document(io.BytesIO(dl.content)).paragraphs

        # 2. Save-as-product conversion (.md -> .pptx) persists as versioned task_delivery
        saved_pptx = client.post(
            '/api/v1/threads/thr_demo_39/products/convert',
            json={'ref': orig_ref, 'target_format': 'pptx', 'save_as_product': True},
            headers=_auth(),
        )
        assert saved_pptx.status_code == 200
        pptx_entry = saved_pptx.json()['product']
        assert pptx_entry['ref']['origin'] == 'task_delivery'
        assert pptx_entry['ref']['revision'] == 1
        assert pptx_entry['source']['file_name'] == '安徽分析.pptx'
        assert pptx_entry['source']['generator'] == 'deterministic-format-convert/1'
        assert orig_ref in pptx_entry['dependencies']

        # 3. Extract PPTX outline & save lossless edited v2
        outline_res = client.post(
            '/api/v1/threads/thr_demo_39/products/pptx-outline',
            json={'ref': pptx_entry['ref']},
            headers=_auth(),
        )
        assert outline_res.status_code == 200
        outline = outline_res.json()
        assert outline['slide_count'] >= 2

        pptx_edit = client.post(
            '/api/v1/threads/thr_demo_39/products/edit',
            json={
                'ref': pptx_entry['ref'],
                'pptx_patch': {'slides': [{'index': 0, 'title': '已就地修订标题'}]},
                'edit_summary': '修改封面标题',
            },
            headers=_auth(),
        )
        assert pptx_edit.status_code == 200
        pptx_v2 = pptx_edit.json()['product']
        assert pptx_v2['source']['artifact_id'] == pptx_entry['source']['artifact_id']
        assert pptx_v2['ref']['revision'] == 2
        v2_bytes = resolve_product(store, objects, 'thr_demo_39', pptx_v2['ref'], binary=True)
        assert extract_pptx_outline(v2_bytes)['slides'][0]['title'] == '已就地修订标题'

        # 4. Inline text edit of original Markdown creates v1, then v2 without mutating original
        md_v1_res = client.post(
            '/api/v1/threads/thr_demo_39/products/edit',
            json={'ref': orig_ref, 'content_text': '# 修订版 v1\n\n新正文\n', 'edit_summary': '首次修订'},
            headers=_auth(),
        )
        assert md_v1_res.status_code == 200
        md_v1 = md_v1_res.json()['product']
        assert md_v1['ref']['revision'] == 1
        assert md_v1['source']['generator'] == 'user-inline-edit/1'

        md_v2_res = client.post(
            '/api/v1/threads/thr_demo_39/products/edit',
            json={'ref': md_v1['ref'], 'content_text': '# 修订版 v2\n\n二次正文\n', 'edit_summary': '二次修订'},
            headers=_auth(),
        )
        assert md_v2_res.status_code == 200
        md_v2 = md_v2_res.json()['product']
        assert md_v2['source']['artifact_id'] == md_v1['source']['artifact_id']
        assert md_v2['ref']['revision'] == 2

        # Original artifact bytes remain completely untouched
        orig_bytes = resolve_product(store, objects, 'thr_demo_39', orig_ref, executor=executor, binary=True)
        assert orig_bytes == SAMPLE_MD.encode('utf-8')
        assert len(product_index(store, 'thr_demo_39')['products']) >= 5
