"""Every name used in src/commands/*.py must resolve (a missing import there is swallowed by try/except at runtime)."""
import ast
import builtins
import glob
import os
import unittest

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
TYPING_ANNOTATION_ONLY = {"Dict", "List", "Optional", "Any", "Tuple"}  # only in never-evaluated local annotations


def undefined_names(path):
    with open(path, encoding="utf-8") as f:
        tree = ast.parse(f.read())
    module_names = set(dir(builtins))
    for n in tree.body:
        if isinstance(n, (ast.Import, ast.ImportFrom)):
            module_names |= {a.asname or a.name.split(".")[0] for a in n.names}
        elif isinstance(n, (ast.FunctionDef, ast.ClassDef)):
            module_names.add(n.name)
        elif isinstance(n, ast.Assign):
            module_names |= {t.id for t in n.targets if isinstance(t, ast.Name)}
    bad = set()
    for fn in [n for n in ast.walk(tree) if isinstance(n, ast.FunctionDef)]:
        local = {a.arg for a in fn.args.args + fn.args.kwonlyargs}
        for x in ast.walk(fn):
            if isinstance(x, ast.Name) and isinstance(x.ctx, ast.Store):
                local.add(x.id)
            elif isinstance(x, (ast.Import, ast.ImportFrom)):
                local |= {a.asname or a.name.split(".")[0] for a in x.names}
            elif isinstance(x, ast.ExceptHandler) and x.name:
                local.add(x.name)
            elif isinstance(x, (ast.FunctionDef, ast.Lambda)):
                local |= {a.arg for a in x.args.args + x.args.kwonlyargs}
                local.add(getattr(x, "name", ""))
        for x in ast.walk(fn):
            if isinstance(x, ast.Name) and isinstance(x.ctx, ast.Load) and x.id not in local | module_names | TYPING_ANNOTATION_ONLY:
                bad.add(x.id)
    return bad


class CommandsNamesResolveTests(unittest.TestCase):
    def test_no_undefined_names(self):
        for path in sorted(glob.glob(os.path.join(ROOT, "src", "commands", "*.py"))):
            self.assertEqual(undefined_names(path), set(), os.path.basename(path))


if __name__ == "__main__":
    unittest.main()
