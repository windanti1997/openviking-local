"""OpenViking 0.6.0 adapter for explicit, single-user MCP memory notes."""
import hashlib
import inspect
import os
import re
import sys
from dataclasses import dataclass
from importlib.metadata import version

PREFIX = "mcp-store-"
MAX_CHARS = 2048


@dataclass(frozen=True)
class Receipt:
    uri: str
    category: str = "memory_write"


def plan(messages, ctx, allowed, self_enabled):
    if (not self_enabled or ctx.actor_peer_id or
            (allowed is not None and "events" not in allowed)):
        raise ValueError("Explicit notes require permission for own events")
    user_id = ctx.user.user_id
    if not re.fullmatch(r"[A-Za-z0-9_-][A-Za-z0-9_.-]{0,127}", user_id):
        raise ValueError("Unsupported user namespace")
    if len(messages) != 1:
        raise ValueError("remember requires exactly one short user summary")
    msg = messages[0]
    if (msg.role != "user" or msg.peer_id or len(msg.parts) != 1 or
            msg.parts[0].type != "text"):
        raise ValueError("Only a single user text note is accepted")
    note = msg.parts[0].text.strip()
    if not note or len(note) > MAX_CHARS or "\x00" in note or "<!--" in note:
        raise ValueError("Empty, oversized or reserved note format")
    root = f"viking://user/{user_id}/memories/events"
    digest = hashlib.sha256(note.encode("utf-8")).hexdigest()
    return root, f"{root}/explicit-{digest}.md", note


async def persist(fs, ctx, root, uri, note):
    # Both the existence precondition and write run under OpenViking's batch lock.
    result = await fs.batch_write(
        root_uri=root, ctx=ctx, wait=True, skip_conflicts=True,
        processing_mode="vectors_only",
        operations=[{"uri": uri, "content": note, "mode": "create", "if_absent": True}],
    )
    if result.get("updated") or result.get("vector_status") == "failed":
        raise RuntimeError("Unexpected explicit note write result")
    saved = await fs.read_visible(uri, ctx=ctx)
    if saved.strip() != note:
        raise RuntimeError("Explicit note conflict or sanitization; inspect locally")
    if result.get("created") == [uri]:
        return [Receipt(uri)]
    if not result.get("created") and (result.get("conflicts") or result.get("unchanged")):
        return []
    raise RuntimeError("Unrecognized explicit note receipt")


def install():
    if version("openviking") != "0.6.0":
        raise RuntimeError("Unsupported OpenViking version")
    from openviking.server.dependencies import get_service
    from openviking.service.task.work_index import detach_task_context
    from openviking.session.compressor_v3 import SessionCompressorV3
    original = SessionCompressorV3.extract_long_term_memories
    signature = inspect.signature(original)

    async def guarded(self, *args, **kwargs):
        bound = signature.bind(self, *args, **kwargs)
        bound.apply_defaults()
        fields = bound.arguments
        sid = fields["session_id"] or ""
        if not sid.startswith(PREFIX):
            return await original(self, *args, **kwargs)
        if not re.fullmatch(r"mcp-store-[0-9a-f]{12}", sid):
            raise ValueError("Unknown MCP memory session format")
        ctx = fields["ctx"]
        target = plan(fields["messages"], ctx, fields["allowed_memory_types"],
                      fields["allow_self_memory"])
        # Let the native write job own its queue work, not the session job.
        with detach_task_context():
            contexts = await persist(get_service().fs, ctx, *target)
        return {"contexts": contexts, "session_skills": []}

    SessionCompressorV3.extract_long_term_memories = guarded


if __name__ == "__main__":
    if len(sys.argv) != 3 or sys.argv[1] != "--config":
        raise SystemExit("Expected --config PATH")
    os.environ["OPENVIKING_CONFIG_FILE"] = sys.argv[2]
    # The adapter must be loaded in the serving process, never a worker parent.
    sys.argv.extend(["--workers", "1"])
    from openviking_cli.server_bootstrap import main
    from openviking.server import bootstrap
    install()
    main()
