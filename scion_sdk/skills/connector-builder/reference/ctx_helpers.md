# SDK context helpers

Use the public SDK helpers; do not copy helper implementations into a connector.

    from scion_sdk.mcp.context import ctx_confirm_destructive, ctx_log
    from scion_sdk.progress import ctx_progress

## Destructive operations

A destructive call runs only with an approval that the serving gate redeemed. State
the effect of the tool; the gate and the SDK dispatcher do the rest, and no tool takes
an argument that confirms the call. What a client answers to a question is never an
approval, because the client can be the agent that makes the call.

A tool can put a question of its own to the person, about something that it found in
an approved call:

    if not await ctx_confirm_destructive(ctx, "delete the 40 records that match"):
        return {"status": "cancelled"}

In a call without an approval the helper refuses with `approval_required`. An approval
does not replace verified authorization, optimistic source versions
or the write-back contract.

## Progress and logging

    await ctx_progress(ctx, 0, 1, message="reading records")
    await ctx_log(ctx, "Read completed", logger=logger, level="info")
    await ctx_progress(ctx, 1, 1)

ctx_log is asynchronous and accepts the message second, with logger and level as
keyword arguments. Keep credentials, raw provider responses and private endpoint
details out of server and client logs. Report bounded progress.

Session state and model sampling are optional framework capabilities, not required
connector scaffolding. Never cache raw credentials in general MCP context state;
use the SDK credential resolver and provider runtime contract.
