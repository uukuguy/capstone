"""Application-owned model profiles; only public frozen identities cross tasks."""
import hashlib
import json
import os
from pathlib import Path


def _config_path():
    configured = os.environ.get('CAPSTONE_WORKBENCH_LLM_PROFILES')
    if configured:
        return Path(configured)
    for root in (Path('/opt/general'), *Path(__file__).resolve().parents):
        candidate = root / 'configs/runtime/workbench-llm-profiles.json'
        if candidate.is_file():
            return candidate
    raise ValueError('Workbench LLM profiles are not installed')


class ProfileRegistry:
    def __init__(self, path=None, *, environment=None):
        self.environment = dict(os.environ if environment is None else environment)
        self.document = json.loads((Path(path) if path else _config_path()).read_text())
        if self.document['schema'] != 'capstone-workbench-llm-profiles/1':
            raise ValueError('Invalid workbench LLM profile schema')
        preset = self.environment.get('CAPSTONE_WORKBENCH_PRESET', 'local')
        if preset not in self.document['defaults']:
            raise ValueError('Unknown workbench deployment preset')
        self.default = self.document['defaults'][preset]
        self.profiles = {p['id']: p for p in self.document['profiles']}
        try:
            overrides = json.loads(self.environment.get('CAPSTONE_THIN_CONTEXT_PROFILES') or '{}')
        except json.JSONDecodeError:
            raise ValueError('Invalid thin context profile overrides') from None
        if (not isinstance(overrides, dict) or any(profile not in self.profiles or type(enabled) is not bool
                for profile, enabled in overrides.items())):
            raise ValueError('Invalid thin context profile overrides')
        self._thin_context_overrides = overrides
        try:
            entry_overrides = json.loads(self.environment.get('CAPSTONE_CONVERSATION_ENTRY_PROFILES') or '{}')
        except json.JSONDecodeError:
            raise ValueError('Invalid conversation entry profile overrides') from None
        if (not isinstance(entry_overrides, dict) or any(profile not in self.profiles or type(enabled) is not bool
                for profile, enabled in entry_overrides.items())):
            raise ValueError('Invalid conversation entry profile overrides')
        self._conversation_entry_overrides = entry_overrides
        try:
            deferred_overrides = json.loads(self.environment.get('CAPSTONE_DEFERRED_RESEARCH_PROFILES') or '{}')
        except json.JSONDecodeError:
            raise ValueError('Invalid deferred research profile overrides') from None
        if (not isinstance(deferred_overrides, dict) or any(profile not in self.profiles or type(enabled) is not bool
                for profile, enabled in deferred_overrides.items())):
            raise ValueError('Invalid deferred research profile overrides')
        self._deferred_research_overrides = deferred_overrides

    def thin_context_enabled(self, profile_id, *, progressive_entry=False):
        mode = self.environment.get('CAPSTONE_THIN_INITIAL_CONTEXT', 'auto')
        default = mode == '1' or mode == 'auto' and progressive_entry
        return self._thin_context_overrides.get(profile_id, default)

    def conversation_entry_enabled(self, profile_id) -> bool:
        mode = self.environment.get('CAPSTONE_CONVERSATION_ENTRY', 'auto').strip().lower()
        if mode == '0':
            return False
        if profile_id in self._conversation_entry_overrides:
            return self._conversation_entry_overrides[profile_id]
        if mode == '1':
            return True
        if mode != 'auto':
            raise ValueError('Invalid conversation entry mode')
        p = self.profiles.get(profile_id)
        if isinstance(p, dict):
            if p.get('reasoning') is False:
                return False
            req_opts = p.get('request_options')
            kwargs = req_opts.get('chat_template_kwargs') if isinstance(req_opts, dict) else None
            if isinstance(kwargs, dict):
                if kwargs.get('enable_thinking') is False:
                    return False
                effort = kwargs.get('reasoning_effort')
                if isinstance(effort, str) and effort.strip().lower() in {'off', 'none', 'disabled', 'false'}:
                    return False
        return True

    def deferred_research_enabled(self, profile_id) -> bool:
        mode = self.environment.get('CAPSTONE_DEFERRED_RESEARCH', 'auto').strip().lower()
        if mode == '0':
            return False
        if profile_id in self._deferred_research_overrides:
            return self._deferred_research_overrides[profile_id]
        if mode == '1':
            return True
        if mode != 'auto':
            raise ValueError('Invalid deferred research mode')
        p = self.profiles.get(profile_id)
        if isinstance(p, dict):
            if p.get('reasoning') is False:
                return False
            req_opts = p.get('request_options')
            kwargs = req_opts.get('chat_template_kwargs') if isinstance(req_opts, dict) else None
            if isinstance(kwargs, dict):
                if kwargs.get('enable_thinking') is False:
                    return False
                effort = kwargs.get('reasoning_effort')
                if isinstance(effort, str) and effort.strip().lower() in {'off', 'none', 'disabled', 'false'}:
                    return False
        return True

    def _resolved(self, profile_id):
        if profile_id not in self.profiles:
            raise ValueError('Unknown workbench LLM profile')
        p = self.profiles[profile_id]
        if 'reasoning' in p and type(p['reasoning']) is not bool:
            raise ValueError('Workbench reasoning capability must be a boolean')
        if 'context_policy' in p:
            from .model_context_policy import checked_context_policy
            checked_context_policy(p['context_policy'])
        if 'request_policy' in p and (
                p['request_policy'] != 'llama-server' or p['provider'] != 'openai-compatible'
                or 'context_policy' not in p):
            raise ValueError('Invalid workbench request policy')
        if 'request_options' in p:
            req_opts = p['request_options']
            reserved = {'model', 'messages', 'stream', 'tools', 'tool_choice', 'max_tokens', 'max_completion_tokens', 'api_key', 'base_url'}
            if (not isinstance(req_opts, dict) or not req_opts
                    or any(not isinstance(k, str) or not k or k in reserved for k in req_opts)):
                raise ValueError('Invalid workbench request options')
            try:
                encoded_opts = json.dumps(req_opts, ensure_ascii=False, allow_nan=False).encode('utf-8')
            except (TypeError, ValueError):
                raise ValueError('Invalid workbench request options') from None
            if len(encoded_opts) > 2048:
                raise ValueError('Invalid workbench request options')
        options = p.get('title_request_options', {})
        model = p.get('model') or self.environment.get(p.get('model_env', ''), '')
        url = p.get('base_url') or self.environment.get(p.get('base_url_env', ''), '')
        if p['provider'] == 'deepseek':
            url = 'https://api.deepseek.com/v1'
        if p.get('request_policy') == 'llama-server' and url not in {
                'http://127.0.0.1:19090/v1', 'http://host.docker.internal:19090/v1',
                'http://127.0.0.1:19091/v1', 'http://host.docker.internal:19091/v1'}:
            url = ''
        key = self.environment.get(p.get('credential_env', ''), '')
        available = bool(model and url and (not p.get('credential_env') or key))
        execution = {key: value for key, value in p.items() if key not in {'label', 'icon', 'title_request_options'}}
        revision = hashlib.sha256(json.dumps({'profile': execution, 'model': model, 'base_url': url}, sort_keys=True).encode()).hexdigest()
        title_revision = hashlib.sha256(json.dumps(options, sort_keys=True).encode()).hexdigest()
        return {**p, 'model': model, 'base_url': url, 'key': key or 'internal', 'available': available, 'profile_revision': revision, 'title_request_revision': title_revision}

    def catalog(self):
        return {'default_profile_id': self.default, 'profiles': [{**{k: p[k] for k in ('id', 'label', 'model', 'available')}, 'icon': p.get('icon', 'server'),
                **({'context_policy': dict(p['context_policy'])} if 'context_policy' in p else {})}
                for p in (self._resolved(i) for i in self.profiles)]}

    def freeze(self, profile_id=None):
        p = self._resolved(profile_id or self.default)
        if not p['available']:
            raise ValueError('Workbench LLM profile is unavailable')
        return {'profile_id': p['id'], **{k: p[k] for k in ('provider', 'model', 'profile_revision')}}

    def resolve(self, selection):
        expected = self.freeze(selection.get('profile_id'))
        if selection != expected:
            # Accept previously issued whole-profile hashes only when they can
            # still be proven against this exact registered execution target.
            p = self.profiles[expected['profile_id']]
            resolved = self._resolved(expected['profile_id'])
            legacy = {hashlib.sha256(json.dumps({'profile': candidate, 'model': resolved['model'],
                'base_url': resolved['base_url']}, sort_keys=True).encode()).hexdigest()
                for candidate in (p, {k: v for k, v in p.items() if k != 'title_request_options'})}
            if p.get('request_policy') == 'llama-server':
                previous_execution = {k: v for k, v in p.items()
                    if k not in {'label', 'icon', 'title_request_options', 'request_policy'}}
                legacy.add(hashlib.sha256(json.dumps({'profile': previous_execution, 'model': resolved['model'],
                    'base_url': resolved['base_url']}, sort_keys=True).encode()).hexdigest())
            if p['id'] == 'intranet-dsv4-16804' and isinstance(p.get('context_policy'), dict):
                prior_policy = {'context_window_tokens': 1048576, 'max_output_tokens': 32768,
                    'compaction_reserve_tokens': 65536, 'compaction_keep_recent_tokens': 20000}
                prior_profile = {**{k: v for k, v in p.items() if k not in {'label', 'icon', 'title_request_options'}},
                                 'context_policy': prior_policy}
                legacy.add(hashlib.sha256(json.dumps({'profile': prior_profile, 'model': resolved['model'],
                    'base_url': resolved['base_url']}, sort_keys=True).encode()).hexdigest())
            if ({**selection, 'profile_revision': expected['profile_revision']} != expected
                    or selection.get('profile_revision') not in legacy):
                raise ValueError('Frozen workbench LLM profile changed; resubmit the instruction')
        return self._resolved(expected['profile_id'])
