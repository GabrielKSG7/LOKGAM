#!/usr/bin/env python3
"""Valida a base da LOKGAM: formato (JSON Schema), regras de curadoria e camadas do pipeline.

Uso: python3 scripts/validate.py
Sai com código 1 se houver qualquer erro.
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

from jsonschema import Draft202012Validator, FormatChecker

ROOT = Path(__file__).resolve().parent.parent
LISTABLE = {"official", "free", "demo", "byo_files"}


def load_json(path: Path):
    return json.loads(path.read_text(encoding="utf-8"))


def load_jsonl(path: Path) -> list[dict]:
    lines = path.read_text(encoding="utf-8").splitlines()
    return [json.loads(line) for line in lines if line.strip()]


def load_base() -> tuple[list[dict], list[dict], list[dict]]:
    return (
        load_json(ROOT / "data" / "ports.json"),
        load_json(ROOT / "data" / "events.json"),
        load_jsonl(ROOT / "data" / "checks.jsonl"),
    )


def load_catalogs() -> list[dict]:
    path = ROOT / "data" / "catalogs.json"
    return load_json(path) if path.exists() else []


def schema_errors(rows: list[dict], schema_name: str, key: str) -> list[str]:
    validator = Draft202012Validator(
        load_json(ROOT / "schema" / schema_name), format_checker=FormatChecker()
    )
    errors = []
    for i, row in enumerate(rows):
        label = row.get(key, f"linha {i + 1}")
        for err in validator.iter_errors(row):
            where = "/".join(str(p) for p in err.absolute_path) or "(raiz)"
            errors.append(f"{schema_name} [{label}] {where}: {err.message}")
    return errors


def rule_errors(ports: list[dict], events: list[dict], checks: list[dict]) -> list[str]:
    errors = []
    ids = [p["id"] for p in ports]
    for dup in sorted({i for i in ids if ids.count(i) > 1}):
        errors.append(f"ports: id repetido: {dup}")
    known = set(ids)
    event_ids = [e["id"] for e in events]
    for dup in sorted({i for i in event_ids if event_ids.count(i) > 1}):
        errors.append(f"events: id repetido: {dup}")
    for e in events:
        if e["port_id"] not in known:
            errors.append(f"events [{e['id']}]: port_id desconhecido: {e['port_id']}")
    for c in checks:
        if c["port_id"] not in known:
            errors.append(f"checks: port_id desconhecido: {c['port_id']}")
    checked = {c["port_id"] for c in checks}
    # Conferência à mão com nota vale como fonte só para rejeitar: rejeitar só tira o link.
    seen_by_hand = {c["port_id"] for c in checks if c.get("method") == "manual" and c.get("note")}
    by_id = {p["id"]: p for p in ports}

    for p in ports:
        pid, state = p["id"], p["curation"]["state"]
        status = p["rights"]["status"]
        files = p["requirements"]["user_files"]
        if state == "approved":
            if not p["links"]["play"]:
                errors.append(f"{pid}: ficha aprovada sem links.play")
            if status not in LISTABLE:
                errors.append(f"{pid}: ficha aprovada com rights.status '{status}'")
            if p["port"]["technique"] == "unknown":
                errors.append(f"{pid}: ficha aprovada com técnica desconhecida")
            if p["curation"]["risk"] is None:
                errors.append(f"{pid}: ficha aprovada sem risco avaliado")
            if "label" not in p:
                errors.append(f"{pid}: ficha aprovada sem capa (label)")
            if not p["requirements"]["controls"]:
                errors.append(f"{pid}: ficha aprovada sem controles")
            if pid not in checked:
                errors.append(f"{pid}: ficha aprovada sem nenhuma conferência de link")
            if status == "byo_files" and not any(f["needed_for"] == "play" for f in files):
                errors.append(f"{pid}: selo 'byo_files' sem arquivo exigido para jogar")
            if status == "demo" and not any(f["needed_for"] == "full_game" for f in files):
                errors.append(f"{pid}: selo 'demo' sem arquivo que libere o jogo completo")
            if status in {"official", "free"} and any(f["needed_for"] == "play" for f in files):
                errors.append(f"{pid}: selo '{status}' não combina com arquivo exigido para jogar")
        if state == "rejected" and p["links"]["play"]:
            errors.append(f"{pid}: ficha rejeitada não guarda links.play")
        if state == "approved" and not p["curation"]["sources"]:
            errors.append(f"{pid}: ficha aprovada precisa de fonte publicada")
        if state == "rejected" and not p["curation"]["sources"] and pid not in seen_by_hand:
            errors.append(f"{pid}: ficha rejeitada precisa de fonte publicada ou de conferência à mão com nota")
        if state == "rejected" and "label" not in p:
            errors.append(f"{pid}: ficha rejeitada sem capa (label)")
        route = p.get("own_copy_route")
        if route is not None:
            target = by_id.get(route)
            if target is None or route == pid:
                errors.append(f"{pid}: own_copy_route aponta para ficha que não existe: {route}")
            elif target["rights"]["status"] != "byo_files" or target["curation"]["state"] == "rejected":
                errors.append(f"{pid}: own_copy_route precisa apontar para ficha 'byo_files' que não esteja rejeitada")
        if status == "bundled" and state != "rejected":
            errors.append(f"{pid}: port que embute o jogo precisa estar rejeitado")
    return errors


def catalog_errors(catalogs: list[dict]) -> list[str]:
    """Catálogo só guarda endereço quando há fonte dizendo que ele não hospeda jogos."""
    errors = []
    ids = [c["id"] for c in catalogs]
    for dup in sorted({i for i in ids if ids.count(i) > 1}):
        errors.append(f"catalogs: id repetido: {dup}")
    for c in catalogs:
        if c["url"] and c["hosts_games"] is not False:
            errors.append(f"catalogs [{c['id']}]: só catálogo que não hospeda jogos guarda url")
        if c["hosts_games"] is not None and not c["sources"]:
            errors.append(f"catalogs [{c['id']}]: dizer o que o catálogo hospeda exige fonte")
    return errors


def load_sources() -> list[dict]:
    path = ROOT / "data" / "sources.json"
    return load_json(path) if path.exists() else []


def load_bronze(root: Path | None = None) -> dict:
    """A camada bronze: execuções, e o retrato e as mudanças de cada fonte."""
    root = root or ROOT / "data" / "bronze"
    bronze = {"runs": [], "status_runs": [], "snapshots": {}, "changes": {}, "status": {}, "status_changes": {}}
    if not root.exists():
        return bronze
    for name in ("runs", "status_runs"):
        if (root / f"{name}.jsonl").exists():
            bronze[name] = load_jsonl(root / f"{name}.jsonl")
    for folder in sorted(path for path in root.iterdir() if path.is_dir()):
        for name, group in (("snapshot.jsonl", "snapshots"), ("changes.jsonl", "changes"),
                            ("status.jsonl", "status"), ("status_changes.jsonl", "status_changes")):
            if (folder / name).exists():
                bronze[group][folder.name] = load_jsonl(folder / name)
    return bronze


def pipeline_errors(sources: list[dict], catalogs: list[dict], bronze: dict) -> list[str]:
    """Regras das fontes de coleta e do que elas gravaram."""
    errors = []
    ids = [s["id"] for s in sources]
    for dup in sorted({i for i in ids if ids.count(i) > 1}):
        errors.append(f"sources: id repetido: {dup}")
    catalog_ids = {c["id"] for c in catalogs}
    for s in sources:
        if s["catalog_id"] not in catalog_ids:
            errors.append(f"sources [{s['id']}]: catálogo inexistente: {s['catalog_id']}")
        if s["status"] == "active" and not (s["parser"] and s["urls"]):
            errors.append(f"sources [{s['id']}]: fonte ativa precisa de leitor e de endereço")
        if s["status"] == "blocked" and s["urls"]:
            errors.append(f"sources [{s['id']}]: fonte que não pode ser lida por robô não guarda endereço")
    for name in sorted(set(bronze["snapshots"]) | set(bronze["changes"])):
        if name not in ids:
            errors.append(f"bronze: pasta sem fonte correspondente: {name}")
    for name, rows in bronze["snapshots"].items():
        keys = [row.get("key", "") for row in rows]
        if keys != sorted(keys) or len(set(keys)) != len(keys):
            errors.append(f"bronze [{name}]: retrato fora de ordem ou com chave repetida")
    for name, rows in bronze.get("status", {}).items():
        known_keys = {row.get("key") for row in bronze["snapshots"].get(name, [])}
        keys = [row.get("key", "") for row in rows]
        if keys != sorted(keys) or len(set(keys)) != len(keys) or not set(keys) <= known_keys:
            errors.append(f"bronze [{name}]: situação fora de ordem, repetida ou de entrada que não está no retrato")
    for run in bronze["runs"] + bronze.get("status_runs", []):
        if run.get("source") not in ids:
            errors.append(f"bronze: execução de fonte desconhecida: {run.get('source')}")
    return errors


def pipeline_checks() -> list[str]:
    sources, bronze = load_sources(), load_bronze()
    errors = schema_errors(sources, "source.schema.json", "id")
    errors += schema_errors(bronze["runs"], "bronze_run.schema.json", "source")
    for rows in bronze["snapshots"].values():
        errors += schema_errors(rows, "bronze_entry.schema.json", "key")
    for rows in bronze["changes"].values():
        errors += schema_errors(rows, "bronze_change.schema.json", "key")
    errors += schema_errors(bronze["status_runs"], "bronze_status_run.schema.json", "source")
    for rows in bronze["status"].values():
        errors += schema_errors(rows, "bronze_status.schema.json", "key")
    for rows in bronze["status_changes"].values():
        errors += schema_errors(rows, "bronze_status_change.schema.json", "key")
    return errors + pipeline_errors(sources, load_catalogs(), bronze)


def silver_checks() -> list[str]:
    """A camada prata e a tabela de referência: formato, e se a prata está em dia com o resto."""
    import silver  # aqui dentro porque silver.py importa este módulo

    reference = silver.load_reference()
    errors = schema_errors(reference, "reference_game.schema.json", "title")
    ids = [silver.game_id(row["title"]) for row in reference]
    for dup in sorted({i for i in ids if ids.count(i) > 1}):
        errors.append(f"reference: jogo repetido: {dup}")
    errors += link_errors(silver.load_links(), set(ids))
    wanted = dict(zip(("ports.jsonl", "games.jsonl"), silver.current()))
    for name, schema in (("ports.jsonl", "silver_port.schema.json"), ("games.jsonl", "silver_game.schema.json")):
        path = silver.SILVER / name
        if not path.exists() or path.read_text(encoding="utf-8") != wanted[name]:
            errors.append(f"data/silver/{name} está desatualizado. Rode: python3 scripts/silver.py")
        else:
            errors += schema_errors(load_jsonl(path), schema, "id")
    return errors


def link_errors(links: list[dict], reference_ids: set[str]) -> list[str]:
    """Ligações manuais: formato, nome repetido, ligação para si mesma, cadeia e conflito com a referência."""
    import silver

    errors = schema_errors(links, "reference_link.schema.json", "title")
    sources = [silver.game_id(row["title"]) for row in links]
    for dup in sorted({i for i in sources if sources.count(i) > 1}):
        errors.append(f"links: nome ligado duas vezes: {dup}")
    for row, source in zip(links, sources):
        target = silver.game_id(row["game"])
        if target == source:
            errors.append(f"links: {row['title']!r} já tem a mesma chave de {row['game']!r}; a ligação não muda nada")
        elif target in sources:
            errors.append(f"links: {row['game']!r} também é um nome ligado; aponte direto para o jogo final")
        if source in reference_ids:
            errors.append(f"links: {row['title']!r} está na tabela de referência; classifique o jogo final, não o nome ligado")
    return errors


def validate() -> list[str]:
    ports, events, checks = load_base()
    return (
        schema_errors(ports, "port.schema.json", "id")
        + schema_errors(events, "event.schema.json", "id")
        + schema_errors(checks, "check.schema.json", "port_id")
        + rule_errors(ports, events, checks)
        + schema_errors(load_catalogs(), "catalog.schema.json", "id")
        + catalog_errors(load_catalogs())
        + pipeline_checks()
        + silver_checks()
    )


def main() -> int:
    errors = validate()
    for line in errors:
        print("ERRO", line)
    ports, events, checks = load_base()
    states = [p["curation"]["state"] for p in ports]
    print(
        f"{len(ports)} fichas ({states.count('approved')} aprovadas, "
        f"{states.count('pending')} em análise, {states.count('rejected')} rejeitadas), "
        f"{len(events)} eventos, {len(checks)} conferências, {len(load_catalogs())} catálogos, "
        f"{sum(len(rows) for rows in load_bronze()['snapshots'].values())} entradas coletadas, {len(errors)} erros"
    )
    return 1 if errors else 0


if __name__ == "__main__":
    sys.exit(main())
