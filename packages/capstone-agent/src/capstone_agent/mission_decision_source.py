"""Project one selected user command from the Mission origin ledger."""
from hashlib import sha256


def decision_source(event, submission, *, mission_id, origin, work_id, attempt_id, event_id):
    """Bind the original text to a previously selected command and execution."""
    binding = submission.get('_mission') or {}
    if (binding.get('schema') != 'capstone-native-mission/1' or binding.get('mission_id') != mission_id
            or binding.get('origin') != origin or '_mission_review' in submission):
        raise ValueError('Mission decision source is outside the selected origin')
    thread_id = origin['thread_id']
    payload = event.payload
    if (event.event_type != 'command_accepted' or event.visibility != 'public'
            or event.thread_id != thread_id or event.event_id != event_id
            or not attempt_id or event.attempt_id != attempt_id
            or payload.get('work_id') != work_id or payload.get('kind') not in {'send_auto', 'send_message'}):
        raise ValueError('Mission decision source does not match the selected user command')
    command_id = payload.get('command_id')
    text = payload.get('payload', {}).get('text')
    if not isinstance(command_id, str) or not command_id or not isinstance(text, str) or not text.strip():
        raise ValueError('Mission decision source is missing its command identity or text')
    if submission.get('input', {}).get('text') != text:
        raise ValueError('Mission decision text differs from the accepted execution input')
    return {'mission_id': mission_id, 'thread_id': thread_id, 'work_id': work_id, 'attempt_id': attempt_id,
            'event_id': event_id, 'command_id': command_id, 'text': text,
            'sha256_utf8': sha256(text.encode('utf-8')).hexdigest()}
