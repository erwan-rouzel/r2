"""The configuration is checked at start, and the one shipped in the repository must be valid."""
import copy
import os
import json
import shutil
import tempfile
import unittest

import yaml

from helpers import BAD_SITE_PATHS, REPO, scenarios


class ConfigCase(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.mkdtemp(prefix='r2-test-config-')
        cls.addClassCleanup(shutil.rmtree, cls.tmp, ignore_errors=True)
        _, data = scenarios.make_site(cls.tmp)
        cls.agent = scenarios.load_agent(cls.tmp, data)
        with open(f'{cls.tmp}/r2.yaml') as f:
            cls.valid = json.load(f)

    def errors(self, change):
        conf = copy.deepcopy(self.valid)
        change(conf)
        return self.agent.config_errors(conf)

    def test_bench_configuration_is_valid(self):
        self.assertEqual(self.agent.config_errors(self.valid), [])

    @unittest.skipUnless(os.path.exists(f'{REPO}/config/r2.yaml'),
                         'the configuration of a deployment is not in the repository')
    def test_deployment_configuration_is_valid(self):
        with open(f'{REPO}/config/r2.yaml') as f:
            self.assertEqual(self.agent.config_errors(yaml.safe_load(f)), [])

    def test_missing_or_wrong_settings_are_named(self):
        cases = {
            'assistant.owner': lambda c: c.pop('assistant'),
            'sites.site1.build': lambda c: c['sites']['site1'].pop('build'),
            'sites.site1.build ': lambda c: c['sites']['site1'].update(build='tools/build.sh'),
            'sites.site1.repo': lambda c: c['sites']['site1'].pop('repo'),
            'claude.auth': lambda c: c['claude'].update(auth='token'),
            'claude.credential_file': lambda c: c['claude'].pop('credential_file'),
            'claude.model': lambda c: c['claude'].update(model='--resume'),
            'claude.model ': lambda c: c['claude'].update(model=5),
            'unknown site nowhere': lambda c: c['senders'][scenarios.OWNER].update(sites=['nowhere']),
            'rebuild_after': lambda c: c['sites']['site1'].update(rebuild_after=['nowhere']),
            'role': lambda c: c['senders'][scenarios.OWNER].update(role='root'),
            'senders': lambda c: c.pop('senders'),
        }
        for expected, change in cases.items():
            with self.subTest(expected):
                errors = self.errors(change)
                self.assertTrue([e for e in errors if expected.strip() in e], errors)

    def test_site_paths_that_r2_promote_refuses_are_refused_here_too(self):
        for settings, expected in BAD_SITE_PATHS:
            with self.subTest(settings):
                errors = self.errors(lambda c, settings=settings: c['sites']['site1'].update(settings))
                self.assertTrue([e for e in errors if expected in e], errors)

    def test_invalid_configuration_stops_the_agent_at_start(self):
        conf = copy.deepcopy(self.valid)
        del conf['sites']['site1']['build']
        with open(f'{self.tmp}/r2.yaml', 'w') as f:
            json.dump(conf, f)
        self.addCleanup(lambda: json.dump(self.valid, open(f'{self.tmp}/r2.yaml', 'w')))
        with self.assertRaises(SystemExit) as stop:
            scenarios.load_agent(self.tmp, f'{self.tmp}/data')
        self.assertIn('sites.site1.build', str(stop.exception))


if __name__ == '__main__':
    unittest.main()
