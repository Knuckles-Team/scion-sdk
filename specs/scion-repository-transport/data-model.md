# SCION-REPOSITORY-TRANSPORT — Data model

The stream machine of SCION-REPOSITORY-TRANSPORT-R008.1 defines these closed sets in `scion_sdk/streaming/_websocket.py`. The vocabulary of SCION-REPOSITORY-TRANSPORT-R008.4 mirrors them in `scion_sdk/ontology/stream_transport.ttl`.

| Type | Members |
|---|---|
| `StreamState` | `Idle`, `Connecting`, `Open`, `Closing`, `Closed`, `Failed` |
| `StreamEvent` | `connect`, `opened`, `close`, `closed`, `error`, `retry` |
| `StreamEdge` | id, source, event, target |
| `StreamTransitionRefused` | machine, from_state, event |

`Closed` is terminal. The retry count is data held beside the state and is not a state. The repository transport records `RepositoryRevision`, `RepositoryPage` and `RepositoryBatchLimits` in `scion_sdk/repository/models.py`.
