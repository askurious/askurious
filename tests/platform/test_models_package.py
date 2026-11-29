"""The models as a package (app/models/, architecture review 2026-11-29, E3): the split into parts changes nothing
for the code that uses them and nothing in what a flush writes first."""
import ast
import os

from app import models
from app.extensions import db

FOLDER = os.path.dirname(models.__file__)


def _defined(path):
    """The classes, functions and constants a part defines at its top."""
    with open(path, encoding="utf-8") as f:
        tree = ast.parse(f.read())
    names = set()
    for node in tree.body:
        if isinstance(node, (ast.ClassDef, ast.FunctionDef)):
            names.add(node.name)
        elif isinstance(node, (ast.Assign, ast.AnnAssign)):
            targets = node.targets if isinstance(node, ast.Assign) else [node.target]
            names.update(t.id for t in targets if isinstance(t, ast.Name))
    return names


def test_the_package_names_everything_its_parts_define():
    """`from app.models import X` finds every model, helper and constant, also one added to a part later."""
    missing = sorted(f"{name[:-3]}.{defined}" for name in sorted(os.listdir(FOLDER))
                     if name.endswith(".py") and name != "__init__.py"
                     for defined in _defined(os.path.join(FOLDER, name)) if not hasattr(models, defined))
    assert not missing, "In app/models/__init__.py fehlt: " + ", ".join(missing)


def test_the_models_count_as_classes_of_app_models(app):
    """The order of a flush between mappers without a relationship follows "<module>.<class>" (app/extensions.py,
    Base): as before the split, by the class name alone."""
    with app.app_context():
        mappers = [m for m in db.Model.registry.mappers if m.class_.__name__ in vars(models)
                   and vars(models)[m.class_.__name__] is m.class_]
        assert len(mappers) > 100
        wrong = sorted(m.class_.__name__ for m in mappers
                       if m.class_.__module__ != "app.models" or m._sort_key != f"app.models.{m.class_.__name__}")
        assert not wrong, wrong


def test_an_account_is_written_before_its_login_in_one_flush(app):
    """Two rows with a foreign key between them and no relationship, added in one step: the account first."""
    with app.app_context():
        db.session.add(models.UserLogin(user_id=901, email="reihenfolge@example.org"))
        db.session.add(models.User(orcid="q-reihenfolgeabcdef", name="Reihenfolge", number=901, id=901))
        db.session.commit()
        assert db.session.get(models.UserLogin, 901).email == "reihenfolge@example.org"
