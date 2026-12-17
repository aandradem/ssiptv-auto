import os
import re
import sys
import urllib.error
import urllib.request
from pathlib import Path
from urllib.parse import urlparse


ARQUIVO_SAIDA = Path("lançamentos.m3u")
PASTA_DEPARTAMENTOS = Path("cache/departamentos")
ARQUIVO_LOG = Path("cache/lancamentos_log.txt")
USER_AGENT = "Mozilla/5.0 (SmartTV; Linux; SS-IPTV) AppleWebKit/537.36"

DEPARTAMENTOS = {
    "LANÇAMENTOS": "cache/departamentos/lancamentos_filtrado.m3u",
    "FILMES": "cache/departamentos/filmes.m3u",
    "SÉRIES": "cache/departamentos/series.m3u",
    "CANAIS AO VIVO": "cache/departamentos/canais_ao_vivo.m3u",
    "OUTROS": "cache/departamentos/outros.m3u",
}

REGEX_SERIE = re.compile(
    r"(?:\bS\d{1,2}\s*E\d{1,2}\b|\b\d{1,2}x\d{1,2}\b|\btemporada\b|\bepis[oó]dio\b)",
    flags=re.IGNORECASE,
)
REGEX_CANAL_AO_VIVO = re.compile(
    r"(?:\b24h\b|\bao vivo\b|\bcanais?\b|\bhd\b|\bfhd\b|\b4k\b|\bpremiere\b|\bespn\b|\bglobo\b|\bsbt\b|\brecord\b|\bband\b|\bsportv\b|\bhbo\b|\btelecine\b)",
    flags=re.IGNORECASE,
)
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
    if not url or re.search(r"\.m3u8\d+$", url, flags=re.IGNORECASE):
        return False
    try:
        parsed = urlparse(url)
        return parsed.scheme in {"http", "https", "rtmp", "rtsp"} and bool(parsed.netloc)
    except ValueError:
        return False


def baixar_m3u(url: str, timeout: int = 25) -> str:
    req = urllib.request.Request(url, headers={"User-Agent": USER_AGENT, "Accept": "*/*"})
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


def classificar_departamento(titulo: str, grupo_original: str, url: str) -> str:
    texto = f"{titulo} {grupo_original}"
    extensao_vod = bool(re.search(r"\.(mp4|mkv|avi|mov|m4v)(?:$|\?)", url, flags=re.IGNORECASE))

    if REGEX_SERIE.search(texto):
        return "SÉRIES"

    if not extensao_vod and REGEX_CANAL_AO_VIVO.search(texto):
        if not re.search(r"\blan[çc]amentos?\b", texto, flags=re.IGNORECASE):
            return "CANAIS AO VIVO"

    if REGEX_LANCAMENTO.search(texto):
        return "LANÇAMENTOS"

    if extensao_vod or re.search(r"\b(filme|cinema|dublado|legendado)\b", texto, flags=re.IGNORECASE):
        return "FILMES"

    return "OUTROS"


def formatar_extinf(linha_extinf: str, titulo_limpo: str) -> str:
    cabecalho = linha_extinf.rsplit(",", 1)[0] if "," in linha_extinf else linha_extinf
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


def parsear_itens(conteudo: str, log: list[str]) -> list[dict]:
    itens = []
    extinf_atual = None
    extgrp_atual = None

    for idx, raw_linha in enumerate(conteudo.splitlines(), start=1):
        linha = raw_linha.strip()
        if not linha or linha.startswith("#EXTM3U"):
            continue

        if linha.startswith("#EXTINF:"):
            if extinf_atual is not None:
                log.append(f"Linha {idx - 1}: #EXTINF descartado sem URL válida.")
            extinf_atual = linha
            extgrp_atual = None
            continue

        if linha.startswith("#EXTGRP:"):
            extgrp_atual = linha
            continue

        if linha.startswith("#"):
            continue

        if extinf_atual is None:
            log.append(f"Linha {idx}: URL sem #EXTINF descartada ({linha[:80]}).")
            continue

        if not url_valida(linha):
            log.append(f"Linha {idx}: URL inválida descartada ({linha[:80]}).")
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
        log.append("Final do arquivo: último #EXTINF descartado sem URL.")

    return itens


def main() -> int:
    fontes = dividir_fontes(os.environ.get("FONTE_URL"))
    log: list[str] = []
    itens_brutos: list[dict] = []

    if fontes:
        for url in fontes:
            if not url_valida(url):
                log.append(f"FONTE_URL inválida ignorada: {url}")
                continue
            try:
                conteudo = baixar_m3u(url)
                itens_brutos.extend(parsear_itens(conteudo, log))
            except (urllib.error.URLError, TimeoutError, OSError) as exc:
                log.append(f"Falha ao baixar {url}: {exc}")
    elif ARQUIVO_SAIDA.exists():
        conteudo = ARQUIVO_SAIDA.read_text(encoding="utf-8", errors="replace")
        itens_brutos.extend(parsear_itens(conteudo, log))
    else:
        print("Erro: FONTE_URL não definida e lançamentos.m3u inexistente.", file=sys.stderr)
        return 1

    if not itens_brutos:
        print("Erro: nenhum item válido encontrado.", file=sys.stderr)
        return 1

    por_departamento: dict[str, list[tuple[str, str, str]]] = {
        dept: [] for dept in DEPARTAMENTOS
    }
    urls_vistas: set[str] = set()
    duplicadas = 0

    for item in itens_brutos:
        url = item["url"].strip()
        if url in urls_vistas:
            duplicadas += 1
            log.append(f"Duplicada ignorada: '{item['titulo_limpo']}' -> {url[:80]}")
            continue
        urls_vistas.add(url)

        dept = classificar_departamento(
            item["titulo_limpo"],
            item["grupo_original"],
            url,
        )
        grupo_tag = dept if dept != "OUTROS" else (item["grupo_original"] or "OUTROS")
        extinf_fmt = formatar_extinf(item["extinf_original"], item["titulo_limpo"])
        extgrp_fmt = f"#EXTGRP:{grupo_tag}"
        por_departamento[dept].append((extinf_fmt, extgrp_fmt, url))

    # Grava cada departamento no seu arquivo próprio
    PASTA_DEPARTAMENTOS.mkdir(parents=True, exist_ok=True)
    for dept, caminho_str in DEPARTAMENTOS.items():
        linhas = ["#EXTM3U"]
        for extinf_fmt, extgrp_fmt, url in por_departamento[dept]:
            linhas.extend([extinf_fmt, extgrp_fmt, url])
        Path(caminho_str).write_text("\n".join(linhas) + "\n", encoding="utf-8")

    # Saída principal em lançamentos.m3u recebe apenas LANÇAMENTOS
    linhas_lancamentos = ["#EXTM3U"]
    for extinf_fmt, extgrp_fmt, url in por_departamento["LANÇAMENTOS"]:
        linhas_lancamentos.extend([extinf_fmt, extgrp_fmt, url])
    ARQUIVO_SAIDA.write_text("\n".join(linhas_lancamentos) + "\n", encoding="utf-8")

    ARQUIVO_LOG.parent.mkdir(parents=True, exist_ok=True)
    resumo = {dept: len(lista) for dept, lista in por_departamento.items()}
    resumo["duplicadas_removidas"] = duplicadas
    ARQUIVO_LOG.write_text(
        "\n".join([f"{k}={v}" for k, v in resumo.items()] + ["--- log ---", *log]) + "\n",
        encoding="utf-8",
    )
    print("Departamentos gerados:", resumo)
    return 0


if __name__ == "__main__":
    sys.exit(main())
