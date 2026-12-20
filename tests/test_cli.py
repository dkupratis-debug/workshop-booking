from pathlib import Path

import pytest

from workshop_booking import __main__ as cli


def test_cli_binds_only_loopback_and_disables_debug_and_reloader(monkeypatch):
    calls = {}

    class FakeApp:
        def run(self, **kwargs):
            calls.update(kwargs)

    def create(database):
        calls["database"] = database
        return FakeApp()

    monkeypatch.setattr(cli, "create_app", create)
    monkeypatch.setenv("FLASK_DEBUG", "1")
    cli.main([])
    assert calls == {
        "database": Path("instance/workshop.sqlite3"),
        "host": "127.0.0.1",
        "port": 8000,
        "debug": False,
        "use_reloader": False,
        "threaded": True,
    }
    cli.main(["--database", "fictional.sqlite3", "--port", "8001"])
    assert calls["database"] == Path("fictional.sqlite3")
    assert calls["port"] == 8001
    assert calls["host"] == "127.0.0.1"


@pytest.mark.parametrize(
    "arguments",
    [["--host", "0.0.0.0"], ["--debug"], ["--port", "0"], ["--port", "65536"], ["--port", "abc"]],
)
def test_cli_rejects_public_host_and_invalid_options(arguments):
    with pytest.raises(SystemExit) as error:
        cli.main(arguments)
    assert error.value.code == 2
