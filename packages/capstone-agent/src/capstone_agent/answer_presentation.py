"""Project explicit public text without classifying natural language."""
import json
import re
from typing import Any

OPEN = '<capstone-answer>'
CLOSE = '</capstone-answer>'
_TOOL_TRAILER = re.compile(r'</｜｜DSML｜｜ parameter>\s*</｜｜DSML｜｜ invoke>\s*</｜｜DSML｜｜ calls>\s*\Z')
_SUMMARY_OPEN = '<capstone-answer-summary>'
_CODE_FENCE = re.compile(r'^```(?:json)?\s*([\s\S]*?)\s*```$', re.IGNORECASE)
_ALLOWED_KEYS = frozenset({'answer', 'summary', 'task_state_report'})
_EXPLICIT_BODY = re.compile(re.escape(OPEN) + r'((?:(?!' + re.escape(OPEN) + r').)*?)' + re.escape(CLOSE), re.DOTALL)
_FORMAT_NOTICE = '> 回答格式异常。已保留可确认的正式回答。'
UNCONFIRMED = '答复格式异常，无法确认正式正文。如有已保存的制品，可继续查看和下载。可以在本会话继续下达指令。'


def has_saved_files(artifacts):
    return any(item.get('source_status') == 'completed' and item.get('download_url')
               and item.get('size_bytes', 0) > 0 for item in artifacts)


def saved_file_reply(artifacts):
    """Report storage only. The attempt stays limited and owns its file cards."""
    saved = [item for item in artifacts if item.get('source_status') == 'completed'
             and item.get('download_url') and item.get('size_bytes', 0) > 0]
    if not saved:
        return '本次未能生成可用的答复。请在本会话中重试。'
    primary = [item for item in saved if item.get('presentation_role') == 'primary']
    if not primary:
        return '本次已保存过程文件。请打开本条回复下方的文件卡片查看。最终结果仍需确认。'
    # Names come from untrusted inputs. Never interpret them as Markdown or links.
    names = [item['file_name'] for item in primary[:4]]
    if all(re.fullmatch(r'[\w. ()（）-]{1,96}', name) for name in names):
        labels = '、'.join(f'《{name}》' for name in names)
        suffix = '等文件' if len(primary) > len(names) else ''
        return f'已保存{labels}{suffix}。请点击本条回复下方的文件卡片查看或下载。'
    return '已保存主要输出。请点击本条回复下方的文件卡片查看或下载。'


class AnswerPresentationError(ValueError):
    """The public answer cannot be isolated from its presentation envelope."""


def unique_fields(items):
    """Do not let a decoder silently choose between conflicting deliveries."""
    result = dict(items)
    if len(items) != len(result):
        raise AnswerPresentationError('duplicate_answer_field')
    return result


def _unfence(text: str) -> str:
    stripped = text.strip()
    fenced = _CODE_FENCE.fullmatch(stripped)
    return fenced.group(1).strip() if fenced is not None else stripped


def _json_object(text: str, *, strict: bool = True) -> dict[str, Any] | None:
    try:
        value = json.loads(_unfence(text), strict=strict, object_pairs_hook=unique_fields)
        if isinstance(value, dict):
            return value
    except AnswerPresentationError:
        raise
    except RecursionError as error:
        raise AnswerPresentationError('answer_nesting_invalid') from error
    except ValueError:
        pass
    if strict or 'capstone-answer-view/1' not in text:
        return None
    from .json_repair import detect_and_repair_json_object
    repaired = detect_and_repair_json_object(
        text,
        expected_schema='capstone-answer-view/1',
        container_owned_keys={
            'table': frozenset({'title', 'columns', 'rows'}),
            'items': frozenset({'title', 'entries'}),
            'report': frozenset({'worthy', 'title', 'formats', 'reason'}),
        },
        hoistable_top_keys=frozenset({'summary_points', 'metrics', 'table', 'items', 'findings', 'limits', 'basis', 'report'}),
    )
    return repaired.data if repaired is not None and not repaired.appendix else None


def _answer_object(text: str, *, strict: bool = True) -> dict[str, Any] | None:
    value = _json_object(text, strict=strict)
    if value is None:
        return None
    if ((value.get('schema') == 'capstone-answer-view/1' or
         ('schema' not in value and len(value) > 1))
            and set(value) <= {'schema', 'verdict', 'summary_points', 'metrics', 'table', 'items', 'findings', 'limits', 'basis', 'report'}
            and isinstance(value.get('verdict'), str) and value['verdict'].strip()):
        return value
    if ({'answer', 'summary'} <= set(value) <= _ALLOWED_KEYS
            and isinstance(value['answer'], str) and value['answer'].strip()
            and isinstance(value['summary'], str) and value['summary'].strip()
            and ('task_state_report' not in value or isinstance(value['task_state_report'], dict))):
        return value
    return None


def _partial_answer_object(text: str, *, strict: bool = False) -> dict[str, Any] | None:
    value = _json_object(text, strict=strict)
    if (value is not None and set(value) <= _ALLOWED_KEYS
            and isinstance(value.get('answer'), str) and value['answer'].strip()):
        summary = value.get('summary')
        report = value.get('task_state_report')
        return {
            'answer': value['answer'].strip(),
            'summary': summary if isinstance(summary, str) and summary.strip() else None,
            **({'task_state_report': report} if isinstance(report, dict) else {}),
        }
    return None


def public_answer(text: str, *, answer_format: str | None = None, recover_unique: bool = False) -> str:
    if answer_format == 'formal-and-core/1' and OPEN in text:
        text = _TOOL_TRAILER.sub('', text)
    if OPEN not in text and CLOSE not in text:
        return text  # Older protocols: do not guess or delete prose.
    if text.count(OPEN) != 1 or text.count(CLOSE) != 1:
        if answer_format == 'formal-and-core/1' and OPEN in text:
            before, _, body = text.rpartition(OPEN)
            candidate = body.strip()
            if CLOSE not in before:
                while candidate.endswith(CLOSE):
                    candidate = candidate[:-len(CLOSE)].rstrip()
                unwrapped = _unfence(candidate)
                if _answer_object(unwrapped) is not None:
                    return unwrapped
                repaired = _answer_object(unwrapped, strict=False)
                if repaired is not None:
                    return json.dumps(repaired, ensure_ascii=False)
                partial = _partial_answer_object(unwrapped, strict=False)
                if partial is not None:
                    partial['answer'] += '\n\n' + _FORMAT_NOTICE
                    return json.dumps(partial, ensure_ascii=False)
        if recover_unique and not (CLOSE in text and OPEN in text.rsplit(CLOSE, 1)[1]):
            bodies = {body.strip() for body in _EXPLICIT_BODY.findall(text) if body.strip()}
            if len(bodies) == 1:
                candidate = bodies.pop()
                if answer_format != 'formal-and-core/1':
                    return candidate + '\n\n' + _FORMAT_NOTICE
                bundle = _answer_object(candidate, strict=False)
                if bundle is not None and 'verdict' in bundle:
                    return json.dumps(bundle, ensure_ascii=False)
                if bundle is not None:
                    bundle['answer'] += '\n\n' + _FORMAT_NOTICE
                    return json.dumps(bundle, ensure_ascii=False)
        raise AnswerPresentationError('answer_presentation_invalid')
    _, remainder = text.split(OPEN, 1)
    body, after = remainder.split(CLOSE, 1)
    body, after = body.strip(), after.strip()
    if body and after and answer_format == 'formal-and-core/1':
        unwrapped = _unfence(body)
        bundle = _answer_object(unwrapped, strict=False)
        if bundle is None and after.startswith(_SUMMARY_OPEN):
            supplemental = _answer_object(after.removeprefix(_SUMMARY_OPEN).strip(), strict=False)
            if supplemental is not None:
                return json.dumps({
                    'answer': body,
                    'summary': supplemental['summary'],
                    **({'task_state_report': supplemental['task_state_report']}
                       if 'task_state_report' in supplemental else {}),
                }, ensure_ascii=False)
        decoded = _json_object(unwrapped, strict=False)
        if decoded is not None and decoded.get('schema') == 'capstone-answer-view/1' and isinstance(decoded.get('verdict'), str) and decoded['verdict'].strip():
            limits = list(decoded.get('limits') or []) if isinstance(decoded.get('limits'), list) else []
            notice = '回答格式异常。已保留正式回答，附加内容未通过校验。'
            if notice not in limits and len(limits) < 12:
                limits.append(notice)
            return json.dumps({**decoded, 'limits': limits}, ensure_ascii=False)
        answer = decoded.get('answer') if decoded is not None else (
            body if not unwrapped.startswith(('{', '[')) else None)
        if isinstance(answer, str) and answer.strip():
            return json.dumps({
                'answer': answer.strip() + '\n\n> 回答格式异常。已保留正式回答，附加内容未通过校验。',
                'summary': bundle['summary'] if bundle is not None else None,
                **({'task_state_report': bundle['task_state_report']}
                   if bundle is not None and 'task_state_report' in bundle else {}),
            }, ensure_ascii=False)
    if not body or after:
        raise AnswerPresentationError('answer_presentation_invalid')
    if answer_format == 'formal-and-core/1':
        unwrapped = _unfence(body)
        if _json_object(body) is None or unwrapped != body.strip():
            repaired = _answer_object(unwrapped, strict=False)
            if repaired is not None:
                return json.dumps(repaired, ensure_ascii=False)
    return body
