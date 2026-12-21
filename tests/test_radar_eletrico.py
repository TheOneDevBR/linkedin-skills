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
    atualizar_radar,
    gerar_pauta_linkedin,
    parse_rss_xml,
    pontuar_noticia,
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


if __name__ == "__main__":
    unittest.main()
