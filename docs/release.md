# Release

## The release process

Every release follows article XXXV of the [organization constitution](https://github.com/Knuckles-Team/pipelines/blob/main/.specify/memory/constitution.md), stated in full in the [release process](https://github.com/Knuckles-Team/pipelines/blob/main/reference/release-process.md). Build on our own build hosts, smoke the sealed files in a Kubernetes prerelease, take the owner's sign-off, and publish only the files whose sha256 the evidence lists. This page records only what differs for the SDK: it is a contract release. A change that renames or removes anything a connector imports ships in a bundle with the connectors' changes, and the SDK tags only after each consumer passes against its release candidate.
