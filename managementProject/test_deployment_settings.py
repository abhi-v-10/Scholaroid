"""Deployment configuration regressions; no database or external services needed."""

import os
import runpy
from pathlib import Path
from unittest.mock import patch

from decouple import Config, RepositoryEmpty
from django.core.exceptions import DisallowedHost
from django.test import RequestFactory, SimpleTestCase, override_settings


class DeploymentHostTests(SimpleTestCase):
    def load_settings(self, **environment):
        # Bypass local .env files and credentials for every configuration scenario.
        with patch.dict(os.environ, environment, clear=True):
            with patch("decouple.config", Config(RepositoryEmpty())):
                return runpy.run_path(str(Path(__file__).with_name("settings.py")))

    def assert_host_allowed(self, configuration, hostname):
        with override_settings(ALLOWED_HOSTS=configuration["ALLOWED_HOSTS"]):
            request = RequestFactory().get("/", HTTP_HOST=hostname)
            self.assertEqual(request.get_host(), hostname)

    def test_production_domain_works_without_platform_variables(self):
        configuration = self.load_settings()
        for hostname in ("scholaroid-drab.vercel.app", "localhost", "127.0.0.1"):
            self.assert_host_allowed(configuration, hostname)
        self.assertIn(
            "https://scholaroid-drab.vercel.app",
            configuration["CSRF_TRUSTED_ORIGINS"],
        )

    def test_platform_domains_extend_explicit_configuration(self):
        domains = {
            "RENDER_EXTERNAL_HOSTNAME": "school.onrender.com",
            "VERCEL_PROJECT_PRODUCTION_URL": "school.example.com",
            "VERCEL_URL": "school-unique.vercel.app",
            "VERCEL_BRANCH_URL": "school-git-main.vercel.app",
        }
        configuration = self.load_settings(
            ALLOWED_HOSTS=" localhost, school.example.com, ",
            CSRF_TRUSTED_ORIGINS=" https://school.example.com, ",
            **domains,
        )
        for hostname in domains.values():
            self.assert_host_allowed(configuration, hostname)
            self.assertIn(f"https://{hostname}", configuration["CSRF_TRUSTED_ORIGINS"])
        for name in ("ALLOWED_HOSTS", "CSRF_TRUSTED_ORIGINS"):
            self.assertEqual(len(configuration[name]), len(set(configuration[name])))

    def test_all_vercel_deployments_work_without_platform_variables(self):
        configuration = self.load_settings(ALLOWED_HOSTS="localhost")
        for hostname in ("scholaroid-lms.vercel.app", "another-project.vercel.app",
                         "school-git-feature-team.vercel.app"):
            with self.subTest(hostname=hostname):
                self.assert_host_allowed(configuration, hostname)
        self.assertNotIn("https://*.vercel.app", configuration["CSRF_TRUSTED_ORIGINS"])

    def test_non_vercel_hosts_are_rejected(self):
        configuration = self.load_settings()
        with override_settings(ALLOWED_HOSTS=configuration["ALLOWED_HOSTS"]):
            for hostname in ("attacker.example", "fakevercel.app",
                             "scholaroid-drab.vercel.app.attacker.example"):
                with self.subTest(hostname=hostname), self.assertRaises(DisallowedHost):
                    RequestFactory().get("/", HTTP_HOST=hostname).get_host()
