# SCION-GOVERNED-WRITEBACK data model

This spec adds no persisted type. Its rows describe the following in-memory shapes.

- Record lifecycle (`scion_sdk/state_machine.py`, SCION-GOVERNED-WRITEBACK-R007.2): frozen `StateMachineDescriptor`, `TransitionDecl` and `GuardDecl`. The external system holds the state; the SDK stores no copy.
- Read state of a record (`ops["_state_machine"]`, SCION-GOVERNED-WRITEBACK-R007.3): the state, the event, the facts and the record version that the sink read before the call.
- Lifecycle declaration of a sink (`scion_sdk/writeback_sinks/core.py`, SCION-GOVERNED-WRITEBACK-R007.6, planned): one entry for each record type, either a `StateMachineDescriptor` or the statement that the record has no lifecycle.
