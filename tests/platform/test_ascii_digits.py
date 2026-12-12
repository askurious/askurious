"""No int() of an input checked only with str.isdigit() (2026-12-12): "²".isdigit() is true and int("²") raises,
which gave an error 500, also on the participants' page without sign-in. A number from what people or files send
goes through app/digits.py (`whole`, `is_whole`) or is checked with isascii() as well. The test reads the syntax
tree of every module of app/: an int(x) beside an x.isdigit() (in the same expression, or in the body of the `if`
whose test asks it) without x.isascii() there is refused."""
import ast
import os

from app import digits

APP = os.path.join(os.path.dirname(__file__), "..", "..", "app")


def _peel(node):
    """The value behind str(x), x.strip(), (x or "") and x.get(k, ...): what int() would be given, as text (x.get(k)
    and x[k] count as the same)."""
    while True:
        if isinstance(node, ast.Call) and isinstance(node.func, ast.Name) and node.func.id == "str" and node.args:
            node = node.args[0]
        elif (isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute)
              and node.func.attr in ("strip", "lstrip", "rstrip")):
            node = node.func.value
        elif isinstance(node, ast.BoolOp) and isinstance(node.op, ast.Or):
            node = node.values[0]
        elif (isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute) and node.func.attr == "get"
              and node.args):
            node = ast.Subscript(value=node.func.value, slice=node.args[0], ctx=ast.Load())
        else:
            return ast.dump(node, annotate_fields=False).replace("ctx=Load()", "").replace(", Load()", "")


def _method_calls(tree, name):
    return {_peel(n.func.value) for n in ast.walk(tree)
            if isinstance(n, ast.Call) and isinstance(n.func, ast.Attribute) and n.func.attr == name}


def _ints(tree):
    return {_peel(n.args[0]) for n in ast.walk(tree)
            if isinstance(n, ast.Call) and isinstance(n.func, ast.Name) and n.func.id == "int" and n.args}


def _scopes(tree):
    """The parts in which an isdigit() and an int() belong together: an `if` with its test and body (not its else),
    and every other statement on its own."""
    for node in ast.walk(tree):
        if isinstance(node, ast.If):
            yield node.lineno, ast.Module(body=[ast.Expr(node.test), *node.body], type_ignores=[])
        elif isinstance(node, (ast.For, ast.AsyncFor)):
            yield node.lineno, ast.Expr(node.iter)
        elif isinstance(node, ast.While):
            yield node.lineno, ast.Expr(node.test)
        elif isinstance(node, ast.stmt) and not isinstance(node, (ast.If, ast.FunctionDef, ast.AsyncFunctionDef,
                                                                  ast.ClassDef, ast.For, ast.While, ast.With,
                                                                  ast.Try)):
            yield node.lineno, node


def unsafe(source, name="<text>"):
    """[(file, line)] of int(x) beside x.isdigit() without x.isascii()."""
    tree = ast.parse(source)
    found = set()
    for line, scope in _scopes(tree):
        bad = (_method_calls(scope, "isdigit") & _ints(scope)) - _method_calls(scope, "isascii")
        if bad:
            found.add((name, line))
    return sorted(found)


def test_no_int_of_an_isdigit_alone():
    rest = []
    for folder, _, files in os.walk(APP):
        for f in files:
            if f.endswith(".py"):
                path = os.path.join(folder, f)
                with open(path, encoding="utf-8") as handle:  # storage: local
                    rel = os.path.relpath(path, os.path.join(APP, "..")).replace(os.sep, "/")
                    rest += unsafe(handle.read(), rel)
    assert rest == [], "int() after isdigit() without isascii(): use app.digits.whole"


def test_the_check_finds_what_it_should():
    assert unsafe("x = int(v) if v.isdigit() else 0")
    assert unsafe("if s.isdigit():\n    n = int(s)")
    assert unsafe("ids = [int(v) for v in vs if str(v).isdigit()]")
    assert unsafe("n = int(t) if str(t).strip().isdigit() else 0")
    assert not unsafe("x = int(v) if v.isascii() and v.isdigit() else 0")
    assert not unsafe("x = digits.whole(v, 0)")
    assert not unsafe("if s.isdigit():\n    pass\nelse:\n    n = int(s)")
    assert unsafe('d = int(f.get("x") or 0) if (f.get("x") or "").isdigit() else 0')
    assert unsafe('n = int(f["x"]) if f.get("x", "").isdigit() else 0')
    assert unsafe('for n in sorted({int(k[2:]) for k in ks if k[2:].isdigit()}):\n    pass')


def test_whole():
    assert digits.whole("12") == 12 and digits.whole("007") == 7
    assert digits.whole("²") is None and digits.whole("١٢") is None and digits.whole("") is None
    assert digits.whole("1" * 19) is None and digits.whole("1" * 19, most=20) == int("1" * 19)
    assert digits.whole(None, 5) == 5 and digits.whole(3, 5) == 5 and digits.whole("-1", 0) == 0
    assert digits.is_whole("3") and not digits.is_whole("3a")
