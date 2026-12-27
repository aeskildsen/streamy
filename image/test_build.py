"""Tests for the pure functions of build.py: .env parsing, validation and the pi-gen config.

The container build itself is not tested here. A real build tests it.
Run from the repository root: python3 -m unittest discover -s image
"""

import shutil
import subprocess
import unittest

import build

VALID_ENV = {
    "STREAMY_HOSTNAME": "streamy",
    "STREAMY_USER": "streamy",
    "STREAMY_PASSWORD": "a good password",
    "STREAMY_SSH_PUBKEY": "ssh-ed25519 AAAAC3Nza me@example",
    "WIFI_COUNTRY": "DK",
    "WIFI_SSID": "home",
    "WIFI_PASSWORD": "wifi-password",
    "LOCALE": "en_DK.UTF-8",
    "KEYMAP": "dk",
    "KEYBOARD_LAYOUT": "Danish",
    "TIMEZONE": "Europe/Copenhagen",
}

# Values that break naive quoting: shell syntax, both quote types, comment and list characters.
HOSTILE_VALUES = {
    "STREAMY_PASSWORD": "it's $(reboot) `id` $HOME \"q\" ;#x \\n",
    "WIFI_SSID": 'My Net; "café"',
    "WIFI_PASSWORD": "p@ss word$1;x'\"",
    "KEYBOARD_LAYOUT": "English (UK)",
}


def env_with(**changes):
    env = dict(VALID_ENV)
    env.update(changes)
    return env


class ParseEnvTest(unittest.TestCase):
    def test_reads_plain_and_quoted_values(self):
        env = build.parse_env("A=plain\nB='single quoted'\nC=\"double quoted\"\nD=\n")
        self.assertEqual(env, {"A": "plain", "B": "single quoted", "C": "double quoted", "D": ""})

    def test_keeps_shell_syntax_in_single_quotes_as_text(self):
        env = build.parse_env("P='$(reboot) `id` $HOME ;#x'\n")
        self.assertEqual(env["P"], "$(reboot) `id` $HOME ;#x")

    def test_skips_comment_and_blank_lines(self):
        env = build.parse_env("# comment\n\n   # indented comment\nA=1\n")
        self.assertEqual(env, {"A": "1"})

    def test_rejects_bad_lines(self):
        cases = {
            "unquoted value with spaces": "A=two words",
            "no equals sign": "JUSTAKEY",
            "lower-case key": "key=value",
            "quote not closed": "A='open",
        }
        for name, text in cases.items():
            with self.subTest(name), self.assertRaises(build.BuildError):
                build.parse_env(text)

    def test_reads_the_example_file(self):
        env = build.parse_env((build.REPO_DIR / ".env.example").read_text())
        self.assertEqual(set(env), set(build.REQUIRED))


class ValidateTest(unittest.TestCase):
    def test_accepts_a_valid_env(self):
        build.validate(VALID_ENV)

    def test_accepts_wifi_password_length_limits(self):
        build.validate(env_with(WIFI_PASSWORD="x" * 8))
        build.validate(env_with(WIFI_PASSWORD="x" * 63))

    def test_rejects_secrets_left_at_the_example_value(self):
        example = build.parse_env((build.REPO_DIR / ".env.example").read_text())
        for key in ("STREAMY_PASSWORD", "STREAMY_SSH_PUBKEY", "WIFI_SSID", "WIFI_PASSWORD"):
            with self.subTest(key), self.assertRaises(build.BuildError):
                build.validate(env_with(**{key: example[key]}))

    def test_rejects_bad_values(self):
        missing = dict(VALID_ENV)
        del missing["WIFI_SSID"]
        cases = {
            "missing key": missing,
            "empty value": env_with(TIMEZONE=""),
            "example password": env_with(STREAMY_PASSWORD="change-me"),
            "bad user name": env_with(STREAMY_USER="Bad User"),
            "bad host name": env_with(STREAMY_HOSTNAME="-streamy"),
            "wifi password too short": env_with(WIFI_PASSWORD="x" * 7),
            "wifi password too long": env_with(WIFI_PASSWORD="x" * 64),
            "not an ssh key": env_with(STREAMY_SSH_PUBKEY="AAAAC3Nza me@example"),
        }
        for name, env in cases.items():
            with self.subTest(name), self.assertRaises(build.BuildError):
                build.validate(env)


@unittest.skipUnless(shutil.which("bash"), "needs bash, which pi-gen uses to read the config")
class PiGenConfigTest(unittest.TestCase):
    def source_config(self, env, script):
        """Source the config in bash, as pi-gen does, and run script after it."""
        result = subprocess.run(
            ["bash", "-c", f"source /dev/stdin\n{script}"],
            input=build.pi_gen_config(env), capture_output=True, text=True, check=True,
        )
        return result.stdout.split("\0")[:-1]

    def test_bash_reads_back_the_exact_values(self):
        env = env_with(**HOSTILE_VALUES)
        names = ["FIRST_USER_PASS", "WIFI_SSID", "WIFI_PASSWORD", "KEYBOARD_LAYOUT",
                 "TARGET_HOSTNAME", "PUBKEY_SSH_FIRST_USER"]
        script = "".join(f'printf "%s\\0" "${name}"\n' for name in names)
        self.assertEqual(
            self.source_config(env, script),
            [env["STREAMY_PASSWORD"], env["WIFI_SSID"], env["WIFI_PASSWORD"],
             env["KEYBOARD_LAYOUT"], env["STREAMY_HOSTNAME"], env["STREAMY_SSH_PUBKEY"]],
        )

    def test_exports_wifi_settings_to_stage_scripts(self):
        env = env_with(**HOSTILE_VALUES)
        script = """bash -c 'printf "%s\\0" "$WIFI_SSID" "$WIFI_PASSWORD"'"""
        self.assertEqual(self.source_config(env, script), [env["WIFI_SSID"], env["WIFI_PASSWORD"]])

    def test_sets_fixed_build_settings(self):
        fixed = {
            "STAGE_LIST": "stage0 stage1 stage2 stage-streamy",
            "ENABLE_CLOUD_INIT": "0",
            "DISABLE_FIRST_BOOT_USER_RENAME": "1",
            "ENABLE_SSH": "1",
            "PUBKEY_ONLY_SSH": "1",
            "CLEAN": "1",
        }
        script = "".join(f'printf "%s\\0" "${name}"\n' for name in fixed)
        self.assertEqual(self.source_config(VALID_ENV, script), list(fixed.values()))


if __name__ == "__main__":
    unittest.main()
