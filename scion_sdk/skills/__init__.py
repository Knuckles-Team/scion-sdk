"""Data-only subpackage that holds the skills the SDK ships:
``scion-sdk-development`` and ``connector-builder``.

The SDK declares itself a content-only connector in the ``scion_sdk.connector``
entry-point group, so the arbora door finds ``skills/*/SKILL.md`` here by the
content convention (SCION-CONNECTOR-CONTROL-R071.1). Carries no runtime
imports: a consumer reads the ``SKILL.md`` files through ``importlib.resources``
and never executes SDK business logic.
"""
