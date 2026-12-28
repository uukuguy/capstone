"""Run inside the lane API. Only the explicit submit operation creates a thread."""
import json
import os
import sys
import time
import uuid
from urllib.parse import urlencode
from urllib.request import Request, urlopen


def call(path, payload=None, workspace='enterprise'):
    headers = {
        'Authorization': 'Bearer ' + os.environ['CAPSTONE_OPERATOR_TOKEN'],
        'Content-Type': 'application/json', 'Capstone-Thread-Version': '2',
        'Capstone-Workspace': workspace,
    }
    request = Request('http://127.0.0.1:8766/api/v1' + path,
                      data=None if payload is None else json.dumps(payload).encode(), headers=headers)
    with urlopen(request, timeout=20) as response:
        return json.load(response)


def inspect_lane():
    from capstone_agent.general_executor_composition import configured_general_executor

    executor = configured_general_executor(os.environ)
    for _ in range(10):
        registry = executor.gateway_connections()
        if not registry.get('checking'):
            break
        time.sleep(2)
    selected = registry['selected_id']
    trial = next(item for item in registry['entries'] if item['id'] == selected)
    if registry.get('checking') or selected != 'dky3-trial' or trial['status'] != 'connected':
        raise RuntimeError('Trial gateway unavailable')
    instance = trial['identity']['instance_id']
    query = urlencode(dict(connection_id=selected, instance_id=instance))
    catalogs = []
    for workspace in ('enterprise', 'personal-admin'):
        data = call('/gateway-knowledge/dossier?' + query, workspace=workspace)
        init, atlas = data['initialization'], data['atlas']
        data_revision = data.get('catalog_revision') or (data.get('instance_profile') or {}).get('catalog_revision')
        catalog = [instance, data_revision, init['digest'],
                   atlas['total_object_types'], atlas['total_type_relations']]
        if init['status'] != 'ready' or not all(catalog):
            raise RuntimeError('Incomplete gateway initialization')
        catalogs.append(catalog)
    if catalogs[0] != catalogs[1]:
        raise RuntimeError('Workspace catalog mismatch')
    print(json.dumps(dict(catalog=catalogs[0], identity=executor.identity['config_revision'])))


def verify_reader(thread, attempt):
    saved = None
    for history in (True, False):
        path = 'history' if history else f'attempts/{attempt}/records'
        query = {'limit': 50} if history else {'limit': 50, 'after': 0}
        step = answer = False
        for _ in range(20):
            page = call(f'/threads/{thread}/{path}?' + urlencode(query))
            if page['thread_id'] != thread:
                raise RuntimeError('Wrong thread')
            for event in page['events']:
                if event.get('attempt_id') != attempt:
                    continue
                payload = event['payload']
                if (payload.get('reader_update') or {}).get('kind') == 'step':
                    step = True
                if event['event_type'] == 'attempt_completed' and payload.get('answer'):
                    body = payload['answer'].strip()
                    # The release probe requests prose about the catalog. No
                    # internal envelope or delivery error is a valid response.
                    if (not body or body.startswith(('{', '[{', '```json', '答复格式异常'))
                            or any(token in body for token in ('<capstone-', '"verdict":', 'capstone-answer-view/'))
                            or (payload.get('admission') or {}).get('mode') == 'limited'):
                        raise RuntimeError('Unusable public probe answer')
                    if saved is not None and body != saved:
                        raise RuntimeError('Public probe answers differ')
                    saved = body
                    answer = True
            if (step and answer) or not page['has_more']:
                break
            if history:
                query['before'] = page['next_before_event_seq']
            else:
                query['after'] = page['next_after']
        if not (step and answer):
            raise RuntimeError('Missing public progress or answer')
    print('reader verified')


def submit():
    if call('/workspace/gateways')['selected_id'] != 'dky3-trial':
        raise RuntimeError('Wrong gateway')
    session = call('/threads', {'session_type': 'enterprise-research'})
    thread = session['thread_id']
    command = dict(schema='capstone-command/2', thread_id=thread, run_id=session['run']['run_id'],
                   command_id='cmd_' + uuid.uuid4().hex, idempotency_key='idem_' + uuid.uuid4().hex,
                   kind='send_message', target=dict(kind='work', id='new', expected_revision=0),
                   payload=dict(work_mode='aligned', text='【部署验证】只读核对三区试用国调 Atlas。请分别查出变电站和交流线路的对象类型名称及各自一个实际字段名，列出来源。不要查询业务记录。'))
    print(thread, flush=True)
    receipt = call('/threads/' + thread + '/commands', command)
    if receipt['status'] != 'accepted':
        raise RuntimeError('Command rejected')
    print(receipt['target']['attempt_id'], flush=True)


if __name__ == '__main__':
    {'inspect': inspect_lane, 'submit': submit, 'reader': verify_reader}[sys.argv[1]](*sys.argv[2:])
