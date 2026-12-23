import pytest
from capstone_agent.answer_presentation import public_answer


def test_saved_file_reply_uses_only_verified_current_outputs():
    from capstone_agent.answer_presentation import saved_file_reply
    primary = dict(source_status='completed', presentation_role='primary',
                   download_url='/download', file_name='结果_校核版.json', size_bytes=400)
    support = dict(primary, file_name='debug.py', presentation_role='support')
    reply = saved_file_reply([support, primary, dict(primary, file_name='summary.csv')])
    assert '结果_校核版.json' in reply and 'summary.csv' in reply and '文件卡片' in reply
    assert 'debug.py' not in reply and '完成' not in reply
    assert '过程文件' in saved_file_reply([support])
    for change in [{'download_url': ''}, {'size_bytes': 0}, {'source_status': 'running'}]:
        assert '已保存' not in saved_file_reply([{**primary, **change}])
    assert '已保存' not in saved_file_reply([])
    assert 'https' not in saved_file_reply([dict(primary, file_name='[x](https://example.org)')])



def test_native_answer_recovers_only_one_explicit_body_from_duplicate_markers():
    text = 'Unpublished preamble <capstone-answer><capstone-answer>Saved report.</capstone-answer></capstone-answer>'
    assert public_answer(text, recover_unique=True).startswith('Saved report.\n\n')
    with pytest.raises(ValueError, match='answer_presentation_invalid'):
        public_answer('<capstone-answer>A</capstone-answer><capstone-answer>B</capstone-answer>', recover_unique=True)

def test_explicit_answer_excludes_preamble_without_language_heuristics():
    assert public_answer('Planning text\n// 交付结果\n<capstone-answer>中文正文 with English terms.</capstone-answer>') == '中文正文 with English terms.'

def test_legacy_prose_is_not_guessed_or_deleted():
    assert public_answer('English is useful here.') == 'English is useful here.'

def test_bundle_recovers_unique_json_when_answer_tags_repeat():
    bundle = '{"answer":"线路排序","summary":"三条线路"}'
    assert public_answer('<capstone-answer><capstone-answer>'+bundle+'</capstone-answer></capstone-answer>',
                         answer_format='formal-and-core/1') == bundle

def test_bundle_recovery_does_not_choose_between_two_answers():
    with pytest.raises(ValueError, match='answer_presentation_invalid'):
        public_answer('<capstone-answer>{"answer":"甲"}</capstone-answer>'
                      '<capstone-answer>{"answer":"乙"}</capstone-answer>',
                      answer_format='formal-and-core/1')


def test_bundle_recovers_complete_json_before_native_tool_closing_markers():
    bundle = '{"answer":"线路排序","summary":"三条线路"}'
    text = ('<capstone-answer>' + bundle + '</｜｜DSML｜｜ parameter>\n'
            '</｜｜DSML｜｜ invoke>\n</｜｜DSML｜｜ calls>')
    assert public_answer(text, answer_format='formal-and-core/1') == bundle

    with pytest.raises(ValueError, match='answer_presentation_invalid'):
        public_answer(text + '\n另一个答案', answer_format='formal-and-core/1')

@pytest.mark.parametrize('text', ['<capstone-answer>x', '<capstone-answer></capstone-answer>', '<capstone-answer>x</capstone-answer>extra'])
def test_malformed_boundary_is_rejected(text):
    with pytest.raises(ValueError, match='answer_presentation_invalid'):
        public_answer(text)


def test_split_formal_and_core_keeps_the_complete_formal_answer():
    import json

    text = ('<capstone-answer>完整报告\n第一项和第二项。</capstone-answer>\n\n'
            '<capstone-answer-summary>{"answer":"简写的报告","summary":"两项已核对。"}'
            '</｜｜DSML｜｜ parameter>\n</｜｜DSML｜｜ invoke>\n</｜｜DSML｜｜ calls>')
    assert json.loads(public_answer(text, answer_format='formal-and-core/1')) == {
        'answer': '完整报告\n第一项和第二项。', 'summary': '两项已核对。'}
    recovered = json.loads(public_answer(text + '\n额外正文', answer_format='formal-and-core/1'))
    assert recovered['answer'].startswith('完整报告\n第一项和第二项。')
    assert '格式异常' in recovered['answer']
    assert '额外正文' not in recovered['answer'] and recovered['summary'] is None


def test_invalid_summary_does_not_hide_a_valid_formal_answer():
    import json

    text = '<capstone-answer>{"answer":"计算已完成","summary":42}</capstone-answer>内容额外'
    recovered = json.loads(public_answer(text, answer_format='formal-and-core/1'))
    assert recovered['answer'].startswith('计算已完成')
    assert '格式异常' in recovered['answer']
    assert recovered['summary'] is None


def test_literal_line_breaks_keep_answer_and_summary_separate():
    import json

    text = '<capstone-answer>{"answer":"第一段\n第二段","summary":"摘要"}</capstone-answer>'
    assert json.loads(public_answer(text, answer_format='formal-and-core/1')) == {
        'answer': '第一段\n第二段', 'summary': '摘要'}


def test_missing_close_tag_recovers_bundle_with_task_state_report():
    import json

    payload = {
        'answer': '**核心结论**\n河北电网新能源出力渗透率最大值为 58.4378%。',
        'summary': '**结论**：最大值 58.4378% 出现在 12:06。',
        'task_state_report': {
            'completed': ['核对 1440 分钟序列并生成 CSV'],
            'open': ['调度口径风电无记录'],
            'defects': [],
            'blockers': [],
        },
    }
    text = '// 整理最终答复<capstone-answer>' + json.dumps(payload, ensure_ascii=False)
    recovered = json.loads(public_answer(text, answer_format='formal-and-core/1', recover_unique=True))
    assert recovered == payload


def test_dsml_trailer_and_fences_recover_bundle_with_task_state_report():
    import json

    payload = {
        'answer': '已核验 1440 点序列。',
        'summary': '已核验。',
        'task_state_report': {'completed': ['核验完成'], 'open': [], 'defects': [], 'blockers': []},
    }
    dsml = (
        '<capstone-answer>' + json.dumps(payload, ensure_ascii=False)
        + '</｜｜DSML｜｜ parameter>\n</｜｜DSML｜｜ invoke>\n</｜｜DSML｜｜ calls>'
    )
    assert json.loads(public_answer(dsml, answer_format='formal-and-core/1', recover_unique=True)) == payload

    with pytest.raises(ValueError, match='answer_presentation_invalid'):
        public_answer(dsml + '\n另一个答案', answer_format='formal-and-core/1', recover_unique=True)

    fenced = '<capstone-answer>\n```json\n' + json.dumps(payload, ensure_ascii=False) + '\n```'
    assert json.loads(public_answer(fenced, answer_format='formal-and-core/1', recover_unique=True)) == payload


def test_literal_newlines_and_duplicate_tags_preserve_task_state_report():
    import json

    raw = (
        '{"answer":"第一段\n第二段","summary":"摘要",'
        '"task_state_report":{"completed":["ok"],"open":[],"defects":[],"blockers":[]}}'
    )
    assert json.loads(public_answer('<capstone-answer>' + raw, answer_format='formal-and-core/1')) == {
        'answer': '第一段\n第二段',
        'summary': '摘要',
        'task_state_report': {'completed': ['ok'], 'open': [], 'defects': [], 'blockers': []},
    }
    assert json.loads(public_answer('<capstone-answer>' + raw + '</capstone-answer>', answer_format='formal-and-core/1')) == {
        'answer': '第一段\n第二段',
        'summary': '摘要',
        'task_state_report': {'completed': ['ok'], 'open': [], 'defects': [], 'blockers': []},
    }

    dup = '<capstone-answer><capstone-answer>' + raw + '</capstone-answer></capstone-answer>'
    assert json.loads(public_answer(dup, answer_format='formal-and-core/1', recover_unique=True)) == {
        'answer': '第一段\n第二段',
        'summary': '摘要',
        'task_state_report': {'completed': ['ok'], 'open': [], 'defects': [], 'blockers': []},
    }

    trailing = '<capstone-answer>' + raw + '</capstone-answer>\n额外正文'
    recovered_trailing = json.loads(public_answer(trailing, answer_format='formal-and-core/1', recover_unique=True))
    assert recovered_trailing['answer'].startswith('第一段\n第二段')
    assert '格式异常' in recovered_trailing['answer']
    assert recovered_trailing['summary'] == '摘要'
    assert recovered_trailing['task_state_report'] == {'completed': ['ok'], 'open': [], 'defects': [], 'blockers': []}


def test_missing_close_tag_partial_answer_preserves_answer_without_fake_summary():
    import json

    partial = '<capstone-answer>{"answer":"计算已完成","summary":42}'
    recovered = json.loads(public_answer(partial, answer_format='formal-and-core/1', recover_unique=True))
    assert recovered['answer'].startswith('计算已完成')
    assert '格式异常' in recovered['answer']
    assert recovered['summary'] is None

    with pytest.raises(ValueError, match='answer_presentation_invalid'):
        public_answer('<capstone-answer>{"answer":"甲","summary":"一"}</capstone-answer>'
                      '<capstone-answer>{"answer":"乙","summary":"二"}',
                      answer_format='formal-and-core/1', recover_unique=True)
