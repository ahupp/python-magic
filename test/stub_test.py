import ast
import inspect
import os
import unittest

import magic

STUB = os.path.join(os.path.dirname(magic.__file__), "__init__.pyi")


def _stub_class_methods(class_name):
    with open(STUB) as f:
        tree = ast.parse(f.read())
    for node in tree.body:
        if isinstance(node, ast.ClassDef) and node.name == class_name:
            return {
                item.name: [a.arg for a in item.args.args]
                for item in node.body
                if isinstance(item, ast.FunctionDef)
            }
    raise AssertionError(f"class {class_name} not found in stub")


class StubTest(unittest.TestCase):
    def test_magic_method_signatures_match_stub(self):
        stub_methods = _stub_class_methods("Magic")
        for name, stub_args in stub_methods.items():
            runtime_args = list(
                inspect.signature(getattr(magic.Magic, name)).parameters
            )
            self.assertEqual(stub_args, runtime_args, name)


if __name__ == "__main__":
    unittest.main()
