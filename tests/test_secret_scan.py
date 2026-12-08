"""Secret scan with a positive control (Phase 9, docs/phase9_design.md §2 test 9, stop S4).

The positive controls must find planted fakes before the real repository's zero is trusted
(rule H7). Planted values are generated here, never real secrets.
"""

import secrets

from tests.conftest import PROJECT_ROOT, load_script

scan_mod = load_script("secret_scan")


def test_positive_control_finds_planted_values(tmp_path):
    fake_key = "fip_000000000000_" + "x" * 43
    fake_env = secrets.token_hex(16)
    planted = tmp_path / "planted.log"
    planted.write_text("ok line\n"
                       f"auth {fake_key}\n"
                       f"PII_HASH_KEY = {'ab' * 32}\n"
                       f"value {fake_env} here\n", encoding="utf-8")
    found = scan_mod.scan([planted], [fake_env], root=tmp_path)
    assert found == ["planted.log:2 api_key", "planted.log:3 hex_secret", "planted.log:4 env_value"]
    assert fake_key not in "\n".join(found) and fake_env not in "\n".join(found)


def test_env_values_are_read_without_short_defaults(tmp_path):
    env = tmp_path / ".env"
    env.write_text("# comment\nUSER=airflow\nTOKEN=\"0123456789abcdef\"\nEMPTY=\n", encoding="utf-8")
    assert scan_mod.env_values(env) == ["0123456789abcdef"]


def test_repository_has_no_secret():
    secrets_ = scan_mod.env_values(PROJECT_ROOT / ".env")
    files = scan_mod.tracked_files()
    assert len(files) > 100                      # the scan really covers the repository
    # positive control inside the real file list: one planted line must be found first
    assert scan_mod.scan_text("x fip_000000000000_" + "y" * 43, secrets_) == [(1, "api_key")]
    found = scan_mod.scan(files, secrets_)
    assert found == [], found
