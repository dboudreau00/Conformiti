"""0.9.5ol audit, installers and entrypoint: a kept database is never taken for a first install, and the demo switch
reads its value as every other switch does."""
import shlex
import subprocess
import tempfile
from pathlib import Path
from unittest import skipUnless

from django.test import SimpleTestCase

from config.tests_installers import INSTALL_PS1, INSTALL_SH, ROOT, _block, _posix_bash

ENTRYPOINT = (ROOT / "backend" / "entrypoint.sh").read_text(encoding="utf-8")

# docker, as far as docker_fresh asks it: containers, the resolved compose file, and the project's database volume.
DOCKER_STUB = r'''
docker() {
  case "$1 $2" in
    "compose ps") printf '%s' "$CONTAINERS" ;;
    "compose config") [ -n "$CONFIG" ] || return 1; printf '%s\n' "$CONFIG" ;;
    "volume ls")
      case "$*" in
        *"label=com.docker.compose.project=acme"*"label=com.docker.compose.volume=pgdata"*) printf '%s' "$VOLUMES" ;;
      esac ;;
  esac
}
'''
CONFIG = 'name: acme\nservices:\n  db:\n    container_name: x\n    labels:\n      name: not-this-one\n'


@skipUnless(_posix_bash(), "needs bash")
class FirstInstallTests(SimpleTestCase):
    """The demo question is for a first install only. `docker compose down` keeps the database, and a stack started
    with plain `docker compose up` never had a .env, so neither a missing .env nor an empty container list shows one."""

    block = _block(INSTALL_SH, "docker_fresh() {", "\n}\n")

    def fresh(self, *, containers="", volumes="", config=CONFIG, env_file=False):
        script = ("set -euo pipefail\n" + DOCKER_STUB + self.block +
                  f"CONTAINERS={shlex.quote(containers)}; VOLUMES={shlex.quote(volumes)}; CONFIG={shlex.quote(config)}\n"
                  'if docker_fresh; then echo "FRESH=yes"; else echo "FRESH="; fi\n')
        with tempfile.TemporaryDirectory() as where:
            if env_file:
                (Path(where) / ".env").write_text("X=1\n", encoding="utf-8")
            done = subprocess.run([_posix_bash(), "-c", script], cwd=where, capture_output=True, text=True, timeout=30)
        self.assertEqual(done.returncode, 0, done.stderr)
        return done.stdout.strip()

    def test_nothing_of_the_project_exists_so_it_is_a_first_install(self):
        self.assertEqual(self.fresh(), "FRESH=yes")

    def test_a_kept_database_volume_is_not_a_first_install(self):
        self.assertEqual(self.fresh(volumes="acme_pgdata\n"), "FRESH=")

    def test_nor_is_a_kept_container_or_a_kept_env_file(self):
        self.assertEqual(self.fresh(containers="3f9a\n"), "FRESH=")
        self.assertEqual(self.fresh(env_file=True), "FRESH=")

    def test_when_the_project_cannot_be_named_it_does_not_guess(self):
        self.assertEqual(self.fresh(config=""), "FRESH=")
        self.assertEqual(self.fresh(config="services: {}\n"), "FRESH=")

    def test_a_quoted_name_with_a_carriage_return_is_read(self):
        self.assertEqual(self.fresh(config='name: "acme"\r\nservices: {}\r\n', volumes="acme_pgdata\r\n"), "FRESH=")

    def test_the_docker_install_asks_through_it(self):
        self.assertIn('if docker_fresh; then FRESH="yes"; fi', INSTALL_SH)
        self.assertNotIn('[ ! -f .env ] && [ -z "$(docker compose ps -aq', INSTALL_SH)


class FirstInstallOnWindowsTests(SimpleTestCase):
    def test_install_ps1_looks_for_the_database_volume_too(self):
        block = _block(INSTALL_PS1, "function Test-DockerFresh {", "\n}\n")
        self.assertIn("docker compose ps -aq", block)
        self.assertIn("label=com.docker.compose.volume=pgdata", block)
        self.assertIn("Request-DemoChoice (Test-DockerFresh)", INSTALL_PS1)
        self.assertNotIn("Request-DemoChoice ((-not (Test-Path", INSTALL_PS1)


@skipUnless(_posix_bash(), "needs bash")
class DemoSwitchSpellingTests(SimpleTestCase):
    """SEED_DEMO_DATA is read as the scanner switch beside it and the settings are: case does not matter."""

    block = _block(ENTRYPOINT, 'case "${SEED_DEMO_DATA:-false}" in', "esac\n")

    def seeds(self, value):
        script = ("set -euo pipefail\nlog() { :; }\npython() { echo SEEDED; }\n"
                  + (f"export SEED_DEMO_DATA={shlex.quote(value)}\n" if value is not None else "")
                  + self.block)
        done = subprocess.run([_posix_bash(), "-c", script], capture_output=True, text=True, timeout=30)
        self.assertEqual(done.returncode, 0, done.stderr)
        return "SEEDED" in done.stdout

    def test_every_spelling_of_on_seeds(self):
        for value in ("1", "true", "True", "TRUE", "yes", "Yes", "YES", "on", "On", "ON"):
            with self.subTest(value=value):
                self.assertTrue(self.seeds(value))

    def test_everything_else_does_not(self):
        for value in (None, "", "false", "False", "0", "no", "off", "maybe"):
            with self.subTest(value=value):
                self.assertFalse(self.seeds(value))
