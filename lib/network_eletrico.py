"""Motor de networking e prospecção para o segmento elétrico no LinkedIn.

Usa apenas a biblioteca padrão do Python na importação; `ApifyClient` é
carregado sob demanda apenas ao consultar URLs ao vivo (`--post-url`).
"""
from __future__ import annotations

import csv
import datetime as _dt
import hashlib
import io
import json
import re
import unicodedata
from pathlib import Path
from typing import Any, Optional, Sequence

from ._env import load_env

BUNDLE = Path(__file__).resolve().parents[1]
DEFAULT_PIPELINE_PATH = BUNDLE / "memory" / "network-eletrico.json"
MAX_CONVITE_CHARS = 200

VALID_STATUSES = (
    "novo",
    "convite_enviado",
    "conectado",
    "comentado",
    "dm_enviada",
    "reuniao",
    "descartado",
)

SUBSEGMENTOS_ELETRICOS: dict[str, dict[str, Any]] = {
    "solar_bess": {
        "titulo": "Solar & BESS",
        "keywords": (
            "solar",
            "fv",
            "fotovoltaica",
            "fotovoltaico",
            "fotovoltaicos",
            "fotovoltaicas",
            "geracao distribuida",
            "gd",
            "bess",
            "armazenamento",
            "baterias",
            "lfp",
            "inversor",
            "usina",
            "usinas solares",
            "usina solar",
            "microgeracao",
            "minigeracao",
            "energia renovavel",
            "off-grid",
            "on-grid",
            "hibrido",
            "comissionamento",
            "curtailment",
            "grid zero",
            "microrrede",
            "microrredes",
        ),
        "peso": 32,
        "tema_convite": "projetos de energia solar, BESS e engenharia aplicada",
        "comentario_foco": (
            "Na prática de campo, alinhar ventilação/reaperto de inversor, proteções (NBR 16690/5410) "
            "e perfil de carga com BESS evita parada no primeiro ano."
        ),
        "dm_pergunta": (
            "Como tem enxergado a demanda por BESS, adequação elétrica e comissionamento "
            "em sistemas solares na sua região?"
        ),
    },
    "engenharia_projetos": {
        "titulo": "Engenharia Elétrica & Projetos",
        "keywords": (
            "engenheiro eletricista",
            "engenheira eletricista",
            "engenheiro de energia",
            "engenheira de energia",
            "engenharia eletrica",
            "projeto eletrico",
            "projetos eletricos",
            "instalacoes eletricas",
            "quadros eletricos",
            "projetista",
            "eletrotecnica",
            "eletrotecnico",
            "eletrotecnicos",
            "homologacao",
            "concessionaria",
            "art",
            "trt",
            "nbr 5410",
            "nbr 16690",
            "eficiencia energetica",
            "geracao de energia",
            "energia eletrica",
            "energias renovaveis",
            "setor eletrico",
            "superintendente de energia",
            "energisa",
            "neoenergia",
            "cemig",
            "cpfl",
            "enel",
            "copel",
            "equatorial",
            "eletrica",
            "eletrico",
        ),
        "peso": 30,
        "tema_convite": "projetos elétricos, homologação e troca técnica de campo",
        "comentario_foco": (
            "No AutoCAD com TRT/ART, projetar já prevendo execução de campo e exigências da concessionária "
            "(NBR 5410) corta reprova e retrabalho."
        ),
        "dm_pergunta": (
            "Como estão as aprovações e homologações junto às concessionárias nos seus projetos recentes?"
        ),
    },
    "subestacao_media_tensao": {
        "titulo": "Subestações, MT & SPDA",
        "keywords": (
            "subestacao",
            "subestacoes",
            "media tensao",
            "alta tensao",
            "mt/at",
            "bt/mt",
            "grupo a",
            "cabine primaria",
            "spda",
            "aterramento",
            "nbr 5419",
            "seletividade",
            "protecao eletrica",
            "rele de protecao",
            "reles de protecao",
            "nr-10 sep",
            "sep",
            "prodist",
            "transformador",
        ),
        "peso": 30,
        "tema_convite": "subestações, proteção em média tensão e SPDA",
        "comentario_foco": (
            "Em média tensão e SPDA, validar seletividade, aterramento (NBR 5419) e procedimentos "
            "NR-10 SEP antes de energizar reduz risco e indisponibilidade."
        ),
        "dm_pergunta": (
            "Como tem visto a procura por adequação de proteção, seletividade e SPDA em instalações comerciais/industriais?"
        ),
    },
    "manutencao_industrial": {
        "titulo": "Manutenção Elétrica & Indústria",
        "keywords": (
            "manutencao eletrica",
            "operacao e manutencao",
            "o&m",
            "pch",
            "eletromecanica",
            "eletromecanico",
            "utilidades",
            "termografia",
            "nr-10",
            "nr10",
            "quadro eletrico",
            "qdc",
            "qta",
            "qualidade de energia",
            "eletricista industrial",
            "instalador eletricista",
            "eletricista predial",
            "eletricista de manutencao",
            "comissionamento eletrico",
            "eletricista",
        ),
        "peso": 28,
        "tema_convite": "confiabilidade elétrica, quadros e eficiência energética",
        "comentario_foco": (
            "Na rotina de O&M, combinar termografia, reaperto de QDC/QTA e checagem de NR-10 "
            "previne parada não planejada e aquece menos os componentes."
        ),
        "dm_pergunta": (
            "Quais falhas têm pesado mais nos chamados de O&M e confiabilidade elétrica na sua operação hoje?"
        ),
    },
    "mobilidade_eletrica": {
        "titulo": "Mobilidade Elétrica & Wallbox",
        "keywords": (
            "wallbox",
            "carregador veicular",
            "carregamento veicular",
            "eletroposto",
            "mobilidade eletrica",
            "eletromobilidade",
            "veiculo eletrico",
            "recarga veicular",
            "recarga rapida",
            "infraestrutura de recarga",
        ),
        "peso": 28,
        "tema_convite": "infraestrutura de recarga VE e adequação elétrica",
        "comentario_foco": (
            "Da recarga dedicada de 7 kW ao rápido de 50 kW, o ponto crítico costuma ser "
            "demanda contratada, proteção no QDC e balanceamento de carga."
        ),
        "dm_pergunta": (
            "Como tem visto a demanda por adequação de padrão e recarga VE em condomínios e empresas?"
        ),
    },
    "distribuidores_fornecedores": {
        "titulo": "Distribuidores & Fabricantes",
        "keywords": (
            "distribuidora de energia",
            "material eletrico",
            "materiais eletricos",
            "equipamentos eletricos",
            "automacao eletrica",
            "painel eletrico",
            "paineis eletricos",
            "inversores",
            "modulos fotovoltaicos",
            "weg",
            "schneider",
            "abb",
            "siemens",
            "fortlev",
            "growatt",
            "deye",
            "sungrow",
            "huawei",
            "delta electronics",
            "fronius",
            "byd",
            "goodwe",
        ),
        "peso": 24,
        "tema_convite": "soluções do setor elétrico e parcerias técnicas",
        "comentario_foco": (
            "Especificação técnica alinhada com quem instala em campo reduz troca de equipamento "
            "e agiliza o comissionamento."
        ),
        "dm_pergunta": (
            "Quais linhas de inversores, proteções ou armazenamento têm saído mais nos projetos recentes?"
        ),
    },
}

DECISORES_KEYWORDS = (
    "diretor",
    "diretora",
    "director",
    "socio",
    "socia",
    "ceo",
    "cto",
    "coo",
    "founder",
    "fundador",
    "fundadora",
    "proprietario",
    "dono",
    "head",
    "gerente",
    "gerente comercial",
    "gerente operacional",
    "gerente de obras",
    "gerente de projetos",
    "coordenador",
    "supervisor",
    "gestor",
    "chefe",
    "site manager",
    "project manager",
    "manager",
    "gestao de obras",
    "responsavel tecnico",
)

PEER_KEYWORDS = (
    "engenheiro",
    "engenheira",
    "engineer",
    "projetista",
    "eletrotecnico",
    "eletromecanico",
    "eletromecanica",
    "eletricista",
    "integrador",
    "tecnico",
    "tecnica",
    "consultor tecnico",
    "especialista",
    "comissionamento",
)

EXECUTIVO_SENIOR_KEYWORDS = (
    "vp",
    "vice presidente",
    "vice-president",
    "cfo",
    "ceo",
    "diretor executivo",
    "diretora executiva",
    "managing director",
    "superintendente",
)

ASPIRATIONAL_PRIORITARIOS = (
    "superintendente",
    "vp",
    "vice presidente",
    "vice-president",
    "diretor executivo",
    "diretora executiva",
    "managing director",
)

ENERGIA_COMPOSTA_TERMOS = (
    "engenharia",
    "usina",
    "pch",
    "uhe",
    "eolica",
    "geracao",
    "concessionaria",
)

EXCLUSAO_KEYWORDS = (
    "social media",
    "trafego pago",
    "drop shipping",
    "dropshipping",
    "day trade",
    "coach de vendas",
    "copywriter",
    "recruiter",
    "tech recruiter",
)

REGIAO_DF_TERMOS = (
    "brasilia",
    "distrito federal",
    "df",
    "taguatinga",
    "aguas claras",
    "ceilandia",
    "guara",
    "sobradinho",
    "gama",
    "planaltina",
)

REGIAO_GO_TERMOS = (
    "goias",
    "goiania",
    "anapolis",
    "alexania",
    "aparecida de goiania",
    "aguas lindas",
    "caldas novas",
    "jatai",
    "rio verde",
    "luziania",
    "valparaiso",
    "turvania",
    "itumbiara",
    "catalao",
    "go",
)

# Nota: NUNCA incluir "mt" aqui, pois no setor elétrico MT significa Média Tensão.
REGIAO_CO_TERMOS = (
    "mato grosso",
    "cuiaba",
    "campo grande",
    "centro-oeste",
    "centro oeste",
    "ms",
)

_CAMPOS_RECLASSIFICACAO = (
    "subsegmento",
    "subsegmento_titulo",
    "subsegmentos",
    "senioridade",
    "regiao",
    "score",
    "tier",
    "motivos",
    "convite_conexao",
    "sugestao_comentario",
    "abertura_dm",
)

_REGEX_CACHE: dict[str, re.Pattern[str]] = {}


def _normalizar(texto: str) -> str:
    sem_acento = unicodedata.normalize("NFKD", texto or "").encode("ascii", "ignore").decode("ascii")
    return re.sub(r"\s+", " ", sem_acento).strip().lower()


def _contem_termo(texto_norm: str, termo: str) -> bool:
    if not texto_norm or not termo:
        return False
    termo_norm = _normalizar(termo)
    if not termo_norm:
        return False
    pat = _REGEX_CACHE.get(termo_norm)
    if pat is None:
        if termo_norm == "eletricista":
            pat = re.compile(r"(?<!engenheiro )(?<!engenheira )(?<![a-z0-9])eletricista(?![a-z0-9])")
        else:
            pat = re.compile(rf"(?<![a-z0-9]){re.escape(termo_norm)}(?![a-z0-9])")
        _REGEX_CACHE[termo_norm] = pat
    return bool(pat.search(texto_norm))


def _detectar_regiao(texto_norm: str) -> str:
    if any(_contem_termo(texto_norm, k) for k in REGIAO_DF_TERMOS):
        return "DF"
    if any(_contem_termo(texto_norm, k) for k in REGIAO_GO_TERMOS):
        return "GO"
    if any(_contem_termo(texto_norm, k) for k in REGIAO_CO_TERMOS):
        return "Centro-Oeste"
    return "Nacional"


def _limitar(texto: str, limite: int = 300) -> str:
    texto = re.sub(r"\s+", " ", (texto or "")).strip()
    if len(texto) <= limite:
        return texto
    cortado = texto[: limite - 1].rsplit(" ", 1)[0].rstrip(",;:-")
    return f"{cortado}." if len(cortado) + 1 <= limite else texto[:limite]


def _gerar_id(nome: str, url: str = "", empresa: str = "") -> str:
    chave = _normalizar(url) or f"{_normalizar(nome)}|{_normalizar(empresa)}"
    return hashlib.sha1(chave.encode("utf-8")).hexdigest()[:12]


def _detectar_senioridade(texto_norm: str) -> str:
    if any(
        _contem_termo(texto_norm, k)
        for k in (
            "ceo",
            "founder",
            "fundador",
            "fundadora",
            "socio",
            "socia",
            "proprietario",
            "dono",
            "vp",
            "vice presidente",
            "vice-president",
        )
    ):
        return "C-level / Fundador"
    if any(_contem_termo(texto_norm, k) for k in ("superintendente", "diretor", "diretora", "director", "head")):
        return "Diretoria / Head"
    if any(
        _contem_termo(texto_norm, k)
        for k in ("gerente", "coordenador", "supervisor", "gestor", "chefe", "site manager", "project manager", "manager")
    ):
        return "Gerência / Coordenação"
    if any(
        _contem_termo(texto_norm, k)
        for k in ("engenheiro", "engenheira", "engineer", "projetista", "especialista", "consultor", "responsavel tecnico")
    ):
        return "Engenharia / Especialista"
    if any(
        _contem_termo(texto_norm, k)
        for k in ("eletrotecnico", "eletrotecnica", "eletromecanico", "eletromecanica", "eletricista", "tecnico", "tecnica", "instalador")
    ):
        return "Técnico / Campo"
    return "Outro"


def classificar_perfil(
    nome: str,
    headline: str = "",
    empresa: str = "",
    url: str = "",
    origem: str = "manual",
    comentario: str = "",
) -> dict[str, Any]:
    """Pontua e classifica um contato do LinkedIn segundo o ICP do segmento elétrico."""
    nome_clean = re.sub(r"\s+", " ", (nome or "")).strip() or "Contato sem nome"
    primeiro_nome = nome_clean.split(" ", 1)[0]
    head_clean = re.sub(r"\s+", " ", (headline or "")).strip()
    emp_clean = re.sub(r"\s+", " ", (empresa or "")).strip()

    texto_base = _normalizar(" ".join(x for x in (head_clean, emp_clean, comentario) if x))
    motivos: list[str] = []

    sub_matches: list[tuple[str, int]] = []
    for slug, cfg in SUBSEGMENTOS_ELETRICOS.items():
        hits = [kw for kw in cfg["keywords"] if _contem_termo(texto_base, kw)]
        if hits:
            sub_matches.append((slug, cfg["peso"] + min(8, (len(hits) - 1) * 4)))
            motivos.append(f"{cfg['titulo']} ({', '.join(hits[:2])})")

    tem_exclusao_bruta = any(_contem_termo(texto_base, k) for k in EXCLUSAO_KEYWORDS)
    if (
        not tem_exclusao_bruta
        and _contem_termo(texto_base, "energia")
        and any(_contem_termo(texto_base, t) for t in ENERGIA_COMPOSTA_TERMOS)
        and all(slug != "engenharia_projetos" for slug, _ in sub_matches)
    ):
        termo_composto = next(t for t in ENERGIA_COMPOSTA_TERMOS if _contem_termo(texto_base, t))
        sub_matches.append(("engenharia_projetos", SUBSEGMENTOS_ELETRICOS["engenharia_projetos"]["peso"]))
        motivos.append(f"Engenharia Elétrica & Projetos (energia + {termo_composto})")

    sub_matches.sort(key=lambda item: item[1], reverse=True)
    subsegmentos = [s for s, _ in sub_matches]
    subsegmento_principal = subsegmentos[0] if subsegmentos else "fora_icp"

    score = 0
    if sub_matches:
        score += sub_matches[0][1]
        if len(sub_matches) > 1:
            score += min(12, len(sub_matches[1:]) * 6)

    tem_decisor = any(_contem_termo(texto_base, k) for k in DECISORES_KEYWORDS)
    tem_peer = any(_contem_termo(texto_base, k) for k in PEER_KEYWORDS)
    tem_exec_senior = any(_contem_termo(texto_base, k) for k in EXECUTIVO_SENIOR_KEYWORDS)
    tem_aspirational_prioritario = any(_contem_termo(texto_base, k) for k in ASPIRATIONAL_PRIORITARIOS)

    if tem_decisor:
        score += 28
        motivos.append("Cargo decisor")
    elif tem_peer:
        score += 22
        motivos.append("Perfil técnico/par")

    if emp_clean:
        score += 8
    if url:
        score += 6
    if comentario and len(comentario.strip()) >= 20:
        score += 12
        motivos.append("Comentário técnico substancial")

    regiao = _detectar_regiao(texto_base)
    if regiao in ("DF", "GO") and sub_matches:
        score += 6
        motivos.append("Região prioritária (DF/GO)")

    tem_exclusao = tem_exclusao_bruta and not sub_matches
    if tem_exclusao:
        score = max(0, score - 40)
        motivos.append("Fora do setor elétrico (regra de exclusão)")

    score = max(0, min(100, score))
    senioridade = _detectar_senioridade(texto_base)

    if not sub_matches or tem_exclusao:
        tier = "Other"
    elif tem_aspirational_prioritario:
        tier = "Aspirational"
    elif tem_decisor and score >= 55:
        tier = "Prospect"
    elif tem_exec_senior:
        tier = "Aspirational"
    elif tem_peer or score >= 35:
        tier = "Peer"
    else:
        tier = "Aspirational"

    cfg_sub = SUBSEGMENTOS_ELETRICOS.get(subsegmento_principal)
    tema_curto = cfg_sub["titulo"] if cfg_sub else "setor elétrico"
    emp_trecho = f" na {emp_clean}" if emp_clean and len(emp_clean) <= 32 else ""

    if tier == "Prospect":
        convite = (
            f"Olá {primeiro_nome}! Vi sua atuação{emp_trecho} em {tema_curto}. "
            "Atuo com elétrica e solar/BESS e gostaria de conectar para trocar experiências."
        )
    elif tier == "Peer":
        convite = (
            f"Olá {primeiro_nome}! Acompanho profissionais de {tema_curto}{emp_trecho}. "
            "Atuo em projetos solares/elétrica e seria ótimo trocarmos referências."
        )
    elif tier == "Aspirational":
        convite = (
            f"Olá {primeiro_nome}, acompanho seu trabalho{emp_trecho} no setor elétrico. "
            "Seria um prazer conectar para acompanhar suas análises."
        )
    else:
        convite = (
            f"Olá {primeiro_nome}! Atuo no segmento elétrico e energia solar "
            "e gostaria de adicionar você à minha rede profissional."
        )

    titulo_sub = cfg_sub["titulo"] if cfg_sub else "Fora ICP"
    tema_texto = cfg_sub["titulo"] if cfg_sub else "o setor elétrico"
    comentario_foco = (
        cfg_sub["comentario_foco"]
        if cfg_sub
        else "Na prática de campo, alinhar proteção (NBR 5410/5419) com o perfil de carga faz toda a diferença no retorno do projeto."
    )
    comentario_sug = f"Excelente ponto sobre {tema_texto}, {primeiro_nome}. {comentario_foco}"

    regiao_trecho = " Também atuo entre o DF e Goiás com projetos FV, TRT, laudos e comissionamento." if regiao in ("DF", "GO") else ""
    dm_pergunta = (
        cfg_sub["dm_pergunta"]
        if cfg_sub
        else "Como tem visto a demanda de adequação elétrica e sistemas solar/BESS nos projetos recentes por aí?"
    )
    dm_sug = (
        f"Obrigado pela conexão, {primeiro_nome}! Vi sua frente em {tema_texto}{emp_trecho}.{regiao_trecho} "
        f"{dm_pergunta}"
    )

    return {
        "id": _gerar_id(nome_clean, url=url, empresa=emp_clean),
        "nome": nome_clean,
        "primeiro_nome": primeiro_nome,
        "headline": head_clean,
        "empresa": emp_clean,
        "url": (url or "").strip(),
        "origem": origem,
        "subsegmento": subsegmento_principal,
        "subsegmento_titulo": titulo_sub,
        "subsegmentos": subsegmentos,
        "senioridade": senioridade,
        "regiao": regiao,
        "score": score,
        "tier": tier,
        "motivos": motivos,
        "convite_conexao": _limitar(convite, MAX_CONVITE_CHARS),
        "sugestao_comentario": comentario_sug,
        "abertura_dm": dm_sug,
        "status": "novo",
        "nota": "",
        "atualizado_em": _dt.datetime.now().isoformat(timespec="seconds"),
    }


def _pick_col(row: dict[str, str], candidates: Sequence[str]) -> str:
    lowered = {k.strip().lower(): (v or "").strip() for k, v in row.items() if k}
    for cand in candidates:
        if cand in lowered and lowered[cand]:
            return lowered[cand]
    return ""


def importar_csv_linkedin(caminho: str | Path) -> list[dict[str, Any]]:
    """Lê CSV de conexões ou leads do LinkedIn (ignora preâmbulo 'Notes:' se presente)."""
    raw = Path(caminho).read_text(encoding="utf-8-sig")
    linhas = raw.splitlines()
    inicio = 0
    for idx, linha in enumerate(linhas[:10]):
        low = linha.lower()
        if ("first name" in low and ("last name" in low or "company" in low)) or (
            "nome" in low and ("cargo" in low or "empresa" in low or "headline" in low)
        ):
            inicio = idx
            break
    conteudo = "\n".join(linhas[inicio:])
    sample = conteudo[:2048]
    delim = ";" if sample.count(";") > sample.count(",") else ","
    reader = csv.DictReader(io.StringIO(conteudo), delimiter=delim)

    out: list[dict[str, Any]] = []
    for row in reader:
        first = _pick_col(row, ("first name", "primeiro nome"))
        last = _pick_col(row, ("last name", "sobrenome"))
        nome = _pick_col(row, ("nome", "name", "full name", "nome completo")) or f"{first} {last}".strip()
        if not nome:
            continue
        headline = _pick_col(row, ("position", "cargo", "headline", "titulo", "título", "subtitle"))
        empresa = _pick_col(row, ("company", "empresa", "organization"))
        url = _pick_col(row, ("url", "profile url", "linkedin", "linkedin url"))
        out.append(classificar_perfil(nome, headline=headline, empresa=empresa, url=url, origem="csv_linkedin"))
    return out


def importar_texto_colado(texto: str) -> list[dict[str, Any]]:
    """Converte linhas coladas (ex.: 'Nome | Cargo / Empresa | URL') em perfis classificados."""
    out: list[dict[str, Any]] = []
    for linha in (texto or "").splitlines():
        item = linha.strip().lstrip("-•* ").strip()
        if not item:
            continue
        url = ""
        m_url = re.search(r"https?://\S+", item)
        if m_url:
            url = m_url.group(0).rstrip(".,;)")
            item = (item[: m_url.start()] + " " + item[m_url.end() :]).strip()

        partes = [p.strip() for p in re.split(r"\s*[|;]\s*|\s+-\s+", item) if p.strip()]
        if not partes:
            continue
        nome = partes[0]
        headline = partes[1] if len(partes) > 1 else ""
        empresa = partes[2] if len(partes) > 2 else ""
        if not empresa and "/" in headline:
            sub = [x.strip() for x in headline.split("/", 1)]
            headline, empresa = sub[0], sub[1]
        elif not empresa and " na " in headline.lower():
            idx = headline.lower().rfind(" na ")
            empresa = headline[idx + 4 :].strip()
            headline = headline[:idx].strip()
        elif not empresa and " at " in headline.lower():
            idx = headline.lower().rfind(" at ")
            empresa = headline[idx + 4 :].strip()
            headline = headline[:idx].strip()

        out.append(classificar_perfil(nome, headline=headline, empresa=empresa, url=url, origem="lista_colada"))
    return out


def importar_engajadores_post(post_url: str, max_items: int = 100) -> list[dict[str, Any]]:
    """Coleta engajadores de um post do LinkedIn via ApifyClient quando APIFY_TOKEN está definido."""
    load_env()
    from .apify_client import ApifyClient, ApifyError

    try:
        client = ApifyClient()
        registros = client.fetch_post_engagers(post_url=post_url, max_items=max_items)
    except ApifyError as exc:
        raise RuntimeError(
            f"Não foi possível consultar o post via Apify ({exc}). "
            "Sem APIFY_TOKEN no .env, cole a lista com --text ou importe um CSV com --csv."
        ) from exc

    out: list[dict[str, Any]] = []
    for r in registros:
        out.append(
            classificar_perfil(
                nome=str(r.get("name") or ""),
                headline=str(r.get("subtitle") or ""),
                empresa="",
                url=str(r.get("url_profile") or ""),
                origem=f"post:{r.get('type', 'engager')}",
                comentario=str(r.get("content") or ""),
            )
        )
    return out


def carregar_pipeline(pipeline_path: Optional[Path] = None) -> list[dict[str, Any]]:
    path = Path(pipeline_path) if pipeline_path else DEFAULT_PIPELINE_PATH
    if not path.exists():
        return []
    try:
        dados = json.loads(path.read_text(encoding="utf-8"))
        return dados if isinstance(dados, list) else []
    except Exception:
        return []


def salvar_pipeline(contatos: list[dict[str, Any]], pipeline_path: Optional[Path] = None) -> Path:
    path = Path(pipeline_path) if pipeline_path else DEFAULT_PIPELINE_PATH
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(contatos, ensure_ascii=False, indent=2), encoding="utf-8")
    return path


def adicionar_contatos(
    novos: Sequence[dict[str, Any]],
    pipeline_path: Optional[Path] = None,
) -> tuple[list[dict[str, Any]], int, int]:
    """Adiciona perfis ao pipeline preservando status existente e evitando duplicatas."""
    atuais = carregar_pipeline(pipeline_path)
    por_id = {c.get("id"): c for c in atuais if c.get("id")}
    adicionados = 0
    atualizados = 0

    for item in novos:
        cid = item.get("id") or _gerar_id(item.get("nome", ""), item.get("url", ""), item.get("empresa", ""))
        item["id"] = cid
        if cid in por_id:
            existente = por_id[cid]
            for campo in ("headline", "empresa", "url", *_CAMPOS_RECLASSIFICACAO):
                if item.get(campo):
                    existente[campo] = item[campo]
            atualizados += 1
        else:
            por_id[cid] = item
            adicionados += 1

    resultado = sorted(por_id.values(), key=lambda c: (-int(c.get("score") or 0), c.get("nome", "")))
    salvar_pipeline(resultado, pipeline_path)
    return resultado, adicionados, atualizados


def reclassificar_pipeline(
    pipeline_path: Optional[Path] = None,
    dry_run: bool = False,
) -> dict[str, Any]:
    """Reclassifica todos os contatos preservando id, status, nota, origem e datas."""
    contatos = carregar_pipeline(pipeline_path)
    alterados = 0
    promovidos_icp = 0
    mudancas_tier: list[dict[str, Any]] = []
    novos_contatos: list[dict[str, Any]] = []

    for c in contatos:
        novo = classificar_perfil(
            nome=c.get("nome", ""),
            headline=c.get("headline", ""),
            empresa=c.get("empresa", ""),
            url=c.get("url", ""),
            origem=c.get("origem", "manual"),
        )
        tier_antes = c.get("tier", "Other")
        score_antes = int(c.get("score") or 0)
        sub_antes = c.get("subsegmento", "fora_icp")
        regiao_antes = c.get("regiao")

        atualizado = dict(c)
        for campo in _CAMPOS_RECLASSIFICACAO:
            atualizado[campo] = novo[campo]

        mudou = (
            atualizado.get("tier") != tier_antes
            or int(atualizado.get("score") or 0) != score_antes
            or atualizado.get("subsegmento") != sub_antes
            or atualizado.get("regiao") != regiao_antes
            or atualizado.get("convite_conexao") != c.get("convite_conexao")
            or atualizado.get("sugestao_comentario") != c.get("sugestao_comentario")
            or atualizado.get("abertura_dm") != c.get("abertura_dm")
        )
        if mudou:
            alterados += 1
        if tier_antes == "Other" and atualizado.get("tier") != "Other":
            promovidos_icp += 1
        if tier_antes != atualizado.get("tier"):
            mudancas_tier.append(
                {
                    "id": atualizado.get("id", ""),
                    "nome": atualizado.get("nome", ""),
                    "de": tier_antes,
                    "para": atualizado.get("tier", ""),
                    "score_antes": score_antes,
                    "score_depois": int(atualizado.get("score") or 0),
                    "subsegmento": atualizado.get("subsegmento", ""),
                    "regiao": atualizado.get("regiao", "Nacional"),
                }
            )
        novos_contatos.append(atualizado)

    ordenados = sorted(novos_contatos, key=lambda item: (-int(item.get("score") or 0), item.get("nome", "")))
    if not dry_run:
        salvar_pipeline(ordenados, pipeline_path)

    return {
        "total": len(ordenados),
        "alterados": alterados,
        "promovidos_icp": promovidos_icp,
        "mudancas_tier": mudancas_tier,
        "dry_run": dry_run,
    }


def _encontrar_contato(contatos: Sequence[dict[str, Any]], identificador: str) -> Optional[dict[str, Any]]:
    alvo = _normalizar(identificador)
    for c in contatos:
        if (
            c.get("id") == identificador
            or (alvo and alvo in _normalizar(c.get("nome", "")))
            or (alvo and c.get("url") and alvo in _normalizar(c.get("url", "")))
        ):
            return c
    return None


def atualizar_status(
    identificador: str,
    novo_status: str,
    nota: str = "",
    pipeline_path: Optional[Path] = None,
    agora: Optional[_dt.datetime] = None,
) -> dict[str, Any]:
    if novo_status not in VALID_STATUSES:
        raise ValueError(f"Status inválido: {novo_status!r}. Use um de: {', '.join(VALID_STATUSES)}")
    contatos = carregar_pipeline(pipeline_path)
    encontrado = _encontrar_contato(contatos, identificador)
    if not encontrado:
        raise KeyError(f"Contato não encontrado no pipeline: {identificador!r}")

    agora_dt = agora or _dt.datetime.now()
    ts = agora_dt.isoformat(timespec="seconds")
    encontrado["status"] = novo_status
    encontrado["atualizado_em"] = ts
    if novo_status in ("conectado", "comentado"):
        encontrado["engajado_em"] = ts
    if nota:
        encontrado["nota"] = nota.strip()
    salvar_pipeline(contatos, pipeline_path)
    return encontrado


def atualizar_status_lote(
    identificadores: Sequence[str],
    novo_status: str,
    nota: str = "",
    pipeline_path: Optional[Path] = None,
    agora: Optional[_dt.datetime] = None,
) -> dict[str, Any]:
    """Atualiza múltiplos contatos em uma única leitura/gravação do pipeline."""
    if novo_status not in VALID_STATUSES:
        raise ValueError(f"Status inválido: {novo_status!r}. Use um de: {', '.join(VALID_STATUSES)}")
    contatos = carregar_pipeline(pipeline_path)
    agora_dt = agora or _dt.datetime.now()
    ts = agora_dt.isoformat(timespec="seconds")

    atualizados: list[dict[str, Any]] = []
    nao_encontrados: list[str] = []
    vistos: set[str] = set()

    for raw_id in identificadores:
        ident = (raw_id or "").strip()
        if not ident:
            continue
        encontrado = _encontrar_contato(contatos, ident)
        if not encontrado:
            nao_encontrados.append(ident)
            continue
        cid = encontrado.get("id", "")
        if cid in vistos:
            continue
        vistos.add(cid)
        encontrado["status"] = novo_status
        encontrado["atualizado_em"] = ts
        if novo_status in ("conectado", "comentado"):
            encontrado["engajado_em"] = ts
        if nota:
            encontrado["nota"] = nota.strip()
        atualizados.append(encontrado)

    if atualizados:
        salvar_pipeline(contatos, pipeline_path)
    return {"atualizados": atualizados, "nao_encontrados": nao_encontrados}


def _normalizar_filtro(valor: Optional[str | Sequence[str]]) -> Optional[set[str]]:
    if valor is None:
        return None
    if isinstance(valor, str):
        itens = [_normalizar(p) for p in valor.split(",") if p.strip()]
    else:
        itens = [_normalizar(str(p)) for p in valor if str(p).strip()]
    return set(itens) if itens else None


def filtrar_contatos(
    contatos: Sequence[dict[str, Any]],
    status: Optional[str | Sequence[str]] = None,
    tier: Optional[str | Sequence[str]] = None,
    regiao: Optional[str | Sequence[str]] = None,
    subsegmento: Optional[str | Sequence[str]] = None,
    busca: Optional[str] = None,
    min_score: int = 0,
) -> list[dict[str, Any]]:
    """Filtra contatos por critérios combináveis e ordena por score decrescente."""
    f_status = _normalizar_filtro(status)
    f_tier = _normalizar_filtro(tier)
    f_regiao = _normalizar_filtro(regiao)
    f_sub = _normalizar_filtro(subsegmento)
    f_busca = _normalizar(busca or "")

    filtrados: list[dict[str, Any]] = []
    for c in contatos:
        if int(c.get("score") or 0) < min_score:
            continue
        if f_status and _normalizar(c.get("status", "novo")) not in f_status:
            continue
        if f_tier and _normalizar(c.get("tier", "Other")) not in f_tier:
            continue
        if f_regiao and _normalizar(c.get("regiao", "Nacional")) not in f_regiao:
            continue
        if f_sub:
            sub_val = _normalizar(c.get("subsegmento", "fora_icp"))
            subs_all = {_normalizar(s) for s in (c.get("subsegmentos") or [])}
            if sub_val not in f_sub and not (subs_all & f_sub):
                continue
        if f_busca:
            blob = _normalizar(
                " ".join(
                    str(c.get(k, ""))
                    for k in ("nome", "headline", "empresa", "url", "nota", "subsegmento_titulo", "regiao")
                )
            )
            if f_busca not in blob:
                continue
        filtrados.append(c)

    return sorted(filtrados, key=lambda item: (-int(item.get("score") or 0), item.get("nome", "")))


def _horas_desde(ts_iso: str, agora: _dt.datetime) -> float:
    if not ts_iso:
        return 0.0
    try:
        dt = _dt.datetime.fromisoformat(ts_iso)
        return (agora - dt).total_seconds() / 3600.0
    except Exception:
        return 0.0


def resumo_funil(
    contatos: Sequence[dict[str, Any]],
    agora: Optional[_dt.datetime] = None,
    dias_convite_pendente: int = 5,
    dias_convite_vencido: int = 14,
    dias_dm_followup: int = 5,
) -> dict[str, Any]:
    """Calcula totais do funil e filas acionáveis de auditoria/follow-up."""
    ref = agora or _dt.datetime.now()
    ordenados = sorted(contatos, key=lambda c: (-int(c.get("score") or 0), c.get("nome", "")))

    totais_status: dict[str, int] = {}
    totais_tier: dict[str, int] = {}
    totais_sub: dict[str, int] = {}
    totais_regiao: dict[str, int] = {}

    dms_janela_quente: list[dict[str, Any]] = []
    dms_atrasadas: list[dict[str, Any]] = []
    convites_verificar: list[dict[str, Any]] = []
    convites_vencidos: list[dict[str, Any]] = []
    dms_followup: list[dict[str, Any]] = []

    for c in ordenados:
        st = c.get("status", "novo")
        t = c.get("tier", "Other")
        sub = c.get("subsegmento_titulo", "Fora ICP")
        reg = c.get("regiao", "Nacional")

        totais_status[st] = totais_status.get(st, 0) + 1
        totais_tier[t] = totais_tier.get(t, 0) + 1
        totais_sub[sub] = totais_sub.get(sub, 0) + 1
        totais_regiao[reg] = totais_regiao.get(reg, 0) + 1

        if st in ("conectado", "comentado") and t in ("Prospect", "Peer"):
            horas = _horas_desde(c.get("engajado_em") or c.get("atualizado_em") or "", ref)
            if 24.0 <= horas <= 72.0:
                dms_janela_quente.append(c)
            elif horas > 72.0:
                dms_atrasadas.append(c)
        elif st == "convite_enviado":
            dias = _horas_desde(c.get("atualizado_em") or "", ref) / 24.0
            if dias >= dias_convite_vencido:
                convites_vencidos.append(c)
            elif dias >= dias_convite_pendente:
                convites_verificar.append(c)
        elif st == "dm_enviada":
            dias = _horas_desde(c.get("atualizado_em") or "", ref) / 24.0
            if dias >= dias_dm_followup:
                dms_followup.append(c)

    return {
        "total": len(ordenados),
        "totais_por_status": totais_status,
        "totais_por_tier": totais_tier,
        "resumo_por_subsegmento": totais_sub,
        "totais_por_regiao": totais_regiao,
        "dms_janela_quente": dms_janela_quente,
        "dms_atrasadas": dms_atrasadas,
        "convites_verificar": convites_verificar,
        "convites_vencidos": convites_vencidos,
        "dms_followup": dms_followup,
    }


def relatorio_diario(
    contatos: Sequence[dict[str, Any]],
    limite_convites: int = 15,
    limite_comentarios: int = 8,
    limite_dms: int = 10,
    agora: Optional[_dt.datetime] = None,
    regioes: Optional[Sequence[str] | str] = None,
) -> dict[str, Any]:
    """Monta filas diárias respeitando limites seguros e janela de 24-72h antes de DM."""
    ref = agora or _dt.datetime.now()
    ordenados = sorted(contatos, key=lambda c: (-int(c.get("score") or 0), c.get("nome", "")))
    funil = resumo_funil(ordenados, agora=ref)

    f_regiao = _normalizar_filtro(regioes)
    candidatos = [
        c for c in ordenados if not f_regiao or _normalizar(c.get("regiao", "Nacional")) in f_regiao
    ]

    convites = [
        c
        for c in candidatos
        if c.get("status", "novo") == "novo" and c.get("tier") in ("Prospect", "Peer")
    ][:limite_convites]

    comentarios = [
        c
        for c in candidatos
        if c.get("status", "novo") in ("novo", "conectado") and c.get("tier") in ("Aspirational", "Peer")
    ][:limite_comentarios]

    dms: list[dict[str, Any]] = []
    aguardando_24h: list[dict[str, Any]] = []
    for c in candidatos:
        if c.get("status") in ("conectado", "comentado") and c.get("tier") in ("Prospect", "Peer"):
            horas = _horas_desde(c.get("engajado_em") or c.get("atualizado_em") or "", ref)
            if horas >= 24.0:
                dms.append(c)
            else:
                aguardando_24h.append(c)
    dms = dms[:limite_dms]

    return {
        "total": len(ordenados),
        "convites": convites,
        "comentarios": comentarios,
        "dms": dms,
        "aguardando_24h": aguardando_24h,
        "dms_atrasadas": funil["dms_atrasadas"],
        "convites_verificar": funil["convites_verificar"],
        "convites_vencidos": funil["convites_vencidos"],
        "dms_followup": funil["dms_followup"],
        "totais_por_tier": funil["totais_por_tier"],
        "resumo_por_subsegmento": funil["resumo_por_subsegmento"],
        "totais_por_regiao": funil["totais_por_regiao"],
    }


def exportar_crm_leads(contatos: Sequence[dict[str, Any]], min_score: int = 55) -> list[dict[str, Any]]:
    """Formata perfis qualificados do LinkedIn no formato aceito pelo endpoint /api/v1/leads/ do CRM."""
    leads: list[dict[str, Any]] = []
    for c in sorted(contatos, key=lambda x: -int(x.get("score") or 0)):
        if int(c.get("score") or 0) < min_score or c.get("tier") == "Other":
            continue
        leads.append(
            {
                "nome": c["nome"],
                "empresa": c.get("empresa", ""),
                "cargo": c.get("headline", ""),
                "origem": "LinkedIn Network Elétrico",
                "subsegmento": c.get("subsegmento_titulo", ""),
                "tier": c.get("tier", ""),
                "regiao": c.get("regiao", "Nacional"),
                "status": c.get("status", "novo"),
                "score": c.get("score", 0),
                "url_linkedin": c.get("url", ""),
                "observacoes": (
                    f"Tier: {c.get('tier')} | Score: {c.get('score')} | "
                    f"Região: {c.get('regiao', 'Nacional')} | "
                    f"Segmento: {c.get('subsegmento_titulo')} | LinkedIn: {c.get('url', '-')}"
                ),
            }
        )
    return leads
