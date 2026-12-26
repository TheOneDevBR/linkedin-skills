"""Radar de notícias e geração de pautas do setor elétrico para o LinkedIn.

Usa apenas a biblioteca padrão do Python (sem dependências externas e sem APIs
pagas). Reaproveita `_contem_termo` e `_normalizar` de `lib.network_eletrico`.
"""
from __future__ import annotations

import datetime as _dt
import email.utils
import hashlib
import html
import json
import re
import urllib.request
import xml.etree.ElementTree as ET
from pathlib import Path
from typing import Any, Optional, Sequence

from .network_eletrico import _contem_termo, _normalizar, carregar_pipeline

BUNDLE = Path(__file__).resolve().parents[1]
DEFAULT_RADAR_PATH = BUNDLE / "memory" / "radar-eletrico.json"
DEFAULT_CURSOS_PATH = BUNDLE / "memory" / "radar-cursos.json"

DEFAULT_FEEDS: tuple[tuple[str, str], ...] = (
    ("Eixos", "https://eixos.com.br/feed/"),
    (
        "Google News — Solar, GD & ANEEL",
        "https://news.google.com/rss/search?q="
        "(%22energia+solar%22+OR+%22geracao+distribuida%22+OR+%22Lei+14.300%22+OR+ANEEL)+Brasil"
        "&hl=pt-BR&gl=BR&ceid=BR:pt-419",
    ),
    (
        "Google News — BESS, Curtailment & Rede",
        "https://news.google.com/rss/search?q="
        "(BESS+OR+%22armazenamento+de+energia%22+OR+curtailment+OR+Prodist+OR+subestacao)+Brasil"
        "&hl=pt-BR&gl=BR&ceid=BR:pt-419",
    ),
    (
        "Google News — Recarga VE & Elétrica Predial",
        "https://news.google.com/rss/search?q="
        "(%22recarga+veicular%22+OR+wallbox+OR+%22carro+eletrico%22+condominio+OR+%22NBR+5410%22)+Brasil"
        "&hl=pt-BR&gl=BR&ceid=BR:pt-419",
    ),
)

TEMAS_SETOR_ELETRICO: dict[str, dict[str, Any]] = {
    "regulatorio_gd_aneel": {
        "titulo": "Regulação, GD & ANEEL",
        "keywords": (
            "aneel",
            "geracao distribuida",
            "gd i",
            "gd ii",
            "gd iii",
            "mmgd",
            "scee",
            "lei 14.300",
            "ren 1.191",
            "ren 1.176",
            "ren 1.000",
            "ecr",
            "cde",
            "tarifa horaria",
            "tarifa de energia",
            "inversao de fluxo",
            "resolucao normativa",
            "consulta publica",
        ),
        "peso": 34,
        "subsegmentos_pipeline": ("engenharia_projetos", "solar_bess"),
        "formula_sugerida": "F10 / F19 (regra regulatória + impacto prático de projeto)",
        "angulo_campo": (
            "Em projetos com TRT própria no DF (8,58 kWp, 11,44 kWp e 18,6 kWp) e laudos em GO, "
            "coerência entre unifilar, memorial e regra vigente evita reprova e retrabalho."
        ),
        "pergunta_fechamento": (
            "Na sua rotina de projetos e homologação, qual mudança regulatória mais travou aprovação nos últimos meses?"
        ),
    },
    "solar_bess": {
        "titulo": "Solar FV & Armazenamento (BESS)",
        "keywords": (
            "bess",
            "armazenamento de energia",
            "armazenamento",
            "bateria",
            "baterias",
            "lfp",
            "lrcap",
            "leilao de baterias",
            "energia solar",
            "solar fotovoltaica",
            "fotovoltaica",
            "fotovoltaico",
            "inversor hibrido",
            "usina solar",
            "microrrede",
            "microrredes",
        ),
        "peso": 32,
        "subsegmentos_pipeline": ("solar_bess", "distribuidores_fornecedores"),
        "formula_sugerida": "F7 / F19 (número de mercado + raciocínio técnico de campo)",
        "angulo_campo": (
            "No meu TCC em Engenharia Elétrica (estudo de dimensionamento), analiso 350 kWp FV "
            "com BESS LFP de 900 kWh e recarga rápida de 50 kW para gestão de ponta e demanda."
        ),
        "pergunta_fechamento": (
            "Nos orçamentos recentes da sua região, qual demanda puxa mais conversa: backup, horário de ponta ou redução de demanda?"
        ),
    },
    "curtailment_rede": {
        "titulo": "Curtailment, ONS & Conexão à Rede",
        "keywords": (
            "curtailment",
            "corte de geracao",
            "ons",
            "sin",
            "prodist",
            "tusd",
            "tust",
            "grid zero",
            "parecer de acesso",
            "transmissao",
            "escoamento",
            "mercado livre",
            "ccee",
        ),
        "peso": 30,
        "subsegmentos_pipeline": ("solar_bess", "subestacao_media_tensao", "engenharia_projetos"),
        "formula_sugerida": "F18 / F20 (mudança estrutural da rede + decisão de engenharia)",
        "angulo_campo": (
            "Entre laudos de solo em GO (116,64 kWp e 76,68 kWp) e acompanhamento de inversão de fluxo, "
            "a viabilidade real sai do kWp bruto e entra em proteção, perfil de carga e despacho."
        ),
        "pergunta_fechamento": (
            "Nos seus projetos, qual restrição da rede pesa mais hoje: inversão de fluxo, curtailment ou adequação do padrão?"
        ),
    },
    "mobilidade_eletrica": {
        "titulo": "Recarga VE & Infraestrutura Predial",
        "keywords": (
            "recarga veicular",
            "carregador veicular",
            "carro eletrico",
            "veiculo eletrico",
            "veiculos eletricos",
            "mobilidade eletrica",
            "eletromobilidade",
            "wallbox",
            "eletroposto",
            "recarga rapida",
            "nt 53",
            "cbmdf",
        ),
        "peso": 30,
        "subsegmentos_pipeline": ("mobilidade_eletrica", "engenharia_projetos"),
        "formula_sugerida": "F7 / F19 (dado de carga predial + checklist NBR 5410)",
        "angulo_campo": (
            "Em campo já executei ponto dedicado de 7 kW em Brasília/DF e publiquei análise da NT 53/2026 "
            "do CBMDF: o gargalo começa no QDC, seccionamento, DPS e demanda contratada."
        ),
        "pergunta_fechamento": (
            "Nos condomínios e empresas que você atende, a maior trava para wallbox está na carga do padrão ou nas regras de incêndio?"
        ),
    },
    "om_confiabilidade": {
        "titulo": "O&M, Monitoramento & Confiabilidade",
        "keywords": (
            "manutencao",
            "operacao e manutencao",
            "monitoramento",
            "datalogger",
            "inversor",
            "inversores",
            "termografia",
            "falha",
            "hotspot",
            "comissionamento",
            "laudo",
            "nr-10",
        ),
        "peso": 28,
        "subsegmentos_pipeline": ("manutencao_industrial", "solar_bess"),
        "formula_sugerida": "F19 (caso real de campo + alerta operacional)",
        "angulo_campo": (
            "Em Turvânia/GO (268 módulos e 2 inversores) e Alexânia/GO (27,72 kWp), "
            "telemetria e teste a frio evitam descobrir parada só na fatura."
        ),
        "pergunta_fechamento": (
            "Na sua rotina de O&M, o que mais gera chamado: falha de comunicação, aquecimento de inversor ou proteção desarmando?"
        ),
    },
    "subestacao_mt_spda": {
        "titulo": "Subestações, MT & SPDA",
        "keywords": (
            "subestacao",
            "subestacoes",
            "media tensao",
            "alta tensao",
            "spda",
            "aterramento",
            "nbr 5419",
            "nbr 5410",
            "nbr 16690",
            "seletividade",
            "protecao eletrica",
            "cabine primaria",
            "nr-10 sep",
        ),
        "peso": 28,
        "subsegmentos_pipeline": ("subestacao_media_tensao", "engenharia_projetos"),
        "formula_sugerida": "F15 / F19 (regra de proteção + aprendizado prático)",
        "angulo_campo": (
            "Em adequações elétricas e testes a frio (como 44,1 kWp em Caldas Novas/GO), "
            "proteção CA/CC e aterramento bem conferidos cortam risco e indisponibilidade."
        ),
        "pergunta_fechamento": (
            "Em média tensão e proteção, qual item costuma aparecer mais fora de norma nas vistorias de campo?"
        ),
    },
}

EXCLUSAO_NOTICIAS = (
    "gas natural",
    "petroleo",
    "oleo e gas",
    "anp",
    "combustivel fossil",
    "etanol",
    "diesel",
    "gasolina",
    "futebol",
    "novela",
)


def _limpar_html(texto: str) -> str:
    if not texto:
        return ""
    sem_tags = re.sub(r"<[^>]+>", " ", texto)
    decodificado = html.unescape(sem_tags)
    return re.sub(r"\s+", " ", decodificado).strip()


def _limitar_texto(texto: str, limite: int = 210) -> str:
    limpo = re.sub(r"\s+", " ", (texto or "")).strip()
    if len(limpo) <= limite:
        return limpo
    cortado = limpo[: limite - 1].rsplit(" ", 1)[0].rstrip(",;:-—–")
    return f"{cortado}." if len(cortado) + 1 <= limite else limpo[:limite]


def _gerar_id_noticia(titulo: str, link: str = "") -> str:
    chave = (link or "").strip().lower() or _normalizar(titulo)
    return hashlib.sha1(chave.encode("utf-8")).hexdigest()[:12]


def _parse_data_iso(raw: str) -> str:
    valor = (raw or "").strip()
    if not valor:
        return ""
    try:
        dt = email.utils.parsedate_to_datetime(valor)
        if dt.tzinfo is not None:
            dt = dt.astimezone(_dt.timezone.utc).replace(tzinfo=None)
        return dt.isoformat(timespec="seconds")
    except Exception:
        pass
    limpo = valor.replace("Z", "+00:00")
    try:
        dt = _dt.datetime.fromisoformat(limpo)
        if dt.tzinfo is not None:
            dt = dt.astimezone(_dt.timezone.utc).replace(tzinfo=None)
        return dt.isoformat(timespec="seconds")
    except Exception:
        m = re.search(r"(20\d{2}-\d{2}-\d{2})", valor)
        return f"{m.group(1)}T00:00:00" if m else ""


def _sanitizar_xml(xml_bytes: bytes) -> bytes:
    texto = xml_bytes.decode("utf-8", errors="replace")
    texto = re.sub(r"[\x00-\x08\x0b\x0c\x0e-\x1f]", "", texto)
    texto = re.sub(r"&(?!amp;|lt;|gt;|quot;|apos;|#\d+;|#x[0-9a-fA-F]+;)", "&amp;", texto)
    return texto.encode("utf-8")


def _tag_local(elem: ET.Element) -> str:
    return elem.tag.split("}", 1)[-1].lower()


def _child_text(elem: ET.Element, *nomes: str) -> str:
    alvos = {n.lower() for n in nomes}
    for child in elem:
        if _tag_local(child) in alvos and child.text:
            return child.text.strip()
    return ""


def _child_link(elem: ET.Element) -> str:
    for child in elem:
        if _tag_local(child) == "link":
            href = (child.attrib.get("href") or "").strip()
            if href:
                return href
            if child.text and child.text.strip():
                return child.text.strip()
    return ""


def parse_rss_xml(xml_bytes: bytes, fonte: str = "") -> list[dict[str, Any]]:
    """Extrai notícias de feeds RSS 2.0 ou Atom, tolerando XML levemente sujo."""
    try:
        root = ET.fromstring(xml_bytes)
    except ET.ParseError:
        root = ET.fromstring(_sanitizar_xml(xml_bytes))

    itens: list[dict[str, Any]] = []
    for elem in root.iter():
        tag = _tag_local(elem)
        if tag not in ("item", "entry"):
            continue
        titulo = _limpar_html(_child_text(elem, "title"))
        if not titulo:
            continue
        resumo = _limpar_html(_child_text(elem, "description", "summary", "content"))
        link = _child_link(elem)
        pub_raw = _child_text(elem, "pubDate", "published", "updated", "date")
        pub_iso = _parse_data_iso(pub_raw)
        fonte_item = fonte or _limpar_html(_child_text(elem, "source")) or "RSS"
        itens.append(
            {
                "titulo": titulo,
                "resumo": resumo[:400],
                "link": link,
                "publicado_em": pub_iso,
                "fonte": fonte_item,
            }
        )
    return itens


def pontuar_noticia(
    titulo: str,
    resumo: str = "",
    fonte: str = "",
    link: str = "",
    publicado_em: str = "",
    agora: Optional[_dt.datetime] = None,
) -> dict[str, Any]:
    """Pontua relevância (0–100) de uma notícia para o segmento elétrico/solar."""
    titulo_limpo = _limpar_html(titulo)
    resumo_limpo = _limpar_html(resumo)
    base = _normalizar(f"{titulo_limpo} {resumo_limpo}")
    motivos: list[str] = []

    matches: list[tuple[str, int]] = []
    for slug, cfg in TEMAS_SETOR_ELETRICO.items():
        hits = [kw for kw in cfg["keywords"] if _contem_termo(base, kw)]
        if hits:
            pontos = cfg["peso"] + min(18, (len(hits) - 1) * 6)
            matches.append((slug, pontos))
            motivos.append(f"{cfg['titulo']} ({', '.join(hits[:3])})")

    matches.sort(key=lambda kv: kv[1], reverse=True)
    temas = [slug for slug, _ in matches]
    tema_principal = temas[0] if temas else "fora_escopo"

    score = 0
    if matches:
        score += matches[0][1]
        if len(matches) > 1:
            score += min(16, len(matches[1:]) * 8)

    if any(_contem_termo(base, kw) for kw in EXCLUSAO_NOTICIAS) and not matches:
        score = max(0, score - 35)
        motivos.append("Fora do escopo elétrico")

    ref = agora or _dt.datetime.now()
    if publicado_em and matches:
        try:
            dt = _dt.datetime.fromisoformat(publicado_em.replace("Z", "+00:00"))
            if dt.tzinfo is not None:
                dt = dt.astimezone(_dt.timezone.utc).replace(tzinfo=None)
            dias = (ref - dt).total_seconds() / 86400.0
            if -1.0 <= dias <= 7.0:
                score += 14
                motivos.append("Recente (<= 7 dias)")
            elif 7.0 < dias <= 14.0:
                score += 8
                motivos.append("Atual (<= 14 dias)")
        except Exception:
            pass

    score = max(0, min(100, score))
    tema_titulo = TEMAS_SETOR_ELETRICO[tema_principal]["titulo"] if tema_principal in TEMAS_SETOR_ELETRICO else "Fora do escopo"

    return {
        "id": _gerar_id_noticia(titulo_limpo, link=link),
        "titulo": titulo_limpo,
        "resumo": resumo_limpo[:400],
        "fonte": (fonte or "").strip() or "RSS",
        "link": (link or "").strip(),
        "publicado_em": (publicado_em or "").strip(),
        "tema": tema_principal,
        "tema_titulo": tema_titulo,
        "temas": temas,
        "score": score,
        "motivos": motivos,
        "relevante": bool(matches) and score >= 25,
    }


def coletar_feeds(
    feeds: Optional[Sequence[tuple[str, str]]] = None,
    dias: int = 14,
    min_score: int = 25,
    timeout: int = 10,
    agora: Optional[_dt.datetime] = None,
) -> tuple[list[dict[str, Any]], list[str]]:
    """Coleta feeds RSS/Atom públicos e devolve notícias relevantes deduplicadas."""
    fontes = feeds if feeds is not None else DEFAULT_FEEDS
    ref = agora or _dt.datetime.now()
    limite_data = ref - _dt.timedelta(days=max(1, dias))

    por_id: dict[str, dict[str, Any]] = {}
    erros: list[str] = []

    for nome, url in fontes:
        try:
            req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0 (compatible; RadarEletrico/1.0)"})
            with urllib.request.urlopen(req, timeout=timeout) as resp:
                raw = resp.read()
            itens = parse_rss_xml(raw, fonte=nome)
        except Exception as exc:
            erros.append(f"{nome}: {exc}")
            continue

        for item in itens:
            pub = item.get("publicado_em") or ""
            if pub:
                try:
                    dt = _dt.datetime.fromisoformat(pub.replace("Z", "+00:00"))
                    if dt.tzinfo is not None:
                        dt = dt.astimezone(_dt.timezone.utc).replace(tzinfo=None)
                    if dt < limite_data:
                        continue
                except Exception:
                    pass
            pontuada = pontuar_noticia(
                titulo=item["titulo"],
                resumo=item.get("resumo", ""),
                fonte=item.get("fonte", nome),
                link=item.get("link", ""),
                publicado_em=pub,
                agora=ref,
            )
            if pontuada["score"] < min_score or pontuada["tema"] == "fora_escopo":
                continue
            nid = pontuada["id"]
            if nid not in por_id or pontuada["score"] > por_id[nid]["score"]:
                por_id[nid] = pontuada

    ordenadas = sorted(
        por_id.values(),
        key=lambda n: (-int(n.get("score") or 0), n.get("publicado_em") or "", n.get("titulo") or ""),
    )
    return ordenadas, erros


def carregar_radar(path: Optional[Path] = None) -> list[dict[str, Any]]:
    alvo = Path(path) if path else DEFAULT_RADAR_PATH
    if not alvo.exists():
        return []
    try:
        dados = json.loads(alvo.read_text(encoding="utf-8"))
        return dados if isinstance(dados, list) else []
    except Exception:
        return []


def salvar_radar(noticias: Sequence[dict[str, Any]], path: Optional[Path] = None) -> Path:
    alvo = Path(path) if path else DEFAULT_RADAR_PATH
    alvo.parent.mkdir(parents=True, exist_ok=True)
    alvo.write_text(json.dumps(list(noticias), ensure_ascii=False, indent=2), encoding="utf-8")
    return alvo


def atualizar_radar(
    novas: Sequence[dict[str, Any]],
    path: Optional[Path] = None,
) -> tuple[list[dict[str, Any]], int, int]:
    """Mescla novas notícias no arquivo local deduplicando por id (link/título)."""
    atuais = carregar_radar(path)
    por_id = {n["id"]: n for n in atuais if n.get("id")}
    adicionadas = 0
    atualizadas = 0

    for item in novas:
        nid = item.get("id") or _gerar_id_noticia(item.get("titulo", ""), item.get("link", ""))
        item = {**item, "id": nid}
        if nid in por_id:
            if int(item.get("score") or 0) >= int(por_id[nid].get("score") or 0):
                por_id[nid] = item
            atualizadas += 1
        else:
            por_id[nid] = item
            adicionadas += 1

    ordenadas = sorted(
        por_id.values(),
        key=lambda n: (-int(n.get("score") or 0), n.get("publicado_em") or "", n.get("titulo") or ""),
    )
    salvar_radar(ordenadas, path)
    return ordenadas, adicionadas, atualizadas


def _gerar_gancho(noticia: dict[str, Any]) -> str:
    titulo = re.sub(r"\s*-\s*[^-]{2,45}$", "", (noticia.get("titulo") or "")).strip()
    titulo = re.sub(r"\s*[—–]\s*", ", ", titulo)
    tema = noticia.get("tema_titulo") or "Setor elétrico"
    if not titulo:
        return f"Atualização recente em {tema} muda a conta de quem projeta e opera em campo."
    base = titulo.rstrip("?.! ") + "."
    if len(base) <= 155:
        candidato = f"{base} Na prática de campo, isso muda o projeto."
    else:
        candidato = base
    return _limitar_texto(candidato, 210)


def gerar_pauta_linkedin(
    noticia: dict[str, Any],
    contatos_pipeline: Optional[Sequence[dict[str, Any]]] = None,
) -> dict[str, Any]:
    """Transforma uma notícia ranqueada em pauta estruturada para o LinkedIn."""
    tema_slug = noticia.get("tema") or "regulatorio_gd_aneel"
    cfg = TEMAS_SETOR_ELETRICO.get(tema_slug) or TEMAS_SETOR_ELETRICO["regulatorio_gd_aneel"]
    gancho = _gerar_gancho(noticia)
    subs_alvo = set(cfg["subsegmentos_pipeline"])

    contatos_sugeridos: list[dict[str, Any]] = []
    if contatos_pipeline:
        elegiveis = [
            c
            for c in contatos_pipeline
            if c.get("tier") in ("Prospect", "Peer", "Aspirational")
            and (
                c.get("subsegmento") in subs_alvo
                or bool(set(c.get("subsegmentos") or []) & subs_alvo)
            )
        ]
        elegiveis.sort(key=lambda c: (-int(c.get("score") or 0), c.get("nome", "")))
        for c in elegiveis[:3]:
            contatos_sugeridos.append(
                {
                    "id": c.get("id", ""),
                    "nome": c.get("nome", ""),
                    "tier": c.get("tier", ""),
                    "regiao": c.get("regiao", "Nacional"),
                    "subsegmento": c.get("subsegmento_titulo", ""),
                    "status": c.get("status", "novo"),
                }
            )

    link = noticia.get("link") or ""
    instrucao_link = (
        f"Publicar fonte no 1º comentário (nunca no corpo): {link}"
        if link
        else "Sem link externo no corpo; citar fonte apenas por nome ou no 1º comentário."
    )

    return {
        "noticia_id": noticia.get("id", ""),
        "titulo_fonte": noticia.get("titulo", ""),
        "fonte": noticia.get("fonte", ""),
        "link": link,
        "publicado_em": noticia.get("publicado_em", ""),
        "tema": tema_slug,
        "tema_titulo": cfg["titulo"],
        "score": int(noticia.get("score") or 0),
        "gancho": gancho,
        "formula_sugerida": cfg["formula_sugerida"],
        "angulo_campo": cfg["angulo_campo"],
        "pergunta_fechamento": cfg["pergunta_fechamento"],
        "instrucao_link": instrucao_link,
        "contatos_para_engajar": contatos_sugeridos,
    }


def resumo_proativo(
    noticias: Sequence[dict[str, Any]],
    contatos_pipeline: Optional[Sequence[dict[str, Any]]] = None,
    top: int = 5,
) -> dict[str, Any]:
    """Gera visão consolidada das melhores notícias e pautas prontas."""
    ordenadas = sorted(
        noticias,
        key=lambda n: (-int(n.get("score") or 0), n.get("publicado_em") or "", n.get("titulo") or ""),
    )
    por_tema: dict[str, int] = {}
    for n in ordenadas:
        tt = n.get("tema_titulo", "Fora do escopo")
        por_tema[tt] = por_tema.get(tt, 0) + 1

    contatos = list(contatos_pipeline) if contatos_pipeline is not None else carregar_pipeline()
    pautas = [gerar_pauta_linkedin(n, contatos_pipeline=contatos) for n in ordenadas[: max(1, top)]]
    return {
        "total": len(ordenadas),
        "por_tema": por_tema,
        "pautas": pautas,
    }


DEFAULT_COURSE_FEEDS: tuple[tuple[str, str], ...] = (
    (
        "Google News — Cursos Gratuitos BIM, Revit MEP & EPLAN",
        "https://news.google.com/rss/search?q="
        "(%22curso+gratuito%22+OR+%22cursos+gratuitos%22+OR+bolsa+OR+%22capacitacao+gratuita%22)"
        "+(%22Revit%22+OR+%22BIM%22+OR+%22EPLAN%22+OR+%22AutoCAD%22+OR+%22projetista+eletrico%22)+Brasil"
        "&hl=pt-BR&gl=BR&ceid=BR:pt-419",
    ),
    (
        "Google News — Cursos Gratuitos Solar, BESS & Eletrotécnica",
        "https://news.google.com/rss/search?q="
        "(%22curso+gratuito%22+OR+%22cursos+gratuitos%22+OR+%22vagas+gratuitas%22)"
        "+(%22energia+solar%22+OR+fotovoltaica+OR+BESS+OR+%22armazenamento%22+OR+eletrotecnica+OR+eletricidade)"
        "+(SENAI+OR+MEC+OR+governo+OR+gratuito)"
        "&hl=pt-BR&gl=BR&ceid=BR:pt-419",
    ),
    (
        "Google News — Capacitação Setor Elétrico, CCEE & Power BI",
        "https://news.google.com/rss/search?q="
        "(%22curso+gratuito%22+OR+%22capacitacao+gratuita%22+OR+%22webinar+gratuito%22)"
        "+(ANEEL+OR+CCEE+OR+%22mercado+livre+de+energia%22+OR+%22Power+BI%22+OR+ETAP+OR+%22protecao+eletrica%22)+Brasil"
        "&hl=pt-BR&gl=BR&ceid=BR:pt-419",
    ),
    (
        "Google News — Cursos Gratuitos O&M, Manutenção & Termografia",
        "https://news.google.com/rss/search?q="
        "(%22curso+gratuito%22+OR+%22cursos+gratuitos%22+OR+%22treinamento+gratuito%22+OR+%22webinar+gratuito%22)"
        "+(%22O%26M%22+OR+%22manutencao+de+usinas%22+OR+%22manutencao+preventiva%22+OR+termografia"
        "+OR+comissionamento+OR+%22inversor+solar%22)+Brasil"
        "&hl=pt-BR&gl=BR&ceid=BR:pt-419",
    ),
)

AREAS_CURSOS: dict[str, dict[str, Any]] = {
    "om_manutencao": {
        "titulo": "O&M, Manutenção & Monitoramento de Usinas",
        "peso": 36,
        "defasagem": "Alta (parque FV crescendo mais rápido que a equipe de O&M)",
        "keywords": (
            "o&m",
            "operacao e manutencao",
            "manutencao preventiva",
            "manutencao preditiva",
            "manutencao corretiva",
            "manutencao eletrica",
            "manutencao de usinas",
            "manutencao de sistemas fotovoltaicos",
            "manutencao fotovoltaica",
            "termografia",
            "comissionamento",
            "inversor solar",
            "inversores solares",
            "datalogger",
            "analise de falhas",
            "performance ratio",
            "monitoramento de usinas",
        ),
    },
    "bim_revit_eplan": {
        "titulo": "BIM Elétrico, Revit MEP & EPLAN",
        "peso": 34,
        "defasagem": "Muito alta (remoto)",
        "keywords": (
            "revit",
            "revit mep",
            "bim",
            "eplan",
            "eplan p8",
            "pro panel",
            "qibuilder",
            "autocad",
            "projetista eletrico",
            "paineis eletricos",
            "quadros eletricos",
        ),
    },
    "bess_solar": {
        "titulo": "BESS & Solar Fotovoltaica",
        "peso": 34,
        "defasagem": "Extrema em BESS / Alta em GD avançada",
        "keywords": (
            "bess",
            "armazenamento de energia",
            "baterias",
            "energia solar",
            "fotovoltaica",
            "fotovoltaico",
            "fotovoltaicas",
            "fotovoltaicos",
            "pvsyst",
            "pvsol",
            "helioscope",
            "homer",
            "usina solar",
            "microrrede",
        ),
    },
    "protecao_subestacao": {
        "titulo": "Proteção, Seletividade & Subestações",
        "peso": 34,
        "defasagem": "Crônica (salários mais altos)",
        "keywords": (
            "etap",
            "ptw",
            "powerfactory",
            "digsi",
            "seletividade",
            "curto-circuito",
            "arc flash",
            "subestacao",
            "subestacoes",
            "media tensao",
            "alta tensao",
            "protecao eletrica",
            "spda",
            "nr-10",
            "sep",
        ),
    },
    "mercado_livre_regulatorio": {
        "titulo": "Mercado Livre (ACL), CCEE & Regulação",
        "peso": 30,
        "defasagem": "Alta",
        "keywords": (
            "ccee",
            "mercado livre",
            "acl",
            "ons",
            "aneel",
            "prodist",
            "tarifacao",
            "gestao de energia",
            "eficiencia energetica",
            "recarga veicular",
            "mobilidade eletrica",
        ),
    },
    "dados_powerbi": {
        "titulo": "Power BI, Automação & Dados de O&M",
        "peso": 26,
        "defasagem": "Alta (diferencial remoto)",
        "keywords": (
            "power bi",
            "python",
            "scada",
            "clp",
            "plc",
            "automacao industrial",
            "monitoramento",
            "telemetria",
        ),
    },
    "eletrica_geral": {
        "titulo": "Eletrotécnica & Instalações Elétricas",
        "peso": 24,
        "defasagem": "Base técnica",
        "keywords": (
            "eletrotecnica",
            "instalacoes eletricas",
            "eletricidade",
            "nbr 5410",
            "nbr 5419",
            "comandos eletricos",
            "eletricista",
        ),
    },
}

TERMOS_CURSO: tuple[str, ...] = (
    "curso",
    "cursos",
    "capacitacao",
    "treinamento",
    "treinamentos",
    "certificacao",
    "webinar",
    "oficina",
    "formacao",
    "bootcamp",
    "trilha",
    "inscricoes",
    "vagas",
    "bolsa",
    "bolsas",
    "ead",
)

SINAIS_GRATUITO: tuple[str, ...] = (
    "gratuito",
    "gratuita",
    "gratuitos",
    "gratuitas",
    "de graca",
    "sem custo",
    "bolsa",
    "bolsas",
    "100% gratuito",
    "vagas gratuitas",
    "senai",
    "ev.g",
    "aprenda mais",
    "mec",
    "ccee",
    "schneider",
    "autodesk",
    "weg",
    "microsoft learn",
    "fundacao bradesco",
)

CURSOS_PERMANENTES_CURADOS: tuple[dict[str, Any], ...] = (
    {
        "id": "huawei-fusionsolar",
        "plataforma": "Huawei Smart PV Community (FusionSolar)",
        "titulo": "Instalação, Comissionamento e Manutenção/Troubleshooting de Inversores",
        "area": "om_manutencao",
        "area_titulo": AREAS_CURSOS["om_manutencao"]["titulo"],
        "formato": "Online gratuito; certificado de instalador após prova (regras por país)",
        "prioridade": "Alta",
        "url": "https://community.solar.huawei.com/",
    },
    {
        "id": "sungrow-academy",
        "plataforma": "Sungrow Academy (Brasil)",
        "titulo": "Treinamentos semanais e webinars de inversores Sungrow",
        "area": "om_manutencao",
        "area_titulo": AREAS_CURSOS["om_manutencao"]["titulo"],
        "formato": "Online gratuito, inscrição pelo site da Sungrow do Brasil",
        "prioridade": "Alta",
        "url": "https://sungrowdobrasil.com/treinamento-e-webinar/",
    },
    {
        "id": "fronius-treinamentos",
        "plataforma": "Fronius Brasil",
        "titulo": "Treinamentos e webinars para instaladores e parceiros",
        "area": "om_manutencao",
        "area_titulo": AREAS_CURSOS["om_manutencao"]["titulo"],
        "formato": "Webinars online (gratuidade varia por turma)",
        "prioridade": "Média",
        "url": "https://www.fronius.com/pt-br/brasil/energia-solar/instaladores-e-parceiros/servico-e-suporte/treinamentos-e-webinars-fronius",
    },
    {
        "id": "solaredge-academy",
        "plataforma": "SolarEdge Academy (Learning Center)",
        "titulo": "Projeto, instalação e manutenção de sistemas SolarEdge",
        "area": "om_manutencao",
        "area_titulo": AREAS_CURSOS["om_manutencao"]["titulo"],
        "formato": "Online com certificado por e-mail; gratuidade a confirmar no cadastro",
        "prioridade": "Média",
        "url": "https://solaredge.com/en/installers/learning-center",
    },
    {
        "id": "heatspring-utility-om",
        "plataforma": "HeatSpring",
        "titulo": "Introduction to Utility-Scale Solar Operations & Maintenance (inglês)",
        "area": "om_manutencao",
        "area_titulo": AREAS_CURSOS["om_manutencao"]["titulo"],
        "formato": "Online; gratuito para membros em campanhas, conferir condição atual",
        "prioridade": "Média",
        "url": "https://www.heatspring.com/courses/introduction-to-utility-scale-solar-operations-maintenance",
    },
    {
        "id": "alison-manutencao-eletrica",
        "plataforma": "Alison",
        "titulo": "Introdução à Manutenção Elétrica",
        "area": "om_manutencao",
        "area_titulo": AREAS_CURSOS["om_manutencao"]["titulo"],
        "formato": "Curso gratuito; certificado digital pago (opcional)",
        "prioridade": "Baixa",
        "url": "https://alison.com/pt-BR/claro/introducao-a-manutencao-eletrica",
    },
    {
        "id": "mitsubishi-ead",
        "plataforma": "Mitsubishi Electric Brasil EAD",
        "titulo": "Automação industrial (CLP, inversores de frequência), nível iniciante",
        "area": "dados_powerbi",
        "area_titulo": AREAS_CURSOS["dados_powerbi"]["titulo"],
        "formato": "Nível iniciante 100% gratuito (~2h por curso)",
        "prioridade": "Média",
        "url": "https://www.osetoreletrico.com.br/?p=162356",
    },
    {
        "id": "evg-bim",
        "plataforma": "Escola Virtual de Governo (EV.G / ENAP)",
        "titulo": "Programa de Capacitação em BIM",
        "area": "bim_revit_eplan",
        "area_titulo": AREAS_CURSOS["bim_revit_eplan"]["titulo"],
        "formato": "Online com certificado gratuito",
        "prioridade": "Alta",
        "url": "https://www.escolavirtual.gov.br/",
    },
    {
        "id": "autodesk-revit-mep",
        "plataforma": "Autodesk Design Academy",
        "titulo": "Trilhas Revit MEP & AutoCAD + Licença Estudantil Autodesk",
        "area": "bim_revit_eplan",
        "area_titulo": AREAS_CURSOS["bim_revit_eplan"]["titulo"],
        "formato": "Grátis oficial + licença estudantil de Revit para graduando em Eng. Elétrica",
        "prioridade": "Alta",
        "url": "https://www.autodesk.com/education/edu-software/overview",
    },
    {
        "id": "eplan-education",
        "plataforma": "EPLAN Education",
        "titulo": "Licença Acadêmica EPLAN + Webinars Oficiais",
        "area": "bim_revit_eplan",
        "area_titulo": AREAS_CURSOS["bim_revit_eplan"]["titulo"],
        "formato": "Grátis para estudantes universitários",
        "prioridade": "Alta",
        "url": "https://www.eplan.com/br-pt/solucoes/eplan-education/",
    },
    {
        "id": "ccee-academy",
        "plataforma": "CCEE Academy",
        "titulo": "Momento Capacita & Simulados de Operação",
        "area": "mercado_livre_regulatorio",
        "area_titulo": AREAS_CURSOS["mercado_livre_regulatorio"]["titulo"],
        "formato": "Grátis oficial online",
        "prioridade": "Alta",
        "url": "https://www.ccee.org.br/servicos/capacitacao",
    },
    {
        "id": "schneider-university",
        "plataforma": "Schneider Electric University",
        "titulo": "Redes, Proteção Elétrica & Eficiência Energética",
        "area": "protecao_subestacao",
        "area_titulo": AREAS_CURSOS["protecao_subestacao"]["titulo"],
        "formato": "Grátis com certificado oficial",
        "prioridade": "Alta",
        "url": "https://www.se.com/br/pt/work/services/training/",
    },
    {
        "id": "weg-treinamentos",
        "plataforma": "WEG Treinamentos Técnicos",
        "titulo": "Webinars Técnicos (Proteção, Inversores, Solar & BESS)",
        "area": "bess_solar",
        "area_titulo": AREAS_CURSOS["bess_solar"]["titulo"],
        "formato": "Webinars técnicos gratuitos",
        "prioridade": "Média",
        "url": "https://www.weg.net/institutional/BR/pt/solutions/training",
    },
    {
        "id": "senai-ead",
        "plataforma": "SENAI EAD / Futuro.Digital",
        "titulo": "Cursos Gratuitos em Elétrica, Solar & NR-10",
        "area": "bess_solar",
        "area_titulo": AREAS_CURSOS["bess_solar"]["titulo"],
        "formato": "Grátis com certificado",
        "prioridade": "Média",
        "url": "https://www.futuro.digital/",
    },
    {
        "id": "mec-aprenda-mais",
        "plataforma": "Aprenda Mais (MEC / Rede Federal)",
        "titulo": "Sistemas Fotovoltaicos & Eletricidade",
        "area": "bess_solar",
        "area_titulo": AREAS_CURSOS["bess_solar"]["titulo"],
        "formato": "Cursos abertos com certificado gratuito",
        "prioridade": "Média",
        "url": "https://aprendamais.mec.gov.br/",
    },
    {
        "id": "mslearn-bradesco-pbi",
        "plataforma": "Microsoft Learn + Fundação Bradesco",
        "titulo": "Power BI para Relatórios de O&M e Geração",
        "area": "dados_powerbi",
        "area_titulo": AREAS_CURSOS["dados_powerbi"]["titulo"],
        "formato": "Grátis com certificado e badges",
        "prioridade": "Média",
        "url": "https://learn.microsoft.com/pt-br/training/powerplatform/power-bi",
    },
)


def pontuar_curso(
    titulo: str,
    resumo: str = "",
    fonte: str = "",
    link: str = "",
    publicado_em: str = "",
    agora: Optional[_dt.datetime] = None,
) -> dict[str, Any]:
    """Pontua relevância (0-100) de uma oportunidade de curso gratuito no setor elétrico."""
    titulo_limpo = _limpar_html(titulo)
    resumo_limpo = _limpar_html(resumo)
    base = _normalizar(f"{titulo_limpo} {resumo_limpo}")
    motivos: list[str] = []

    matches: list[tuple[str, int]] = []
    for slug, cfg in AREAS_CURSOS.items():
        hits = [kw for kw in cfg["keywords"] if _contem_termo(base, kw)]
        if hits:
            pontos = cfg["peso"] + min(14, (len(hits) - 1) * 6)
            matches.append((slug, pontos))
            motivos.append(f"{cfg['titulo']} ({', '.join(hits[:3])})")

    hits_curso = [kw for kw in TERMOS_CURSO if _contem_termo(base, kw)]
    hits_gratuito = [kw for kw in SINAIS_GRATUITO if _contem_termo(base, kw)]
    tem_contexto_curso = bool(hits_curso or hits_gratuito)
    gratuito_confirmado = bool(hits_gratuito)

    if any(_contem_termo(base, kw) for kw in EXCLUSAO_NOTICIAS) and not matches:
        return {
            "id": _gerar_id_noticia(titulo_limpo, link=link),
            "titulo": titulo_limpo,
            "resumo": resumo_limpo[:400],
            "fonte": (fonte or "").strip() or "RSS",
            "link": (link or "").strip(),
            "publicado_em": (publicado_em or "").strip(),
            "area": "fora_escopo",
            "area_titulo": "Fora do escopo",
            "areas": [],
            "defasagem": "-",
            "gratuito_confirmado": False,
            "score": 0,
            "motivos": ["Fora do escopo elétrico"],
            "relevante": False,
        }

    if not matches or not tem_contexto_curso:
        return {
            "id": _gerar_id_noticia(titulo_limpo, link=link),
            "titulo": titulo_limpo,
            "resumo": resumo_limpo[:400],
            "fonte": (fonte or "").strip() or "RSS",
            "link": (link or "").strip(),
            "publicado_em": (publicado_em or "").strip(),
            "area": "fora_escopo",
            "area_titulo": "Fora do escopo",
            "areas": [],
            "defasagem": "-",
            "gratuito_confirmado": gratuito_confirmado,
            "score": 0,
            "motivos": ["Sem área elétrica ou contexto de curso/gratuidade"],
            "relevante": False,
        }

    matches.sort(key=lambda kv: kv[1], reverse=True)
    areas = [slug for slug, _ in matches]
    area_principal = areas[0]

    score = matches[0][1]
    if len(matches) > 1:
        score += min(10, len(matches[1:]) * 5)

    if gratuito_confirmado:
        score += 22
        motivos.append(f"Gratuidade/plataforma oficial ({', '.join(hits_gratuito[:3])})")
    elif hits_curso:
        motivos.append(f"Contexto de capacitação ({', '.join(hits_curso[:3])})")

    ref = agora or _dt.datetime.now()
    if publicado_em:
        try:
            dt = _dt.datetime.fromisoformat(publicado_em.replace("Z", "+00:00"))
            if dt.tzinfo is not None:
                dt = dt.astimezone(_dt.timezone.utc).replace(tzinfo=None)
            dias = (ref - dt).total_seconds() / 86400.0
            if -1.0 <= dias <= 14.0:
                score += 14
                motivos.append("Recente (<= 14 dias)")
            elif 14.0 < dias <= 30.0:
                score += 8
                motivos.append("Atual (<= 30 dias)")
        except Exception:
            pass

    score = max(0, min(100, score))
    cfg_principal = AREAS_CURSOS[area_principal]

    return {
        "id": _gerar_id_noticia(titulo_limpo, link=link),
        "titulo": titulo_limpo,
        "resumo": resumo_limpo[:400],
        "fonte": (fonte or "").strip() or "RSS",
        "link": (link or "").strip(),
        "publicado_em": (publicado_em or "").strip(),
        "area": area_principal,
        "area_titulo": cfg_principal["titulo"],
        "areas": areas,
        "defasagem": cfg_principal["defasagem"],
        "gratuito_confirmado": gratuito_confirmado,
        "score": score,
        "motivos": motivos,
        "relevante": bool(matches) and tem_contexto_curso and score >= 30,
    }


def coletar_cursos(
    feeds: Optional[Sequence[tuple[str, str]]] = None,
    dias: int = 45,
    min_score: int = 30,
    timeout: int = 10,
    agora: Optional[_dt.datetime] = None,
) -> tuple[list[dict[str, Any]], list[str]]:
    """Coleta feeds RSS públicos de cursos gratuitos do setor elétrico."""
    fontes = feeds if feeds is not None else DEFAULT_COURSE_FEEDS
    ref = agora or _dt.datetime.now()
    limite_data = ref - _dt.timedelta(days=max(1, dias))

    por_id: dict[str, dict[str, Any]] = {}
    erros: list[str] = []

    for nome, url in fontes:
        try:
            req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0 (compatible; RadarEletrico/1.0)"})
            with urllib.request.urlopen(req, timeout=timeout) as resp:
                raw = resp.read()
            itens = parse_rss_xml(raw, fonte=nome)
        except Exception as exc:
            erros.append(f"{nome}: {exc}")
            continue

        for item in itens:
            pub = item.get("publicado_em") or ""
            if pub:
                try:
                    dt = _dt.datetime.fromisoformat(pub.replace("Z", "+00:00"))
                    if dt.tzinfo is not None:
                        dt = dt.astimezone(_dt.timezone.utc).replace(tzinfo=None)
                    if dt < limite_data:
                        continue
                except Exception:
                    pass
            pontuado = pontuar_curso(
                titulo=item["titulo"],
                resumo=item.get("resumo", ""),
                fonte=item.get("fonte", nome),
                link=item.get("link", ""),
                publicado_em=pub,
                agora=ref,
            )
            if not pontuado["relevante"] or pontuado["score"] < min_score or pontuado["area"] == "fora_escopo":
                continue
            cid = pontuado["id"]
            if cid not in por_id or pontuado["score"] > por_id[cid]["score"]:
                por_id[cid] = pontuado

    ordenados = sorted(
        por_id.values(),
        key=lambda c: (-int(c.get("score") or 0), c.get("publicado_em") or "", c.get("titulo") or ""),
    )
    return ordenados, erros


def carregar_cursos(path: Optional[Path] = None) -> list[dict[str, Any]]:
    alvo = Path(path) if path else DEFAULT_CURSOS_PATH
    if not alvo.exists():
        return []
    try:
        dados = json.loads(alvo.read_text(encoding="utf-8"))
        return dados if isinstance(dados, list) else []
    except Exception:
        return []


def salvar_cursos(cursos: Sequence[dict[str, Any]], path: Optional[Path] = None) -> Path:
    alvo = Path(path) if path else DEFAULT_CURSOS_PATH
    alvo.parent.mkdir(parents=True, exist_ok=True)
    alvo.write_text(json.dumps(list(cursos), ensure_ascii=False, indent=2), encoding="utf-8")
    return alvo


def atualizar_cursos(
    novos: Sequence[dict[str, Any]],
    path: Optional[Path] = None,
) -> tuple[list[dict[str, Any]], int, int]:
    """Mescla novas oportunidades de cursos gratuitos deduplicando por id."""
    atuais = carregar_cursos(path)
    por_id = {c["id"]: c for c in atuais if c.get("id")}
    adicionados = 0
    atualizados = 0

    for item in novos:
        cid = item.get("id") or _gerar_id_noticia(item.get("titulo", ""), item.get("link", ""))
        item = {**item, "id": cid}
        if cid in por_id:
            if int(item.get("score") or 0) >= int(por_id[cid].get("score") or 0):
                por_id[cid] = item
            atualizados += 1
        else:
            por_id[cid] = item
            adicionados += 1

    ordenados = sorted(
        por_id.values(),
        key=lambda c: (-int(c.get("score") or 0), c.get("publicado_em") or "", c.get("titulo") or ""),
    )
    salvar_cursos(ordenados, path)
    return ordenados, adicionados, atualizados


def resumo_cursos(
    oportunidades: Sequence[dict[str, Any]],
    top: int = 10,
    area: Optional[str] = None,
) -> dict[str, Any]:
    """Consolida catálogo permanente e oportunidades recentes de cursos gratuitos."""
    filtro = area.strip().lower() if area else ""

    permanentes = [
        dict(c)
        for c in CURSOS_PERMANENTES_CURADOS
        if not filtro or c.get("area") == filtro
    ]
    filtradas = [
        c
        for c in oportunidades
        if not filtro or c.get("area") == filtro or filtro in (c.get("areas") or [])
    ]
    ordenadas = sorted(
        filtradas,
        key=lambda c: (-int(c.get("score") or 0), c.get("publicado_em") or "", c.get("titulo") or ""),
    )

    por_area: dict[str, int] = {}
    for c in ordenadas:
        at = c.get("area_titulo", "Fora do escopo")
        por_area[at] = por_area.get(at, 0) + 1

    return {
        "total_oportunidades": len(ordenadas),
        "total_permanentes": len(permanentes),
        "por_area": por_area,
        "permanentes": permanentes,
        "oportunidades": ordenadas[: max(1, top)],
    }
