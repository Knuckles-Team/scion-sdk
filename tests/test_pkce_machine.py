"""The sign-in ceremony is one explicit machine; a code is exchanged once (SCION-CONNECTOR-CONTROL-R945)."""

from __future__ import annotations

import itertools

import pytest
from credential_support import make_binding
from pkce_support import make_manager

from scion_sdk.auth.pkce import PkceAuthRefusedError
from scion_sdk.auth.pkce_ceremony import CeremonyRefused, CeremonyStatus, transition

S = CeremonyStatus
LIVE = (S.ISSUED, S.CLAIMED, S.DELIVERED, S.EXCHANGED)
LEGAL = {
    (S.ISSUED, "claim"): S.CLAIMED,
    (S.CLAIMED, "deliver"): S.DELIVERED,
    (S.DELIVERED, "exchange"): S.EXCHANGED,
    (S.EXCHANGED, "persist"): S.AUTHENTICATED,
    **{(status, "refuse"): S.REFUSED for status in LIVE},
    **{(status, "lapse"): S.EXPIRED for status in LIVE},
}
EVENTS = ("claim", "deliver", "exchange", "persist", "refuse", "lapse")


@pytest.mark.parametrize(("edge", "target"), list(LEGAL.items()))
@pytest.mark.spec("SCION-CONNECTOR-CONTROL-R945")
def test_every_legal_edge_is_taken(edge: tuple[S, str], target: S) -> None:
    assert transition(*edge) is target


@pytest.mark.spec("SCION-CONNECTOR-CONTROL-R945")
def test_every_other_pair_is_refused_ceremony_transition_refused() -> None:
    for status, event in itertools.product(S, (*EVENTS, "bogus")):
        if (status, event) in LEGAL:
            continue
        with pytest.raises(CeremonyRefused) as refused:
            transition(status, event)
        assert refused.value.code == "ceremony_transition_refused"
        assert (refused.value.status, refused.value.event) == (status, event)


@pytest.mark.spec("SCION-CONNECTOR-CONTROL-R945.1")
def test_one_exchange_per_ceremony_and_never_after_it_ended() -> None:
    """Bounded exhaustive check of `pkce/single_redemption` over the machine table.

    Over every event sequence up to length 7 from ISSUED, `exchange` is taken at most
    once, only straight after `deliver`, and no terminal status has a way out.
    """
    frontier: set[tuple[S, tuple[str, ...]]] = {(S.ISSUED, ())}
    for _ in range(7):
        grown: set[tuple[S, tuple[str, ...]]] = set()
        for status, path in frontier:
            for event in EVENTS:
                try:
                    after = transition(status, event)
                except CeremonyRefused:
                    continue
                grown.add((after, (*path, event)))
        for _, path in grown:
            assert path.count("exchange") <= 1
            if "exchange" in path:
                assert path[path.index("exchange") - 1] == "deliver"
        frontier = grown
    for terminal in (S.AUTHENTICATED, S.REFUSED, S.EXPIRED):
        assert not [e for e in EVENTS if (terminal, e) in LEGAL]


async def _run(manager) -> str:  # type: ignore[no-untyped-def]
    try:
        await manager.authenticate(
            make_binding(), operation_digest="d" * 64, interactive=True
        )
    except PkceAuthRefusedError as refused:
        return refused.reason
    return "authenticated"


@pytest.mark.spec("SCION-CONNECTOR-CONTROL-R945")
async def test_a_completed_ceremony_ends_authenticated_and_records_the_status() -> None:
    manager, issuer, _, _ = make_manager()
    assert await _run(manager) == "authenticated"
    assert [r.status for r in manager.records] == ["authenticated"]
    assert issuer.exchanges == 1


@pytest.mark.spec("SCION-CONNECTOR-CONTROL-R945")
async def test_a_second_claim_is_refused_and_the_code_is_never_exchanged() -> None:
    manager, issuer, _, broker = make_manager()
    broker.deny_claim = True
    assert await _run(manager) == "expired"
    assert [r.status for r in manager.records] == ["expired"]
    assert issuer.exchanges == 0


@pytest.mark.spec("SCION-CONNECTOR-CONTROL-R945")
async def test_a_late_code_expires_the_ceremony_before_any_exchange() -> None:
    now = {"ms": 1_000_000}
    manager, issuer, transport, _ = make_manager(now=now)
    transport.advance_ms = 10_000_000
    assert await _run(manager) == "expired"
    assert [r.status for r in manager.records] == ["expired"]
    assert issuer.exchanges == 0


@pytest.mark.spec("SCION-CONNECTOR-CONTROL-R945")
async def test_a_failed_exchange_spends_the_code_and_ends_refused() -> None:
    manager, issuer, _, _ = make_manager()
    issuer.fail = True
    assert await _run(manager) == "provider_unavailable"
    assert [r.status for r in manager.records] == ["refused"]
    assert issuer.exchanges == 1


@pytest.mark.spec("SCION-CONNECTOR-CONTROL-R945.1")
async def test_no_record_holds_a_code_verifier_or_token() -> None:
    manager, _, _, _ = make_manager()
    await _run(manager)
    dump = " ".join(r.model_dump_json() for r in manager.records)
    from pkce_support import CODE, TOKEN

    assert CODE not in dump and TOKEN not in dump
    assert all(
        "verifier" not in name and "code" not in name.replace("challenge_ref", "")
        for name in type(manager.records[0]).model_fields
    )
