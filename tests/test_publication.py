"""A render approves the bytes it delivered; a person approves everything else."""
import hashlib
import json
from pathlib import Path
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'tools'))
import publication
import validate

RECORD = '.github/toolkit-render.json'
REVIEWED = ['publication.json', RECORD]


class PublicationTests(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name)
        self.delivered = set()

    def write(self, name, text):
        path = self.root / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text)
        return path

    def tree(self, reviewed=REVIEWED):
        """A tree whose reviewed inventory names `reviewed`."""
        self.write('publication.json', json.dumps({'format': 1, 'files': sorted(reviewed)}))

    def render(self, rendered):
        """A render that delivers `rendered`, retiring what it delivered before."""
        for name in self.delivered - set(rendered):
            (self.root / name).unlink()
        record = {}
        for name, text in rendered.items():
            record[name] = hashlib.sha256(text.encode()).hexdigest()
            self.write(name, text)
        self.write(RECORD, json.dumps({'schema': 1, 'revision': 'a' * 40, 'files': record}))
        self.delivered = set(rendered)

    def actual(self):
        return {str(path.relative_to(self.root)) for path in self.root.rglob('*') if path.is_file()}

    def problems(self):
        return validate.publication_problems(self.root, self.actual())[0]

    def test_a_render_that_adds_renames_or_removes_a_file_needs_no_inventory_edit(self):
        self.tree()
        for rendered in (
            {'scripts/release.py': 'first', 'scripts/prepare_version.py': 'second'},
            {'scripts/release.py': 'first', 'scripts/prepare_version.py': 'second',
             'scripts/version_plan.py': 'added'},
            {'scripts/release.py': 'first', 'scripts/version_plan.py': 'renamed'},
            {'scripts/version_plan.py': 'renamed'},
        ):
            with self.subTest(delivered=sorted(rendered)):
                self.render(rendered)
                self.assertEqual(self.problems(), [])
        self.assertEqual(publication.published(self.root),
                         sorted(REVIEWED + ['scripts/version_plan.py']))

    def test_a_locally_edited_rendered_file_is_refused_by_name(self):
        self.tree()
        self.render({'scripts/release.py': 'as rendered'})
        (self.root / 'scripts/release.py').write_text('as edited')
        problems = self.problems()
        self.assertEqual(len(problems), 1)
        self.assertIn('scripts/release.py', problems[0])
        self.assertIn('never edited', problems[0])

    def test_a_hand_added_file_still_needs_approval(self):
        self.tree()
        self.render({'scripts/release.py': 'as rendered'})
        (self.root / 'docs').mkdir()
        (self.root / 'docs/notes.md').write_text('unreviewed')
        problems = self.problems()
        self.assertEqual(len(problems), 1)
        self.assertIn('docs/notes.md', problems[0])
        self.assertIn('review', problems[0])

    def test_the_inventory_cannot_approve_a_file_the_render_delivers(self):
        self.tree(REVIEWED + ['scripts/release.py'])
        self.render({'scripts/release.py': 'as rendered'})
        problems = self.problems()
        self.assertEqual(len(problems), 1)
        self.assertIn('scripts/release.py', problems[0])
        self.assertIn('publication.json', problems[0])

    def test_a_record_naming_a_path_the_tree_does_not_carry_is_refused(self):
        self.tree()
        self.render({'scripts/release.py': 'as rendered'})
        (self.root / 'scripts/release.py').unlink()
        problems = self.problems()
        self.assertEqual(len(problems), 1)
        self.assertIn('scripts/release.py', problems[0])
        self.assertIn('does not carry', problems[0])

    def test_a_record_path_that_leaves_the_tree_is_refused(self):
        self.tree(REVIEWED + ['scripts/linked.py'])
        outside = Path(self.root.parent) / 'outside-published.py'
        outside.write_text('elsewhere')
        self.addCleanup(outside.unlink)
        (self.root / 'scripts').mkdir(exist_ok=True)
        (self.root / 'scripts/linked.py').symlink_to(outside)
        self.render({'scripts/release.py': 'as rendered'})
        record = json.loads((self.root / RECORD).read_text())
        record['files']['scripts/linked.py'] = hashlib.sha256(b'elsewhere').hexdigest()
        (self.root / RECORD).write_text(json.dumps(record))
        with self.assertRaisesRegex(ValueError, 'outside the tree'):
            publication.record(self.root)
        with self.assertRaisesRegex(ValueError, 'outside the tree'):
            publication.published(self.root)

    def test_a_broken_record_is_refused_instead_of_read_as_no_record(self):
        self.tree()
        self.render({'scripts/release.py': 'as rendered'})
        record = self.root / RECORD
        for broken in (
            {'schema': 2, 'revision': 'a' * 40, 'files': {'a': 'b' * 64}},
            {'schema': 1, 'revision': 'ef16a77c', 'files': {'a': 'b' * 64}},
            {'schema': 1, 'revision': 'a' * 40, 'files': {'a': 'not-a-digest'}},
            {'schema': 1, 'revision': 'a' * 40, 'files': {}},
            {'schema': 1, 'revision': 'a' * 40, 'files': {'../outside': 'b' * 64}},
        ):
            with self.subTest(record=broken):
                record.write_text(json.dumps(broken))
                with self.assertRaisesRegex(ValueError, 'toolkit-render.json'):
                    publication.published(self.root)


if __name__ == '__main__':
    unittest.main()
