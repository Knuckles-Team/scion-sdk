# Panoramic episode source

Seam between the SDK's episode source adapter and the engine's multi-sensor episode ingest.

Provider: scion-sdk SCION-SOURCE-INGEST-R930
Consumer: medulla MEDULLA-ROBOTICS-MODALITIES-R012

## Wire shape

- Declaration: episode id, device id, and per channel its name, kind, rate, element type, drop policy and, for a camera, its projection, field of view and device orientation.
- Clock sample: sensor, device tick and host time.
- Item: channel, device tick, episode position and the payload by reference or inline within the declared bound.

## Refusal codes

- `SOURCE_PROJECTION_UNDECLARED`, `SOURCE_CHANNEL_UNDECLARED`, `SOURCE_CLOCK_SAMPLE_MISSING`, `SOURCE_BACKPRESSURE`.

## Authoritative types

- `scion_sdk/ingest/episode_source.py` (planned by R930).
- The `EpisodeChannel` and `PanoramicImage` declarations of the engine's robotics family.

## Test vectors

`tests/test_episode_source.py::test_every_admitted_item_carries_channel_projection_and_tick` (planned); the fixture holds one declaration with three channels and a clock sample per sensor.
