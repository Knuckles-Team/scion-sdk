"""The condensed MCP surface: one tool per resource with a ``method`` parameter.

SCION-CONNECTOR-CONTROL-R941 binds the standard end to end: the loaders
(OpenAPI 3, Swagger 2, route tables, GraphQL) produce one operation model;
the grouping names collection and item paths as one resource, nested chains
as ``parent_child``, write leaves after an item parameter as actions with
the method implied, and the method enum as exactly the resource's methods;
the input schema is a discriminated union of the operations' own parameter
schemas; the annotations follow the method set; the same input gives a
byte-identical tool set; every operation is reachable through exactly one
(tool, method[, action]) and the census counts both layers; a condensed tool
calls only the layer-1 method, a write asks confirmation whatever the
annotation says, and hand-written tools are preserved whole.
"""

from __future__ import annotations

import asyncio
import json
from typing import Any, Literal

import pytest
from fastmcp import Client, FastMCP
from fastmcp.exceptions import ToolError

from scion_sdk.mcp._condensed_dispatch import (
    DispatchPlan,
    build_handler,
    build_plan,
    select_operation,
)
from scion_sdk.mcp._condensed_group import ServedOperation, singularize_segment
from scion_sdk.mcp._condensed_model import (
    CANONICAL_METHODS,
    IDEMPOTENT_METHODS,
    WRITE_METHODS,
    Operation,
    body_name,
    derive_operation_id,
    is_untyped,
    parameter_names,
    path_param_entries,
)
from scion_sdk.mcp._condensed_schema import (
    ToolControls,
    tool_controls,
    tool_description,
    tool_schema,
)
from scion_sdk.mcp.condensed_surface import (
    CENSUS_ATTRIBUTE,
    UNTYPED_TOOLS_ATTRIBUTE,
    CondensedTool,
    condensed_census,
    group_operations,
    needs_owner_approval,
    operations_from_client,
    operations_from_graphql,
    operations_from_openapi,
    operations_from_routes,
    register_condensed_surface,
    surface_annotations,
    surface_census,
)

_PET_SCHEMA = {"type": "object", "properties": {"name": {"type": "string"}}}


def _openapi_three() -> dict[str, Any]:
    """One small API in OpenAPI 3: shared path parameters, a $ref body."""
    return {
        "openapi": "3.0.3",
        "paths": {
            "/pets": {
                "parameters": [
                    {
                        "name": "X-Trace",
                        "in": "header",
                        "schema": {"type": "string"},
                    }
                ],
                "get": {
                    "operationId": "list_pets",
                    "summary": "List pets.",
                    "tags": ["pets"],
                    "parameters": [
                        {
                            "name": "limit",
                            "in": "query",
                            "schema": {"type": "integer"},
                        }
                    ],
                },
                "post": {
                    "operationId": "create_pet",
                    "tags": ["pets"],
                    "requestBody": {
                        "required": True,
                        "content": {
                            "application/json": {
                                "schema": {"$ref": "#/components/schemas/Pet"}
                            }
                        },
                    },
                },
            },
            "/pets/{pet_id}": {
                "parameters": [
                    {
                        "name": "pet_id",
                        "in": "path",
                        "required": True,
                        "schema": {"type": "string"},
                    }
                ],
                "get": {"operationId": "get_pet", "tags": ["pets"]},
                "delete": {"operationId": "delete_pet", "tags": ["pets"]},
            },
        },
        "components": {"schemas": {"Pet": _PET_SCHEMA}},
    }


def _swagger_two() -> dict[str, Any]:
    """The same API in Swagger 2.0: the body is an inline parameter."""
    return {
        "swagger": "2.0",
        "paths": {
            "/pets": {
                "parameters": [
                    {
                        "name": "X-Trace",
                        "in": "header",
                        "schema": {"type": "string"},
                    }
                ],
                "get": {
                    "operationId": "list_pets",
                    "summary": "List pets.",
                    "tags": ["pets"],
                    "parameters": [
                        {
                            "name": "limit",
                            "in": "query",
                            "schema": {"type": "integer"},
                        }
                    ],
                },
                "post": {
                    "operationId": "create_pet",
                    "tags": ["pets"],
                    "parameters": [
                        {
                            "name": "body",
                            "in": "body",
                            "required": True,
                            "schema": {"$ref": "#/definitions/Pet"},
                        }
                    ],
                },
            },
            "/pets/{pet_id}": {
                "parameters": [
                    {
                        "name": "pet_id",
                        "in": "path",
                        "required": True,
                        "schema": {"type": "string"},
                    }
                ],
                "get": {"operationId": "get_pet", "tags": ["pets"]},
                "delete": {"operationId": "delete_pet", "tags": ["pets"]},
            },
        },
        "definitions": {"Pet": _PET_SCHEMA},
    }


def _by_id(operations: list[Operation]) -> dict[str, Operation]:
    return {operation.operation_id: operation for operation in operations}


@pytest.mark.spec("SCION-CONNECTOR-CONTROL-R941.1")
def test_openapi_three_and_swagger_two_load_the_same_model() -> None:
    three = _by_id(operations_from_openapi(_openapi_three()))
    two = _by_id(operations_from_openapi(_swagger_two()))
    assert set(three) == {"list_pets", "create_pet", "get_pet", "delete_pet"}
    assert set(two) == set(three)
    for operation_id, expected in three.items():
        actual = two[operation_id]
        assert actual.method == expected.method
        assert actual.path == expected.path
        assert actual.summary == expected.summary
        assert actual.tags == expected.tags
        assert [dict(p) for p in actual.parameters] == [
            dict(p) for p in expected.parameters
        ]
        assert actual.body == expected.body
    # The $ref schemas resolve to the same shape in both formats.
    assert three["create_pet"].body is not None
    assert three["create_pet"].body["schema"] == _PET_SCHEMA
    assert two["create_pet"].body["schema"] == _PET_SCHEMA
    assert three["create_pet"].body["required"] is True
    # A document without paths, or without a supported version, refuses.
    with pytest.raises(ValueError, match="no paths"):
        operations_from_openapi({"openapi": "3.0.3"})
    with pytest.raises(ValueError, match="version"):
        operations_from_openapi({"paths": {"/pets": {}}})


@pytest.mark.spec("SCION-CONNECTOR-CONTROL-R941.1")
def test_route_tables_and_graphql_ride_the_same_model() -> None:
    routes = operations_from_routes(
        [
            {"method": "get", "path": "/widgets"},
            {
                "method": "POST",
                "path": "/widgets",
                "operation_id": "create_widget",
                "body": {"schema": {"type": "object"}},
            },
        ]
    )
    assert [op.operation_id for op in routes] == [
        "get_widgets",  # derived deterministically from method and path
        "create_widget",
    ]
    assert derive_operation_id("GET", "/widgets/{widget_id}") == (
        "get_widgets_widget_id"
    )
    assert routes[1].body == {"schema": {"type": "object"}}
    with pytest.raises(ValueError, match="method and a path"):
        operations_from_routes([{"method": "GET"}])

    graphql = operations_from_graphql(
        [{"name": "ListWidgets", "summary": "List widgets via GraphQL."}]
    )
    assert [(op.operation_id, op.method, op.path) for op in graphql] == [
        ("ListWidgets", "POST", "/graphql")
    ]
    with pytest.raises(ValueError, match="name"):
        operations_from_graphql([{"summary": "unnamed"}])


class _GuardedApi:
    """A layer-1 client whose hand-written guard must always run."""

    def __init__(self) -> None:
        self.calls: list[tuple[str, Any]] = []

    def get_thing(self, thing_id: str) -> dict[str, str]:
        """Read one thing.

        GET /things/{thing_id}
        """
        self.calls.append(("get_thing", thing_id))
        if thing_id == "banned":
            raise ValueError("the hand-written guard refused this thing")
        return {"id": thing_id}

    def create_thing(self, name: str) -> dict[str, str]:
        """Create a thing.

        POST /things
        """
        self.calls.append(("create_thing", name))
        return {"name": name}


class _ReportsApi:
    """A second layer-1 client: a connector serves it beside the first one."""

    def get_report(self, report_id: str) -> dict[str, str]:
        """Read one report.

        GET /reports/{report_id}
        """
        return {"id": report_id}

    def create_report(self, name: str) -> dict[str, str]:
        """Create a report.

        POST /reports
        """
        return {"name": name}


class _NoPathApi:
    def submit(self, payload: str) -> str:
        """Submit a payload upstream."""
        return self._send("POST", payload)

    def _send(self, verb: str, payload: str) -> str:
        return f"{verb} {payload}"


@pytest.mark.spec("SCION-CONNECTOR-CONTROL-R941.1")
def test_a_method_without_a_path_refuses_registration() -> None:
    mcp: FastMCP[Any] = FastMCP("demo")
    with pytest.raises(ValueError, match="CONNECTOR_OPERATION_PATH_MISSING") as exc:
        register_condensed_surface(
            mcp, client_cls=_NoPathApi, get_client=_NoPathApi, prefix="demo"
        )
    assert "submit" in str(exc.value)
    # A manifest entry without a path refuses too.
    with pytest.raises(ValueError, match="CONNECTOR_OPERATION_PATH_MISSING"):
        register_condensed_surface(
            FastMCP("x"),
            client_cls=_NoPathApi,
            get_client=_NoPathApi,
            prefix="demo",
            manifest=[{"method": "submit", "http": "POST"}],
        )


@pytest.mark.spec("SCION-CONNECTOR-CONTROL-R941.2")
def test_collection_and_item_form_one_resource() -> None:
    operations = operations_from_openapi(_openapi_three())
    tools = group_operations(operations, prefix="demo")
    by_name = {tool.name: tool for tool in tools}
    assert set(by_name) == {"demo_pets"}
    pets = by_name["demo_pets"]
    assert pets.resource == "pets"
    assert pets.methods == ("GET", "POST", "DELETE")
    # The collection and its item serve under one tool: four operations.
    assert {s.operation.operation_id for s in pets.operations} == {
        "list_pets",
        "create_pet",
        "get_pet",
        "delete_pet",
    }


def _project_operations() -> list[Operation]:
    return operations_from_openapi(
        {
            "openapi": "3.0.3",
            "paths": {
                "/projects": {"get": {"operationId": "list_projects"}},
                "/projects/{project_id}": {"get": {"operationId": "get_project"}},
                "/projects/{project_id}/issues": {
                    "get": {"operationId": "list_issues"}
                },
                "/projects/{project_id}/issues/{iid}": {
                    "get": {"operationId": "get_issue"}
                },
            },
        }
    )


@pytest.mark.spec("SCION-CONNECTOR-CONTROL-R941.2")
def test_nested_resources_are_named_parent_child() -> None:
    tools = {
        tool.name: tool
        for tool in group_operations(_project_operations(), prefix="demo")
    }
    assert set(tools) == {"demo_projects", "demo_project_issues"}
    assert tools["demo_project_issues"].resource == "project_issues"
    # The singularisation of the parent segment is the documented one.
    assert singularize_segment("companies") == "company"
    assert singularize_segment("projects") == "project"
    assert singularize_segment("status") == "status"  # an ss ending is kept
    assert singularize_segment("bus") == "bus"  # an us ending is kept
    assert singularize_segment("axis") == "axis"  # an is ending is kept
    assert singularize_segment("box") == "box"


def _archive_operations(tags: tuple[str, ...] | None) -> list[Operation]:
    archive = {"tags": list(tags)} if tags else {}
    return operations_from_openapi(
        {
            "openapi": "3.0.3",
            "paths": {
                "/projects": {
                    "get": {
                        "operationId": "list_projects",
                        **({"tags": ["projects"]} if tags else {}),
                    }
                },
                "/projects/{project_id}/archive": {
                    "post": {
                        "operationId": "archive_project",
                        **archive,
                    }
                },
            },
        }
    )


@pytest.mark.spec("SCION-CONNECTOR-CONTROL-R941.2")
def test_a_write_leaf_after_an_item_parameter_is_an_action() -> None:
    # Both sides carry the same tag: the write leaf is the action.
    tagged = group_operations(_archive_operations(("projects",)), prefix="demo")
    assert [tool.name for tool in tagged] == ["demo_projects"]
    actions = tagged[0].actions
    assert actions == ("archive",)
    branches = tool_schema(
        tagged[0], tool_controls(tagged[0].operations, with_instance=False)
    )
    archive_branch = [
        branch
        for branch in branches["oneOf"]
        if branch["properties"].get("action") == {"const": "archive"}
    ]
    assert archive_branch, "the action branch carries the implied method"
    assert archive_branch[0]["properties"]["method"] == {"const": "POST"}
    # Disjoint tags name a nested resource instead.
    disjoint = group_operations(_archive_operations(("archive",)), prefix="demo")
    assert {tool.resource for tool in disjoint} == {"projects", "project_archive"}
    # No tags on either side: the tie-breaker stays silent, still an action.
    silent = group_operations(_archive_operations(None), prefix="demo")
    assert [tool.name for tool in silent] == ["demo_projects"]
    assert silent[0].actions == ("archive",)


@pytest.mark.spec("SCION-CONNECTOR-CONTROL-R941.2")
def test_the_method_enum_is_exactly_the_resources_methods() -> None:
    operations = [
        Operation(operation_id="patch", method="PATCH", path="/things/{id}"),
        Operation(operation_id="head", method="HEAD", path="/things/{id}"),
        Operation(operation_id="put", method="PUT", path="/things/{id}"),
        Operation(operation_id="delete", method="DELETE", path="/things/{id}"),
        Operation(operation_id="get", method="GET", path="/things"),
        Operation(operation_id="post", method="POST", path="/things"),
    ]
    (tool,) = group_operations(operations, prefix="demo")
    assert tool.methods == CANONICAL_METHODS
    assert set(tool.methods) <= {"GET", "HEAD", "POST", "PUT", "PATCH", "DELETE"}
    schema = tool_schema(tool, tool_controls(tool.operations, with_instance=False))
    assert schema["properties"]["method"]["enum"] == list(CANONICAL_METHODS)
    assert frozenset({"GET", "HEAD", "PUT", "DELETE"}) == IDEMPOTENT_METHODS
    assert frozenset({"POST", "PUT", "PATCH", "DELETE"}) == WRITE_METHODS


@pytest.mark.spec("SCION-CONNECTOR-CONTROL-R941.2")
def test_the_input_schema_is_a_discriminated_union_of_the_operations_own_schemas() -> (
    None
):
    tool = group_operations(operations_from_openapi(_openapi_three()), prefix="demo")[0]
    controls = tool_controls(tool.operations, with_instance=True)
    schema = tool_schema(tool, controls)
    assert schema["properties"]["method"]["enum"] == ["GET", "POST", "DELETE"]
    assert schema["required"] == ["method"]
    branches = schema["oneOf"]
    assert len(branches) == 4
    for branch in branches:
        assert branch["additionalProperties"] is False
        assert "params_json" not in branch["properties"]  # typed: no fallback
        assert "instance" in branch["properties"]  # the control argument
        assert branch["properties"]["method"]["const"] in tool.methods
    # The collection branch carries the query parameter; the item branch the path one.
    collection = next(
        b
        for b in branches
        if b["properties"]["method"] == {"const": "GET"} and "limit" in b["properties"]
    )
    assert collection["properties"]["limit"] == {"type": "integer"}
    assert "pet_id" not in collection["properties"]
    item = next(
        b
        for b in branches
        if b["properties"]["method"] == {"const": "GET"} and "pet_id" in b["properties"]
    )
    assert item["required"] == ["method", "pet_id"]
    create = next(b for b in branches if b["properties"]["method"] == {"const": "POST"})
    assert create["required"] == ["method", "body"]
    assert create["properties"]["body"] == _PET_SCHEMA


def test_model_and_parameter_helpers() -> None:
    operation = Operation(
        operation_id="op",
        method="GET",
        path="/things/{thing_id}",
        path_params=path_param_entries("/things/{thing_id}"),
    )
    assert operation.parameters == path_param_entries("/things/{thing_id}")
    assert parameter_names({"name": "widgetId"}) == ("widgetId", "widget_id")
    assert body_name(None) == "body"
    assert body_name({"python_name": "payload"}) == "payload"
    assert is_untyped(operation) is False
    assert is_untyped(Operation(operation_id="op", method="GET", path="/x")) is True
    assert isinstance(ServedOperation(operation), ServedOperation)
    assert isinstance(operation, Operation)


@pytest.mark.spec("SCION-CONNECTOR-CONTROL-R941.2")
def test_annotations_follow_the_method_set() -> None:
    def with_methods(methods: tuple[str, ...]) -> CondensedTool:
        operations = [
            ServedOperation(Operation(operation_id=f"op{i}", method=m, path="/things"))
            for i, m in enumerate(methods)
        ]
        return CondensedTool(
            name="demo_things",
            resource="things",
            methods=methods,
            actions=(),
            operations=tuple(operations),
        )

    read = surface_annotations(with_methods(("GET", "HEAD")))
    assert (read.read_only_hint, read.destructive_hint, read.idempotent_hint) == (
        True,
        False,
        True,
    )
    mixed = surface_annotations(with_methods(("GET", "POST")))
    assert (mixed.read_only_hint, mixed.destructive_hint, mixed.idempotent_hint) == (
        False,
        False,
        False,
    )
    deleting = surface_annotations(with_methods(("GET", "DELETE")))
    assert (
        deleting.read_only_hint,
        deleting.destructive_hint,
        deleting.idempotent_hint,
    ) == (False, True, True)
    patching = surface_annotations(with_methods(("GET", "PATCH")))
    assert (
        patching.read_only_hint,
        patching.destructive_hint,
        patching.idempotent_hint,
    ) == (False, False, False)


@pytest.mark.spec("SCION-CONNECTOR-CONTROL-R941.2")
def test_the_same_input_gives_a_byte_identical_tool_set() -> None:
    operations = operations_from_openapi(_openapi_three())
    first = group_operations(operations, prefix="demo")
    second = group_operations(list(reversed(operations)), prefix="demo")
    assert json.dumps(_wire_form(first), sort_keys=True) == json.dumps(
        _wire_form(second), sort_keys=True
    )
    assert json.dumps(_wire_form(first), sort_keys=True) == json.dumps(
        _wire_form(group_operations(operations, prefix="demo")), sort_keys=True
    )


def _wire_form(tools: list[CondensedTool]) -> list[dict[str, Any]]:
    """Names, schemas, annotations and descriptions of a tool set."""
    rows: list[dict[str, Any]] = []
    for tool in tools:
        rows.append(
            {
                "name": tool.name,
                "schema": tool_schema(
                    tool, tool_controls(tool.operations, with_instance=False)
                ),
                "annotations": surface_annotations(tool).model_dump(),
                "description": tool_description(tool),
            }
        )
    return rows


@pytest.mark.spec("SCION-CONNECTOR-CONTROL-R941.3")
def test_every_operation_is_reachable_through_exactly_one_tool_method_action() -> None:
    operations = operations_from_openapi(_openapi_three())
    tools = group_operations(operations, prefix="demo")
    census = surface_census(operations, tools)
    assert census["operations"] == 4
    assert census["tools"] == 1
    reachability = census["reachability"]
    assert reachability["get_pet"] == {
        "tool": "demo_pets",
        "method": "GET",
        "action": None,
    }
    assert reachability["create_pet"]["method"] == "POST"
    assert sorted(reachability) == ["create_pet", "delete_pet", "get_pet", "list_pets"]


@pytest.mark.spec("SCION-CONNECTOR-CONTROL-R941.3")
def test_the_census_counts_both_layers() -> None:
    mcp: FastMCP[Any] = FastMCP("demo")
    register_condensed_surface(
        mcp,
        client_cls=_GuardedApi,
        get_client=_GuardedApi,
        prefix="demo",
    )
    census = condensed_census(mcp)
    assert getattr(mcp, CENSUS_ATTRIBUTE) == census
    # Layer 2: one tool; layer 1: its operations, as (method, path, operation_id).
    assert list(census) == ["demo_things"]
    entry = census["demo_things"]
    assert entry["resource"] == "things"
    assert entry["methods"] == ["GET", "POST"]
    assert entry["actions"] == []
    assert sorted(tuple(op) for op in entry["operations"]) == [
        ("GET", "/things/{thing_id}", "get_thing"),
        ("POST", "/things", "create_thing"),
    ]
    # Every served operation is reachable exactly once across the tools.
    served = [op[2] for tool in census.values() for op in tool["operations"]]
    assert len(served) == len(set(served)) == len(operations_from_client(_GuardedApi))


@pytest.mark.spec("SCION-CONNECTOR-CONTROL-R941.3")
def test_a_second_registration_merges_the_census() -> None:
    mcp: FastMCP[Any] = FastMCP("demo")
    register_condensed_surface(
        mcp, client_cls=_GuardedApi, get_client=_GuardedApi, prefix="demo"
    )
    register_condensed_surface(
        mcp, client_cls=_ReportsApi, get_client=_ReportsApi, prefix="demo2"
    )
    census = condensed_census(mcp)
    assert sorted(census) == ["demo2_reports", "demo_things"]
    assert census["demo2_reports"]["resource"] == "reports"
    assert sorted(tuple(op) for op in census["demo2_reports"]["operations"]) == [
        ("GET", "/reports/{report_id}", "get_report"),
        ("POST", "/reports", "create_report"),
    ]
    # The first registration's entries survive the second.
    assert sorted(tuple(op) for op in census["demo_things"]["operations"]) == [
        ("GET", "/things/{thing_id}", "get_thing"),
        ("POST", "/things", "create_thing"),
    ]


@pytest.mark.spec("SCION-CONNECTOR-CONTROL-R941.3")
def test_a_duplicate_or_uncovered_operation_refuses() -> None:
    operation = Operation(operation_id="get_thing", method="GET", path="/things/{id}")
    served = ServedOperation(operation)
    first = CondensedTool(
        name="demo_a", resource="a", methods=("GET",), actions=(), operations=(served,)
    )
    second = CondensedTool(
        name="demo_b", resource="b", methods=("GET",), actions=(), operations=(served,)
    )
    with pytest.raises(ValueError, match="SURFACE_REACHABILITY") as exc:
        surface_census([operation], [first, second])
    assert "get_thing" in str(exc.value)
    with pytest.raises(ValueError, match="SURFACE_REACHABILITY") as exc:
        surface_census([operation], [])
    assert "get_thing" in str(exc.value)
    # Two tools of one name refuse too.
    with pytest.raises(ValueError, match="SURFACE_REACHABILITY"):
        surface_census([operation], [first, first])
    # Registering the same surface twice collides by name.
    mcp: FastMCP[Any] = FastMCP("demo")
    register_condensed_surface(
        mcp, client_cls=_GuardedApi, get_client=_GuardedApi, prefix="demo"
    )
    with pytest.raises(ValueError, match="collides"):
        register_condensed_surface(
            mcp, client_cls=_GuardedApi, get_client=_GuardedApi, prefix="demo"
        )


@pytest.mark.spec("SCION-CONNECTOR-CONTROL-R941.5")
async def test_a_condensed_tool_calls_only_the_layer_one_method() -> None:
    api = _GuardedApi()
    mcp: FastMCP[Any] = FastMCP("demo")
    register_condensed_surface(
        mcp, client_cls=_GuardedApi, get_client=lambda: api, prefix="demo"
    )
    async with Client(mcp) as client:
        result = await client.call_tool(
            "demo_things", {"method": "GET", "thing_id": "t1"}
        )
        assert result.data == {"id": "t1"}
        assert api.calls == [("get_thing", "t1")]
        # The hand-written guard still runs: it refuses, through the tool.
        with pytest.raises(ToolError, match="hand-written guard"):
            await client.call_tool(
                "demo_things", {"method": "GET", "thing_id": "banned"}
            )
    assert api.calls == [("get_thing", "t1"), ("get_thing", "banned")]


def test_dispatch_selects_the_most_specific_operation() -> None:
    class _ThingsApi:
        def list_things(self) -> list[str]:
            """List things."""
            return []

        def get_thing(self, thing_id: str) -> dict[str, str]:
            """Read one thing."""
            return {"id": thing_id}

    operations = operations_from_openapi(
        {
            "openapi": "3.0.3",
            "paths": {
                "/things": {
                    "get": {
                        "operationId": "list_things",
                        "parameters": [
                            {
                                "name": "limit",
                                "in": "query",
                                "required": True,
                                "schema": {"type": "integer"},
                            }
                        ],
                    }
                },
                "/things/{thing_id}": {"get": {"operationId": "get_thing"}},
            },
        }
    )
    served = tuple(ServedOperation(op) for op in operations)
    plan: DispatchPlan = build_plan(served, _ThingsApi)
    arguments = {"thing_id": "t1"}
    chosen = select_operation(plan, "GET", None, arguments)
    assert chosen.served.operation.operation_id == "get_thing"
    assert select_operation(
        plan, "GET", None, {"limit": 5}
    ).served.operation.operation_id == ("list_things")
    with pytest.raises(ValueError, match="unknown method"):
        select_operation(plan, "PUT", None, {})
    # Two GET candidates and arguments carrying neither one's required
    # parameter: the call matches no served operation.
    with pytest.raises(ValueError, match="no operation"):
        select_operation(plan, "GET", None, {})
    # The handler path refuses an undeclared argument.
    handler = build_handler(plan, get_client=_ThingsApi)
    assert callable(handler)
    with pytest.raises(ValueError, match="unexpected argument"):
        asyncio.run(handler(method="GET", thing_id="t1", nope=1))


@pytest.mark.spec("SCION-CONNECTOR-CONTROL-R941.5")
async def test_a_write_asks_confirmation_whatever_the_annotation_says() -> None:
    api = _GuardedApi()
    mcp: FastMCP[Any] = FastMCP("demo")
    register_condensed_surface(
        mcp, client_cls=_GuardedApi, get_client=lambda: api, prefix="demo"
    )
    tool = await _listed(mcp, "demo_things")
    # A POST-only method set carries no destructiveHint, yet the write is a write.
    assert tool.annotations.destructive_hint is False
    assert tool.annotations.read_only_hint is False

    async def accept(*_: Any) -> Any:
        return {"confirmed": True}

    async def decline(*_: Any) -> Any:
        from fastmcp.client.elicitation import ElicitResult

        return ElicitResult(action="decline")

    async with Client(mcp, elicitation_handler=accept) as client:
        result = await client.call_tool(
            "demo_things", {"method": "POST", "params_json": '{"name": "w1"}'}
        )
        assert result.data == {"name": "w1"}
        assert api.calls == [("create_thing", "w1")]
    async with Client(mcp, elicitation_handler=decline) as client:
        refused = await client.call_tool(
            "demo_things", {"method": "POST", "params_json": '{"name": "w2"}'}
        )
        # The write stopped at the gate: a cancellation payload, no effect.
        assert refused.data == {"cancelled": True, "operation": "create_thing"}
        assert api.calls == [("create_thing", "w1")]


async def _listed(mcp: FastMCP[Any], name: str) -> Any:
    async with Client(mcp) as client:
        for tool in await client.list_tools():
            if tool.name == name:
                return tool
    raise AssertionError(f"{name} is not served")


@pytest.mark.spec("SCION-CONNECTOR-CONTROL-R941.5")
async def test_hand_written_tools_are_preserved_whole() -> None:
    from scion_sdk.mcp.tool_surface import register_tool_surface

    def register_widgets(mcp: FastMCP[Any]) -> None:
        @mcp.tool()
        def demo_widgets(action: Literal["ping"], params_json: str = "{}") -> str:
            """Hand-written action-routed tool."""
            return action

    mcp: FastMCP[Any] = FastMCP("demo")
    register_tool_surface(
        mcp,
        service="demo-api",
        client_cls=_GuardedApi,
        get_client=_GuardedApi,
        registrars=[register_widgets],
        tool_prefix="demo",
    )
    tools = {tool.name: tool for tool in await _all_listed(mcp)}
    # The hand-written tool is served exactly as registered: action and all.
    assert set(tools) == {"demo_things", "demo_widgets"}
    assert set(tools["demo_widgets"].input_schema["properties"]) == {
        "action",
        "params_json",
    }
    # The generated tool carries the method parameter of its resource.
    assert "method" in tools["demo_things"].input_schema["properties"]


async def _all_listed(mcp: FastMCP[Any]) -> list[Any]:
    async with Client(mcp) as client:
        return await client.list_tools()


@pytest.mark.spec("SCION-CONNECTOR-CONTROL-R941")
async def test_a_connector_serves_one_condensed_tool_per_resource() -> None:
    from scion_sdk.mcp.tool_surface import register_tool_surface

    mcp: FastMCP[Any] = FastMCP("demo")
    register_tool_surface(
        mcp,
        service="demo-api",
        client_cls=_GuardedApi,
        get_client=_GuardedApi,
        tool_prefix="demo",
    )
    tools = await _all_listed(mcp)
    assert [tool.name for tool in tools] == ["demo_things"]
    tool = tools[0]
    schema = tool.input_schema
    assert schema["required"] == ["method"]
    assert schema["properties"]["method"]["enum"] == ["GET", "POST"]
    assert len(schema["oneOf"]) == 2
    census = condensed_census(mcp)
    assert census["demo_things"]["methods"] == ["GET", "POST"]
    # The POST operation carries no typed parameters: the tool is recorded
    # untyped and its branch keeps the params_json fallback.
    assert getattr(mcp, UNTYPED_TOOLS_ATTRIBUTE) == {"demo_things"}
    post_branch = next(
        b for b in schema["oneOf"] if b["properties"]["method"] == {"const": "POST"}
    )
    assert post_branch["properties"]["params_json"]["type"] == "string"
    assert tool.description  # the resource's operations, listed


def test_client_loader_reads_manifest_and_docstring_paths() -> None:
    operations = operations_from_client(_GuardedApi)
    assert {op.operation_id for op in operations} == {"get_thing", "create_thing"}
    get = next(op for op in operations if op.operation_id == "get_thing")
    assert get.path == "/things/{thing_id}"
    assert get.summary == "Read one thing."
    # A hand-written client helper (no verb, no path) is skipped, not served.
    assert not any(op.operation_id.startswith("_") for op in operations)


@pytest.mark.spec("SCION-CONNECTOR-CONTROL-R941.2")
def test_control_fragments_are_advertised_on_every_branch() -> None:
    operations = operations_from_openapi(_openapi_three())
    tool = group_operations(operations, prefix="demo")[0]
    controls = ToolControls(confirm=True, dry_run=True, approval=True, instance=True)
    assert set(controls.fragments()) == {
        "confirm",
        "dry_run",
        "approval_ref",
        "instance",
    }
    schema = tool_schema(tool, controls)
    for branch in schema["oneOf"]:
        assert "confirm" in branch["properties"]
        assert "approval_ref" in branch["properties"]
    assert tool_controls(tool.operations, with_instance=False).confirm is True


@pytest.mark.spec("SCION-CONNECTOR-CONTROL-R019.4")
def test_needs_owner_approval_flags_merge_writes_only() -> None:
    # The one rule of the owner-approval flag (SCION-SCM-R003.3): a merge or
    # arm-merge write carries it; a read, a cancel/disable prefix and a name
    # without the merge token do not. A generator asks this rule instead of
    # copying it.
    assert needs_owner_approval("merge_pull_request")
    assert needs_owner_approval("post_merge_versions")
    assert needs_owner_approval(
        "put_api_v4_projects_id_merge_requests_merge_request_iid_merge_ref"
    )
    assert needs_owner_approval(
        "delete_api_v4_projects_id_merge_requests_merge_request_iid"
    )
    assert not needs_owner_approval("get_merge_request")
    assert not needs_owner_approval("list_merge_requests")
    assert not needs_owner_approval("cancel_merge_queue")
    assert not needs_owner_approval("disable_merge_bot")
    assert not needs_owner_approval("list_items")
    assert not needs_owner_approval("post_pull_request")
