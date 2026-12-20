"""Run inside the lane API. Only the explicit submit operation creates a thread."""
import json
import os
import sys
import time
import uuid
from urllib.parse import urlencode
from urllib.request import Request, urlopen

from capstone_agent.general_executor_composition import configured_general_executor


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
        catalog = [instance, data['catalog_revision'], init['digest'],
                   atlas['total_object_types'], atlas['total_type_relations']]
        if init['status'] != 'ready' or not all(catalog):
            raise RuntimeError('Incomplete gateway initialization')
        catalogs.append(catalog)
    if catalogs[0] != catalogs[1]:
        raise RuntimeError('Workspace catalog mismatch')
    print(json.dumps(dict(catalog=catalogs[0], identity=executor.identity['config_revision'])))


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
    {'inspect': inspect_lane, 'submit': submit}[sys.argv[1]]()
