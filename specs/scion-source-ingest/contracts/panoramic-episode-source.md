# Seam: panoramic multi-sensor episode source

Provider: scion-sdk SCION-SOURCE-INGEST-R930
Consumer: medulla MEDULLA-ROBOTICS-MODALITIES-R018
Consumer: medulla MEDULLA-UNIFIED-DATA-PLANE-R711

## Wire shape

The gateway batches the streams of one robot as `Records` submissions on the served `SourceIngest` surface (`MEDULLA-UNIFIED-DATA-PLANE-R711`). The batch header carries once per recording the channel declarations (`channel`, `kind`, `rate_hz`, `shape`, `unit`, `sensor_clock`, `drop_policy`), the device serial and the sequence number. Each record carries its channel name, source time in nanoseconds, a payload reference and, for a camera record, the projection declaration (`projection_kind`, `width`, `height`, `wrap`, `orientation` as a unit quaternion). Clock samples are records of their own `clock` channel. The batch digest and the device identity follow the edge device ingest contract (`SCION-SOURCE-INGEST-R001`); this seam adds the two declarations and no second digest.

## Refusal codes

Gateway side (this repository): `SOURCE_PROJECTION_UNDECLARED`, `SOURCE_CHANNEL_UNDECLARED`. Engine side: `PANO_PROJECTION_UNSUPPORTED`, `PANO_ASPECT_INVALID`, `EPISODE_CHANNEL_UNDECLARED`, `STREAM_CHANNEL_POLICY_UNDECLARED`.

## Authoritative types

`ChannelDeclaration`, `ProjectionDeclaration` and `EpisodeRecord` are in `scion_sdk/ingest/episode.py`. The episode record and the aligned read are the engine's (`MEDULLA-ROBOTICS-MODALITIES-R018`).

## Test vectors

`tests/ingest/test_episode_source.py::test_a_batch_declares_channels_once_and_carries_each_projection` holds one panoramic frame with its projection, one inertial record and one action record.
