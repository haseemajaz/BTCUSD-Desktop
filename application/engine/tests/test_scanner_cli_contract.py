"""Static CLI-contract check; catches config references without argparse options."""
import ast
import unittest
from pathlib import Path

class ScannerCliContractTests(unittest.TestCase):
    def test_every_args_reference_has_a_parser_definition(self):
        tree=ast.parse(Path("scanner.py").read_text(encoding="utf-8"))
        referenced=set()
        defined=set()
        for node in ast.walk(tree):
            if isinstance(node,ast.Attribute) and isinstance(node.value,ast.Name) and node.value.id=="args":
                referenced.add(node.attr)
            if isinstance(node,ast.Call) and isinstance(node.func,ast.Attribute) and node.func.attr=="add_argument":
                option=None
                for arg in node.args:
                    if isinstance(arg,ast.Constant) and isinstance(arg.value,str) and arg.value.startswith("--"):
                        option=arg.value; break
                if option:
                    dest=option[2:].replace("-","_")
                    for kw in node.keywords:
                        if kw.arg=="dest" and isinstance(kw.value,ast.Constant): dest=kw.value.value
                    defined.add(dest)
        missing=referenced-defined
        self.assertFalse(missing,f"scanner.py references undefined CLI arguments: {sorted(missing)}")

if __name__=="__main__": unittest.main()
