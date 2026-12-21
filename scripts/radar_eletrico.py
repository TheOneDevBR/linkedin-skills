#!/usr/bin/env python3
"""CLI do radar de notícias e pautas do setor elétrico para o LinkedIn."""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from lib._env import utf8_stdio
from lib.network_eletrico import carregar_pipeline
from lib.radar_eletrico import (
    atualizar_radar,
    carregar_radar,
    coletar_feeds,
    resumo_proativo,
)

utf8_stdio()


def _formatar_brief_markdown(res: dict, erros: list[str] | None = None) -> str:
    linhas = [
        "# Radar de Notícias — Setor Elétrico & Solar",
        "",
        f"- Total de notícias relevantes no radar: **{res['total']}**",
        f"- Pautas exibidas: **{len(res['pautas'])}**",
    ]
    if erros:
        linhas.append(f"- Feeds com falha temporária: **{len(erros)}**")
    if res["por_tema"]:
        linhas.extend(["", "## Por Tema", "", "| Tema | Quantidade |", "|---|---:|"])
        for tema, qtd in sorted(res["por_tema"].items(), key=lambda kv: (-kv[1], kv[0])):
            linhas.append(f"| {tema} | {qtd} |")

    if res["pautas"]:
        linhas.extend(["", "## Top Pautas Proativas"])
        for idx, p in enumerate(res["pautas"], 1):
            data_str = p["publicado_em"][:10] if p.get("publicado_em") else "-"
            linhas.extend(
                [
                    "",
                    f"### {idx}. [{p['score']}] {p['titulo_fonte']}",
                    f"- **Tema:** {p['tema_titulo']} · **Fonte:** {p['fonte']} · **Data:** {data_str}",
                    f"- **Gancho ({len(p['gancho'])} chars):** `{p['gancho']}`",
                    f"- **Fórmula:** {p['formula_sugerida']}",
                    f"- **Ângulo de campo:** {p['angulo_campo']}",
                    f"- **Fechamento:** {p['pergunta_fechamento']}",
                    f"- **Regra de link:** {p['instrucao_link']}",
                ]
            )
            if p["contatos_para_engajar"]:
                nomes = ", ".join(
                    f"{c['nome']} ({c['tier']} · {c['regiao']})" for c in p["contatos_para_engajar"]
                )
                linhas.append(f"- **Contatos do pipeline para engajar:** {nomes}")
    if erros:
        linhas.extend(["", "## Avisos de Coleta"])
        for e in erros:
            linhas.append(f"- `{e}`")
    return "\n".join(linhas)


def _formatar_pautas_markdown(res: dict) -> str:
    linhas = ["# Pautas Prontas para Rascunho — LinkedIn Setor Elétrico", ""]
    if not res["pautas"]:
        linhas.append("Nenhuma notícia encontrada no radar. Execute `fetch` primeiro.")
        return "\n".join(linhas)
    for idx, p in enumerate(res["pautas"], 1):
        linhas.extend(
            [
                f"## Pauta {idx} — {p['tema_titulo']} (score {p['score']})",
                f"- **Notícia:** {p['titulo_fonte']} ({p['fonte']})",
                f"- **Fórmula:** {p['formula_sugerida']}",
                f"- **Gancho:** {p['gancho']}",
                f"- **Conexão com campo:** {p['angulo_campo']}",
                f"- **Pergunta final:** {p['pergunta_fechamento']}",
                f"- **1º comentário:** {p['link'] or '-'}",
                "",
            ]
        )
    return "\n".join(linhas).rstrip()


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Radar de notícias do setor elétrico para proatividade no LinkedIn")
    sub = parser.add_subparsers(dest="cmd", required=True)

    p_f = sub.add_parser("fetch", help="Coleta feeds RSS/Atom públicos e atualiza o radar local")
    p_f.add_argument("--days", type=int, default=14)
    p_f.add_argument("--min-score", type=int, default=25)
    p_f.add_argument("--limit", type=int, default=30)
    p_f.add_argument("--timeout", type=int, default=10)
    p_f.add_argument("--radar", help="Caminho alternativo para o JSON do radar")
    p_f.add_argument("--pipeline", help="Caminho alternativo para o JSON do pipeline")
    p_f.add_argument("--json", action="store_true")

    p_b = sub.add_parser("brief", help="Exibe briefing proativo com notícias e contatos aderentes")
    p_b.add_argument("--top", type=int, default=8)
    p_b.add_argument("--tema", help="Filtra por slug de tema (ex.: solar_bess)")
    p_b.add_argument("--radar")
    p_b.add_argument("--pipeline")
    p_b.add_argument("--json", action="store_true")

    p_p = sub.add_parser("pautas", help="Gera pautas estruturadas prontas para rascunho")
    p_p.add_argument("--top", type=int, default=3)
    p_p.add_argument("--tema")
    p_p.add_argument("--radar")
    p_p.add_argument("--pipeline")
    p_p.add_argument("--json", action="store_true")

    args = parser.parse_args(argv)
    radar_path = Path(args.radar) if getattr(args, "radar", None) else None
    pipe_path = Path(args.pipeline) if getattr(args, "pipeline", None) else None

    if args.cmd == "fetch":
        coletadas, erros = coletar_feeds(
            dias=args.days,
            min_score=args.min_score,
            timeout=args.timeout,
        )
        if args.limit > 0:
            coletadas = coletadas[: args.limit]
        todas, add_n, upd_n = atualizar_radar(coletadas, path=radar_path)
        contatos = carregar_pipeline(pipe_path)
        res = resumo_proativo(todas, contatos_pipeline=contatos, top=min(8, max(1, len(todas))))
        if args.json:
            print(
                json.dumps(
                    {"adicionadas": add_n, "atualizadas": upd_n, "erros": erros, **res},
                    ensure_ascii=False,
                    indent=2,
                )
            )
        else:
            print(f"Coleta concluída: +{add_n} nova(s), {upd_n} atualizada(s), {len(erros)} erro(s) de feed.")
            print("")
            print(_formatar_brief_markdown(res, erros=erros))
        return 0

    noticias = carregar_radar(radar_path)
    if args.tema:
        alvo = args.tema.strip().lower()
        noticias = [n for n in noticias if n.get("tema") == alvo or alvo in (n.get("temas") or [])]
    contatos = carregar_pipeline(pipe_path)
    res = resumo_proativo(noticias, contatos_pipeline=contatos, top=args.top)

    if args.json:
        print(json.dumps(res, ensure_ascii=False, indent=2))
    elif args.cmd == "brief":
        print(_formatar_brief_markdown(res))
    else:
        print(_formatar_pautas_markdown(res))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
