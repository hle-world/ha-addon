"""Only the add-on's own address may be trusted as an HA reverse proxy.

Trusting the whole hassio /23 would let another add-on on the same Supervisor
spoof X-Forwarded-For.  The generated configuration must always contain the
add-on's single-host /32 entry, including when migrating from older versions.
"""

from __future__ import annotations

from pathlib import Path

import pytest

from panel import ha_proxy


def _connect_from(monkeypatch, ip: str) -> None:
    class _Socket:
        def __enter__(self):
            return self

        def __exit__(self, *args):
            return False

        def getsockname(self):
            return (ip, 12345)

    monkeypatch.setattr(
        ha_proxy.socket, "create_connection", lambda *args, **kw: _Socket()
    )


def _config(tmp_path: Path, text: str) -> Path:
    path = tmp_path / "configuration.yaml"
    path.write_text(text)
    return path


def test_detect_trusted_proxy_returns_single_address(monkeypatch) -> None:
    _connect_from(monkeypatch, "172.30.32.42")
    assert ha_proxy.detect_trusted_proxy() == "172.30.32.42/32"


def test_detect_trusted_proxy_none_when_unreachable(monkeypatch) -> None:
    def _fail(*args, **kw):
        raise OSError("unreachable")

    monkeypatch.setattr(ha_proxy.socket, "create_connection", _fail)
    assert ha_proxy.detect_trusted_proxy() is None


def test_apply_appends_block_when_no_http_section(tmp_path) -> None:
    config = _config(tmp_path, "default_config:\n")
    result = ha_proxy.apply(config, "172.30.32.42/32")

    text = config.read_text()
    assert result["changed"] is True
    assert "use_x_forwarded_for: true" in text
    assert "172.30.32.42/32" in text
    assert "/23" not in text


def test_apply_replaces_marked_legacy_subnet(tmp_path) -> None:
    config = _config(
        tmp_path,
        "http:\n"
        "  use_x_forwarded_for: true\n"
        "  trusted_proxies:\n"
        "    - 172.30.32.0/23  # Added by HLE addon\n",
    )
    result = ha_proxy.apply(config, "172.30.32.42/32")

    text = config.read_text()
    assert result["changed"] is True
    assert "172.30.32.42/32" in text
    assert "172.30.32.0/23" not in text


def test_apply_keeps_handwritten_subnet_and_adds_address(tmp_path) -> None:
    config = _config(
        tmp_path,
        "http:\n"
        "  use_x_forwarded_for: true\n"
        "  trusted_proxies:\n"
        "    - 172.30.32.0/23\n",
    )
    result = ha_proxy.apply(config, "172.30.32.42/32")

    text = config.read_text()
    assert result["changed"] is True
    assert "172.30.32.0/23" in text
    assert "172.30.32.42/32" in text


def test_apply_preserves_secret_entries(tmp_path) -> None:
    config = _config(
        tmp_path,
        "http:\n"
        "  use_x_forwarded_for: true\n"
        "  trusted_proxies:\n"
        "    - !secret proxy_ip\n",
    )
    ha_proxy.apply(config, "172.30.32.42/32")

    text = config.read_text()
    assert "!secret proxy_ip" in text
    assert "172.30.32.42/32" in text


def test_refresh_keeps_changed_address_marked(tmp_path) -> None:
    config = _config(
        tmp_path,
        "http:\n"
        "  use_x_forwarded_for: true\n"
        "  trusted_proxies:\n"
        "    - 172.30.32.10/32  # Added by HLE addon\n",
    )
    changed = ha_proxy.refresh(config, "172.30.32.42/32")

    text = config.read_text()
    assert changed is True
    assert "172.30.32.42/32" in text
    assert "172.30.32.10" not in text


def test_startup_migrates_block_written_by_older_version(tmp_path) -> None:
    config = _config(
        tmp_path,
        "\n# Added by HLE addon — required for tunnel reverse-proxy support\n"
        "http:\n"
        "  use_x_forwarded_for: true\n"
        "  trusted_proxies:\n"
        "    - 172.30.32.0/23\n",
    )
    changed = ha_proxy.refresh(config, "172.30.32.42/32")

    text = config.read_text()
    assert changed is True
    assert "172.30.32.42/32" in text
    assert "172.30.32.0/23" not in text


def test_handwritten_legacy_subnet_is_kept_with_warning(tmp_path, capsys) -> None:
    original = (
        "http:\n  use_x_forwarded_for: true\n  trusted_proxies:\n    - 172.30.32.0/23\n"
    )
    config = _config(tmp_path, original)

    assert ha_proxy.refresh(config, "172.30.32.42/32") is False
    assert config.read_text() == original
    assert "consider narrowing" in capsys.readouterr().out


def test_refresh_leaves_user_entries_alone(tmp_path) -> None:
    config = _config(
        tmp_path,
        "http:\n"
        "  use_x_forwarded_for: true\n"
        "  trusted_proxies:\n"
        "    - 192.168.1.0/24\n",
    )

    assert ha_proxy.refresh(config, "172.30.32.42/32") is False
    text = config.read_text()
    assert "192.168.1.0/24" in text
    assert "172.30.32.42/32" not in text


def test_already_correct_means_no_write(tmp_path) -> None:
    original = (
        "http:\n"
        "  use_x_forwarded_for: true\n"
        "  trusted_proxies:\n"
        "    - 172.30.32.42/32  # Added by HLE addon\n"
    )
    config = _config(tmp_path, original)

    assert ha_proxy.refresh(config, "172.30.32.42/32") is False
    result = ha_proxy.apply(config, "172.30.32.42/32")
    assert result["changed"] is False
    assert config.read_text() == original
    assert not config.with_name(config.name + ".hle-backup").exists()


def test_http_include_is_untouched(tmp_path) -> None:
    original = "http: !include http_config.yaml\n"
    config = _config(tmp_path, original)

    assert ha_proxy.status(config, "172.30.32.42/32")["status"] == "http_include"
    with pytest.raises(ha_proxy.ConfigError):
        ha_proxy.apply(config, "172.30.32.42/32")
    assert config.read_text() == original


IP = "172.30.32.42/32"


def test_existing_http_block_gets_the_settings_and_keeps_its_keys(tmp_path) -> None:
    original = (
        "default_config:\n\n"
        "http:\n"
        "  # certs from the Let's Encrypt add-on\n"
        "  ssl_certificate: /ssl/fullchain.pem\n"
        "  ssl_key: /ssl/privkey.pem\n\n"
        "automation: !include automations.yaml\n"
    )
    config = _config(tmp_path, original)

    assert ha_proxy.status(config, IP)["status"] == "needs_setup"
    assert ha_proxy.apply(config, IP)["changed"] is True
    text = config.read_text()
    assert "  use_x_forwarded_for: true  # Added by HLE addon\n" in text
    assert f"  trusted_proxies:\n    - {IP}  # Added by HLE addon\n" in text
    # The user's lines survive byte for byte, in order.
    for line in original.splitlines(keepends=True):
        assert line in text
    assert ha_proxy.status(config, IP)["status"] == "configured"
    assert ha_proxy.apply(config, IP)["changed"] is False


def test_forwarding_turned_off_is_turned_on(tmp_path) -> None:
    config = _config(
        tmp_path,
        "http:\n  use_x_forwarded_for: false\n  trusted_proxies:\n    - 10.0.0.2\n",
    )

    ha_proxy.apply(config, IP)
    text = config.read_text()
    assert "use_x_forwarded_for: false" not in text
    assert "  use_x_forwarded_for: true  # Added by HLE addon\n" in text
    assert "    - 10.0.0.2\n" in text
    assert ha_proxy.status(config, IP)["status"] == "configured"


@pytest.mark.parametrize(
    ("value", "kept"),
    [("10.0.0.2", ["10.0.0.2"]), ("[10.0.0.2, '10.0.0.3']", ["10.0.0.2", "10.0.0.3"])],
)
def test_inline_trusted_proxies_become_a_block_list(tmp_path, value, kept) -> None:
    config = _config(
        tmp_path, f"http:\n  use_x_forwarded_for: true\n  trusted_proxies: {value}\n"
    )

    ha_proxy.apply(config, IP)
    expected = "".join(f"    - {item}\n" for item in kept)
    assert (
        f"  trusted_proxies:\n{expected}    - {IP}  # Added by HLE addon\n"
        in config.read_text()
    )


def test_unsupported_trusted_proxies_shape_is_left_for_the_user(tmp_path) -> None:
    original = (
        "http:\n  use_x_forwarded_for: true\n  trusted_proxies: !secret proxies\n"
    )
    config = _config(tmp_path, original)

    assert ha_proxy.status(config, IP)["status"] == "trusted_proxies_shape"
    with pytest.raises(ha_proxy.ConfigError):
        ha_proxy.apply(config, IP)
    assert config.read_text() == original


def test_missing_file_reports_not_touched(tmp_path) -> None:
    config = tmp_path / "configuration.yaml"
    assert ha_proxy.status(config, "172.30.32.42/32")["status"] == "no_file"
    assert ha_proxy.refresh(config, "172.30.32.42/32") is False


def test_disabled_option_leaves_file_untouched(tmp_path) -> None:
    original = "default_config:\n"
    config = _config(tmp_path, original)

    result = ha_proxy.configure_on_startup(config, "172.30.32.42/32", enabled=False)

    assert result["status"] == "disabled"
    assert result["changed"] is False
    assert config.read_text() == original


def test_enabled_option_applies_and_backs_up(tmp_path) -> None:
    config = _config(tmp_path, "default_config:\n")

    result = ha_proxy.configure_on_startup(config, "172.30.32.42/32", enabled=True)

    assert result["changed"] is True
    backup = config.with_name(config.name + ".hle-backup")
    assert backup.exists()
    assert "172.30.32.42/32" in config.read_text()
