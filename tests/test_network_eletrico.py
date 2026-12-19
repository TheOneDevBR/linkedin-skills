"""Testes para o motor e CLI de networking do segmento elétrico (lib/network_eletrico)."""
from __future__ import annotations

import datetime as _dt
import io
import json
import sys
import tempfile
import unittest
from contextlib import redirect_stdout
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from lib.network_eletrico import (
    MAX_CONVITE_CHARS,
    adicionar_contatos,
    atualizar_status,
    atualizar_status_lote,
    carregar_pipeline,
    classificar_perfil,
    exportar_crm_leads,
    filtrar_contatos,
    importar_csv_linkedin,
    importar_texto_colado,
    reclassificar_pipeline,
    relatorio_diario,
    resumo_funil,
)
from scripts import network_eletrico as cli_network


class TestNetworkEletrico(unittest.TestCase):
    def test_classificacao_subsegmentos_e_exclusao(self):
        prospect = classificar_perfil(
            "Carlos Eduardo",
            headline="Diretor Técnico — Energia Solar Fotovoltaica e BESS",
            empresa="Helios Engenharia",
            url="https://www.linkedin.com/in/carlos-helios",
        )
        self.assertEqual(prospect["subsegmento"], "solar_bess")
        self.assertEqual(prospect["tier"], "Prospect")
        self.assertGreaterEqual(prospect["score"], 60)
        self.assertLessEqual(len(prospect["convite_conexao"]), MAX_CONVITE_CHARS)

        eng = classificar_perfil(
            "Mariana Lima",
            headline="Engenheira Eletricista | Projetos Elétricos, Subestação e SPDA NBR 5419",
            empresa="ML Projetos Elétricos",
            url="https://www.linkedin.com/in/mariana-spda",
        )
        self.assertIn(eng["subsegmento"], ("engenharia_projetos", "subestacao_media_tensao"))
        self.assertEqual(eng["tier"], "Peer")
        # Não pode inflar manutencao_industrial via "eletricista" dentro de "engenheira eletricista"
        self.assertNotIn("manutencao_industrial", eng["subsegmentos"])

        ve = classificar_perfil(
            "Rafael Souza",
            headline="Gerente de Infraestrutura e Carregador Veicular Wallbox",
            empresa="EletroMove",
        )
        self.assertEqual(ve["subsegmento"], "mobilidade_eletrica")
        self.assertEqual(ve["tier"], "Prospect")

        fora = classificar_perfil(
            "Lucas Marketing",
            headline="Social Media Freelancer & Day Trade",
            empresa="Agência X",
        )
        self.assertEqual(fora["tier"], "Other")
        self.assertLess(fora["score"], 30)

    def test_sem_falso_positivo_art_e_eletricista_e_novas_regras(self):
        # "art" não pode casar dentro de "marketing" ou "startup"
        mkt = classificar_perfil(
            "Julia Nogueira",
            headline="Head de Marketing & Startup Growth",
            empresa="GrowthLab",
        )
        self.assertEqual(mkt["tier"], "Other")
        self.assertEqual(mkt["subsegmento"], "fora_icp")

        # PCH / O&M
        pch = classificar_perfil(
            "Danillo Alves",
            headline="Coordenador de Operação e Manutenção, O&M, Jataí, GO",
            empresa="Brasil PCH S.A.",
            url="https://linkedin.com/in/danillo-pch",
        )
        self.assertEqual(pch["subsegmento"], "manutencao_industrial")
        self.assertEqual(pch["tier"], "Prospect")
        self.assertEqual(pch["regiao"], "GO")

        # Superintendente de Energia -> Aspirational (mesmo com "Diretor" na headline)
        sup = classificar_perfil(
            "Cássio Vieira",
            headline="Superintendente de Energia Diretor Governo de Goias",
            empresa="Governo de Goias",
            url="https://linkedin.com/in/cassio-go",
        )
        self.assertEqual(sup["subsegmento"], "engenharia_projetos")
        self.assertEqual(sup["tier"], "Aspirational")
        self.assertEqual(sup["regiao"], "GO")

        # Site Manager -> Prospect
        site = classificar_perfil(
            "Anderson Willian",
            headline="Engenheiro Eletricista, Energia Solar Fotovoltaica, Site Manager, Brasília, DF",
            empresa="MTEC Energia",
            url="https://linkedin.com/in/anderson-site",
        )
        self.assertEqual(site["tier"], "Prospect")
        self.assertEqual(site["regiao"], "DF")
        self.assertNotIn("manutencao_industrial", site["subsegmentos"])

        # Chefe de vendas Fotovoltaica -> Prospect
        chefe = classificar_perfil(
            "Alexsandro Filho",
            headline="Chefe de vendas na WL Energy, Energia Fotovoltaica, Brasília, DF",
            empresa="WL Energy",
            url="https://linkedin.com/in/alexsandro-wl",
        )
        self.assertEqual(chefe["subsegmento"], "solar_bess")
        self.assertEqual(chefe["tier"], "Prospect")
        self.assertEqual(chefe["regiao"], "DF")

        # Regra composta energia + engenharia
        bc = classificar_perfil(
            "Rafael Borges",
            headline="Gerente de Desenvolvimento, Engenharia, Goiânia, GO",
            empresa="Grupo BC Energia",
            url="https://linkedin.com/in/rafael-bc",
        )
        self.assertEqual(bc["subsegmento"], "engenharia_projetos")
        self.assertEqual(bc["tier"], "Prospect")
        self.assertEqual(bc["regiao"], "GO")

    def test_deteccao_regiao_e_protecao_sigla_mt(self):
        df = classificar_perfil("Ana DF", headline="Projetista Elétrica, Brasília, DF")
        self.assertEqual(df["regiao"], "DF")

        go = classificar_perfil("Bruno GO", headline="Engenheiro Eletricista, Alexânia/GO")
        self.assertEqual(go["regiao"], "GO")

        co = classificar_perfil("Carla MS", headline="Engenheira Eletricista, Campo Grande, MS")
        self.assertEqual(co["regiao"], "Centro-Oeste")

        # MT em elétrica significa Média Tensão, nunca Mato Grosso
        mt = classificar_perfil("Diego MT", headline="Engenheiro Eletricista | Projetos BT/MT e Subestações")
        self.assertEqual(mt["regiao"], "Nacional")

        # Bônus regional DF/GO aplicado sobre perfil ICP equivalente
        nac = classificar_perfil("Diego Nac", headline="Engenheiro Eletricista | Projetos Elétricos")
        df_eq = classificar_perfil("Diego DF", headline="Engenheiro Eletricista | Projetos Elétricos, DF")
        self.assertEqual(df_eq["score"] - nac["score"], 6)

    def test_convite_sempre_menor_que_200_caracteres(self):
        longo = classificar_perfil(
            "Pedro Henrique Alcântara de Bragança Sobrinho Júnior Segundo Terceiro " * 2,
            headline="Diretor Geral de Engenharia Elétrica, Subestações em Média Tensão, SPDA NBR 5419, Energia Solar Fotovoltaica e BESS",
            empresa="Integradora Gigante de Infraestrutura Elétrica e Mobilidade Brasil Ltda",
            url="https://www.linkedin.com/in/pedro-longo",
        )
        self.assertLessEqual(len(longo["convite_conexao"]), MAX_CONVITE_CHARS)
        self.assertTrue(len(longo["convite_conexao"]) > 20)

    def test_importar_csv_linkedin_com_preambulo_e_ptbr(self):
        with tempfile.TemporaryDirectory() as tmp:
            p_en = Path(tmp) / "Connections.csv"
            p_en.write_text(
                "Notes:\n"
                "\"When exporting connections...\"\n"
                "\n"
                "First Name,Last Name,URL,Email Address,Company,Position,Connected On\n"
                "Ana,Silva,https://linkedin.com/in/anasilva,,Volt Solar,Gerente de Engenharia Elétrica,01 Dec 2026\n",
                encoding="utf-8",
            )
            lista_en = importar_csv_linkedin(p_en)
            self.assertEqual(len(lista_en), 1)
            self.assertEqual(lista_en[0]["nome"], "Ana Silva")
            self.assertEqual(lista_en[0]["tier"], "Prospect")

            p_pt = Path(tmp) / "leads.csv"
            p_pt.write_text(
                "Nome;Cargo;Empresa;URL\n"
                "João Eletricista;Eletricista Industrial NR-10;Indústria Beta;https://linkedin.com/in/joao\n",
                encoding="utf-8",
            )
            lista_pt = importar_csv_linkedin(p_pt)
            self.assertEqual(len(lista_pt), 1)
            self.assertEqual(lista_pt[0]["subsegmento"], "manutencao_industrial")
            self.assertEqual(lista_pt[0]["tier"], "Peer")

    def test_pipeline_deduplicacao_janela_24h_e_export_crm(self):
        texto = "\n".join(
            [
                "Roberto Mendes | Diretor de Manutenção Elétrica / Metalúrgica Sul | https://linkedin.com/in/roberto-m",
                "Roberto Mendes | Diretor de Manutenção Elétrica / Metalúrgica Sul | https://linkedin.com/in/roberto-m",
                "Camila Torres | Engenheira Projetista Fotovoltaica / Sol Engenharia | https://linkedin.com/in/camila-t",
                "Eduardo VP | Vice-Presidente de Operações Elétricas / Grupo Energia | https://linkedin.com/in/edu-vp",
            ]
        )
        perfis = importar_texto_colado(texto)
        self.assertEqual(len(perfis), 4)

        with tempfile.TemporaryDirectory() as tmp:
            pipe = Path(tmp) / "pipeline.json"
            contatos, add_n, upd_n = adicionar_contatos(perfis, pipeline_path=pipe)
            self.assertEqual(len(contatos), 3)
            self.assertEqual(add_n, 3)
            self.assertEqual(upd_n, 1)

            t0 = _dt.datetime(2026, 12, 11, 9, 0, 0)
            atualizar_status("roberto-m", "conectado", nota="Aceitou convite", pipeline_path=pipe, agora=t0)
            carregados = carregar_pipeline(pipe)

            # Antes de 24h DM fica em aguardo
            rep_cedo = relatorio_diario(carregados, agora=t0 + _dt.timedelta(hours=6))
            self.assertEqual(len(rep_cedo["dms"]), 0)
            self.assertEqual(len(rep_cedo["aguardando_24h"]), 1)

            # Após 24h DM entra na fila
            rep_24h = relatorio_diario(carregados, agora=t0 + _dt.timedelta(hours=25))
            self.assertEqual(len(rep_24h["dms"]), 1)
            self.assertEqual(rep_24h["dms"][0]["nome"], "Roberto Mendes")

            leads_crm = exportar_crm_leads(carregados, min_score=55)
            self.assertGreaterEqual(len(leads_crm), 2)
            self.assertEqual(leads_crm[0]["origem"], "LinkedIn Network Elétrico")
            self.assertIn("regiao", leads_crm[0])
            self.assertIn("status", leads_crm[0])

    def test_reclassificar_batch_filtros_e_resumo_funil(self):
        with tempfile.TemporaryDirectory() as tmp:
            pipe = Path(tmp) / "pipe.json"
            antigo = [
                {
                    "id": "abc123456789",
                    "nome": "Rafael Borges",
                    "headline": "Gerente de Desenvolvimento, Engenharia, Goiânia, GO",
                    "empresa": "Grupo BC Energia",
                    "url": "https://linkedin.com/in/rafael-bc",
                    "origem": "lista_colada",
                    "subsegmento": "fora_icp",
                    "subsegmento_titulo": "Fora ICP",
                    "score": 42,
                    "tier": "Other",
                    "status": "convite_enviado",
                    "nota": "Nota preservada",
                    "atualizado_em": "2026-12-10T10:00:00",
                    "engajado_em": "2026-12-10T10:00:00",
                },
                {
                    "id": "def987654321",
                    "nome": "Contato Conectado",
                    "headline": "Engenheiro Eletricista Solar, Brasília, DF",
                    "empresa": "Sol DF",
                    "url": "https://linkedin.com/in/contato-df",
                    "origem": "lista_colada",
                    "score": 80,
                    "tier": "Peer",
                    "regiao": "DF",
                    "status": "conectado",
                    "nota": "",
                    "atualizado_em": "2026-12-12T10:00:00",
                    "engajado_em": "2026-12-12T10:00:00",
                },
                {
                    "id": "ghi111222333",
                    "nome": "Contato DM",
                    "headline": "Diretor Solar, São Paulo, SP",
                    "empresa": "SP Solar",
                    "url": "https://linkedin.com/in/contato-sp",
                    "origem": "lista_colada",
                    "score": 85,
                    "tier": "Prospect",
                    "regiao": "Nacional",
                    "status": "dm_enviada",
                    "nota": "",
                    "atualizado_em": "2026-12-12T10:00:00",
                },
                {
                    "id": "jkl444555666",
                    "nome": "Convite Vencido",
                    "headline": "Engenheiro Solar, Goiânia, GO",
                    "empresa": "GO Solar",
                    "url": "https://linkedin.com/in/vencido-go",
                    "origem": "lista_colada",
                    "score": 70,
                    "tier": "Peer",
                    "regiao": "GO",
                    "status": "convite_enviado",
                    "nota": "",
                    "atualizado_em": "2026-12-01T10:00:00",
                },
            ]
            pipe.write_text(json.dumps(antigo, ensure_ascii=False, indent=2), encoding="utf-8")

            res_dry = reclassificar_pipeline(pipe, dry_run=True)
            self.assertEqual(res_dry["promovidos_icp"], 1)
            self.assertEqual(carregar_pipeline(pipe)[0]["tier"], "Other")

            res = reclassificar_pipeline(pipe)
            self.assertEqual(res["total"], 4)
            self.assertEqual(res["promovidos_icp"], 1)

            lista = carregar_pipeline(pipe)
            rafael = next(c for c in lista if c["id"] == "abc123456789")
            self.assertEqual(rafael["tier"], "Prospect")
            self.assertEqual(rafael["regiao"], "GO")
            self.assertEqual(rafael["status"], "convite_enviado")
            self.assertEqual(rafael["nota"], "Nota preservada")
            self.assertEqual(rafael["atualizado_em"], "2026-12-10T10:00:00")
            self.assertEqual(rafael["engajado_em"], "2026-12-10T10:00:00")

            ref = _dt.datetime(2026, 12, 19, 12, 0, 0)
            funil = resumo_funil(lista, agora=ref)
            self.assertEqual(len(funil["dms_atrasadas"]), 1)
            self.assertEqual(len(funil["convites_verificar"]), 1)
            self.assertEqual(len(funil["convites_vencidos"]), 1)
            self.assertEqual(len(funil["dms_followup"]), 1)

            # Filtro por região no daily
            rep_df = relatorio_diario(lista, agora=ref, regioes=["DF"])
            self.assertEqual(len(rep_df["dms"]), 1)
            self.assertEqual(rep_df["dms"][0]["id"], "def987654321")

            # Filtrar contatos
            so_go = filtrar_contatos(lista, regiao="GO", tier="Prospect,Peer")
            self.assertEqual(len(so_go), 2)

            # Atualização em lote
            lote = atualizar_status_lote(["abc123456789", "nao-existe"], "comentado", nota="Em lote", pipeline_path=pipe, agora=ref)
            self.assertEqual(len(lote["atualizados"]), 1)
            self.assertEqual(lote["nao_encontrados"], ["nao-existe"])
            rafael_pos = next(c for c in carregar_pipeline(pipe) if c["id"] == "abc123456789")
            self.assertEqual(rafael_pos["status"], "comentado")
            self.assertEqual(rafael_pos["nota"], "Em lote")

    def test_cli_analyze_daily_list_stats_reclassify_batch_e_export(self):
        with tempfile.TemporaryDirectory() as tmp:
            pipe = Path(tmp) / "pipe.json"
            out_a = io.StringIO()
            with redirect_stdout(out_a):
                rc = cli_network.main(
                    [
                        "analyze",
                        "--text",
                        "Marcos Ferreira | Sócio Integrador Solar BESS Brasília DF / Energia Forte | https://linkedin.com/in/marcos-f\n"
                        "Lucas SP | Diretor Solar São Paulo | https://linkedin.com/in/lucas-sp",
                        "--pipeline",
                        str(pipe),
                    ]
                )
            self.assertEqual(rc, 0)
            self.assertIn("Marcos Ferreira", out_a.getvalue())
            self.assertIn("Prospect", out_a.getvalue())

            out_d = io.StringIO()
            with redirect_stdout(out_d):
                rc_d = cli_network.main(["daily", "--regiao", "DF,GO", "--pipeline", str(pipe)])
            self.assertEqual(rc_d, 0)
            self.assertIn("Marcos Ferreira", out_d.getvalue())
            self.assertNotIn("Lucas SP", out_d.getvalue())

            out_ls = io.StringIO()
            with redirect_stdout(out_ls):
                rc_ls = cli_network.main(["list", "--regiao", "DF", "--json", "--pipeline", str(pipe)])
            self.assertEqual(rc_ls, 0)
            self.assertEqual(len(json.loads(out_ls.getvalue())), 1)

            out_st = io.StringIO()
            with redirect_stdout(out_st):
                rc_st = cli_network.main(["stats", "--pipeline", str(pipe)])
            self.assertEqual(rc_st, 0)
            self.assertIn("Funil de Network", out_st.getvalue())

            out_rec = io.StringIO()
            with redirect_stdout(out_rec):
                rc_rec = cli_network.main(["reclassify", "--dry-run", "--pipeline", str(pipe)])
            self.assertEqual(rc_rec, 0)
            self.assertIn("SIMULAÇÃO", out_rec.getvalue())

            out_bs = io.StringIO()
            with redirect_stdout(out_bs):
                rc_bs = cli_network.main(["batch-status", "--ids", "marcos-f,lucas-sp", "convite_enviado", "--nota", "Lote 1", "--pipeline", str(pipe)])
            self.assertEqual(rc_bs, 0)
            self.assertIn("Atualizados: 2", out_bs.getvalue())

            out_e = io.StringIO()
            with redirect_stdout(out_e):
                rc_e = cli_network.main(["export", "--format", "crm", "--regiao", "DF", "--status", "convite_enviado", "--pipeline", str(pipe)])
            self.assertEqual(rc_e, 0)
            payload = json.loads(out_e.getvalue())
            self.assertEqual(len(payload), 1)
            self.assertEqual(payload[0]["nome"], "Marcos Ferreira")


if __name__ == "__main__":
    unittest.main()
