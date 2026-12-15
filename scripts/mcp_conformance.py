#!/usr/bin/env python3
"""Conformance run of the InkScriptio MCP endpoint with the official Python client.

Usage (the key is read from the environment, never from the command line):

    INK_API_KEY=... uv run --with 'mcp==2.3.0' scripts/mcp_conformance.py --url https://host/mcp

Two runs over Streamable HTTP, each listing the tools, calling whoami and
list_transcriptions, and reading the first completed transcription of the list
with read_transcript (skipped, with a note, when the key sees none):

  1. protocol era 2026-07-28: Client(mode="auto") probes server/discover.
  2. protocol era 2025-06-18: Client(mode="legacy") runs the initialize
     handshake. The 2.x client always offers its newest handshake revision
     (2025-11-25) and has no public switch for an older one, so a small
     Transport wrapper (the public Transport protocol) rewrites the
     protocolVersion of the outgoing initialize request to 2025-06-18. The
     client then adopts whatever the server answers and stamps the
     MCP-Protocol-Version header from it.

Exits non-zero naming the failing step. The key is never printed.
"""
import argparse
import asyncio
import os
import re
import sys

import httpx2
import mcp_types as types
from mcp import Client
from mcp.client.streamable_http import streamable_http_client
from mcp.shared.exceptions import MCPError
from mcp.shared.message import SessionMessage

EXPECTED_TOOLS = {
    'whoami',
    'list_transcriptions',
    'search_transcriptions',
    'get_transcription',
    'read_transcript',
}
MODERN = '2026-07-28'
LEGACY = '2025-06-18'
# First completed transcription in the list_transcriptions text (id | date | length | status | ...).
DONE_ITEM = re.compile(r'^- id ([0-9a-f-]{36}) \| [^|\n]* \| [^|\n]* \| done \| ', re.MULTILINE)


class Failure(Exception):
    pass


def check(condition, step, detail):
    if not condition:
        raise Failure(f'{step}: {detail}')


class _PinWriter:
    """Write stream that rewrites the protocol version offered in initialize."""

    def __init__(self, inner, version):
        self._inner = inner
        self._version = version

    async def send(self, item, /):
        message = getattr(item, 'message', None)
        if isinstance(message, types.JSONRPCRequest) and message.method == 'initialize' and message.params:
            params = dict(message.params)
            params['protocolVersion'] = self._version
            item = SessionMessage(message.model_copy(update={'params': params}), item.metadata)
        await self._inner.send(item)

    async def aclose(self):
        await self._inner.aclose()

    async def __aenter__(self):
        await self._inner.__aenter__()
        return self

    async def __aexit__(self, *exc):
        return await self._inner.__aexit__(*exc)


class PinnedVersionTransport:
    """Streamable HTTP transport that offers a fixed handshake-era revision."""

    def __init__(self, url, http_client, version):
        self._cm = streamable_http_client(url, http_client=http_client)
        self._version = version

    async def __aenter__(self):
        read, write = await self._cm.__aenter__()
        return read, _PinWriter(write, self._version)

    async def __aexit__(self, *exc):
        return await self._cm.__aexit__(*exc)


def _text(result):
    return ''.join(block.text for block in result.content if getattr(block, 'type', '') == 'text')


async def run_era(label, expected_version, url, key):
    step_prefix = f'[{label}]'
    http_client = httpx2.AsyncClient(
        headers={'Authorization': f'Bearer {key}'},
        timeout=httpx2.Timeout(30.0, read=300.0),
    )
    async with http_client:
        if expected_version == MODERN:
            client = Client(streamable_http_client(url, http_client=http_client), mode='auto')
        else:
            client = Client(PinnedVersionTransport(url, http_client, expected_version), mode='legacy')
        try:
            async with client:
                check(client.protocol_version == expected_version, f'{step_prefix} negotiate',
                      f'negotiated {client.protocol_version}, expected {expected_version}')
                print(f'{step_prefix} negotiated protocol revision {client.protocol_version}')

                tools = await client.list_tools()
                names = {tool.name for tool in tools.tools}
                check(names == EXPECTED_TOOLS, f'{step_prefix} list tools', f'got {sorted(names)}')
                print(f'{step_prefix} tools: {", ".join(sorted(names))}')

                who = await client.call_tool('whoami', {})
                check(not who.is_error, f'{step_prefix} call whoami', f'tool error: {_text(who)[:200]}')
                check(_text(who).strip(), f'{step_prefix} call whoami', 'empty text content')
                print(f'{step_prefix} whoami ok')

                listing = await client.call_tool('list_transcriptions', {})
                check(not listing.is_error, f'{step_prefix} call list_transcriptions',
                      f'tool error: {_text(listing)[:200]}')
                check(_text(listing).strip(), f'{step_prefix} call list_transcriptions', 'empty text content')
                print(f'{step_prefix} list_transcriptions ok')

                found = DONE_ITEM.search(_text(listing))
                if found is None:
                    print(f'{step_prefix} read_transcript skipped: no completed transcription '
                          'visible to this key')
                else:
                    page = await client.call_tool('read_transcript', {'id': found.group(1)})
                    check(not page.is_error, f'{step_prefix} call read_transcript',
                          f'tool error: {_text(page)[:200]}')
                    check('<<<TRANSCRIPT' in _text(page), f'{step_prefix} call read_transcript',
                          'no transcript block in the text content')
                    print(f'{step_prefix} read_transcript ok')
        except Failure:
            raise
        except MCPError as exc:
            raise Failure(f'{step_prefix} protocol error {exc.code}: {exc.error.message}') from None
        except Exception as exc:  # noqa: BLE001 - report the step, never a payload with headers
            while isinstance(exc, BaseExceptionGroup) and len(exc.exceptions) == 1:
                exc = exc.exceptions[0]
            raise Failure(f'{step_prefix} {type(exc).__name__}: {str(exc)[:300]}') from None


async def main_async(url, key):
    await run_era('2026-07-28', MODERN, url, key)
    await run_era('2025-06-18', LEGACY, url, key)


def main():
    parser = argparse.ArgumentParser(description=__doc__.split('\n')[0])
    parser.add_argument('--url', required=True, help='MCP endpoint, e.g. http://127.0.0.1:8140/mcp')
    args = parser.parse_args()
    key = os.environ.get('INK_API_KEY', '')
    if not key:
        print('conformance failed: INK_API_KEY is not set', file=sys.stderr)
        return 2
    try:
        asyncio.run(main_async(args.url, key))
    except Failure as exc:
        print(f'conformance failed at {str(exc).replace(key, "***")}', file=sys.stderr)
        return 1
    print('conformance ok (2 protocol eras)')
    return 0


if __name__ == '__main__':
    sys.exit(main())
