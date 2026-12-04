"""The figures of docs/architecture.md (Ralf 2026-12-04) follow the code: every service of compose.yaml, every step
of create_app and of the housekeeping round and every guard test they name exists, and the files in
docs/architecture/ are what tools/architecture_figures.py writes."""
import importlib.util
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent.parent


@pytest.fixture(scope="module")
def figures():
    spec = importlib.util.spec_from_file_location("architecture_figures", ROOT / "tools" / "architecture_figures.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def test_the_script_reads_the_services_and_steps_from_the_code(figures):
    services = figures.compose_services()
    assert {"nginx", "db", "researcher", "participant-a", "participant-b"} <= set(services)
    assert not [name for name in services if name.startswith("brand-")]
    assert figures.factory_steps()[0] == "checks" and figures.factory_steps()[-1] == "startup"
    assert all((ROOT / "app" / "factory" / f"{step}.py").is_file() for step in figures.factory_steps())
    assert "close_due_surveys" in figures.housekeeping_steps()


def test_every_service_of_compose_is_in_the_figure_of_the_server(figures):
    drawn, services = set(figures.SERVICES), set(figures.compose_services())
    assert not services - drawn, (f"tools/architecture_figures.py: add {sorted(services - drawn)} to SERVICES and "
                                  "run it again")
    assert not drawn - services, f"tools/architecture_figures.py: {sorted(drawn - services)} left compose.yaml"
    words = figures.words("operations")
    assert not {figures.SERVICE_TITLES.get(name, name) for name in services} - words


def test_the_host_scripts_of_the_figure_exist(figures):
    for name in ("backup.sh", "maintenance.sh", "update.sh"):
        assert any(name in word for word in figures.words("operations"))
        assert (ROOT / "deploy" / "docker" / name).is_file()


def test_every_step_of_create_app_is_in_the_figure_of_the_layers(figures):
    assert not set(figures.factory_steps()) - figures.words("layers")


def test_every_guard_test_of_the_figure_exists(figures):
    for name, _keeps in figures.GUARDS:
        assert (ROOT / "tests" / "platform" / name).is_file(), name
        assert name in figures.words("layers")


def test_every_step_of_the_housekeeping_round_has_its_line(figures):
    steps = set(figures.housekeeping_steps())
    missing = steps - set(figures.HOUSEKEEPING)
    assert not missing, f"tools/architecture_figures.py: say in HOUSEKEEPING what {sorted(missing)} does"
    assert not set(figures.HOUSEKEEPING) - steps, "a step named in HOUSEKEEPING left app/housekeeping.py"
    assert not steps - figures.words("background")


def test_the_tables_of_the_background_figure_are_tables_of_the_app(figures):
    import app.models  # noqa: F401 - fills the metadata
    from app.extensions import db

    words = " ".join(figures.words("background"))
    for table in ("background_job", "mail_outbox", "account_job"):
        assert table in words and table in db.metadata.tables


@pytest.mark.parametrize("name", ["operations", "layers", "background"])
def test_the_svg_files_are_the_script_s_output(figures, name):
    path = ROOT / "docs" / "architecture" / f"{name}.svg"
    assert path.is_file(), "run python tools/architecture_figures.py"
    assert path.read_bytes().decode("utf-8") == figures.FIGURES[name](), (
        f"run python tools/architecture_figures.py (docs/architecture/{name}.svg differs)")


def test_the_readme_and_the_page_show_the_figures():
    readme = (ROOT / "README.md").read_text(encoding="utf-8")
    assert "docs/architecture/operations.svg" in readme and "docs/architecture.md" in readme
    page = (ROOT / "docs" / "architecture.md").read_text(encoding="utf-8")
    for name in ("operations", "layers", "background"):
        assert f"architecture/{name}.svg" in page
