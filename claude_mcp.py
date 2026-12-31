"""Optional local stdio bridge for Claude Desktop. No persistent state."""
import argparse

import anyio
import httpx2
from mcp.client.streamable_http import streamable_http_client
from mcp.server.stdio import stdio_server


async def main(port):
    url = f"http://127.0.0.1:{port}/mcp"
    async with httpx2.AsyncClient(trust_env=False, timeout=600) as client:
        async with streamable_http_client(url, http_client=client) as (incoming, outgoing):
            async with stdio_server() as (requests, responses):
                async with anyio.create_task_group() as group:
                    async def relay(source, target):
                        async for msg in source:
                            if isinstance(msg, Exception):
                                raise msg
                            await target.send(msg)
                        group.cancel_scope.cancel()

                    group.start_soon(relay, requests, outgoing)
                    group.start_soon(relay, incoming, responses)


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--port", type=int, default=1933)
    anyio.run(main, parser.parse_args().port)
