"""Testes offline para o radar de notícias do setor elétrico (lib/radar_eletrico)."""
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

from lib.radar_eletrico import (
    atualizar_cursos,
    atualizar_radar,
    gerar_pauta_linkedin,
    parse_rss_xml,
    pontuar_curso,
    pontuar_noticia,
    resumo_cursos,
    resumo_proativo,
)
from scripts import radar_eletrico as cli_radar


class TestRadarEletrico(unittest.TestCase):
    def test_parse_rss_e_atom_e_xml_com_ampersand(self):
        rss = b"""<?xml version="1.0" encoding="UTF-8"?>
        <rss version="2.0"><channel><title>Teste</title>
          <item>
            <title>ANEEL & GD: novas regras para BESS no SCEE</title>
            <link>https://exemplo.com/ren-1191</link>
            <description>&lt;p&gt;Resolucao sobre &lt;b&gt;geracao distribuida&lt;/b&gt; e baterias.&lt;/p&gt;</description>
            <pubDate>Fri, 18 Dec 2026 10:00:00 -0300</pubDate>
          </item>
        </channel></rss>"""
        itens = parse_rss_xml(rss, fonte="Canal Teste")
        self.assertEqual(len(itens), 1)
        self.assertIn("ANEEL", itens[0]["titulo"])
        self.assertNotIn("<p>", itens[0]["resumo"])
        self.assertTrue(itens[0]["publicado_em"].startswith("2026-12-18"))

        atom = b"""<?xml version="1.0" encoding="UTF-8"?>
        <feed xmlns="http://www.w3.org/2005/Atom">
          <entry>
            <title>Recarga veicular em condominios exige adequacao NBR 5410</title>
            <link href="https://exemplo.com/recarga-ve"/>
            <summary>Infraestrutura de wallbox e aumento de carga.</summary>
            <updated>2026-12-19T12:00:00Z</updated>
          </entry>
        </feed>"""
        itens_atom = parse_rss_xml(atom, fonte="Atom Teste")
        self.assertEqual(len(itens_atom), 1)
        self.assertEqual(itens_atom[0]["link"], "https://exemplo.com/recarga-ve")

    def test_pontuacao_relevantes_vs_irrelevantes(self):
        ref = _dt.datetime(2026, 12, 20, 12, 0, 0)
        n_aneel = pontuar_noticia(
            "ANEEL publica REN 1.191 com regras para baterias no SCEE e geracao distribuida",
            resumo="Prazo de regularizacao MMGD ate 2027.",
            fonte="Canal",
            link="https://ex.com/1",
            publicado_em="2026-12-18T10:00:00",
            agora=ref,
        )
        self.assertTrue(n_aneel["relevante"])
        self.assertGreaterEqual(n_aneel["score"], 60)
        self.assertIn("regulatorio_gd_aneel", n_aneel["temas"])

        n_ve = pontuar_noticia(
            "Recarga veicular em condominio exige adequacao e wallbox",
            publicado_em="2026-12-17T09:00:00",
            agora=ref,
        )
        self.assertTrue(n_ve["relevante"])
        self.assertEqual(n_ve["tema"], "mobilidade_eletrica")

        n_curt = pontuar_noticia(
            "Curtailment em usina solar pressiona operacao no ONS",
            publicado_em="2026-12-16T09:00:00",
            agora=ref,
        )
        self.assertTrue(n_curt["relevante"])
        self.assertIn("curtailment_rede", n_curt["temas"])

        n_gas = pontuar_noticia(
            "O ano que nao terminou para a agenda do gas natural na ANP e petroleo",
            publicado_em="2026-12-19T12:00:00",
            agora=ref,
        )
        self.assertFalse(n_gas["relevante"])
        self.assertEqual(n_gas["tema"], "fora_escopo")
        self.assertEqual(n_gas["score"], 0)

    def test_deduplicacao_pauta_e_cli(self):
        ref = _dt.datetime(2026, 12, 20, 12, 0, 0)
        n1 = pontuar_noticia(
            "Leilao BESS e armazenamento de energia em baterias LFP - Portal Energia",
            resumo="Novos contratos de capacidade para horario de ponta.",
            fonte="Portal",
            link="https://ex.com/bess-1",
            publicado_em="2026-12-18T12:00:00",
            agora=ref,
        )
        contatos = [
            {
                "id": "c1",
                "nome": "Renato Ferreira",
                "tier": "Peer",
                "regiao": "Nacional",
                "subsegmento": "solar_bess",
                "subsegmentos": ["solar_bess"],
                "subsegmento_titulo": "Solar & BESS",
                "score": 86,
                "status": "dm_enviada",
            },
            {
                "id": "c2",
                "nome": "Contato Fora",
                "tier": "Other",
                "regiao": "GO",
                "subsegmento": "fora_icp",
                "score": 42,
                "status": "novo",
            },
        ]

        pauta = gerar_pauta_linkedin(n1, contatos_pipeline=contatos)
        self.assertLessEqual(len(pauta["gancho"]), 210)
        self.assertFalse(pauta["gancho"].endswith("?"))
        self.assertEqual(pauta["gancho"].count("—"), 0)
        self.assertEqual(len(pauta["contatos_para_engajar"]), 1)
        self.assertEqual(pauta["contatos_para_engajar"][0]["nome"], "Renato Ferreira")

        with tempfile.TemporaryDirectory() as tmp:
            radar_path = Path(tmp) / "radar.json"
            pipe_path = Path(tmp) / "pipe.json"
            pipe_path.write_text(json.dumps(contatos, ensure_ascii=False), encoding="utf-8")

            todas, add_n, upd_n = atualizar_radar([n1, n1], path=radar_path)
            self.assertEqual(len(todas), 1)
            self.assertEqual(add_n, 1)
            self.assertEqual(upd_n, 1)

            res = resumo_proativo(todas, contatos_pipeline=contatos, top=3)
            self.assertEqual(res["total"], 1)

            out_b = io.StringIO()
            with redirect_stdout(out_b):
                rc_b = cli_radar.main(["brief", "--radar", str(radar_path), "--pipeline", str(pipe_path)])
            self.assertEqual(rc_b, 0)
            self.assertIn("Radar de Notícias", out_b.getvalue())
            self.assertIn("Renato Ferreira", out_b.getvalue())

            out_p = io.StringIO()
            with redirect_stdout(out_p):
                rc_p = cli_radar.main(["pautas", "--top", "1", "--json", "--radar", str(radar_path), "--pipeline", str(pipe_path)])
            self.assertEqual(rc_p, 0)
            payload = json.loads(out_p.getvalue())
            self.assertEqual(len(payload["pautas"]), 1)

    def test_pontuar_curso_relevantes_vs_irrelevantes(self):
        ref = _dt.datetime(2026, 12, 20, 12, 0, 0)
        c_bim = pontuar_curso(
            "SENAI abre vagas gratuitas em curso de Revit MEP e BIM para projetista elétrico",
            resumo="Capacitação EAD com certificado gratuito.",
            fonte="Portal Educação",
            link="https://ex.com/curso-bim",
            publicado_em="2026-12-15T10:00:00",
            agora=ref,
        )
        self.assertTrue(c_bim["relevante"])
        self.assertTrue(c_bim["gratuito_confirmado"])
        self.assertEqual(c_bim["area"], "bim_revit_eplan")
        self.assertGreaterEqual(c_bim["score"], 65)

        c_bess = pontuar_curso(
            "Curso gratuito de energia solar fotovoltaica e armazenamento BESS pelo MEC",
            publicado_em="2026-12-10T10:00:00",
            agora=ref,
        )
        self.assertTrue(c_bess["relevante"])
        self.assertTrue(c_bess["gratuito_confirmado"])
        self.assertEqual(c_bess["area"], "bess_solar")

        c_ccee = pontuar_curso(
            "CCEE oferece capacitação gratuita online sobre mercado livre de energia",
            publicado_em="2026-12-18T10:00:00",
            agora=ref,
        )
        self.assertTrue(c_ccee["relevante"])
        self.assertTrue(c_ccee["gratuito_confirmado"])
        self.assertEqual(c_ccee["area"], "mercado_livre_regulatorio")

        c_om = pontuar_curso(
            "SENAI abre curso gratuito de O&amp;M e manutenção preventiva de usinas fotovoltaicas",
            resumo="Inclui termografia e comissionamento de inversores.",
            publicado_em="2026-12-16T10:00:00",
            agora=ref,
        )
        self.assertTrue(c_om["relevante"])
        self.assertTrue(c_om["gratuito_confirmado"])
        self.assertEqual(c_om["area"], "om_manutencao")
        self.assertIn("bess_solar", c_om["areas"])
        self.assertGreaterEqual(c_om["score"], 80)

        c_automotiva = pontuar_curso(
            "Curso gratuito de manutenção automotiva e funilaria",
            publicado_em="2026-12-16T10:00:00",
            agora=ref,
        )
        self.assertFalse(c_automotiva["relevante"])

        c_petroleo = pontuar_curso(
            "Curso gratuito de petróleo e óleo e gás na ANP",
            publicado_em="2026-12-19T10:00:00",
            agora=ref,
        )
        self.assertFalse(c_petroleo["relevante"])
        self.assertEqual(c_petroleo["area"], "fora_escopo")
        self.assertEqual(c_petroleo["score"], 0)

        c_futebol = pontuar_curso(
            "Campeonato de futebol tem ingressos gratuitos neste domingo",
            publicado_em="2026-12-19T10:00:00",
            agora=ref,
        )
        self.assertFalse(c_futebol["relevante"])
        self.assertEqual(c_futebol["area"], "fora_escopo")

        c_sem_curso = pontuar_curso(
            "Empresa inaugura nova usina solar fotovoltaica no Nordeste",
            publicado_em="2026-12-19T10:00:00",
            agora=ref,
        )
        self.assertFalse(c_sem_curso["relevante"])
        self.assertEqual(c_sem_curso["area"], "fora_escopo")

    def test_atualizar_cursos_e_cli(self):
        ref = _dt.datetime(2026, 12, 20, 12, 0, 0)
        c1 = pontuar_curso(
            "Curso gratuito de Revit MEP e BIM elétrico",
            fonte="Portal",
            link="https://ex.com/revit-1",
            publicado_em="2026-12-18T12:00:00",
            agora=ref,
        )
        c2 = pontuar_curso(
            "CCEE lança treinamento gratuito sobre ACL e mercado livre",
            fonte="CCEE",
            link="https://ex.com/ccee-1",
            publicado_em="2026-12-17T12:00:00",
            agora=ref,
        )

        with tempfile.TemporaryDirectory() as tmp:
            cursos_path = Path(tmp) / "radar-cursos.json"
            todos, add_n, upd_n = atualizar_cursos([c1, c1, c2], path=cursos_path)
            self.assertEqual(len(todos), 2)
            self.assertEqual(add_n, 2)
            self.assertEqual(upd_n, 1)

            res_all = resumo_cursos(todos, top=10)
            self.assertEqual(res_all["total_oportunidades"], 2)
            self.assertEqual(res_all["total_permanentes"], 16)

            res_om = resumo_cursos(todos, top=10, area="om_manutencao")
            self.assertEqual(res_om["total_oportunidades"], 0)
            self.assertEqual(len(res_om["permanentes"]), 6)
            self.assertTrue(all(p["area"] == "om_manutencao" for p in res_om["permanentes"]))

            res_bim = resumo_cursos(todos, top=10, area="bim_revit_eplan")
            self.assertEqual(res_bim["total_oportunidades"], 1)
            self.assertTrue(all(p["area"] == "bim_revit_eplan" for p in res_bim["permanentes"]))

            out_md = io.StringIO()
            with redirect_stdout(out_md):
                rc_md = cli_radar.main(["cursos", "--cursos", str(cursos_path)])
            self.assertEqual(rc_md, 0)
            self.assertIn("Radar de Cursos Gratuitos", out_md.getvalue())
            self.assertIn("EV.G", out_md.getvalue())

            out_json = io.StringIO()
            with redirect_stdout(out_json):
                rc_json = cli_radar.main(
                    ["cursos", "--cursos", str(cursos_path), "--area", "bim_revit_eplan", "--json"]
                )
            self.assertEqual(rc_json, 0)
            payload = json.loads(out_json.getvalue())
            self.assertEqual(payload["total_oportunidades"], 1)
            self.assertTrue(payload["permanentes"])


if __name__ == "__main__":
    unittest.main()
