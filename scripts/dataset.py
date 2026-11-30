#!/usr/bin/env python3
"""Conjunto de dados aberto: as tabelas da LOKGAM em CSV, com um Data Package que as descreve.

Sai em docs/dados/, publicado junto com o site:

    datapackage.json   descrição no padrão Frictionless Data Package: licença, fontes, e para cada
                       tabela o arquivo, a chave e o tipo e o significado de cada coluna
    <tabela>.csv       UTF-8, separado por vírgula, uma linha de cabeçalho

Cada tabela é declarada uma vez só, em TABLES, com as colunas e de onde vêm os valores: o CSV,
o datapackage.json e a página /dados/ saem dessa declaração.

As mesmas regras das páginas valem aqui: títulos adultos ou sensíveis ficam de fora, e endereço
completo só aparece para ficha aprovada, que já está na vitrine. A saída depende só dos arquivos
do repositório, para o CI conseguir conferir se está em dia.

Uso: python3 scripts/dataset.py   (o build.py já roda isto)
"""
from __future__ import annotations

import csv
import io
import json
import sys
from dataclasses import dataclass
from typing import Callable

import silver
from validate import ROOT, load_json, load_jsonl

OUT = ROOT / "docs" / "dados"
GOLD = ROOT / "data" / "gold"
REPO_URL = "https://github.com/GabrielKSG7/LOKGAM"
SITE_URL = "https://gabrielksg7.github.io/LOKGAM/"


@dataclass(frozen=True)
class Field:
    name: str
    type: str  # tipos do Table Schema: string, integer, number, boolean, date, datetime
    description: str
    get: Callable[[dict], object] | None = None  # sem get, o valor é row[name]


@dataclass(frozen=True)
class Table:
    name: str
    title: str
    description: str
    key: list[str]
    fields: list[Field]
    rows: Callable[[], list[dict]]


def _gold(name: str) -> list[dict]:
    return load_json(GOLD / f"{name}.json")


def _silver(name: str) -> list[dict]:
    return load_jsonl(silver.SILVER / f"{name}.jsonl")


def _visible_ports() -> list[dict]:
    return [p for p in _silver("ports") if not p["flags"]]


def _visible_games() -> list[dict]:
    return [g for g in _silver("games") if not g["flags"]]


def _visible_outages() -> list[dict]:
    return [o for o in _gold("outages") if not silver.flags_of(o["title"])]


def _approved(ficha: dict, url: str | None) -> str | None:
    return url if ficha["curation"]["state"] == "approved" else None


def _urls(sources: list[dict]) -> str:
    return " ".join(source["url"] for source in sources)


S, I, N, B, DT = "string", "integer", "number", "boolean", "datetime"

TABLES = [
    Table(
        "jogos", "Jogos",
        "Um jogo por linha: quantos ports as listas trazem e a plataforma em que ele saiu primeiro.",
        ["id"],
        [
            Field("id", S, "Chave do jogo: o nome sem o que a lista põe entre parênteses, sem pontuação e com as grafias niveladas."),
            Field("title", S, "Nome do jogo."),
            Field("origin", S, "Plataforma em que o jogo saiu primeiro. Vazio: não classificado."),
            Field("console", B, "true: console ou fliperama. false: computador, celular ou navegador. Vazio: não classificado."),
            Field("ports", I, "Ports conhecidos, listados ou que já saíram da lista."),
            Field("listed_ports", I, "Ports listados agora."),
            Field("playable_ports", I, "Ports listados agora com versão para abrir no navegador."),
            Field("sources", S, "Catálogos em que o jogo aparece, separados por ponto e vírgula.", lambda r: ";".join(r["sources"])),
            Field("ficha_ids", S, "Fichas curadas do jogo, separadas por ponto e vírgula.", lambda r: ";".join(r["ficha_ids"])),
        ],
        _visible_games,
    ),
    Table(
        "ports", "Ports",
        "Um port por linha: entradas de catálogo que apontam para a mesma versão jogável viram uma só. "
        "O endereço completo não é publicado, só o domínio.",
        ["id"],
        [
            Field("id", S, "Chave do port: a primeira entrada de catálogo, como fonte:chave."),
            Field("game_id", S, "Jogo do port (jogos.id)."),
            Field("title", S, "Título como o catálogo escreve."),
            Field("variant", S, "O que o catálogo põe entre parênteses no fim do título, quando não é só um número."),
            Field("play_host", S, "Domínio da versão jogável. Vazio: só código-fonte."),
            Field("hosting", S, "own: domínio próprio. shared: hospedagem compartilhada (GitHub Pages, itch.io etc.). none: sem versão jogável."),
            Field("source_owner", S, "Dono do repositório do código, quando há."),
            Field("ficha_ids", S, "Fichas curadas ligadas ao port, separadas por ponto e vírgula.", lambda r: ";".join(r["ficha_ids"])),
            Field("first_seen", DT, "Quando a coleta viu o port pela primeira vez (UTC)."),
            Field("first_seen_basis", S, "added: o port chegou depois do primeiro retrato e a data é a da chegada. baseline: já estava no primeiro retrato, e a data é só um teto."),
            Field("listed", B, "Se o port está listado agora."),
            Field("removed_at", DT, "Quando saiu da lista (UTC), se saiu."),
            Field("state", S, "Situação na última conferência: online, unstable, offline ou unverified (o site barrou o robô)."),
            Field("state_since", DT, "Desde quando está nessa situação (UTC)."),
        ],
        _visible_ports,
    ),
    Table(
        "fichas", "Fichas",
        "As fichas curadas: o que cada port distribui, com que direito, e a avaliação editorial. "
        "O endereço para jogar só aparece nas fichas aprovadas.",
        ["id"],
        [
            Field("id", S, "Chave da ficha."),
            Field("title", S, "Nome do jogo, revisado."),
            Field("year", I, "Ano do primeiro lançamento do jogo.", lambda r: r["game"]["year"]),
            Field("platforms", S, "Plataformas originais, separadas por ponto e vírgula.", lambda r: ";".join(r["game"]["platforms"])),
            Field("rights_holder", S, "Dono dos direitos do jogo.", lambda r: r["game"].get("rights_holder")),
            Field("port_name", S, "Nome do port.", lambda r: r["port"].get("name")),
            Field("technique", S, "Como o jogo chegou ao navegador.", lambda r: r["port"]["technique"]),
            Field("rights_status", S, "O que o port distribui: official, free, demo, byo_files (pede a cópia do jogador), bundled (traz o jogo comercial) ou unknown.", lambda r: r["rights"]["status"]),
            Field("curation_state", S, "approved (na vitrine), pending (em análise) ou rejected (só a ficha).", lambda r: r["curation"]["state"]),
            Field("risk", S, "Avaliação editorial do risco de remoção. Não é parecer jurídico.", lambda r: r["curation"].get("risk")),
            Field("play_url", S, "Endereço para jogar. Só nas fichas aprovadas.", lambda r: _approved(r, r["links"].get("play"))),
            Field("source_urls", S, "Fontes da ficha, separadas por espaço.", lambda r: _urls(r["curation"].get("sources", []))),
        ],
        lambda: load_json(ROOT / "data" / "ports.json"),
    ),
    Table(
        "eventos", "Eventos",
        "Fatos datados sobre as fichas, cada um com fonte: lançamentos, notificações de direitos, remoções e quedas.",
        ["id"],
        [
            Field("id", S, "Chave do evento."),
            Field("port_id", S, "Ficha a que o evento se refere (fichas.id)."),
            Field("date", S, "Data com a precisão conhecida: AAAA-MM ou AAAA-MM-DD."),
            Field("date_basis", S, "occurred: dia do fato. reported: dia em que foi noticiado."),
            Field("kind", S, "launch, dmca_notice, removal, outage, restored ou model_change."),
            Field("actor", S, "Quem agiu, quando se sabe."),
            Field("summary", S, "Resumo do fato."),
            Field("source_urls", S, "Fontes, separadas por espaço.", lambda r: _urls(r["sources"])),
        ],
        lambda: load_json(ROOT / "data" / "events.json"),
    ),
    Table(
        "quedas", "Quedas",
        "Cada período fora do ar de uma versão listada, visto pela conferência diária.",
        ["source", "key", "started_at"],
        [
            Field("source", S, "Catálogo."),
            Field("key", S, "Chave da entrada no catálogo."),
            Field("title", S, "Título como o catálogo escreve."),
            Field("play_host", S, "Domínio da versão."),
            Field("started_at", DT, "Conferência em que a queda foi vista (UTC)."),
            Field("started_basis", S, "observed: vista acontecer. before_first_check: já estava fora do ar na primeira conferência."),
            Field("ended_at", DT, "Fim da queda (UTC). Vazio enquanto dura."),
            Field("end_reason", S, "recovered (voltou) ou removed (saiu da lista ainda fora do ar)."),
            Field("hours_down", N, "Horas fora do ar, com a resolução de uma conferência por dia."),
            Field("collective", B, "Se fez parte de uma queda coletiva: três ou mais versões do mesmo domínio na mesma conferência."),
        ],
        _visible_outages,
    ),
    Table(
        "situacao_diaria", "Situação diária",
        "Quantas versões estavam em cada situação em cada conferência.",
        ["source", "run_at"],
        [
            Field("source", S, "Catálogo."),
            Field("run_at", DT, "Conferência (UTC)."),
            Field("checked", I, "Versões conferidas."),
            Field("online", I, "No ar."),
            Field("unstable", I, "Instáveis."),
            Field("offline", I, "Fora do ar."),
            Field("offline_collective", I, "Fora do ar em queda coletiva."),
            Field("offline_isolated", I, "Fora do ar sozinhas."),
            Field("unverified", I, "Não conferidas: o site barrou o robô."),
        ],
        lambda: _gold("daily_status"),
    ),
    Table(
        "evolucao_diaria", "Evolução diária",
        "A lista de cada dia de coleta, refeita a partir do registro de mudanças.",
        ["day"],
        [
            Field("day", "date", "Dia da coleta."),
            Field("ports", I, "Ports listados."),
            Field("console_ports", I, "Ports listados de jogos de console ou fliperama."),
            Field("added", I, "Ports que entraram neste dia."),
            Field("added_console", I, "Dos que entraram, os de console ou fliperama."),
            Field("removed", I, "Ports que saíram neste dia."),
            Field("checked", I, "Versões conferidas na última conferência do dia."),
            Field("offline", I, "Versões fora do ar na última conferência do dia."),
        ],
        lambda: _gold("evolution_daily"),
    ),
    Table(
        "sobrevivencia", "Sobrevivência",
        "Curvas de Kaplan-Meier por dia: quanto tempo uma versão fica sem cair (online) e quanto tempo um port novo fica na lista (listed). "
        "Com poucas semanas de coleta, o fim de cada curva se apoia em poucos casos.",
        ["measure", "day"],
        [
            Field("measure", S, "online: até a primeira queda, para quem estava no ar na primeira conferência. listed: até sair da lista, só para quem chegou depois do primeiro retrato."),
            Field("day", I, "Dias desde o começo da observação."),
            Field("at_risk", I, "Quantos ainda estavam sendo observados no começo do dia."),
            Field("events", I, "Quantos tiveram o evento neste dia."),
            Field("censored", I, "Quantos deixaram de ser observados neste dia sem ter o evento."),
            Field("survival", N, "Fração estimada que ainda não teve o evento ao fim do dia."),
            Field("cohort", I, "Tamanho do grupo acompanhado."),
        ],
        lambda: _gold("survival"),
    ),
]


def _cell(value) -> str:
    if value is None:
        return ""
    if isinstance(value, bool):
        return "true" if value else "false"
    return str(value)


def render_csv(table: Table, rows: list[dict]) -> str:
    buffer = io.StringIO()
    writer = csv.writer(buffer, lineterminator="\n")
    writer.writerow(field.name for field in table.fields)
    for row in sorted(rows, key=lambda r: tuple(_cell(r[k]) for k in table.key)):
        writer.writerow(_cell(field.get(row) if field.get else row[field.name]) for field in table.fields)
    return buffer.getvalue()


def build() -> dict[str, str]:
    """O texto de cada arquivo de docs/dados, pelo nome."""
    rows = {table.name: table.rows() for table in TABLES}
    files = {f"{table.name}.csv": render_csv(table, rows[table.name]) for table in TABLES}
    stamps = [row["run_at"] for row in _gold("daily_status")] + [row["run_at"] for row in _gold("catalog_daily")]
    package = {
        "profile": "tabular-data-package",
        "name": "lokgam",
        "title": "LOKGAM: observatório dos ports de jogos de console para navegador",
        "description": "Ports de jogos que rodam no navegador: o que os catálogos públicos listam, se cada versão continua no ar, "
                       "fichas curadas sobre o que cada port distribui e quanto tempo os ports duram. Atualizado pelos robôs do projeto.",
        "homepage": SITE_URL,
        "updated": max(stamps) if stamps else None,
        "licenses": [{"name": "CC-BY-4.0", "title": "Creative Commons Atribuição 4.0", "path": "https://creativecommons.org/licenses/by/4.0/"}],
        "sources": [{"title": "Repositório da LOKGAM", "path": REPO_URL},
                    {"title": "Catálogos de origem e suas licenças", "path": f"{REPO_URL}/blob/main/data/README.md"}],
        "resources": [
            {
                "name": table.name,
                "title": table.title,
                "description": table.description,
                "path": f"{table.name}.csv",
                "format": "csv",
                "mediatype": "text/csv",
                "encoding": "utf-8",
                "rows": len(rows[table.name]),
                "bytes": len(files[f"{table.name}.csv"].encode("utf-8")),
                "schema": {
                    "fields": [{"name": f.name, "type": f.type, "description": f.description} for f in table.fields],
                    "primaryKey": table.key,
                    "missingValues": [""],
                },
            }
            for table in TABLES
        ],
    }
    files["datapackage.json"] = json.dumps(package, ensure_ascii=False, indent=2) + "\n"
    return files


def write() -> dict:
    """Grava docs/dados e devolve o datapackage, para a página /dados/."""
    files = build()
    OUT.mkdir(parents=True, exist_ok=True)
    for name in sorted(path.name for path in OUT.glob("*.csv")):
        if name not in files:
            (OUT / name).unlink()  # tabela que deixou de existir
    for name, text in files.items():
        (OUT / name).write_text(text, encoding="utf-8")
    return json.loads(files["datapackage.json"])


def main() -> int:
    package = write()
    for resource in package["resources"]:
        print(f"docs/dados/{resource['path']}: {resource['rows']} linhas")
    return 0


if __name__ == "__main__":
    sys.exit(main())
