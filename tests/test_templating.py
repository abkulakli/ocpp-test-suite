import re
import uuid
from datetime import datetime

import pytest

from ocpp_test_suite.templating import UnresolvedTemplate, jsonpath_get, render


def test_render_nested_and_type_preserving():
    ctx = {"cp": {"id": "CP1", "port": 3, "tags": ["a", "b"]}}
    value = {
        "url": "ws://host/{{cp.id}}/x",
        "port": "{{cp.port}}",
        "tags": "{{cp.tags}}",
        "list": ["{{cp.id}}", 5, {"deep": "{{ cp.port }}"}],
        "plain": 7,
    }
    out = render(value, ctx)
    assert out["url"] == "ws://host/CP1/x"
    assert out["port"] == 3 and isinstance(out["port"], int)
    assert out["tags"] == ["a", "b"]
    assert out["list"] == ["CP1", 5, {"deep": 3}]
    assert out["plain"] == 7
    assert render("n={{cp.port}}", ctx) == "n=3"


def test_render_builtins():
    now = render("{{now}}", {})
    assert re.fullmatch(r"\d{4}-\d\d-\d\dT\d\d:\d\d:\d\d\.\d{3}Z", now)
    datetime.fromisoformat(now.replace("Z", "+00:00"))
    a, b = render("{{uuid}}", {}), render("{{uuid}}", {})
    assert a != b
    assert str(uuid.UUID(a)) == a


def test_render_unresolved_raises():
    with pytest.raises(UnresolvedTemplate) as exc:
        render({"a": "{{missing.key}}"}, {"missing": {}})
    assert exc.value.name == "missing.key"
    with pytest.raises(UnresolvedTemplate):
        render("x {{nope}} y", {})


def test_jsonpath_index_and_key():
    doc = {"a": [{"b": 1}, {"b": 2}], "k": {"x": "y"}}
    assert jsonpath_get(doc, "$") == doc
    assert jsonpath_get(doc, "$.a[1].b") == 2
    assert jsonpath_get(doc, "$.k.x") == "y"
    assert jsonpath_get([[1, 2], [3]], "$[0][1]") == 2
    with pytest.raises(KeyError):
        jsonpath_get(doc, "$.nope")
    with pytest.raises(KeyError):
        jsonpath_get(doc, "$.a[5]")
    with pytest.raises(ValueError):
        jsonpath_get(doc, "a.b")


def test_template_paths_walk_into_lists_by_index():
    ctx = {"a": ["x", "y"], "n": {"k": [{"v": 1}]}}
    assert render("{{a.0}}", ctx) == "x" and render("{{a.1}}", ctx) == "y"
    assert render("{{n.k.0.v}}", ctx) == 1
    for name in ("a.2", "a.first", "a.-1", "a.0.0", "n.k.0.v.0"):
        with pytest.raises(UnresolvedTemplate):
            render("{{" + name + "}}", ctx)


def test_jsonpath_errors_name_the_step_that_leads_nowhere():
    doc = {"a": [1], "k": {}}
    with pytest.raises(KeyError) as key_error:
        jsonpath_get(doc, "$.k.missing")
    assert "$.k.missing: nothing at missing" in str(key_error.value)
    with pytest.raises(KeyError) as index_error:
        jsonpath_get(doc, "$.a[3]")
    assert "$.a[3]: nothing at [3]" in str(index_error.value)
    with pytest.raises(KeyError) as wrong_kind:
        jsonpath_get(doc, "$.a.x")
    assert "nothing at x" in str(wrong_kind.value)
