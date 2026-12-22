# SCION-COMPUTER-USE — One computer-use session contract

Owner: scion-sdk. Cross-repo IDs: `CONN-SYSTEMS-MANAGER-COMPUTER-USE-R013`.

## Delivery mapping

Component: scion-sdk computer use
Part: sdk.computer — Computer use

## Why a new spec

`SCION-CONNECTOR-CONTROL-R060` owns background click, type and verify actions in a sandbox. No row owns a session on a screen that a person may use: consent, visibility, takeover, limits and stale states. Two connectors need that contract, and a connector depends on the SDK only. The contract therefore has one home here.

## User Scenarios & Testing

### User Story 1 - A person stays in control of a screen that an agent uses (Priority: P1)

A person whose screen an agent uses gives consent first, sees that a session runs, and takes control at any moment. The person can then trust the help.

**Acceptance Scenarios**:

1. **Given** an attended host, **When** an agent asks for a session and the person does not answer, **Then** the session is refused after 60 seconds.
2. **Given** an active session, **When** the person moves the mouse, **Then** agent actions refuse `HUMAN_CONTROL` until the person hands control back.
3. **Given** a view session, **When** an agent sends a click, **Then** the click refuses `SESSION_SCOPE_EXCEEDED`.

### User Story 2 - A connector author proves a new screen provider (Priority: P1)

A connector author adds a way to reach a screen. One suite proves consent, takeover and stale refusal, so each provider behaves the same.

**Acceptance Scenarios**:

1. **Given** a provider that ignores a takeover, **When** the suite runs, **Then** it fails and names the broken rule.

### Edge Cases

- The person acts while an agent action waits: the person wins and the action refuses `HUMAN_CONTROL`.
- The provider process restarts: the session ends and every state id is invalid.
- The host cannot show a prompt: the request refuses `CONSENT_UNAVAILABLE`, and nothing opens.
- The operator setting for unattended destructive calls is on: consent is still required.

## Requirements

- **FR-001**: A session starts from one typed, bounded request with a target class. Rows: `SCION-COMPUTER-USE-R001.1`.
- **FR-002**: One explicit machine holds the session, and only the person returns control to the agent. Rows: `SCION-COMPUTER-USE-R001.2`.
- **FR-003**: Consent follows the target class and no setting replaces it. Rows: `SCION-COMPUTER-USE-R001.3`.
- **FR-004**: An action runs only on a current observation. Rows: `SCION-COMPUTER-USE-R001.4`.
- **FR-005**: One suite proves every provider, and one desktop action port remains. Rows: `SCION-COMPUTER-USE-R001`, `SCION-COMPUTER-USE-R001.5`, `SCION-COMPUTER-USE-R001.6`.

## Success Criteria

- **SC-001**: No provider passes the suite when it acts without consent, after a takeover or on a stale state. Rows: `SCION-COMPUTER-USE-R001.5`.
- **SC-002**: A person's input pauses the agent within 100 ms, and a stop ends the session within 250 ms. Rows: `SCION-COMPUTER-USE-R001.2`, `SCION-COMPUTER-USE-R001.5`.

## Assumptions

- The provider shows the prompt and the indicator on the target; the SDK has no screen of its own.
- Approval of each call stays with the serving door; consent of the person at the target is a second, separate condition.
