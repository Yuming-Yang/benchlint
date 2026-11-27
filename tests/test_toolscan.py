import textwrap

from benchlint.model import ToolKind
from benchlint.toolscan import classify_tau2_tool_source, classify_v1_tool_source


def tool(body: str, params: str = "data, x") -> str:
    lines = [
        "class T:",
        "    @staticmethod",
        f"    def invoke({params}):",
        *("        " + line for line in body.splitlines()),
        "    @staticmethod",
        "    def get_info():",
        '        return {"function": {"name": "t"}}',
    ]
    return "\n".join(lines) + "\n"


def kind(body: str, params: str = "data, x") -> ToolKind:
    return classify_v1_tool_source(tool(body, params))["t"]


def test_subscript_assignment_is_write():
    assert kind('data["a"][x] = 1\nreturn ""') is ToolKind.WRITE


def test_alias_through_tuple_unpacking_is_write():
    assert kind('a, b = data["a"], data["b"]\nb[x]["s"] = 2\nreturn ""') is ToolKind.WRITE


def test_element_of_comprehension_is_write():
    body = 'it = [i for i in data["a"].values() if i == x][0]\nit["n"] -= 1\nreturn ""'
    assert kind(body) is ToolKind.WRITE


def test_mutating_method_on_alias_is_write():
    assert kind('for u in data["users"].values():\n    u["orders"].append(x)\nreturn ""') is (
        ToolKind.WRITE
    )


def test_delete_is_write():
    assert kind('del data["a"][x]\nreturn ""') is ToolKind.WRITE


def test_fresh_dict_from_comprehension_is_read():
    body = (
        "out = []\n"
        'for f in data["flights"].values():\n'
        '    r = {k: v for k, v in f.items() if k != "dates"}\n'
        '    r["date"] = x\n'
        '    r.update(f["dates"])\n'
        "    out.append(r)\n"
        "return str(out)"
    )
    assert kind(body) is ToolKind.READ


def test_tool_that_ignores_data_is_generic():
    assert kind("return str(x)") is ToolKind.GENERIC
    assert kind("return str(x)", params="x") is ToolKind.GENERIC


def test_classes_without_invoke_or_name_are_skipped():
    assert classify_v1_tool_source("class Helper:\n    pass\n") == {}


def test_tau2_decorators():
    src = textwrap.dedent(
        """
        class Tools:
            @is_tool(ToolType.READ)
            def a(self): ...
            @is_tool(ToolType.WRITE)
            def b(self): ...
            @is_tool(ToolType.GENERIC)
            def c(self): ...
            def helper(self): ...
        """
    )
    assert classify_tau2_tool_source(src) == {
        "a": ToolKind.READ,
        "b": ToolKind.WRITE,
        "c": ToolKind.GENERIC,
    }
