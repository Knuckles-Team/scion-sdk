# Seam: declared consequences and content arguments of a connector tool

Provider: scion-sdk SCION-CONNECTOR-CONTROL-R943.1
Provider: scion-sdk SCION-CONNECTOR-CONTROL-R943.2
Consumer: arbora ARBORA-OPS-R867.5
Consumer: arbora ARBORA-OPS-R945.8.2
Consumer: arbora ARBORA-OPS-R945.8.3

## Wire shape

Each served tool carries `scion/consequences` and `content_arguments` in its metadata, and the body of its pack entry carries `consequences` and `content_arguments`. A consumer decides from the accepted pack. `consequences` is a list; each entry is a name, or `{name: {unless, in?}}` for a condition; `unless` names an argument and `in` lists the values that avoid the consequence. `content_arguments` is a list of argument names and is empty when the tool declares none. The values are `money`, `credentials`, `access`, `outsiders`, `release`, `delete`, `merge`, `publish`, `mass_send` and `settings`. The set of names is closed for one contract version. A consumer treats an absent key, a name that it does not know and a form that it does not know as every consequence, so a name that a later version adds is unknown in every older declaration and never none.

The SDK itself reads the declaration once, for a standing approval (SCION-CONNECTOR-CONTROL-R986.4): it refuses a declared `money` and a declaration that it cannot read. For an absent key it does not decide; the rule of the consumer stands alone.

## Refusal codes

`CONSEQUENCE_UNKNOWN`, `CONSEQUENCE_ARGUMENT_UNKNOWN`, `CONSEQUENCE_TOOL_UNKNOWN`, `CONTENT_ARGUMENT_UNKNOWN` and `CONTENT_ARGUMENT_IN_ADDRESS` stop the start of the connector, so a consumer never reads a faulty entry.

## Authoritative types

`declared_consequences` and `declared_content_arguments` in `scion_sdk/mcp/declared_effects.py` (planned).

## Test vectors

`tests/test_declared_consequences.py` (planned): one tool for each form of an entry, one without an entry, and one for each refusal.
