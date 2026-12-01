"""The source of a route together with its parts: the private functions of its module it returns the answer of
(`return _part(...)`, tests/platform/test_transactions.py), followed through. For tests that read what a route does."""
import inspect
import re
import sys


def source(view):
    module = sys.modules[inspect.unwrap(view).__module__]
    seen, texts, todo = set(), [], [inspect.unwrap(view)]
    while todo:
        fn = todo.pop()
        if fn in seen:
            continue
        seen.add(fn)
        text = inspect.getsource(fn)
        texts.append(text)
        for name in re.findall(r"\breturn (_\w+)\(", text):
            part = getattr(module, name, None)
            if inspect.isfunction(part):
                todo.append(part)
    return "\n".join(texts)
