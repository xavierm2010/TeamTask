"""Garde-fou de la feuille de style : toute classe écrite dans index.html est définie, aucune couleur « en dur »."""
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
CSS = re.sub(r"/\*.*?\*/", "", (ROOT / "gui" / "style.css").read_text(encoding="utf-8"), flags=re.S)
NO_STYLE = {"active", "view-section", "icon"}    # classes d'état ou crochets JavaScript sans règle propre


def test_every_class_in_index_html_is_styled():
    html = (ROOT / "gui" / "index.html").read_text(encoding="utf-8")
    used = {c for attr in re.findall(r'class="([^"]*)"', html) for c in attr.split()}
    defined = set(re.findall(r"\.([a-zA-Z_][\w-]*)", re.sub(r"\{[^}]*\}", "{}", CSS)))
    assert sorted(c for c in used - defined - NO_STYLE) == []


def test_colors_are_only_declared_in_root():
    body = re.sub(r":root\s*\{[^}]*\}", "", CSS)
    assert re.findall(r"#[0-9a-fA-F]{3,8}\b|rgba?\(", body) == []
