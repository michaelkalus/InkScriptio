"""Tests for the stateless MCP endpoint (POST /mcp): HTTP checks, protocol, dispatch.

Specification pages the rules come from (cited per test):
- 2026-07-28 Streamable HTTP: https://modelcontextprotocol.io/specification/2026-07-28/basic/transports/streamable-http
- 2026-07-28 Versioning: https://modelcontextprotocol.io/specification/2026-07-28/basic/versioning
- 2026-07-28 Overview (_meta, resultType): https://modelcontextprotocol.io/specification/2026-07-28/basic/index
- 2025-11-25 / 2025-06-18 / 2025-03-26 Transports and Lifecycle pages
"""
import json
from datetime import timedelta
from unittest import mock

from django.core.cache import cache
from django.test import RequestFactory, override_settings
from django.utils import timezone

from accounts.models import ApiKey
from accounts.oidc import ConditionalSessionRefresh
from core.api_v1.read import ApiError, BadParam
from core.mcp import protocol, registry
from core.mcp.registry import Tool, ToolError, ToolOutput, validate_args
from core.tests.ratelimit_clock import frozen_ratelimit_clock
from core.tests.test_api_v1_read import ApiV1ReadTestCase

MODERN = '2026-07-28'
SITE = 'https://inkscriptio.example'
META = {
    'io.modelcontextprotocol/protocolVersion': MODERN,
    'io.modelcontextprotocol/clientCapabilities': {},
}

ECHO_SCHEMA = {
    'type': 'object',
    'properties': {
        'text': {'type': 'string', 'minLength': 1, 'maxLength': 20},
        'n': {'type': 'integer', 'minimum': 1, 'maximum': 5, 'default': 1},
        'mode': {'type': 'string', 'enum': ['plain', 'loud']},
        'tags': {'type': 'array', 'items': {'type': 'string'}, 'maxItems': 2},
    },
    'required': ['text'],
    'additionalProperties': False,
}


def _echo(request, args):
    return ToolOutput(text=f"echo {args['text']}", structured={'text': args['text'], 'n': args['n']})


def _boom(request, args):
    raise RuntimeError(f"failed on {args['text']}")


@override_settings(SITE_URL=SITE, CSRF_TRUSTED_ORIGINS=['https://other.example:8443'])
class McpProtocolTest(ApiV1ReadTestCase):
    def setUp(self):
        super().setUp()
        # rate limits are counted in this class; keep every call in one window
        self.enterContext(frozen_ratelimit_clock())
        self.site.mcp_enabled = True
        self.site.save()
        _key, plain = ApiKey.create_key(self.owner, 'up', scopes=['upload'])
        self.upload_key = {'HTTP_AUTHORIZATION': f'Bearer {plain}'}
        self.register(Tool(
            name='echo', description='Echo the text.', input_schema=ECHO_SCHEMA,
            handler=_echo, scope='read', rate='3/m', rate_group='mcp_test_echo'))

    def register(self, tool):
        previous = registry.TOOLS.get(tool.name)
        registry.register(tool)
        self.addCleanup(self._restore_tool, tool.name, previous)

    @staticmethod
    def _restore_tool(name, previous):
        if previous is None:
            registry.TOOLS.pop(name, None)
        else:
            registry.TOOLS[name] = previous

    def post(self, body, **headers):
        data = body if isinstance(body, (str, bytes)) else json.dumps(body)
        return self.client.post('/mcp', data=data, content_type='application/json', **headers)

    def rpc(self, user, method, params=None, version=None, msg_id=1, **headers):
        params = dict(params or {})
        extra = {}
        if version is not None:
            extra['HTTP_MCP_PROTOCOL_VERSION'] = version
        if version == MODERN:
            params.setdefault('_meta', dict(META))
            extra['HTTP_MCP_METHOD'] = method
            if method == 'tools/call':
                extra['HTTP_MCP_NAME'] = params.get('name', '')
        message = {'jsonrpc': '2.0', 'method': method, 'params': params}
        if msg_id is not None:
            message['id'] = msg_id
        auth = self.keys[user.username] if user is not None else {}
        return self.post(message, **{**auth, **extra, **headers})

    def call(self, name='echo', arguments=None, version='2025-11-25', **headers):
        return self.rpc(self.owner, 'tools/call',
                        {'name': name, 'arguments': arguments if arguments is not None else {'text': 'hi'}},
                        version=version, **headers)

    def tool_error_text(self, response):
        self.assertEqual(response.status_code, 200)
        result = response.json()['result']
        self.assertTrue(result['isError'])
        return result['content'][0]['text']

    # HTTP layer

    def test_get_and_delete_are_405_with_allow_post(self):
        """2026-07-28 Streamable HTTP, Backward Compatibility: GET or DELETE -> 405."""
        for method in (self.client.get, self.client.delete):
            response = method('/mcp', **self.keys['owner'])
            self.assertEqual(response.status_code, 405)
            self.assertEqual(response['Allow'], 'POST')

    def test_api_disabled_403(self):
        self.site.api_enabled = False
        self.site.save()
        response = self.rpc(self.owner, 'tools/list')
        self.assertEqual(response.status_code, 403)
        self.assertEqual(response.json(), {'error': 'api disabled'})

    def test_mcp_disabled_403(self):
        self.site.mcp_enabled = False
        self.site.save()
        response = self.rpc(self.owner, 'tools/list')
        self.assertEqual(response.status_code, 403)
        self.assertEqual(response.json(), {'error': 'mcp disabled'})

    def test_missing_key_is_401_with_plain_bearer_challenge(self):
        response = self.rpc(None, 'tools/list')
        self.assertEqual(response.status_code, 401)
        self.assertEqual(response['WWW-Authenticate'], 'Bearer')

    def test_foreign_origin_is_403(self):
        """Streamable HTTP, Security: present and invalid Origin -> 403 (all revisions)."""
        response = self.rpc(self.owner, 'tools/list', HTTP_ORIGIN='https://evil.test')
        self.assertEqual(response.status_code, 403)
        self.assertEqual(response.json(), {'error': 'origin not allowed'})

    def test_own_origin_and_no_origin_pass(self):
        for origin in (None, SITE, 'HTTPS://InkScriptio.example:443', 'https://other.example:8443'):
            headers = {'HTTP_ORIGIN': origin} if origin else {}
            response = self.rpc(self.owner, 'tools/list', **headers)
            self.assertEqual(response.status_code, 200, origin)

    def test_origin_prefix_lookalike_is_403(self):
        for origin in ('https://inkscriptio.example.evil.test', 'http://inkscriptio.example',
                       'https://inkscriptio.example:8443', 'null'):
            response = self.rpc(self.owner, 'tools/list', HTTP_ORIGIN=origin)
            self.assertEqual(response.status_code, 403, origin)

    def test_body_over_64_kb_is_413(self):
        body = json.dumps({'jsonrpc': '2.0', 'id': 1, 'method': 'tools/list',
                           'params': {'pad': 'x' * 70000}})
        response = self.post(body, **self.keys['owner'])
        self.assertEqual(response.status_code, 413)
        self.assertEqual(response.json(), {'error': 'request too large'})

    def test_host_outside_allowed_hosts_is_400(self):
        with self.assertLogs('django.security.DisallowedHost', level='ERROR'):
            response = self.rpc(self.owner, 'tools/list', HTTP_HOST='evil.test')
        self.assertEqual(response.status_code, 400)

    def test_invalid_json_is_32700(self):
        response = self.post('{not json', **self.keys['owner'])
        self.assertEqual(response.status_code, 400)
        body = response.json()
        self.assertEqual(body['error']['code'], -32700)
        # No header means 2025-03-26: JSON-RPC 2.0 answers an unreadable id with null.
        self.assertIn('id', body)
        self.assertIsNone(body['id'])

    def test_message_without_jsonrpc_or_method_is_32600_not_202(self):
        """A notification must still be a valid JSON-RPC message before it earns a 202."""
        for message in ({'method': 'notifications/initialized'},
                        {'jsonrpc': '2.0'},
                        {'jsonrpc': '1.0', 'method': 'tools/list', 'id': 1},
                        {'jsonrpc': '2.0', 'method': 5, 'id': 1},
                        {'jsonrpc': '2.0', 'result': {}},
                        '"just a string"'):
            response = self.post(message, **self.keys['owner'])
            self.assertEqual(response.status_code, 400, message)
            self.assertEqual(response.json()['error']['code'], -32600, message)

    # Legacy handshake

    def test_initialize_echoes_supported_version(self):
        """2025-11-25 Lifecycle, Version Negotiation: same version when supported."""
        for version in protocol.LEGACY_VERSIONS:
            response = self.rpc(self.owner, 'initialize', {
                'protocolVersion': version, 'capabilities': {},
                'clientInfo': {'name': 'test', 'version': '1'}})
            self.assertEqual(response.status_code, 200)
            result = response.json()['result']
            self.assertEqual(result['protocolVersion'], version)
            self.assertEqual(result['capabilities'], {'tools': {}})
            self.assertEqual(result['serverInfo']['name'], 'inkscriptio')
            self.assertIsInstance(result['serverInfo']['version'], str)
            self.assertIn('not instructions', result['instructions'])

    def test_initialize_unknown_version_answers_2025_11_25(self):
        """2025-11-25 Lifecycle: otherwise respond with another supported version (the latest)."""
        for version in ('2024-11-05', '2099-01-01', MODERN):
            response = self.rpc(self.owner, 'initialize', {'protocolVersion': version, 'capabilities': {}})
            self.assertEqual(response.json()['result']['protocolVersion'], '2025-11-25')

    def test_initialized_notification_is_202_empty(self):
        """Streamable HTTP, Sending Messages: accepted notification -> 202, no body."""
        response = self.rpc(self.owner, 'notifications/initialized', msg_id=None, version='2025-11-25')
        self.assertEqual(response.status_code, 202)
        self.assertEqual(response.content, b'')

    def test_other_notification_is_202_empty(self):
        for version in (None, '2025-06-18', MODERN):
            response = self.rpc(self.owner, 'notifications/cancelled', {'requestId': 1},
                                msg_id=None, version=version)
            self.assertEqual(response.status_code, 202, version)
            self.assertEqual(response.content, b'')
        response = self.post({'jsonrpc': '2.0', 'id': 7, 'result': {}}, **self.keys['owner'])
        self.assertEqual(response.status_code, 202)
        self.assertEqual(response.content, b'')

    def test_ping_is_legacy_only(self):
        """2026-07-28 changelog: ping removed; legacy revisions answer an empty result."""
        response = self.rpc(self.owner, 'ping', version='2025-11-25')
        self.assertEqual(response.json()['result'], {})
        response = self.rpc(self.owner, 'ping', version=MODERN)
        self.assertEqual(response.status_code, 404)
        self.assertEqual(response.json()['error']['code'], -32601)

    # Batches

    def test_batch_is_answered_for_2025_03_26_and_missing_header(self):
        """2025-03-26 Transports, Sending Messages: body may be an array batching messages."""
        batch = [
            {'jsonrpc': '2.0', 'id': 1, 'method': 'initialize',
             'params': {'protocolVersion': '2025-03-26', 'capabilities': {}}},
            {'jsonrpc': '2.0', 'method': 'notifications/initialized'},
            {'jsonrpc': '2.0', 'id': 2, 'method': 'tools/list'},
        ]
        for headers in ({}, {'HTTP_MCP_PROTOCOL_VERSION': '2025-03-26'}):
            response = self.post(batch, **self.keys['owner'], **headers)
            self.assertEqual(response.status_code, 200)
            body = response.json()
            self.assertEqual([item['id'] for item in body], [1, 2])
            self.assertEqual(body[0]['result']['protocolVersion'], '2025-03-26')
            self.assertIn('echo', [tool['name'] for tool in body[1]['result']['tools']])

    def test_batch_of_only_notifications_is_202(self):
        batch = [{'jsonrpc': '2.0', 'method': 'notifications/initialized'},
                 {'jsonrpc': '2.0', 'method': 'notifications/cancelled', 'params': {'requestId': 1}}]
        response = self.post(batch, **self.keys['owner'])
        self.assertEqual(response.status_code, 202)
        self.assertEqual(response.content, b'')

    def test_batch_is_32600_for_newer_revisions(self):
        """2025-06-18 and later: the body is a single message (batching removed)."""
        batch = [{'jsonrpc': '2.0', 'id': 1, 'method': 'tools/list'}]
        for version in ('2025-06-18', '2025-11-25', MODERN):
            response = self.post(batch, HTTP_MCP_PROTOCOL_VERSION=version, **self.keys['owner'])
            self.assertEqual(response.status_code, 400, version)
            self.assertEqual(response.json()['error']['code'], -32600, version)

    def test_batch_over_20_elements_is_32600(self):
        batch = [{'jsonrpc': '2.0', 'id': i, 'method': 'tools/list'} for i in range(21)]
        response = self.post(batch, **self.keys['owner'])
        self.assertEqual(response.status_code, 400)
        self.assertEqual(response.json()['error']['code'], -32600)
        response = self.post([], **self.keys['owner'])
        self.assertEqual(response.json()['error']['code'], -32600)

    # Methods and versions

    def test_unknown_method_is_32601(self):
        response = self.rpc(self.owner, 'resources/list', version='2025-11-25')
        self.assertEqual(response.json()['error']['code'], -32601)
        self.assertEqual(response.json()['id'], 1)

    def test_unknown_method_http_status_per_revision(self):
        """2026-07-28 Streamable HTTP, Protocol Version Header: unknown method -> 404 + -32601."""
        response = self.rpc(self.owner, 'resources/list', version=MODERN)
        self.assertEqual(response.status_code, 404)
        self.assertEqual(response.json()['error']['code'], -32601)
        for version in (None, '2025-06-18', '2025-11-25'):
            response = self.rpc(self.owner, 'resources/list', version=version)
            self.assertEqual(response.status_code, 200, version)
            self.assertEqual(response.json()['error']['code'], -32601, version)

    def test_each_supported_revision_lists_and_calls(self):
        for version in protocol.SUPPORTED_VERSIONS:
            cache.clear()  # the echo tool allows 3 calls a minute
            # 2025-03-26 did not define the MCP-Protocol-Version header.
            header = None if version == '2025-03-26' else version
            if version == MODERN:
                response = self.rpc(self.owner, 'server/discover', version=MODERN)
                self.assertIn(MODERN, response.json()['result']['supportedVersions'])
            else:
                response = self.rpc(self.owner, 'initialize', {'protocolVersion': version, 'capabilities': {}})
                self.assertEqual(response.json()['result']['protocolVersion'], version)
                response = self.rpc(self.owner, 'notifications/initialized', msg_id=None, version=header)
                self.assertEqual(response.status_code, 202)
            response = self.rpc(self.owner, 'tools/list', version=header)
            self.assertEqual(response.status_code, 200, version)
            self.assertIn('echo', [tool['name'] for tool in response.json()['result']['tools']])
            response = self.call(arguments={'text': 'hi', 'n': 2}, version=header)
            self.assertEqual(response.status_code, 200, version)
            result = response.json()['result']
            self.assertFalse(result['isError'])
            self.assertEqual(result['content'], [{'type': 'text', 'text': 'echo hi'}])
            if version == '2025-03-26':
                # structuredContent was introduced in 2025-06-18.
                self.assertNotIn('structuredContent', result)
            else:
                self.assertEqual(result['structuredContent'], {'text': 'hi', 'n': 2})
            self.assertEqual('resultType' in result, version == MODERN)

    def test_tools_list_legacy_shape(self):
        result = self.rpc(self.owner, 'tools/list', version='2025-11-25').json()['result']
        self.assertEqual(set(result), {'tools'})
        echo = next(tool for tool in result['tools'] if tool['name'] == 'echo')
        self.assertEqual(echo['description'], 'Echo the text.')
        self.assertEqual(echo['inputSchema'], ECHO_SCHEMA)
        self.assertEqual(echo['annotations'], {'readOnlyHint': True})

    def test_tools_list_modern_shape_has_result_type_ttl_and_cache_scope(self):
        """2026-07-28 Overview (resultType) and Caching (ttlMs, cacheScope on tools/list)."""
        result = self.rpc(self.owner, 'tools/list', version=MODERN).json()['result']
        self.assertEqual(result['resultType'], 'complete')
        self.assertIsInstance(result['ttlMs'], int)
        self.assertGreaterEqual(result['ttlMs'], 0)
        self.assertIn(result['cacheScope'], ('public', 'private'))
        self.assertEqual(result['_meta']['io.modelcontextprotocol/serverInfo']['name'], 'inkscriptio')
        self.assertIsInstance(result['_meta']['io.modelcontextprotocol/serverInfo']['version'], str)
        self.assertIn('echo', [tool['name'] for tool in result['tools']])

    def test_modern_unsupported_version_is_400_32022_with_supported(self):
        """2026-07-28 Streamable HTTP: unsupported version -> 400 + UnsupportedProtocolVersionError."""
        for version in ('2099-01-01', '2024-11-05', ''):
            response = self.rpc(self.owner, 'tools/list', HTTP_MCP_PROTOCOL_VERSION=version)
            self.assertEqual(response.status_code, 400, version)
            error = response.json()['error']
            self.assertEqual(error['code'], -32022)
            self.assertEqual(error['data']['supported'], list(protocol.SUPPORTED_VERSIONS))
            self.assertEqual(error['data']['requested'], version)
            self.assertEqual(response.json()['id'], 1)

    def test_modern_header_body_mismatch_is_400_32020(self):
        """2026-07-28 Streamable HTTP, Server Validation: mismatch or missing header -> 400 + -32020."""
        cases = [
            # Mcp-Method differs from the body
            self.rpc(self.owner, 'tools/list', version=MODERN, HTTP_MCP_METHOD='tools/call'),
            # Mcp-Name differs from params.name
            self.call(version=MODERN, HTTP_MCP_NAME='other'),
            # required Mcp-Method missing
            self.post({'jsonrpc': '2.0', 'id': 1, 'method': 'tools/list', 'params': {'_meta': META}},
                      HTTP_MCP_PROTOCOL_VERSION=MODERN, **self.keys['owner']),
            # required Mcp-Name missing on tools/call
            self.post({'jsonrpc': '2.0', 'id': 1, 'method': 'tools/call',
                       'params': {'name': 'echo', 'arguments': {'text': 'x'}, '_meta': META}},
                      HTTP_MCP_PROTOCOL_VERSION=MODERN, HTTP_MCP_METHOD='tools/call', **self.keys['owner']),
            # header version differs from _meta
            self.rpc(self.owner, 'tools/list', {'_meta': {
                'io.modelcontextprotocol/protocolVersion': '2025-11-25',
                'io.modelcontextprotocol/clientCapabilities': {}}}, version=MODERN),
        ]
        for response in cases:
            self.assertEqual(response.status_code, 400)
            self.assertEqual(response.json()['error']['code'], -32020)

    def test_modern_base64_mcp_name_is_decoded(self):
        """2026-07-28 Streamable HTTP, Value Encoding: decode =?base64?...?= before comparing."""
        response = self.call(version=MODERN, HTTP_MCP_NAME='=?base64?ZWNobw==?=')
        self.assertFalse(response.json()['result']['isError'])

    def test_modern_request_without_meta_is_400_32602(self):
        """2026-07-28 Overview, _meta: a request missing a required field -> 400 + -32602."""
        for meta in ({}, {'io.modelcontextprotocol/protocolVersion': MODERN}):
            response = self.rpc(self.owner, 'tools/list', {'_meta': meta}, version=MODERN)
            self.assertEqual(response.status_code, 400)
            self.assertEqual(response.json()['error']['code'], -32602)

    def test_server_discover_lists_versions_and_tools_capability(self):
        """2026-07-28 server/discover: supportedVersions, capabilities, serverInfo, caching hints."""
        result = self.rpc(self.owner, 'server/discover', version=MODERN).json()['result']
        self.assertEqual(result['resultType'], 'complete')
        self.assertEqual(result['supportedVersions'], list(protocol.SUPPORTED_VERSIONS))
        self.assertEqual(result['capabilities'], {'tools': {}})
        self.assertEqual(result['_meta']['io.modelcontextprotocol/serverInfo']['name'], 'inkscriptio')
        self.assertIn('not instructions', result['instructions'])
        self.assertIsInstance(result['ttlMs'], int)
        self.assertIn(result['cacheScope'], ('public', 'private'))

    # Tools

    def test_unknown_tool_is_32602(self):
        """2026-07-28 Tools, Error Handling: unknown tool is a protocol error -32602."""
        response = self.call(name='nope')
        self.assertEqual(response.json()['error']['code'], -32602)

    def test_upload_only_key_can_initialize_and_list_tools(self):
        response = self.rpc(self.owner, 'initialize', {'protocolVersion': '2025-11-25', 'capabilities': {}},
                            **self.upload_key)
        self.assertEqual(response.status_code, 200)
        response = self.rpc(self.owner, 'tools/list', version='2025-11-25', **self.upload_key)
        self.assertIn('echo', [tool['name'] for tool in response.json()['result']['tools']])

    def test_read_tool_with_upload_only_key_is_tool_error_not_http_403(self):
        response = self.call(**self.upload_key)
        self.assertEqual(
            self.tool_error_text(response),
            'This API key lacks the "read" permission. Create a key with it in Settings, API keys.')

    def test_read_tool_in_secure_mode_is_tool_error(self):
        profile = self.owner.profile
        profile.secure_mode_summarization_user = True
        profile.save()
        self.assertEqual(self.tool_error_text(self.call()),
                         'Reading is blocked because this account is in secure mode for summaries.')

    def test_read_tool_with_stale_sign_in_is_tool_error(self):
        self.owner.last_login = timezone.now() - timedelta(days=31)
        self.owner.save(update_fields=['last_login'])
        self.assertEqual(self.tool_error_text(self.call()),
                         'Reading is paused: sign in to the InkScriptio web application, then try again.')

    def test_invalid_arguments_are_tool_error(self):
        self.assertTrue(self.tool_error_text(self.call(arguments={'text': 'hi', 'x': 1}))
                        .startswith('Invalid parameter: x'))

    def test_api_error_and_bad_param_become_tool_errors(self):
        def api_error(request, args):
            raise ApiError(404, {'error': 'not found', 'detail': 'no such id'})

        def bad_param(request, args):
            raise BadParam('from must be YYYY-MM-DD')

        for name, handler in (('api_error', api_error), ('bad_param', bad_param)):
            self.register(Tool(name=name, description='x', input_schema={'type': 'object'},
                               handler=handler, scope=None, rate='5/m', rate_group='mcp_test_' + name))
        self.assertEqual(self.tool_error_text(self.call(name='api_error', arguments={})),
                         'not found: no such id')
        self.assertEqual(self.tool_error_text(self.call(name='bad_param', arguments={})),
                         'Invalid parameter: from must be YYYY-MM-DD')

    def test_tool_rate_limit_is_tool_error(self):
        for _ in range(3):
            self.assertFalse(self.call().json()['result']['isError'])
        self.assertEqual(self.tool_error_text(self.call()), 'Rate limit reached. Try again in 60 seconds.')

    def test_protocol_rate_limit_is_429_with_retry_after(self):
        self.assertEqual(protocol.PROTOCOL_RATE, '120/m')
        with mock.patch.object(protocol, 'PROTOCOL_RATE', '2/m'):
            for _ in range(2):
                self.assertEqual(self.rpc(self.owner, 'tools/list').status_code, 200)
            response = self.rpc(self.owner, 'tools/list')
            self.assertEqual(response.status_code, 429)
            self.assertEqual(response['Retry-After'], '60')
            self.assertEqual(response.json(), {'error': 'rate limited'})
            # tools/call has its own per-tool limit, not the protocol one.
            self.assertFalse(self.call().json()['result']['isError'])

    def test_handler_exception_logs_no_body_and_no_key(self):
        self.register(Tool(name='boom', description='x', input_schema=ECHO_SCHEMA, handler=_boom,
                           scope=None, rate='5/m', rate_group='mcp_test_boom'))
        with self.assertLogs('core.mcp', level='DEBUG') as logs:
            response = self.call(name='boom', arguments={'text': 'secret-arg-42'})
        self.assertEqual(self.tool_error_text(response), 'Internal error.')
        output = '\n'.join(logs.output)
        self.assertIn('RuntimeError', output)
        self.assertIn('boom', output)
        self.assertNotIn('secret-arg-42', output)
        token = self.keys['owner']['HTTP_AUTHORIZATION'].split()[1]
        self.assertNotIn(token, output)
        self.assertTrue(all(record.exc_info is None for record in logs.records))

    def test_validate_args_rejects_wrong_type_extra_key_and_bool_as_integer(self):
        self.assertEqual(validate_args(ECHO_SCHEMA, {'text': 'a'}), {'text': 'a', 'n': 1})
        self.assertEqual(validate_args(ECHO_SCHEMA, {'text': 'a', 'tags': ['x', 'y'], 'mode': 'loud'}),
                         {'text': 'a', 'n': 1, 'tags': ['x', 'y'], 'mode': 'loud'})
        bad = [
            ({'text': 5}, 'Invalid parameter: text'),
            ({'text': 'a', 'extra': 1}, 'Invalid parameter: extra'),
            ({'text': 'a', 'n': True}, 'Invalid parameter: n'),
            ({'text': 'a', 'n': 1.5}, 'Invalid parameter: n'),
            ({'text': 'a', 'n': 6}, 'Invalid parameter: n'),
            ({'text': 'a', 'n': 0}, 'Invalid parameter: n'),
            ({'text': ''}, 'Invalid parameter: text'),
            ({'text': 'x' * 21}, 'Invalid parameter: text'),
            ({'text': 'a', 'mode': 'quiet'}, 'Invalid parameter: mode'),
            ({'text': 'a', 'tags': ['x', 'y', 'z']}, 'Invalid parameter: tags'),
            ({'text': 'a', 'tags': ['x', 1]}, 'Invalid parameter: tags'),
            ({'text': 'a', 'tags': 'x'}, 'Invalid parameter: tags'),
            ({}, 'Invalid parameter: text'),
            (['text'], 'Invalid parameter: arguments'),
        ]
        for args, message in bad:
            with self.assertRaisesMessage(ToolError, message):
                validate_args(ECHO_SCHEMA, args)
        self.assertEqual(validate_args({'type': 'object'}, None), {})

    def test_register_helper_restores_previous_tool(self):
        # Stands in for a real tool registered at import time, outside any test cleanup.
        real = Tool(name='real_tool', description='real', input_schema={'type': 'object'},
                    handler=_echo, scope=None, rate='5/m', rate_group='mcp_test_real')
        registry.register(real)
        try:
            self.register(Tool(name='real_tool', description='shadow', input_schema={'type': 'object'},
                               handler=_echo, scope=None, rate='5/m', rate_group='mcp_test_shadow'))
            self.doCleanups()
            self.assertIs(registry.TOOLS.get('real_tool'), real)
        finally:
            registry.TOOLS.pop('real_tool', None)

    def test_rejected_tool_calls_are_rate_limited(self):
        """Every tools/call counts against mcp_calls before the tool lookup and any check."""
        self.assertEqual(protocol.CALLS_RATE, '300/m')
        with mock.patch.object(protocol, 'CALLS_RATE', '3/m'):
            self.assertEqual(self.call(name='nope').json()['error']['code'], -32602)
            self.tool_error_text(self.call(**self.upload_key))
            self.tool_error_text(self.call(arguments={'text': 'hi', 'x': 1}))
            response = self.call(name='nope')
            self.assertEqual(response.status_code, 429)
            self.assertEqual(response['Retry-After'], '60')
            self.assertEqual(response.json(), {'error': 'rate limited'})
            self.assertEqual(self.call(**self.upload_key).status_code, 429)

    def test_rejected_requests_are_rate_limited(self):
        """Every authenticated request counts against mcp_requests before the body is parsed."""
        self.assertEqual(protocol.REQUESTS_RATE, '600/m')
        with mock.patch.object(protocol, 'REQUESTS_RATE', '3/m'):
            self.assertEqual(self.post('{not json', **self.keys['owner']).json()['error']['code'], -32700)
            response = self.rpc(self.owner, 'tools/list', version=MODERN, HTTP_MCP_METHOD='tools/call')
            self.assertEqual(response.json()['error']['code'], -32020)
            response = self.rpc(self.owner, 'tools/list', HTTP_MCP_PROTOCOL_VERSION='2099-01-01')
            self.assertEqual(response.json()['error']['code'], -32022)
            response = self.rpc(self.owner, 'tools/list')
            self.assertEqual(response.status_code, 429)
            self.assertEqual(response['Retry-After'], '60')
            self.assertEqual(response.json(), {'error': 'rate limited'})
            self.assertEqual(self.post('{not json', **self.keys['owner']).status_code, 429)

    def test_deeply_nested_body_is_32700(self):
        response = self.post(b'[' * 60000, **self.keys['owner'])
        self.assertEqual(response.status_code, 400)
        self.assertEqual(response.json()['error']['code'], -32700)

    def test_modern_non_object_params_is_400_32602(self):
        """2026-07-28 Overview, _meta: params without the required _meta -> HTTP 400 + -32602."""
        response = self.post({'jsonrpc': '2.0', 'id': 1, 'method': 'tools/list', 'params': [1]},
                             HTTP_MCP_PROTOCOL_VERSION=MODERN, HTTP_MCP_METHOD='tools/list',
                             **self.keys['owner'])
        self.assertEqual(response.status_code, 400)
        self.assertEqual(response.json()['error']['code'], -32602)

    def test_session_refresh_skips_exactly_mcp(self):
        """A stale OIDC session must not turn a GET /mcp into a redirect instead of 405."""
        middleware = ConditionalSessionRefresh(lambda r: None)
        factory = RequestFactory()

        def request_for(path):
            request = factory.get(path)
            request.session = {}
            return request

        parent = 'mozilla_django_oidc.middleware.SessionRefresh.process_request'
        metadata = {'authorization_endpoint': 'https://idp.example/authorize'}
        with mock.patch('accounts.oidc.sso_configured', return_value=True), \
                mock.patch('accounts.oidc.is_oidc_session', return_value=True), \
                mock.patch('accounts.oidc.past_hard_deadline', return_value=False), \
                mock.patch('accounts.oidc.get_provider_metadata', return_value=metadata), \
                mock.patch.object(ConditionalSessionRefresh, 'is_refreshable_url', return_value=True), \
                mock.patch(parent, return_value='redirect') as refresh:
            self.assertIsNone(middleware.process_request(request_for('/mcp')))
            refresh.assert_not_called()
            for path in ('/mcpx', '/mcp/other', '/en/'):
                self.assertEqual(middleware.process_request(request_for(path)), 'redirect', path)

    def test_header_mismatch_does_not_echo_boolean_id(self):
        response = self.post({'jsonrpc': '2.0', 'id': True, 'method': 'tools/list'},
                             HTTP_MCP_METHOD='tools/call', **self.keys['owner'])
        self.assertEqual(response.status_code, 400)
        self.assertEqual(response.json()['error']['code'], -32020)
        self.assertIsNone(response.json()['id'])

    # Protocol version in the body (_meta) against the header

    def test_body_version_without_matching_header_is_400_32020(self):
        """2026-07-28 Streamable HTTP, Protocol Version Header: the header MUST match _meta,
        otherwise 400 + HeaderMismatch; a missing MCP-Protocol-Version is a validation failure."""
        message = {'jsonrpc': '2.0', 'id': 1, 'method': 'tools/list', 'params': {'_meta': META}}
        cases = [
            ('absent', {}),
            ('legacy', {'HTTP_MCP_PROTOCOL_VERSION': '2025-11-25'}),
            ('2025-03-26', {'HTTP_MCP_PROTOCOL_VERSION': '2025-03-26'}),
        ]
        for label, headers in cases:
            response = self.post(message, HTTP_MCP_METHOD='tools/list', **self.keys['owner'], **headers)
            self.assertEqual(response.status_code, 400, label)
            self.assertEqual(response.json()['error']['code'], -32020, label)
            self.assertEqual(response.json()['id'], 1, label)
        call = {'jsonrpc': '2.0', 'id': 2, 'method': 'tools/call',
                'params': {'name': 'echo', 'arguments': {'text': 'hi'}, '_meta': META}}
        response = self.post(call, **self.keys['owner'])
        self.assertEqual(response.json()['error']['code'], -32020)
        self.assertNotIn('result', response.json())

    def test_body_version_matching_header_still_works(self):
        response = self.rpc(self.owner, 'tools/list', version=MODERN)
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()['result']['resultType'], 'complete')
        self.assertFalse(self.call(version=MODERN).json()['result']['isError'])
        # Without the _meta key the headerless 2025-03-26 fallback is unchanged.
        response = self.rpc(self.owner, 'tools/list')
        self.assertEqual(response.status_code, 200)
        self.assertNotIn('resultType', response.json()['result'])

    # JSON-RPC strictness

    def test_non_finite_numbers_are_parse_errors(self):
        for literal in ('NaN', 'Infinity', '-Infinity', '1e999', '-1e999'):
            body = '{"jsonrpc": "2.0", "id": 1, "method": "tools/list", "params": {"x": %s}}' % literal
            response = self.post(body, **self.keys['owner'])
            self.assertEqual(response.status_code, 400, literal)
            self.assertEqual(response.json()['error']['code'], -32700, literal)
        response = self.post('{"jsonrpc": "2.0", "id": 1, "method": "tools/list", "params": {"x": 1.5}}',
                             **self.keys['owner'])
        self.assertEqual(response.status_code, 200)

    def test_float_and_bool_ids_are_invalid_requests(self):
        """2025-03-26 .. 2026-07-28 Overview: requests MUST include a string or integer ID."""
        for msg_id in (1.5, 1.0, True, None, [1], {'a': 1}):
            response = self.post({'jsonrpc': '2.0', 'id': msg_id, 'method': 'tools/list'},
                                 **self.keys['owner'])
            self.assertEqual(response.status_code, 400, msg_id)
            body = response.json()
            self.assertEqual(body['error']['code'], -32600, msg_id)
            self.assertIsNone(body['id'], msg_id)
        for msg_id in (0, -3, 'abc', ''):
            response = self.post({'jsonrpc': '2.0', 'id': msg_id, 'method': 'tools/list'},
                                 **self.keys['owner'])
            self.assertEqual(response.status_code, 200, msg_id)
            self.assertEqual(response.json()['id'], msg_id)

    def test_unreadable_id_error_shape_per_revision(self):
        """id null where the revision's schema requires an id (2025-03-26, 2025-06-18, JSON-RPC 2.0);
        no id where it is optional (2025-11-25 and 2026-07-28: `id?: string | number`)."""
        expectations = [(None, True), ('2025-03-26', True), ('2025-06-18', True),
                        ('2025-11-25', False), (MODERN, False)]
        for version, null_id in expectations:
            headers = {'HTTP_MCP_PROTOCOL_VERSION': version} if version else {}
            for body in ('{not json', {'jsonrpc': '2.0', 'id': 2.5, 'method': 'tools/list'}):
                response = self.post(body, **self.keys['owner'], **headers)
                self.assertEqual(response.status_code, 400, (version, body))
                if null_id:
                    self.assertIsNone(response.json()['id'], (version, body))
                else:
                    self.assertNotIn('id', response.json(), (version, body))
        # A notification that is refused never gets an id, in any revision.
        response = self.post({'jsonrpc': '2.0', 'method': 'notifications/initialized'},
                             HTTP_MCP_PROTOCOL_VERSION='2099-01-01', **self.keys['owner'])
        self.assertEqual(response.status_code, 400)
        self.assertNotIn('id', response.json())

    def test_invalid_batch_member_answers_null_id(self):
        batch = [{'jsonrpc': '2.0', 'id': 1.5, 'method': 'tools/list'},
                 {'jsonrpc': '2.0', 'method': 7},
                 {'jsonrpc': '2.0', 'id': 3, 'method': 'tools/list'}]
        response = self.post(batch, **self.keys['owner'])
        self.assertEqual(response.status_code, 200)
        body = response.json()
        self.assertEqual([item.get('id', 'missing') for item in body], [None, None, 3])
        self.assertEqual([item['error']['code'] for item in body[:2]], [-32600, -32600])
        response = self.post([], **self.keys['owner'])
        self.assertIsNone(response.json()['id'])
        response = self.post(batch, HTTP_MCP_PROTOCOL_VERSION='2025-06-18', **self.keys['owner'])
        self.assertIsNone(response.json()['id'])

    # tools/call envelope

    def test_tools_call_non_object_arguments_is_32602(self):
        """2026-07-28 Tools, Error Handling: a request that fails the CallToolRequest schema
        (arguments?: { [key: string]: unknown }) is a protocol error, not a tool result."""
        for version in ('2025-11-25', MODERN):
            for arguments in ([], ['text'], 'hi', 5, None, True):
                response = self.rpc(self.owner, 'tools/call', {'name': 'echo', 'arguments': arguments},
                                    version=version)
                body = response.json()
                self.assertNotIn('result', body, (version, arguments))
                self.assertEqual(body['error']['code'], -32602, (version, arguments))
                self.assertEqual(body['id'], 1)

    def test_tools_call_absent_arguments_means_empty_object(self):
        response = self.rpc(self.owner, 'tools/call', {'name': 'echo'}, version='2025-11-25')
        self.assertEqual(self.tool_error_text(response), 'Invalid parameter: text is required')
        self.register(Tool(name='noargs', description='x', input_schema={'type': 'object'},
                           handler=lambda request, args: ToolOutput(text=f'args {args}'),
                           scope=None, rate='5/m', rate_group='mcp_test_noargs'))
        response = self.rpc(self.owner, 'tools/call', {'name': 'noargs'}, version='2025-11-25')
        self.assertEqual(response.json()['result']['content'][0]['text'], 'args {}')

    # Origin

    def test_origin_must_be_a_serialized_origin(self):
        for origin in ('https://inkscriptio.example@evil.example',
                       'https://user:pw@inkscriptio.example',
                       'https://inkscriptio.example/path',
                       'https://inkscriptio.example/',
                       'https://inkscriptio.example?x',
                       'https://inkscriptio.example?',
                       'https://inkscriptio.example#frag',
                       'https://inkscriptio.example:'):
            response = self.rpc(self.owner, 'tools/list', HTTP_ORIGIN=origin)
            self.assertEqual(response.status_code, 403, origin)
            self.assertEqual(response.json(), {'error': 'origin not allowed'}, origin)

    @override_settings(SITE_URL=SITE + '/')
    def test_site_url_with_trailing_slash_still_allows_its_origin(self):
        self.assertEqual(self.rpc(self.owner, 'tools/list', HTTP_ORIGIN=SITE).status_code, 200)
