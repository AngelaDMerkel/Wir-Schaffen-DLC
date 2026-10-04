import hashlib
import io
from pathlib import Path
import tempfile
import unittest
from unittest import mock

import civ5_gamecore as core


class Response(io.BytesIO):
    url = 'https://release-assets.githubusercontent.com/native.zip'


class NativeReleaseTests(unittest.TestCase):
    def release(self, tag='macos-v35.2003-abcdef12', published='2026-10-04T12:00:00Z', **changes):
        release = {
            'id': 1, 'tag_name': tag, 'published_at': published, 'draft': False, 'prerelease': True,
            'assets': [{'name': 'Lekmod-native.zip', 'size': 7, 'state': 'uploaded',
                        'digest': 'sha256:' + hashlib.sha256(b'package').hexdigest(),
                        'browser_download_url': 'https://github.com/AngelaDMerkel/Lekmod/releases/download/' + tag + '/Lekmod-native.zip'}],
        }
        release.update(changes)
        return release

    def resolve(self, releases):
        with mock.patch.object(core, 'github_json', side_effect=[releases, {'sha': 'a' * 40}]):
            return core.resolve_release('lekmod')

    def test_latest_native_preview_is_selected_instead_of_windows_or_drafts(self):
        release = self.resolve([
            self.release('macos-old', '2026-09-01T12:00:00Z'),
            self.release('v99.0', '2026-10-05T12:00:00Z'),
            self.release(),
            self.release('macos-draft', '2026-10-06T12:00:00Z', draft=True),
        ])
        self.assertEqual(release['tag'], 'macos-v35.2003-abcdef12')
        self.assertEqual(release['source_commit'], 'a' * 40)
        self.assertTrue(release['prerelease'])

    def test_missing_native_releases_do_not_fall_back_to_windows_packages(self):
        with self.assertRaisesRegex(core.GameCoreError, 'no native lekmod release'):
            self.resolve([self.release('v35.2003')])

    def test_missing_github_digest_is_rejected(self):
        release = self.release()
        release['assets'][0]['digest'] = None
        with self.assertRaisesRegex(core.GameCoreError, 'SHA-256 digest'):
            self.resolve([release])

    def test_latest_incomplete_release_is_not_silently_replaced_by_an_older_one(self):
        with self.assertRaisesRegex(core.GameCoreError, 'missing its unique'):
            self.resolve([self.release('macos-old', '2026-09-01T12:00:00Z'), self.release(assets=[])])

    def test_asset_redirect_url_cannot_select_another_publisher(self):
        release = self.release()
        release['assets'][0]['browser_download_url'] = 'https://github.com/other/repo/releases/download/tag/Lekmod-native.zip'
        with self.assertRaisesRegex(core.GameCoreError, 'trusted repository'):
            self.resolve([release])

    def test_source_and_product_must_match_the_published_release(self):
        manifest = {'product': 'lekmod', 'source': {'commit': 'a' * 40, 'dirty': False}}
        release = {'source_commit': 'a' * 40}
        core.verify_release_identity(manifest, 'lekmod', release)
        for changed in [dict(manifest, product='vox-populi'),
                        dict(manifest, source={'commit': 'b' * 40, 'dirty': False}),
                        dict(manifest, source={'commit': 'a' * 40, 'dirty': True})]:
            with self.assertRaises(core.GameCoreError):
                core.verify_release_identity(changed, 'lekmod', release)

    def test_download_hash_and_size_are_checked_and_progress_is_reported(self):
        release = self.resolve([self.release()])
        with tempfile.TemporaryDirectory() as directory:
            destination = Path(directory) / 'native.zip'
            progress = []
            with mock.patch.object(core, 'urlopen', return_value=Response(b'package')):
                result, digest = core.download_release('lekmod', destination, release, lambda a, b: progress.append((a, b)))
            self.assertEqual(result.read_bytes(), b'package')
            self.assertEqual(digest, hashlib.sha256(b'package').hexdigest())
            self.assertEqual(progress, [(0, 7), (7, 7)])

    def test_failed_download_is_removed_and_existing_files_are_preserved(self):
        release = self.resolve([self.release()])
        with tempfile.TemporaryDirectory() as directory:
            destination = Path(directory) / 'native.zip'
            for data in (b'short', b'wrong!!', b'oversized data'):
                with mock.patch.object(core, 'urlopen', return_value=Response(data)):
                    with self.assertRaises(core.GameCoreError):
                        core.download_release('lekmod', destination, release)
                self.assertFalse(destination.exists())
            destination.write_bytes(b'keep existing file')
            with mock.patch.object(core, 'urlopen', return_value=Response(b'package')):
                with self.assertRaises(FileExistsError):
                    core.download_release('lekmod', destination, release)
            self.assertEqual(destination.read_bytes(), b'keep existing file')

    def test_download_rejects_redirects_outside_github(self):
        release = self.resolve([self.release()])
        with tempfile.TemporaryDirectory() as directory:
            destination = Path(directory) / 'native.zip'
            response = Response(b'package')
            response.url = 'https://example.invalid/package.zip'
            with mock.patch.object(core, 'urlopen', return_value=response):
                with self.assertRaisesRegex(core.GameCoreError, 'outside GitHub'):
                    core.download_release('lekmod', destination, release)
            self.assertFalse(destination.exists())


if __name__ == '__main__':
    unittest.main()
