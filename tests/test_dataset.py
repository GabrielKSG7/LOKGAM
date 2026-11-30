"""Conjunto de dados aberto: os CSV batem com o datapackage.json, com a base e com as regras do site."""
import csv
import io
import json
import re

import pytest

import dataset
import silver
import validate

DADOS = validate.ROOT / "docs" / "dados"


@pytest.fixture(scope="module")
def files():
    return dataset.build()


def read(text):
    return list(csv.DictReader(io.StringIO(text)))


def test_published_files_are_up_to_date(files):
    for name, text in files.items():
        assert (DADOS / name).read_text(encoding="utf-8") == text, f"docs/dados/{name} desatualizado: rode scripts/build.py"
    assert sorted(p.name for p in DADOS.glob("*.csv")) == sorted(n for n in files if n.endswith(".csv"))


def test_package_describes_every_csv(files):
    package = json.loads(files["datapackage.json"])
    assert package["profile"] == "tabular-data-package" and package["licenses"][0]["name"] == "CC-BY-4.0"
    for resource in package["resources"]:
        text = files[resource["path"]]
        rows = read(text)
        names = [f["name"] for f in resource["schema"]["fields"]]
        assert list(rows[0]) == names if rows else text.startswith(",".join(names))
        assert resource["rows"] == len(rows) and resource["bytes"] == len(text.encode("utf-8"))
        keys = [tuple(row[k] for k in resource["schema"]["primaryKey"]) for row in rows]
        assert len(keys) == len(set(keys)), f"{resource['name']}: chave repetida"
        assert all(f["description"] and f["type"] in {"string", "integer", "number", "boolean", "date", "datetime"}
                   for f in resource["schema"]["fields"])


def test_values_match_their_declared_types(files):
    patterns = {
        "integer": r"-?\d+", "number": r"-?\d+(\.\d+)?", "boolean": r"true|false",
        "date": r"\d{4}-\d{2}-\d{2}", "datetime": r"\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}Z",
    }
    for resource in json.loads(files["datapackage.json"])["resources"]:
        for row in read(files[resource["path"]]):
            for field in resource["schema"]["fields"]:
                value, pattern = row[field["name"]], patterns.get(field["type"])
                if value and pattern:
                    assert re.fullmatch(pattern, value), f"{resource['name']}.{field['name']} = {value!r}"


def test_no_hidden_titles_and_no_addresses_outside_the_storefront(files):
    for name in ("jogos.csv", "ports.csv", "quedas.csv"):
        rows = read(files[name])
        assert not any(silver.flags_of(row["title"]) for row in rows), name
        assert "://" not in files[name], f"{name} não pode trazer endereço completo"
    for row in read(files["fichas.csv"]):
        assert not row["play_url"] or row["curation_state"] == "approved"


def test_counts_match_the_base(files):
    games = [g for g in validate.load_jsonl(silver.SILVER / "games.jsonl") if not g["flags"]]
    fichas, events, _ = validate.load_base()
    assert (len(read(files["jogos.csv"])), len(read(files["fichas.csv"])), len(read(files["eventos.csv"]))) == (
        len(games), len(fichas), len(events))
