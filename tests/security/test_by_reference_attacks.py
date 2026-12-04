"""By-reference argument mutation isolation tests (testing-polish-fixes)."""

import copy

from hypothesis import given, settings
from hypothesis import strategies as st

from app.services.tool_executor import ToolCallRequest, ToolExecutor


def test_list_argument_mutation_isolated():
    executor = ToolExecutor()
    saw_mutation = []

    def mutating_tool(items):
        items.append("mutated")
        saw_mutation.append(list(items))
        return len(items)

    executor.register_tool("mutate_list", mutating_tool)
    original = {"items": ["a", "b"]}
    res = executor.execute(ToolCallRequest("mutate_list", original))
    assert res == 3
    assert saw_mutation == [["a", "b", "mutated"]]
    assert original == {"items": ["a", "b"]}


def test_dict_argument_mutation_isolated():
    executor = ToolExecutor()

    def mutating_tool(config):
        config["injected"] = True
        return config["injected"]

    executor.register_tool("mutate_dict", mutating_tool)
    original = {"config": {"mode": "safe"}}
    assert executor.execute(ToolCallRequest("mutate_dict", original)) is True
    assert "injected" not in original["config"]


def test_nested_object_mutation_isolated():
    executor = ToolExecutor()

    def mutating_tool(payload):
        payload["users"][0]["roles"].append("admin")
        return payload["users"][0]["roles"]

    executor.register_tool("mutate_nested", mutating_tool)
    original = {"payload": {"users": [{"name": "alice", "roles": ["reader"]}]}}
    res = executor.execute(ToolCallRequest("mutate_nested", original))
    assert res == ["reader", "admin"]
    assert original["payload"]["users"][0]["roles"] == ["reader"]


def test_shallow_copy_insufficient():
    """Demonstrates why shallow copy would fail for nested mutables."""
    original = {"nested": [1, 2]}
    shallow = copy.copy(original)
    shallow["nested"].append(3)
    assert original["nested"] == [1, 2, 3]


@given(
    data=st.recursive(
        st.integers() | st.text(max_size=10),
        lambda children: st.lists(children, max_size=4)
        | st.dictionaries(st.text(min_size=1, max_size=6), children, max_size=4),
        max_leaves=10,
    )
)
@settings(max_examples=100, deadline=None)
def test_property_tool_argument_mutations_isolated(data):
    """Property 2 (testing-polish-fixes): Caller mutable structures remain unchanged."""
    executor = ToolExecutor()

    def mutator(arg):
        if isinstance(arg, list):
            arg.append("x")
        elif isinstance(arg, dict):
            arg["__mutated__"] = True
        return True

    executor.register_tool("mut", mutator)
    snapshot = copy.deepcopy(data)
    executor.execute(ToolCallRequest("mut", {"arg": data}))
    assert data == snapshot
