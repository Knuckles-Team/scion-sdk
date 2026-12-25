"""A published description is read as it is written, from the disk only."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from scion_sdk.connector_builder import api_surface
from scion_sdk.connector_builder.api_surface import SurfaceError, undefined_names
from scion_sdk.connector_builder.description_file import read_description

PANTRY = {
    "openapi": "3.1.0",
    "info": {"title": "Pantry", "version": "1"},
    "paths": {
        "/stock/{productId}/add": {
            "post": {
                "operationId": "addStock",
                "tags": ["Stock"],
                "parameters": [
                    {
                        "name": "productId",
                        "in": "path",
                        "required": True,
                        "description": "The <b>product</b> to add.",
                        "schema": {"type": "integer", "minimum": 1},
                        "example": 7,
                    },
                    {"name": "X-Trace", "in": "header", "required": True},
                ],
                "requestBody": {
                    "content": {
                        "application/json": {
                            "schema": {"$ref": "#/components/schemas/Purchase"}
                        }
                    }
                },
                "responses": {
                    "200": {
                        "content": {
                            "application/json": {
                                "schema": {
                                    "type": "array",
                                    "items": {"$ref": "#/components/schemas/Entry"},
                                }
                            }
                        }
                    }
                },
            }
        },
        "/objects/{kind}": {
            "get": {
                "operationId": "listObjects",
                "parameters": [
                    {
                        "name": "kind",
                        "in": "path",
                        "required": True,
                        "schema": {"$ref": "#/components/schemas/FilledByTheServer"},
                    }
                ],
                "responses": {"200": {"content": {"text/calendar": {}}}},
            }
        },
        "/files": {
            "put": {
                "operationId": "putFile",
                "requestBody": {"content": {"application/octet-stream": {}}},
                "responses": {"204": {}},
            }
        },
    },
    "components": {
        "schemas": {
            "Entry": {"type": "object", "properties": {"id": {"type": "integer"}}},
            "Purchase": {
                "required": ["amount"],
                "properties": {
                    "id": {"type": "integer", "readOnly": True},
                    "amount": {"type": ["number", "null"]},
                    "tags": {"type": "array", "items": {"type": "string"}},
                    "kind": {"enum": ["buy", "gift"]},
                    "place": {"anyOf": [{"type": "integer"}, {"type": "null"}]},
                },
            },
        }
    },
}


def _write(path: Path, document: object) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(document, indent="\t"), encoding="utf-8")
    return path


# spec: SCION-CONNECTOR-BUILDER-R015.7
def test_the_description_states_the_types_the_values_and_the_answers(tmp_path):
    source = _write(tmp_path / "pantry.json", PANTRY)  # tabs, that YAML refuses
    add, objects, files = api_surface.load_surface(source)
    held = {param.wire: param for param in add.params}
    assert {wire: param.type for wire, param in held.items()} == {
        "productId": "int",
        "amount": "float",
        "tags": "list[str]",
        "kind": "str",
        "place": "int",
    }
    product = held["productId"]
    assert product.description == "The product to add."
    assert (product.minimum, product.example) == (1, 7)
    assert held["kind"].enum == ("buy", "gift")
    assert add.response is not None and add.response["type"] == "array"
    assert (add.tags, add.unsent) == (("Stock",), ("X-Trace!",))
    assert (objects.media, objects.response_type) == ("text", "text/calendar")
    assert files.request_type == "application/octet-stream"


# spec: SCION-CONNECTOR-BUILDER-R015.8
def test_a_name_the_document_never_defines_is_reported_and_refuses_nothing(tmp_path):
    document, joined = read_description(_write(tmp_path / "pantry.json", PANTRY))
    assert isinstance(document, dict) and not joined
    assert undefined_names(document) == ["#/components/schemas/FilledByTheServer"]
    kind = next(
        op for op in api_surface.extract_openapi(document) if op.name == "list_objects"
    ).params[0]
    assert (kind.wire, kind.type) == ("kind", "Any")


# spec: SCION-CONNECTOR-BUILDER-R015.8
def test_files_beside_the_description_become_one_document(tmp_path):
    main = tmp_path / "api" / "main.json"
    _write(
        tmp_path / "api" / "parts" / "id.yaml",
        {
            "Id": {"name": "id", "in": "query", "schema": {"$ref": "#/Kind"}},
            "Kind": {"type": "integer"},
        },
    )
    document = {
        "openapi": "3.0.3",
        "paths": {
            "/a": {
                "get": {
                    "operationId": "listA",
                    "parameters": [{"$ref": "./parts/id.yaml#/Id"}],
                }
            }
        },
    }
    joined, several = read_description(_write(main, document))
    assert several and isinstance(joined, dict)
    assert undefined_names(joined) == []
    (operation,) = api_surface.extract_openapi(joined)
    assert [(p.wire, p.type) for p in operation.params] == [("id", "int")]


# spec: SCION-CONNECTOR-BUILDER-R015.8
@pytest.mark.parametrize(
    "reference",
    ["../outside.yaml#/Id", "https://elsewhere.invalid/p.json", "file:///etc/hostname"],
)
def test_a_reference_that_leaves_the_folder_refuses_and_nothing_is_fetched(
    tmp_path, reference
):
    _write(tmp_path / "outside.yaml", {"Id": {}})
    main = _write(
        tmp_path / "api" / "main.json", {"paths": {"/a": {"$ref": reference}}}
    )
    with pytest.raises(SurfaceError) as raised:
        read_description(main)
    assert raised.value.code == "SURFACE_EXTERNAL_REF"
