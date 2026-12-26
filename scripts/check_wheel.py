"""Exercise packaged assets from the built wheel, outside the source tree."""

import os
import subprocess
import sys
import tempfile
import zipfile
from pathlib import Path

root = Path(__file__).resolve().parents[1]
wheels = list((root / "dist").glob("*.whl"))
if len(wheels) != 1:
    raise SystemExit("Expected exactly one built wheel.")

with tempfile.TemporaryDirectory(prefix="workshop-wheel-") as temp:
    target = Path(temp)
    with zipfile.ZipFile(wheels[0]) as wheel:
        required = {
            "workshop_booking/__init__.py",
            "workshop_booking/__main__.py",
            "workshop_booking/templates/index.html",
            "workshop_booking/static/app.js",
            "workshop_booking/static/api.js",
            "workshop_booking/static/model.js",
            "workshop_booking/static/style.css",
        }
        missing = required - set(wheel.namelist())
        if missing:
            raise SystemExit(f"Packaged files missing: {sorted(missing)}")
    subprocess.run(
        [
            sys.executable,
            "-m",
            "pip",
            "install",
            "--no-deps",
            "--target",
            str(target),
            str(wheels[0]),
        ],
        check=True,
    )
    env = os.environ.copy()
    env.pop("PYTHONPATH", None)
    subprocess.run(
        [
            sys.executable,
            "-c",
            "from pathlib import Path; import sys; sys.path.insert(0, str(Path.cwd())); "
            "import workshop_booking; "
            "loaded = Path(workshop_booking.__file__).resolve(); "
            "assert loaded.is_relative_to(Path.cwd().resolve()); "
            "app = workshop_booking.create_app('smoke.sqlite3', testing=True); "
            "client = app.test_client(); "
            "assert client.get('/health').status_code == 200; "
            "assert client.get('/__test__/reservations').status_code == 404; "
            "assert client.get('/').status_code == 200; "
            "assert client.get('/static/app.js').status_code == 200; "
            "assert client.get('/static/api.js').status_code == 200; "
            "assert client.get('/static/model.js').status_code == 200; "
            "assert client.get('/static/style.css').status_code == 200; "
            "print('Packaged app, HTML, JavaScript, CSS and database smoke check passed.')",
        ],
        cwd=target,
        env=env,
        check=True,
    )
