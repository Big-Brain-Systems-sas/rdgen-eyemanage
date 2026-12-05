import base64
import json
import os
import tempfile
from unittest import mock

import pyzipper
from django.conf import settings
from django.test import RequestFactory, SimpleTestCase, TestCase, override_settings

from .api_views import validate_generate_params
from .advanced_keys import ADVANCED_KEYS
from .forms import GenerateForm
from nacl.exceptions import BadSignatureError
from nacl.signing import SigningKey

from .views import get_full_url, _norm_hex_color, _sign_custom_config


def _use_fresh_config_key(test):
    """EyeManage: per-test ed25519 key in a temp file, wired via settings.
    Call after chdir to the temp dir. Returns the SigningKey."""
    key = SigningKey.generate()
    path = os.path.abspath('config-signing.key')
    with open(path, 'w') as f:
        f.write(base64.b64encode(bytes(key)).decode())
    override = override_settings(CONFIG_SIGNING_KEY_FILE=path)
    override.enable()
    test.addCleanup(override.disable)
    return key


def _open_custom(encoded, verify_key):
    """Same semantics as RustDesk read_custom_client(): base64 standard decode,
    then combined-mode verify (signature || message)."""
    return json.loads(verify_key.verify(base64.b64decode(encoded)))


class ThemeColorValidationTests(SimpleTestCase):
    base = {
        'platform': 'windows',
        'version': '1.5.3',
        'exename': 'client',
        'direction': 'both',
        'installation': 'installationY',
        'settings': 'settingsY',
        'theme': 'system',
        'themeDorO': 'default',
        'passApproveMode': 'password-click',
        'permissionsType': 'custom',
    }

    def _form(self, **overrides):
        data = dict(self.base)
        data.update(overrides)
        return GenerateForm(data)

    def test_theme_colors_accept_hash_or_bare_hex(self):
        form = self._form(themeColor='ff8800', themeSurfaceLight='#FFF6E9')
        self.assertTrue(form.is_valid(), form.errors)
        self.assertEqual(form.cleaned_data['themeColor'], '#FF8800')
        self.assertEqual(form.cleaned_data['themeSurfaceLight'], '#FFF6E9')

    def test_blank_theme_color_means_stock(self):
        form = self._form(themeColor='', themeSurfaceDark='   ')
        self.assertTrue(form.is_valid(), form.errors)
        self.assertEqual(form.cleaned_data['themeColor'], '')
        self.assertEqual(form.cleaned_data['themeSurfaceDark'], '')

    def test_bad_theme_color_is_rejected(self):
        for value in ('red', '#ff880', '#gg8800', '#ff8800ff'):
            with self.subTest(value=value):
                form = self._form(themeColor=value)
                self.assertFalse(form.is_valid())
                self.assertIn('themeColor', form.errors)

    def test_api_normalizes_theme_colors(self):
        data = dict(self.base)
        data.update({
            'themeColor': 'ff8800',
            'themeSurfaceLight': '#FFF6E9',
            'themeSurfaceDark': '',
            'themeMeColor': '#00AA66',
        })
        cleaned, errors = validate_generate_params(data)
        self.assertEqual(errors, {})
        self.assertEqual(cleaned['themeColor'], '#FF8800')
        self.assertEqual(cleaned['themeSurfaceLight'], '#FFF6E9')
        self.assertEqual(cleaned['themeSurfaceDark'], '')
        self.assertEqual(cleaned['themeMeColor'], '#00AA66')

    def test_api_rejects_bad_theme_color(self):
        data = dict(self.base)
        data['themeMeColor'] = 'green'
        _, errors = validate_generate_params(data)
        self.assertIn('themeMeColor', errors)

    def test_norm_hex_color(self):
        self.assertEqual(_norm_hex_color('ff8800'), '#FF8800')
        self.assertEqual(_norm_hex_color('#ff8800'), '#FF8800')
        self.assertEqual(_norm_hex_color(''), '')
        self.assertEqual(_norm_hex_color('nope'), '')

    def test_verification_method_defaults_to_both(self):
        form = self._form()
        self.assertTrue(form.is_valid(), form.errors)
        self.assertEqual(form.cleaned_data['verificationMethod'], 'use-both-passwords')

    def test_verification_method_accepts_one_time(self):
        form = self._form(verificationMethod='use-temporary-password')
        self.assertTrue(form.is_valid(), form.errors)
        self.assertEqual(
            form.cleaned_data['verificationMethod'], 'use-temporary-password')

    def test_api_verification_method_defaults_to_both(self):
        cleaned, errors = validate_generate_params(dict(self.base))
        self.assertEqual(errors, {})
        self.assertEqual(cleaned['verificationMethod'], 'use-both-passwords')


class GetFullUrlTests(SimpleTestCase):
    def setUp(self):
        self.request = RequestFactory().get('/', HTTP_HOST='127.0.0.1:8000')

    @override_settings(GENURL='', PROTOCOL='https')
    def test_uses_request_host_without_genurl(self):
        self.assertEqual(get_full_url(self.request), 'https://127.0.0.1:8000')

    @override_settings(GENURL='https://rdgen.example.com:4433/', PROTOCOL='https')
    def test_uses_genurl(self):
        self.assertEqual(get_full_url(self.request), 'https://rdgen.example.com:4433')

    @override_settings(GENURL='rdgen.example.com:8000', PROTOCOL='http')
    def test_adds_protocol_to_genurl_without_one(self):
        self.assertEqual(get_full_url(self.request), 'http://rdgen.example.com:8000')


@override_settings(GENURL='https://rdgen.example.com', PROTOCOL='https')
class GeneratorViewTests(TestCase):
    def setUp(self):
        cwd = os.getcwd()
        tmp = tempfile.TemporaryDirectory()
        os.chdir(tmp.name)
        self.addCleanup(tmp.cleanup)
        self.addCleanup(os.chdir, cwd)
        self.key = _use_fresh_config_key(self)

    def test_workflow_downloads_zip_from_genurl(self):
        github = mock.Mock(status_code=200)
        github.json.return_value = {'workflow_run_id': 1, 'html_url': ''}
        with mock.patch('rdgenerator.views.requests.post', return_value=github) as post:
            self.client.post('/generator', {
                'platform': 'windows',
                'version': '1.5.3',
                'exename': 'client',
                'direction': 'both',
                'installation': 'installationY',
                'settings': 'settingsY',
                'theme': 'system',
                'themeDorO': 'default',
                'passApproveMode': 'password-click',
                'permissionsType': 'custom',
            }, HTTP_HOST='127.0.0.1')

        post.assert_called_once()
        zip_url = json.loads(post.call_args.kwargs['json']['inputs']['zip_url'])
        self.assertEqual(zip_url['url'], 'https://rdgen.example.com')

        # The generated custom_.txt must hide RustDesk's "Powered by" link
        # through the built-in option, not by rewriting the translation.
        zip_path = os.path.join('temp_zips', zip_url['file'])
        with pyzipper.AESZipFile(zip_path) as zf:
            zf.setpassword(settings.ZIP_PASSWORD.encode())
            secrets = json.loads(zf.read('secrets.json'))
        custom = _open_custom(secrets['custom'], self.key.verify_key)
        self.assertEqual(custom['override-settings']['hide-powered-by-me'], 'Y')
        self.assertEqual(
            custom['default-settings']['verification-method'],
            'use-both-passwords')


class AdvancedKeysCatalogTests(SimpleTestCase):
    def test_catalog_entries_are_complete_and_unique(self):
        keys = [item['key'] for item in ADVANCED_KEYS]
        self.assertEqual(len(keys), len(set(keys)), 'duplicate advanced settings key')
        for item in ADVANCED_KEYS:
            for field in ('group', 'key', 'values', 'default', 'sample', 'hint'):
                self.assertIn(field, item, f'{item.get("key", "?")} is missing {field}')
            self.assertNotIn('=', item['key'], 'key must be a bare option name')

    def test_owned_sections_match_the_form(self):
        sections = {'General', 'Security', 'Permissions', 'Visual', 'Other'}
        for item in ADVANCED_KEYS:
            if item.get('owned'):
                self.assertIn(item['owned'], sections, item['key'])


@override_settings(GENURL='https://rdgen.example.com', PROTOCOL='https')
class RunnerEndpointTests(TestCase):
    """EyeManage: the public runner endpoints only serve a running build, and
    save_custom_client needs the per-build token from the encrypted zip."""

    def setUp(self):
        cwd = os.getcwd()
        tmp = tempfile.TemporaryDirectory()
        os.chdir(tmp.name)
        self.addCleanup(tmp.cleanup)
        self.addCleanup(os.chdir, cwd)
        self.key = _use_fresh_config_key(self)
        github = mock.Mock(status_code=200)
        github.json.return_value = {'workflow_run_id': 42, 'html_url': ''}
        with mock.patch('rdgenerator.views.requests.post', return_value=github) as post:
            self.client.post('/generator', {
                'platform': 'windows', 'version': '1.5.3', 'exename': 'client',
                'direction': 'incoming', 'installation': 'installationY',
                'settings': 'settingsY', 'theme': 'system', 'themeDorO': 'default',
                'passApproveMode': 'password', 'permissionsType': 'custom',
            }, HTTP_HOST='127.0.0.1')
        self.zip_file = json.loads(post.call_args.kwargs['json']['inputs']['zip_url'])['file']
        with pyzipper.AESZipFile(os.path.join('temp_zips', self.zip_file)) as zf:
            zf.setpassword(settings.ZIP_PASSWORD.encode())
            data = json.loads(zf.read('secrets.json'))
        self.uuid = data['uuid']
        self.token = data['token']

    def _upload(self, token=None, name='client.exe'):
        from django.core.files.uploadedfile import SimpleUploadedFile
        extra = {'HTTP_AUTHORIZATION': f'Bearer {token}'} if token is not None else {}
        return self.client.post('/save_custom_client', {
            'uuid': self.uuid, 'file': SimpleUploadedFile(name, b'MZ'),
        }, **extra)

    def test_one_run_row_with_token_hash_and_zip(self):
        from .models import GithubRun
        runs = GithubRun.objects.filter(uuid=self.uuid)
        self.assertEqual(runs.count(), 1)
        self.assertEqual(runs[0].status, 'in_progress')
        self.assertEqual(runs[0].github_run_id, 42)
        self.assertEqual(runs[0].zip_file, self.zip_file)
        self.assertNotEqual(runs[0].token_hash, self.token)

    def test_get_zip_only_for_running_build(self):
        self.assertEqual(self.client.get('/get_zip', {'filename': self.zip_file}).status_code, 200)
        self.assertEqual(self.client.get('/get_zip', {'filename': 'secrets_x.zip'}).status_code, 403)
        from .models import GithubRun
        GithubRun.objects.filter(uuid=self.uuid).update(status='success')
        self.assertEqual(self.client.get('/get_zip', {'filename': self.zip_file}).status_code, 403)

    def test_upload_needs_valid_token(self):
        self.assertEqual(self._upload().status_code, 403)
        self.assertEqual(self._upload('wrong').status_code, 403)
        self.assertEqual(self._upload(self.token).status_code, 200)
        self.assertTrue(os.path.isfile(os.path.join('exe', self.uuid, 'client.exe')))

    def test_upload_refused_after_build_finished(self):
        from .models import GithubRun
        GithubRun.objects.filter(uuid=self.uuid).update(status='failure')
        self.assertEqual(self._upload(self.token).status_code, 403)

    def test_cleanzip_removes_exactly_the_recorded_zip(self):
        other = os.path.join('temp_zips', f'secrets_{self.uuid}_other.zip')
        open(other, 'wb').close()
        bad = self.client.post('/cleanzip', data=json.dumps({'uuid': self.uuid[:8]}),
                               content_type='application/json')
        self.assertEqual(bad.status_code, 400)
        self.assertTrue(os.path.isfile(other))
        ok = self.client.post('/cleanzip', data=json.dumps({'uuid': self.uuid}),
                              content_type='application/json')
        self.assertEqual(ok.status_code, 200)
        self.assertFalse(os.path.isfile(os.path.join('temp_zips', self.zip_file)))
        self.assertTrue(os.path.isfile(other))


class ConfigSigningTests(SimpleTestCase):
    """EyeManage: custom_.txt is signed so the client (with CONFIG_PUBKEY) only
    accepts a config produced by our rdgen."""

    def test_signed_config_verifies_and_tampering_fails(self):
        key = SigningKey.generate()
        config = json.dumps({'conn-type': 'incoming', 'app-name': 'EyeManageSupport'}).encode('ascii')
        encoded = _sign_custom_config(config, key)
        self.assertEqual(_open_custom(encoded, key.verify_key)['conn-type'], 'incoming')

        signed = bytearray(base64.b64decode(encoded))
        self.assertEqual(len(signed), 64 + len(config))      # combined mode: sig || msg
        signed[-5] ^= 0x01                                   # change one byte of the JSON
        with self.assertRaises(BadSignatureError):
            key.verify_key.verify(bytes(signed))

    def test_other_key_is_rejected(self):
        encoded = _sign_custom_config(b'{"conn-type": "outgoing"}', SigningKey.generate())
        with self.assertRaises(BadSignatureError):
            _open_custom(encoded, SigningKey.generate().verify_key)


@override_settings(GENURL='https://rdgen.example.com', PROTOCOL='https')
class MissingConfigKeyTests(TestCase):
    def setUp(self):
        cwd = os.getcwd()
        tmp = tempfile.TemporaryDirectory()
        os.chdir(tmp.name)
        self.addCleanup(tmp.cleanup)
        self.addCleanup(os.chdir, cwd)

    def _generate(self):
        with mock.patch('rdgenerator.views.requests.post') as post:
            response = self.client.post('/generator', {
                'platform': 'windows', 'version': '1.5.3', 'exename': 'client',
                'direction': 'incoming', 'installation': 'installationY',
                'settings': 'settingsY', 'theme': 'system', 'themeDorO': 'default',
                'passApproveMode': 'password', 'permissionsType': 'custom',
            }, HTTP_HOST='127.0.0.1')
        return response, post

    @override_settings(CONFIG_SIGNING_KEY_FILE='')
    def test_no_key_refuses_build(self):
        response, post = self._generate()
        self.assertEqual(response.status_code, 500)
        self.assertIn('Config signing key', response.json()['error'])
        post.assert_not_called()
        self.assertFalse(os.path.isdir('temp_zips'))

    def test_bad_key_file_refuses_build(self):
        with open('bad.key', 'w') as f:
            f.write('not-a-key')
        with override_settings(CONFIG_SIGNING_KEY_FILE=os.path.abspath('bad.key')):
            response, post = self._generate()
        self.assertEqual(response.status_code, 500)
        post.assert_not_called()
