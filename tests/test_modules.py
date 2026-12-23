"""The agent is in several files, with borders that hold: a module uses only those listed here, and never the frame that
uses it (ADR-0040). A new dependency is a decision: it is added here, on purpose."""
import ast
import glob
import unittest

from helpers import REPO

MAY_USE = {
    'base': set(),
    'mail_in': {'base'},
    'containers': {'base'},
    'frame': set(),
    'watches': {'base', 'containers', 'frame'},
    'research': {'base', 'containers', 'frame', 'mail_in', 'watches'},
}


LOCAL = {p.rsplit('/', 1)[1][:-3] for p in glob.glob(f'{REPO}/agent/*.py')}


def imports(name):
    """The files of the agent that this one imports, inside a function too."""
    with open(f'{REPO}/agent/{name}.py') as f:
        nodes = list(ast.walk(ast.parse(f.read())))
    return LOCAL & ({alias.name for n in nodes if isinstance(n, ast.Import) for alias in n.names}
                    | {n.module for n in nodes if isinstance(n, ast.ImportFrom)})


class Modules(unittest.TestCase):
    def test_a_module_uses_only_what_it_may(self):
        for name, allowed in MAY_USE.items():
            with self.subTest(module=name):
                self.assertEqual(imports(name), allowed)

    def test_every_module_of_the_agent_has_its_borders(self):
        self.assertEqual(imports('r2agent'), {*MAY_USE})


if __name__ == '__main__':
    unittest.main()
