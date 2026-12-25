"""The companion archive is local, isolated and optional for Radar Scope."""
import contextlib
import io
import os
from pathlib import Path
import subprocess
import sys
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'scripts'))
import collect


class ObservatoryTests(unittest.TestCase):
    def test_credential_isolation_and_nonfatal_timeout(self):
        output = io.StringIO()
        with patch.dict(os.environ, CLOUDFLARE_RADAR_API_TOKEN='DO_NOT_PASS', GH_TOKEN='NEVER_PASS'), \
             patch.object(subprocess, 'run', side_effect=subprocess.TimeoutExpired('child', 1)) as run, \
             contextlib.redirect_stdout(output):
            collect.refresh_observatory()
        args, kwargs = run.call_args
        self.assertEqual(kwargs['env'], {'PATH': os.defpath})
        self.assertLessEqual(kwargs['timeout'], 180)
        self.assertTrue(kwargs['check'])
        self.assertIn('-I', args[0])
        script = collect.ROOT/'scripts/observatory/collect.py'
        self.assertIn(str(script), args[0])
        self.assertTrue(script.is_file() and script.with_name('sources.json').is_file())
        self.assertIn(str(collect.ROOT/'data/observatory'), args[0])
        self.assertIn('warning', output.getvalue())
        self.assertNotIn('DO_NOT_PASS', str(run.call_args) + output.getvalue())

    @patch.dict(os.environ, CLOUDFLARE_RADAR_API_TOKEN='example')
    @patch('directory.main')
    @patch('collect.refresh_observatory')
    @patch.object(sys, 'argv', ['collect.py', '--if-missing'])
    def test_runs_before_cached_return_even_when_directory_fails(self, companion, directory):
        directory.side_effect = TimeoutError()
        with patch.object(collect, 'collect') as fetch, contextlib.redirect_stdout(io.StringIO()):
            collect.main()
        fetch.assert_not_called()
        companion.assert_called_once()

    @patch.dict(os.environ, CLOUDFLARE_RADAR_API_TOKEN='example')
    @patch('directory.main')
    @patch('collect.refresh_observatory')
    @patch.object(sys, 'argv', ['collect.py'])
    def test_scheduled_collection_sees_validated_data(self, companion, directory):
        events = []
        companion.side_effect = lambda: events.append('companion')
        with patch.object(collect, 'save', side_effect=lambda data:events.append('saved')), \
             patch.object(collect, 'collect'):
            collect.main()
        self.assertEqual(events, ['saved', 'companion'])
