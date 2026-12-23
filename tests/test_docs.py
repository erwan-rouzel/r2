"""The documentation names code and tests: those names must exist, and the example configuration must be valid.

ARCHITECTURE.md ties each invariant to the function that enforces it and to the tests that cover it. If one of
them is renamed or removed, this fails: the document cannot silently drift from the code."""
import glob
import re
import unittest

import yaml

from helpers import REPO, scenarios


def read(*paths):
    return '\n'.join(open(p).read() for pattern in paths for p in sorted(glob.glob(f'{REPO}/{pattern}')))


class DocsCase(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        rows = [line.split('|')[1:-1] for line in read('ARCHITECTURE.md').splitlines()
                if re.match(r'\| \d+ \|', line)]
        cls.rows = [[cell.strip() for cell in row] for row in rows]
        cls.tests = read('tests/*.py')
        cls.bench = read('bench/scenarios.py')

    def test_invariants_table_is_read(self):
        self.assertGreaterEqual(len(self.rows), 15)
        self.assertTrue(all(len(row) == 4 for row in self.rows))

    def test_every_enforcing_function_exists(self):
        for number, _, enforced, _ in self.rows:
            for module, name in re.findall(r'`(?:([a-z_0-9]+)\.)?([a-z_]+)`', enforced):       # `name`, `module.name`
                with self.subTest(invariant=number, function=name):
                    code = read(f'agent/{module or "*"}.py', f'promote/{module or "*"}.py')
                    self.assertRegex(code, rf'(?m)^def {name}\(')

    def test_every_invariant_names_tests_that_exist(self):
        for number, _, _, covered in self.rows:
            names = re.findall(r'`([a-z_0-9/.]+)`', covered)
            self.assertTrue(names, f'invariant {number} names no test')
            for name in names:
                with self.subTest(invariant=number, test=name):
                    if name.startswith('tests/'):
                        self.assertTrue(glob.glob(f'{REPO}/{name}'))
                    elif name.startswith('test_'):
                        self.assertIn(f'def {name}(', self.tests)
                    else:
                        self.assertIn(f'def s_{name}(', self.bench)

    def test_example_configuration_is_valid(self):
        import shutil
        import tempfile
        tmp = tempfile.mkdtemp(prefix='r2-test-docs-')
        self.addCleanup(shutil.rmtree, tmp, ignore_errors=True)
        _, data = scenarios.make_site(tmp)
        agent = scenarios.load_agent(tmp, data)
        with open(f'{REPO}/config/r2.example.yaml') as f:
            self.assertEqual(agent.config_errors(yaml.safe_load(f)), [])

    def test_decision_records_are_named_and_have_a_status(self):
        """ADR-NNNN in the title, one status of the list, the same in the index."""
        index = {m[1]: (m[2], m[3]) for m in re.finditer(
            r'(?m)^\| \[ADR-(\d{4})\]\((\S+)\) \| .* \| ([A-Z]+) \| [\d-]+ \|$', read('docs/adr/README.md'))}
        records = {p.rsplit('/', 1)[1]: open(p).read() for p in glob.glob(f'{REPO}/docs/adr/[0-9]*.md')}
        self.assertEqual(sorted(name for name, _ in index.values()), sorted(records))
        for number, (name, listed) in index.items():
            with self.subTest(record=name):
                self.assertTrue(name.startswith(f'{number}-'))
                self.assertTrue(records[name].startswith(f'# ADR-{number} — '))
                status = re.search(r'(?m)^Status: (DRAFT|PROPOSED|ACCEPTED|IMPLEMENTED|REFUSED|SUPERSEDED(?= by ))\b',
                                   records[name])
                self.assertEqual(status and status[1], listed)
                if listed == 'IMPLEMENTED':
                    self.assertNotIn('Not built yet', records[name].split('\n## ')[0])

    def test_relative_links_of_the_documents_exist(self):
        for doc in glob.glob(f'{REPO}/*.md') + glob.glob(f'{REPO}/docs/**/*.md', recursive=True):
            base = doc.rsplit('/', 1)[0]
            for target in re.findall(r'\]\((?!https?://|#)([^)#\s]+)', open(doc).read()) \
                    + re.findall(r'(?:src|srcset)="([^"]+)"', open(doc).read()):
                with self.subTest(doc=doc[len(REPO) + 1:], link=target):
                    self.assertTrue(glob.glob(f'{base}/{target}'), 'broken link')


if __name__ == '__main__':
    unittest.main()
