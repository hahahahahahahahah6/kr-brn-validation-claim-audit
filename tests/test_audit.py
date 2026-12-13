import importlib.util
import json
import os
import re
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'src'))
from kr_brn_validation_claim_audit.audit import audit, claims, evidence, prose
from kr_brn_validation_claim_audit.phrases import BRNVALIDATION, NOBRNVALIDATION, GENERIC_NAMES


class AuditTests(unittest.TestCase):
    def test_phrases(self):
        for items, count in ((BRNVALIDATION, 50), (NOBRNVALIDATION, 24), (GENERIC_NAMES, 24)):
            self.assertEqual(len(items), count)
            self.assertEqual(len(set(items)), count)
        for phrase in NOBRNVALIDATION:
            self.assertTrue(any(p in phrase for p in BRNVALIDATION), phrase)
            self.assertEqual(claims(phrase), (False, True))
        for phrase in BRNVALIDATION:
            self.assertEqual(claims(phrase), (True, False), phrase)
        self.assertEqual(claims('Does not validate BRN; verify BRN number.'), (True, True))
        self.assertEqual(claims(prose('```\nvalidate brn\n```')), (False, False))

    def test_evidence(self):
        for source in ('import stdnum.kr.brn\nstdnum.kr.brn.validate(x)', 'from stdnum.kr import brn as biz\nbiz.is_valid(x)', 'from stdnum.kr.brn import validate as check\ncheck(x)', 'from custom import is_valid_brn\nis_valid_brn(x)', 'obj.check_business_registration_number(x)'):
            self.assertTrue(evidence(source), source)
        for source in ('from stdnum.kr.brn import validate\nvalidate = other\nvalidate(x)', 'from stdnum.kr import brn\nbrn = other\nbrn.validate(x)', 'def validate(x): pass\nvalidate(x)', 'broken !'):
            self.assertFalse(evidence(source), source)

    def test_findings_and_cli(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            (root / 'README.md').write_text('We validate BRN.\n')
            (root / 'tests').mkdir()
            (root / 'tests/test_sample.py').write_text('from stdnum.kr.brn import validate\nvalidate(x)\n')
            self.assertEqual(audit(root)['findings'][0]['severity'], 'MEDIUM')
            cmd = [sys.executable, '-m', 'kr_brn_validation_claim_audit', 'audit', temp]
            env = dict(os.environ, PYTHONPATH=str(ROOT / 'src'))
            def run(*args):
                return subprocess.run(cmd + list(args), env=env, text=True, capture_output=True)
            finding = 'documented-kr-brn-validation-claim-false'
            self.assertEqual(run().returncode, 2)
            self.assertEqual(run('--fail-on', finding).returncode, 1)
            self.assertEqual(run('--ignore', finding).returncode, 0)
            self.assertEqual(json.loads(run('--json', '--verbose').stdout)['findings'][0]['id'], finding)
            (root / 'app.py').write_text('from stdnum.kr.brn import is_valid\nis_valid(x)\n')
            (root / 'README.md').write_text('It does not validate BRN.\n')
            self.assertEqual(audit(root)['findings'][0]['id'], 'documented-no-kr-brn-validation-claim-false')
            self.assertEqual(run().returncode, 2)
            self.assertEqual(run('--bad').returncode, 1)
            self.assertEqual(run(str(root / 'missing')).returncode, 1)

    def test_self_audit_and_text(self):
        self.assertFalse(audit(ROOT)['findings'])
        self.assertEqual(claims(prose((ROOT / 'README.md').read_text())), (False, False))
        for path in ROOT.rglob('*'):
            if path.is_file() and '__pycache__' not in path.parts and path.suffix != '.pyc' and 'dist' not in path.parts:
                text = path.read_text(errors='ignore').lower()
                for banned in ('p' + 'an', 'permanent acc' + 'ount', 'ind' + 'ia', 'ind' + 'ian'):
                    self.assertIsNone(re.search(r'(?<![a-z])' + banned + r'(?![a-z])', text), str(path))

    def test_version(self):
        env = dict(os.environ, PYTHONPATH=str(ROOT / 'src'))
        result = subprocess.run([sys.executable, '-m', 'kr_brn_validation_claim_audit', '--version'], env=env, text=True, capture_output=True)
        self.assertEqual((result.returncode, result.stdout.strip()), (0, '0.1.0'))


@unittest.skipUnless(importlib.util.find_spec('stdnum'), 'python-stdnum not installed')
class LiveFacts(unittest.TestCase):
    def test_brn(self):
        from stdnum.kr import brn
        from stdnum.exceptions import InvalidLength, InvalidFormat, InvalidComponent
        for name in ('validate', 'is_valid', 'compact', 'clean', 'format'):
            self.assertTrue(callable(getattr(brn, name)))
        for name in ('calc_check_digit', 'checksum', 'mask', 'info', 'to_iban'):
            self.assertFalse(hasattr(brn, name), name)
        for value in ('116-82-00276', '1168200276', ' 116 - 82 - 00276  ',
                      '1168200277', '1348672683', '1018200276', '9999999999',
                      '\uff11\uff11\uff16\uff18\uff12\uff10\uff10\uff12\uff17\uff16'):
            self.assertTrue(brn.is_valid(value), value)
        cases = ((InvalidLength, ('123456789', '12345678901', '',
                                  '116/82/00276', '116.82.00276')),
                 (InvalidFormat, ('116-82-0027A', '116820027A')),
                 (InvalidComponent, ('1008200276', '1160000276',
                                     '1168200006', '0000000000')))
        for exception, values in cases:
            for value in values:
                with self.subTest(value=value), self.assertRaises(exception):
                    brn.validate(value)
        self.assertEqual(brn.compact(' 116 - 82 - 00276  '), '1168200276')
        self.assertEqual(brn.validate('116-82-00276'), '1168200276')
        self.assertEqual(brn.format('1348672683'), '134-86-72683')
        self.assertEqual(brn.format('1168200276'), '116-82-00276')


if __name__ == '__main__':
    unittest.main()
