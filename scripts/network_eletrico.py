#!/usr/bin/env python3
"""CLI de networking e prospecção para o segmento elétrico no LinkedIn."""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from lib._env import utf8_stdio
from lib.network_eletrico import (
    VALID_STATUSES,
    adicionar_contatos,
    atualizar_status,
    atualizar_status_lote,
    carregar_pipeline,
    exportar_crm_leads,
    filtrar_contatos,
    importar_csv_linkedin,
    importar_engajadores_post,
    importar_texto_colado,
    reclassificar_pipeline,
    relatorio_diario,
    resumo_funil,
)

utf8_stdio()


def _formatar_analise_markdown(contatos: list[dict]) -> str:
    linhas = [
        "# Análise de Network — Segmento Elétrico",
        "",
        f"Total analisado: **{len(contatos)}** perfil(is)",
        "",
        "| Score | Tier | Região | Status | Nome | Sub-segmento | Headline / Empresa |",
        "|---:|---|---|---|---|---|---|",
    ]
    for c in sorted(contatos, key=lambda x: (-int(x.get("score") or 0), x.get("nome", ""))):
        info = f"{c.get('headline', '')} / {c.get('empresa', '')}".strip(" /")
        linhas.append(
            f"| {c['score']} | {c['tier']} | {c.get('regiao', 'Nacional')} | "
            f"{c.get('status', 'novo')} | {c['nome']} | {c['subsegmento_titulo']} | {info or '-'} |"
        )
    elegiveis = [
        c
        for c in sorted(contatos, key=lambda x: (-int(x.get("score") or 0), x.get("nome", "")))
        if c.get("tier") != "Other"
    ][:10]
    if elegiveis:
        linhas.extend(["", "## Sugestões prontas para aprovação (até 200 caracteres no convite)"])
        for c in elegiveis:
            linhas.extend(
                [
                    "",
                    f"### {c['nome']} — {c['tier']} (score {c['score']}, {c.get('regiao', 'Nacional')}, {c['subsegmento_titulo']})",
                    f"- Convite ({len(c['convite_conexao'])} chars): `{c['convite_conexao']}`",
                    f"- Comentário sugerido: {c['sugestao_comentario']}",
                ]
            )
    linhas.append("")
    linhas.append("_Modo rascunho: revise e aprove manualmente antes de enviar no LinkedIn._")
    return "\n".join(linhas)


def _formatar_lista_markdown(contatos: list[dict]) -> str:
    linhas = [
        "# Lista de Contatos — Segmento Elétrico",
        "",
        f"Total encontrado: **{len(contatos)}** contato(s)",
        "",
        "| ID | Score | Tier | Região | Status | Nome | Sub-segmento | Empresa |",
        "|---|---:|---|---|---|---|---|---|",
    ]
    for c in contatos:
        linhas.append(
            f"| `{c.get('id', '')}` | {c.get('score', 0)} | {c.get('tier', 'Other')} | "
            f"{c.get('regiao', 'Nacional')} | {c.get('status', 'novo')} | {c.get('nome', '')} | "
            f"{c.get('subsegmento_titulo', 'Fora ICP')} | {c.get('empresa', '') or '-'} |"
        )
    return "\n".join(linhas)


def _formatar_tabela_contagem(titulo: str, dados: dict[str, int]) -> list[str]:
    linhas = ["", f"## {titulo}", "", "| Categoria | Quantidade |", "|---|---:|"]
    for chave, valor in sorted(dados.items(), key=lambda kv: (-kv[1], kv[0])):
        linhas.append(f"| {chave} | {valor} |")
    return linhas


def _formatar_stats(stats: dict) -> str:
    linhas = [
        "# Funil de Network — Segmento Elétrico",
        "",
        f"- Total no pipeline: **{stats['total']}**",
        f"- DMs na janela quente (24–72h): **{len(stats['dms_janela_quente'])}**",
        f"- DMs atrasadas (>72h): **{len(stats['dms_atrasadas'])}**",
        f"- Convites pendentes para verificar (5–14 dias): **{len(stats['convites_verificar'])}**",
        f"- Convites vencidos para avaliar retirada (14+ dias): **{len(stats['convites_vencidos'])}**",
        f"- DMs para follow-up (5+ dias): **{len(stats['dms_followup'])}**",
    ]
    linhas.extend(_formatar_tabela_contagem("Por Status", stats["totais_por_status"]))
    linhas.extend(_formatar_tabela_contagem("Por Tier", stats["totais_por_tier"]))
    linhas.extend(_formatar_tabela_contagem("Por Região", stats["totais_por_regiao"]))
    linhas.extend(_formatar_tabela_contagem("Por Sub-segmento", stats["resumo_por_subsegmento"]))

    if stats["dms_atrasadas"]:
        linhas.extend(["", "## Alerta: DMs atrasadas (>72h)"])
        for c in stats["dms_atrasadas"]:
            linhas.append(f"- **{c['nome']}** ({c.get('regiao', 'Nacional')} · {c['tier']}) — `{c.get('id', '')}`")
    if stats["convites_verificar"]:
        linhas.extend(["", "## Auditoria: Convites pendentes (5–14 dias)"])
        for c in stats["convites_verificar"]:
            linhas.append(f"- **{c['nome']}** ({c.get('regiao', 'Nacional')} · {c['tier']}) — {c.get('atualizado_em', '')[:10]}")
    if stats["convites_vencidos"]:
        linhas.extend(["", "## Auditoria: Convites vencidos (14+ dias)"])
        for c in stats["convites_vencidos"]:
            linhas.append(f"- **{c['nome']}** ({c.get('regiao', 'Nacional')} · {c['tier']}) — {c.get('atualizado_em', '')[:10]}")
    if stats["dms_followup"]:
        linhas.extend(["", "## Follow-up: DMs enviadas há 5+ dias"])
        for c in stats["dms_followup"]:
            linhas.append(f"- **{c['nome']}** ({c.get('regiao', 'Nacional')} · {c['tier']}) — {c.get('atualizado_em', '')[:10]}")
    return "\n".join(linhas)


def _formatar_diario(rep: dict) -> str:
    linhas = [
        "# Fila Diária de Network — Segmento Elétrico",
        "",
        f"- Total no pipeline: **{rep['total']}**",
        f"- Convites sugeridos hoje (Prospect/Peer): **{len(rep['convites'])}**",
        f"- Comentários técnicos hoje (Aspirational/Peer): **{len(rep['comentarios'])}**",
        f"- DMs liberadas (>24h de aquecimento): **{len(rep['dms'])}**",
        f"- Em aquecimento (<24h): **{len(rep['aguardando_24h'])}**",
        f"- DMs atrasadas (>72h): **{len(rep.get('dms_atrasadas', []))}**",
        f"- Convites pendentes há 5+ dias: **{len(rep.get('convites_verificar', []))}**",
        f"- Convites vencidos (14+ dias): **{len(rep.get('convites_vencidos', []))}**",
        f"- DMs para follow-up (5+ dias): **{len(rep.get('dms_followup', []))}**",
    ]
    if rep["convites"]:
        linhas.extend(["", "## 1. Convites de conexão para aprovar"])
        for c in rep["convites"]:
            linhas.append(
                f"- **{c['nome']}** ({c['tier']} · {c['score']} · {c.get('regiao', 'Nacional')}) — `{c['convite_conexao']}`"
            )
    if rep["comentarios"]:
        linhas.extend(["", "## 2. Perfis para comentar tecnicamente"])
        for c in rep["comentarios"]:
            linhas.append(
                f"- **{c['nome']}** ({c['subsegmento_titulo']} · {c.get('regiao', 'Nacional')}) — {c['sugestao_comentario']}"
            )
    if rep["dms"]:
        linhas.extend(["", "## 3. DMs pós-aquecimento (24h+)"])
        for c in rep["dms"]:
            linhas.append(f"- **{c['nome']}** ({c['subsegmento_titulo']} · {c.get('regiao', 'Nacional')}) — `{c['abertura_dm']}`")
    if rep.get("dms_atrasadas"):
        linhas.extend(["", "## 4. DMs atrasadas (>72h)"])
        for c in rep["dms_atrasadas"]:
            linhas.append(
                f"- **{c['nome']}** ({c['tier']} · {c.get('regiao', 'Nacional')}) — `{c['abertura_dm']}`"
            )
    if rep.get("convites_verificar"):
        linhas.extend(["", "## 5. Convites pendentes há 5+ dias"])
        for c in rep["convites_verificar"]:
            linhas.append(
                f"- **{c['nome']}** ({c['tier']} · {c.get('regiao', 'Nacional')}) — enviado em {c.get('atualizado_em', '')[:10]}"
            )
    if rep.get("convites_vencidos"):
        linhas.extend(["", "## 6. Convites vencidos (14+ dias)"])
        for c in rep["convites_vencidos"]:
            linhas.append(
                f"- **{c['nome']}** ({c['tier']} · {c.get('regiao', 'Nacional')}) — enviado em {c.get('atualizado_em', '')[:10]}"
            )
    if rep.get("dms_followup"):
        linhas.extend(["", "## 7. DMs para follow-up (5+ dias)"])
        for c in rep["dms_followup"]:
            linhas.append(
                f"- **{c['nome']}** ({c['tier']} · {c.get('regiao', 'Nacional')}) — enviada em {c.get('atualizado_em', '')[:10]}"
            )
    linhas.append("")
    linhas.append("_Nenhuma ação é enviada automaticamente sem sua aprovação._")
    return "\n".join(linhas)


def _formatar_reclassificacao(res: dict) -> str:
    modo = "SIMULAÇÃO (dry-run)" if res.get("dry_run") else "APLICADA"
    linhas = [
        f"# Reclassificação do Pipeline ({modo})",
        "",
        f"- Total analisado: **{res['total']}**",
        f"- Registros alterados: **{res['alterados']}**",
        f"- Promovidos de `Other` para ICP: **{res['promovidos_icp']}**",
        f"- Mudanças de tier: **{len(res['mudancas_tier'])}**",
    ]
    if res["mudancas_tier"]:
        linhas.extend(["", "| Nome | De | Para | Score | Sub-segmento | Região |", "|---|---|---|---:|---|---|"])
        for m in res["mudancas_tier"]:
            linhas.append(
                f"| {m['nome']} | {m['de']} | {m['para']} | {m['score_antes']} -> {m['score_depois']} | "
                f"{m['subsegmento']} | {m['regiao']} |"
            )
    return "\n".join(linhas)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Agente de networking LinkedIn para o segmento elétrico")
    sub = parser.add_subparsers(dest="cmd", required=True)

    p_an = sub.add_parser("analyze", help="Classifica perfis de lista colada, CSV ou URL de post")
    src = p_an.add_mutually_exclusive_group(required=True)
    src.add_argument("--text", help="Lista colada de perfis (uma pessoa por linha)")
    src.add_argument("--file", help="Arquivo texto com lista de perfis")
    src.add_argument("--csv", help="Caminho para CSV exportado do LinkedIn (Connections.csv)")
    src.add_argument("--post-url", help="URL de post do LinkedIn (requer APIFY_TOKEN no .env)")
    p_an.add_argument("--max-items", type=int, default=100)
    p_an.add_argument("--pipeline", help="Caminho alternativo para o JSON do pipeline")
    p_an.add_argument("--dry-run", action="store_true", help="Não grava no pipeline local")
    p_an.add_argument("--json", action="store_true", help="Saída em JSON")

    p_day = sub.add_parser("daily", help="Gera a fila diária segura de networking")
    p_day.add_argument("--pipeline")
    p_day.add_argument("--max-invites", type=int, default=15)
    p_day.add_argument("--max-comments", type=int, default=8)
    p_day.add_argument("--max-dms", type=int, default=10)
    p_day.add_argument("--regiao", help="Filtra fila por região (ex.: DF,GO)")
    p_day.add_argument("--json", action="store_true")

    p_st = sub.add_parser("status", help="Atualiza status de um contato no pipeline")
    p_st.add_argument("query", help="ID, URL ou parte do nome do contato")
    p_st.add_argument("novo_status", choices=VALID_STATUSES)
    p_st.add_argument("--nota", default="")
    p_st.add_argument("--pipeline")

    p_bs = sub.add_parser("batch-status", help="Atualiza status de múltiplos contatos de uma vez")
    bs_src = p_bs.add_mutually_exclusive_group(required=True)
    bs_src.add_argument("--ids", help="Lista de IDs/nomes/URLs separados por vírgula")
    bs_src.add_argument("--file", help="Arquivo com um ID/nome/URL por linha")
    p_bs.add_argument("novo_status", choices=VALID_STATUSES)
    p_bs.add_argument("--nota", default="")
    p_bs.add_argument("--pipeline")
    p_bs.add_argument("--json", action="store_true")

    p_ls = sub.add_parser("list", help="Lista contatos filtrados do pipeline")
    p_ls.add_argument("--status", help="Filtra por status (separados por vírgula)")
    p_ls.add_argument("--tier", help="Filtra por tier (ex.: Prospect,Peer)")
    p_ls.add_argument("--regiao", help="Filtra por região (ex.: DF,GO)")
    p_ls.add_argument("--subsegmento", help="Filtra por slug de sub-segmento (ex.: solar_bess)")
    p_ls.add_argument("--search", help="Busca textual em nome, headline, empresa ou nota")
    p_ls.add_argument("--min-score", type=int, default=0)
    p_ls.add_argument("--pipeline")
    p_ls.add_argument("--json", action="store_true")

    p_stat = sub.add_parser("stats", help="Exibe funil completo e alertas de follow-up")
    p_stat.add_argument("--pipeline")
    p_stat.add_argument("--json", action="store_true")

    p_rec = sub.add_parser("reclassify", help="Reclassifica o pipeline preservando status e datas")
    p_rec.add_argument("--dry-run", action="store_true")
    p_rec.add_argument("--pipeline")
    p_rec.add_argument("--json", action="store_true")

    p_ex = sub.add_parser("export", help="Exporta contatos qualificados")
    p_ex.add_argument("--format", choices=("markdown", "json", "crm"), default="crm")
    p_ex.add_argument("--min-score", type=int, default=55)
    p_ex.add_argument("--regiao", help="Filtra por região (ex.: DF,GO)")
    p_ex.add_argument("--status", help="Filtra por status (ex.: conectado,dm_enviada)")
    p_ex.add_argument("--pipeline")

    args = parser.parse_args(argv)
    pipe_path = Path(args.pipeline) if getattr(args, "pipeline", None) else None

    if args.cmd == "analyze":
        if args.text:
            contatos = importar_texto_colado(args.text)
        elif args.file:
            contatos = importar_texto_colado(Path(args.file).read_text(encoding="utf-8"))
        elif args.csv:
            contatos = importar_csv_linkedin(args.csv)
        else:
            contatos = importar_engajadores_post(args.post_url, max_items=args.max_items)

        if not args.dry_run and contatos:
            adicionar_contatos(contatos, pipeline_path=pipe_path)

        if args.json:
            print(json.dumps(contatos, ensure_ascii=False, indent=2))
        else:
            print(_formatar_analise_markdown(contatos))
        return 0

    if args.cmd == "daily":
        contatos = carregar_pipeline(pipe_path)
        rep = relatorio_diario(
            contatos,
            limite_convites=args.max_invites,
            limite_comentarios=args.max_comments,
            limite_dms=args.max_dms,
            regioes=args.regiao,
        )
        if args.json:
            print(json.dumps(rep, ensure_ascii=False, indent=2))
        else:
            print(_formatar_diario(rep))
        return 0

    if args.cmd == "status":
        atualizado = atualizar_status(args.query, args.novo_status, nota=args.nota, pipeline_path=pipe_path)
        print(f"Atualizado: {atualizado['nome']} -> {atualizado['status']} ({atualizado['atualizado_em']})")
        return 0

    if args.cmd == "batch-status":
        if args.ids:
            itens = [p.strip() for p in args.ids.split(",") if p.strip()]
        else:
            itens = [ln.strip() for ln in Path(args.file).read_text(encoding="utf-8").splitlines() if ln.strip()]
        res = atualizar_status_lote(itens, args.novo_status, nota=args.nota, pipeline_path=pipe_path)
        if args.json:
            print(json.dumps(res, ensure_ascii=False, indent=2))
        else:
            print(f"Atualizados: {len(res['atualizados'])} | Não encontrados: {len(res['nao_encontrados'])}")
            for c in res["atualizados"]:
                print(f"- {c['nome']} -> {c['status']} ({c['atualizado_em']})")
            for miss in res["nao_encontrados"]:
                print(f"- [não encontrado] {miss}")
        return 0

    if args.cmd == "list":
        contatos = carregar_pipeline(pipe_path)
        filtrados = filtrar_contatos(
            contatos,
            status=args.status,
            tier=args.tier,
            regiao=args.regiao,
            subsegmento=args.subsegmento,
            busca=args.search,
            min_score=args.min_score,
        )
        if args.json:
            print(json.dumps(filtrados, ensure_ascii=False, indent=2))
        else:
            print(_formatar_lista_markdown(filtrados))
        return 0

    if args.cmd == "stats":
        contatos = carregar_pipeline(pipe_path)
        st = resumo_funil(contatos)
        if args.json:
            print(json.dumps(st, ensure_ascii=False, indent=2))
        else:
            print(_formatar_stats(st))
        return 0

    if args.cmd == "reclassify":
        res = reclassificar_pipeline(pipeline_path=pipe_path, dry_run=args.dry_run)
        if args.json:
            print(json.dumps(res, ensure_ascii=False, indent=2))
        else:
            print(_formatar_reclassificacao(res))
        return 0

    if args.cmd == "export":
        contatos = carregar_pipeline(pipe_path)
        filtrados = filtrar_contatos(
            contatos,
            status=args.status,
            regiao=args.regiao,
            min_score=args.min_score,
        )
        if args.format == "crm":
            print(json.dumps(exportar_crm_leads(filtrados, min_score=args.min_score), ensure_ascii=False, indent=2))
        elif args.format == "json":
            print(json.dumps(filtrados, ensure_ascii=False, indent=2))
        else:
            print(_formatar_analise_markdown(filtrados))
        return 0

    return 0


if __name__ == "__main__":
    raise SystemExit(main())
