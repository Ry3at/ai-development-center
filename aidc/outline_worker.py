"""Parse text received over stdin. Never import or execute the project."""
import ast
import csv
import io
import json
import re
import resource
import sys


def python_tree(text):
    tree = ast.parse(text)
    symbols, imports = [], []
    for node in tree.body:
        if isinstance(node, ast.ClassDef):
            symbols.append(("class", node.name, node.lineno))
            for method in node.body:
                if isinstance(method, (ast.FunctionDef, ast.AsyncFunctionDef)):
                    symbols.append(("method", node.name + "." + method.name, method.lineno))
        elif isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
            symbols.append(("function", node.name, node.lineno))
    for node in ast.walk(tree):
        if len(imports) > 256:
            break
        if isinstance(node, ast.Import):
            imports.extend(alias.name for alias in node.names)
        elif isinstance(node, ast.ImportFrom):
            module = "." * node.level + (node.module or "")
            if node.module:
                imports.append(module)
            for alias in node.names:
                if len(imports) > 256:
                    break
                if alias.name != "*" and len(module) <= 256:
                    imports.append(module + ("." if node.module else "") + alias.name)
    return symbols, imports


def parse(language, text):
    if language == "Python":
        return python_tree(text)
    if language == "Markdown":
        headings = []
        fence = None
        for line, value in enumerate(text.splitlines(), 1):
            if fence:
                if re.fullmatch(r" {0,3}" + fence[0] + "{" + str(len(fence)) + r",}\s*", value):
                    fence = None
            elif match := re.match(r" {0,3}(`{3,}|~{3,})", value):
                fence = match[1]
            elif match := re.match(r" {0,3}#{1,6}\s+(.+)", value):
                headings.append(("heading", match[1].strip(), line))
        return headings, []
    if language == "CSV":
        labels = next(csv.reader(io.StringIO(text), strict=True), [])
        return [("column", label, 1) for label in labels], []
    data = json.loads(text)
    return [("key", key, None) for key in data] if isinstance(data, dict) else [], []


if __name__ == "__main__":
    resource.setrlimit(resource.RLIMIT_AS, (256 << 20, 256 << 20))
    resource.setrlimit(resource.RLIMIT_CORE, (0, 0))
    result = {}
    for name, (language, text) in json.load(sys.stdin).items():
        try:
            symbols, imports = parse(language, text)
            result[name] = [symbols[:41], imports[:256], len(imports) > 256]
        except (ValueError, SyntaxError, RecursionError, csv.Error, MemoryError):
            result[name] = None
    json.dump(result, sys.stdout)
