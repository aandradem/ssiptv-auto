import os
import re
import sys
import urllib.error
import urllib.request
from pathlib import Path
from urllib.parse import urlparse


ARQUIVO_SAIDA = Path("lançamentos.m3u")
ARQUIVO_DEMAIS_CACHE = Path("cache/demais_itens_nao_lancamento.m3u")
ARQUIVO_LOG = Path("cache/lancamentos_log.txt")
GRUPO_PADRAO = "LANÇAMENTOS"
USER_AGENT = "Mozilla/5.0 (SmartTV; Linux; SS-IPTV) AppleWebKit/537.36"

# Padrões que indicam série/episódio ou canal ao vivo (devem ficar fora de lançamentos.m3u)
REGEX_SERIE = re.compile(
    r"(?:\bS\d{1,2}\s*E\d{1,2}\b|\b\d{1,2}x\d{1,2}\b|\btemporada\b|\bepis[oó]dio\b)",
    flags=re.IGNORECASE,
)
REGEX_CANAL_AO_VIVO = re.compile(
    r"(?:\b24h\b|\bao vivo\b|\bcanais?\b|\bhd\b|\bfhd\b|\b4k\b|\bpremiere\b|\bespn\b|\bglobo\b|\bsbt\b|\brecord\b|\bband\b|\bsportv\b|\bhbo\b|\btelecine\b)",
    flags=re.IGNORECASE,
)
# Critérios para considerar um item como filme lançamento
REGEX_LANCAMENTO = re.compile(
    r"(?:\blan[çc]amentos?\b|\bestr[ée]ia\b|\bnovo\b|\b2026\b|\b2025\b)",
    flags=re.IGNORECASE,
)


def dividir_fontes(raw_env: str | None) -> list[str]:
    if not raw_env:
        return []
    partes = re.split(r"[\n,;]+", raw_env)
    return [p.strip() for p in partes if p.strip()]


def url_valida(url: str) -> bool:
    if not url:
        return False
    if re.search(r"\.m3u8\d+$", url, flags=re.IGNORECASE):
        return False
    try:
        parsed = urlparse(url)
        return parsed.scheme in {"http", "https", "rtmp", "rtsp"} and bool(parsed.netloc)
    except ValueError:
        return False


def baixar_m3u(url: str, timeout: int = 25) -> str:
    req = urllib.request.Request(
        url,
        headers={
            "User-Agent": USER_AGENT,
            "Accept": "*/*",
        },
    )
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        raw = resp.read()
    for encoding in ("utf-8-sig", "utf-8", "latin-1"):
        try:
            return raw.decode(encoding)
        except UnicodeDecodeError:
            continue
    return raw.decode("utf-8", errors="replace")


def limpar_titulo(titulo: str) -> str:
    titulo = re.sub(r"\s+", " ", (titulo or "")).strip(" ,;-")
    return titulo if titulo else "Sem título"


def extrair_grupo_original(extinf: str, extgrp_linha: str | None) -> str:
    if extgrp_linha and extgrp_linha.startswith("#EXTGRP:"):
        return extgrp_linha.split(":", 1)[1].strip()
    m = re.search(r'group-title="([^"]*)"', extinf, flags=re.IGNORECASE)
    return m.group(1).strip() if m else ""


def eh_filme_lancamento(titulo: str, grupo_original: str, url: str) -> bool:
    texto_contexto = f"{titulo} {grupo_original}"

    # Exclui explicitamente episódios de série
    if REGEX_SERIE.search(texto_contexto):
        return False

    # Exclui canais ao vivo (preserva links com extensão de filme/VOD se houver)
    extensao_vod = bool(re.search(r"\.(mp4|mkv|avi|mov|m4v)(?:$|\?)", url, flags=re.IGNORECASE))
    if not extensao_vod and REGEX_CANAL_AO_VIVO.search(texto_contexto):
        # Permite se o grupo ou título disser explicitamente "lançamento" ou "lançamentos"
        if not re.search(r"\blan[çc]amentos?\b", texto_contexto, flags=re.IGNORECASE):
            return False

    return bool(REGEX_LANCAMENTO.search(texto_contexto))


def formatar_extinf(linha_extinf: str, titulo_limpo: str) -> str:
    if "," in linha_extinf:
        cabecalho = linha_extinf.rsplit(",", 1)[0]
    else:
        cabecalho = linha_extinf

    if not cabecalho.startswith("#EXTINF:"):
        cabecalho = "#EXTINF:-1"
    else:
        cabecalho = re.sub(r"^#EXTINF:-?\d+", "#EXTINF:-1", cabecalho, count=1)

    cabecalho = re.sub(r'\s*group-title="[^"]*"', "", cabecalho, flags=re.IGNORECASE)
    cabecalho = re.sub(r"\s*group-title=[^\s]+", "", cabecalho, flags=re.IGNORECASE)

    if re.search(r'audio-track="[^"]*"', cabecalho, flags=re.IGNORECASE):
        cabecalho = re.sub(
            r'audio-track="[^"]*"',
            'audio-track="por"',
            cabecalho,
            count=1,
            flags=re.IGNORECASE,
        )
    else:
        cabecalho = f'{cabecalho} audio-track="por"'

    cabecalho = re.sub(r"\s{2,}", " ", cabecalho).strip()
    return f"{cabecalho},{titulo_limpo}"


def normalizar_chave_dedup(titulo: str, url: str) -> tuple[str, str]:
    titulo_norm = re.sub(r"[^a-z0-9]+", "", titulo.lower())
    url_norm = url.strip()
    return (url_norm, titulo_norm)


def parsear_itens(conteudo: str, estatisticas: dict) -> list[dict]:
    itens = []
    extinf_atual = None
    extgrp_atual = None

    for idx, raw_linha in enumerate(conteudo.splitlines(), start=1):
        linha = raw_linha.strip()
        if not linha or linha.startswith("#EXTM3U"):
            continue

        if linha.startswith("#EXTINF:"):
            if extinf_atual is not None:
                estatisticas["descartados_sem_url"] += 1
                estatisticas["log"].append(f"Linha {idx - 1}: #EXTINF descartado sem URL válida.")
            extinf_atual = linha
            extgrp_atual = None
            continue

        if linha.startswith("#EXTGRP:"):
            extgrp_atual = linha
            continue

        if linha.startswith("#"):
            continue

        if extinf_atual is None:
            estatisticas["descartados_sem_extinf"] += 1
            estatisticas["log"].append(f"Linha {idx}: URL ignorada sem #EXTINF anterior ({linha[:80]}).")
            continue

        if not url_valida(linha):
            estatisticas["descartados_url_invalida"] += 1
            estatisticas["log"].append(f"Linha {idx}: URL inválida descartada ({linha[:80]}).")
            extinf_atual = None
            extgrp_atual = None
            continue

        titulo_bruto = extinf_atual.rsplit(",", 1)[1] if "," in extinf_atual else extinf_atual
        titulo_limpo = limpar_titulo(titulo_bruto)
        grupo_original = extrair_grupo_original(extinf_atual, extgrp_atual)

        itens.append({
            "extinf_original": extinf_atual,
            "extgrp_original": extgrp_atual,
            "grupo_original": grupo_original,
            "titulo_limpo": titulo_limpo,
            "url": linha,
        })
        extinf_atual = None
        extgrp_atual = None

    if extinf_atual is not None:
        estatisticas["descartados_sem_url"] += 1
        estatisticas["log"].append("Final do arquivo: último #EXTINF descartado sem URL.")

    return itens


def main() -> int:
    fontes = dividir_fontes(os.environ.get("FONTE_URL"))
    estatisticas = {
        "fontes_processadas": 0,
        "itens_lidos": 0,
        "nao_lancamento_mantidos_fora": 0,
        "duplicadas_removidas": 0,
        "descartados_sem_url": 0,
        "descartados_sem_extinf": 0,
        "descartados_url_invalida": 0,
        "lancamentos_finais": 0,
        "log": [],
    }

    itens_brutos: list[dict] = []

    if fontes:
        for url in fontes:
            if not url_valida(url):
                estatisticas["log"].append(f"FONTE_URL inválida ignorada: {url}")
                continue
            try:
                conteudo = baixar_m3u(url)
                estatisticas["fontes_processadas"] += 1
                lidos = parsear_itens(conteudo, estatisticas)
                estatisticas["itens_lidos"] += len(lidos)
                itens_brutos.extend(lidos)
            except (urllib.error.URLError, TimeoutError, OSError) as exc:
                estatisticas["log"].append(f"Falha ao baixar fonte {url}: {exc}")
    elif ARQUIVO_SAIDA.exists():
        conteudo = ARQUIVO_SAIDA.read_text(encoding="utf-8", errors="replace")
        lidos = parsear_itens(conteudo, estatisticas)
        estatisticas["itens_lidos"] += len(lidos)
        itens_brutos.extend(lidos)
    else:
        print("Erro: FONTE_URL não definida e lançamentos.m3u inexistente.", file=sys.stderr)
        return 1

    if not itens_brutos:
        print("Erro: nenhum item válido lido da fonte.", file=sys.stderr)
        return 1

    urls_vistas: set[str] = set()
    titulos_vistos: set[str] = set()
    lancamentos_finais: list[tuple[str, str, str]] = []
    demais_linhas: list[str] = ["#EXTM3U"]

    for item in itens_brutos:
        titulo_limpo = item["titulo_limpo"]
        grupo_original = item["grupo_original"]
        url = item["url"]

        if not eh_filme_lancamento(titulo_limpo, grupo_original, url):
            estatisticas["nao_lancamento_mantidos_fora"] += 1
            demais_linhas.append(item["extinf_original"])
            if item["extgrp_original"]:
                demais_linhas.append(item["extgrp_original"])
            demais_linhas.append(url)
            continue

        url_norm, titulo_norm = normalizar_chave_dedup(titulo_limpo, url)
        if url_norm in urls_vistas or (titulo_norm and titulo_norm in titulos_vistos):
            estatisticas["duplicadas_removidas"] += 1
            estatisticas["log"].append(f"Duplicada removida: '{titulo_limpo}' -> {url_norm[:80]}")
            continue

        urls_vistas.add(url_norm)
        if titulo_norm:
            titulos_vistos.add(titulo_norm)

        extinf_padrao = formatar_extinf(item["extinf_original"], titulo_limpo)
        extgrp_padrao = f"#EXTGRP:{GRUPO_PADRAO}"
        lancamentos_finais.append((extinf_padrao, extgrp_padrao, url))

    estatisticas["lancamentos_finais"] = len(lancamentos_finais)

    linhas_saida = ["#EXTM3U"]
    for extinf_padrao, extgrp_padrao, url in lancamentos_finais:
        linhas_saida.append(extinf_padrao)
        linhas_saida.append(extgrp_padrao)
        linhas_saida.append(url)

    ARQUIVO_SAIDA.parent.mkdir(parents=True, exist_ok=True)
    ARQUIVO_SAIDA.write_text("\n".join(linhas_saida) + "\n", encoding="utf-8")

    ARQUIVO_DEMAIS_CACHE.parent.mkdir(parents=True, exist_ok=True)
    ARQUIVO_DEMAIS_CACHE.write_text("\n".join(demais_linhas) + "\n", encoding="utf-8")

    ARQUIVO_LOG.parent.mkdir(parents=True, exist_ok=True)
    resumo_linhas = [
        f"fontes_processadas={estatisticas['fontes_processadas']}",
        f"itens_lidos={estatisticas['itens_lidos']}",
        f"nao_lancamento_mantidos_fora={estatisticas['nao_lancamento_mantidos_fora']}",
        f"duplicadas_removidas={estatisticas['duplicadas_removidas']}",
        f"lancamentos_finais={estatisticas['lancamentos_finais']}",
        "--- detalhes ---",
        *estatisticas["log"],
    ]
    ARQUIVO_LOG.write_text("\n".join(resumo_linhas) + "\n", encoding="utf-8")

    print("Atualização concluída:", {k: v for k, v in estatisticas.items() if k != "log"})
    return 0


if __name__ == "__main__":
    sys.exit(main())
