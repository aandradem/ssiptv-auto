import os
import re
import sys
import urllib.error
import urllib.request
from pathlib import Path
from urllib.parse import urlparse


ARQUIVO_SAIDA = Path("lançamentos.m3u")
ARQUIVO_LOG = Path("cache/lancamentos_log.txt")
GRUPO_PADRAO = "LANÇAMENTOS"
USER_AGENT = "Mozilla/5.0 (SmartTV; Linux; SS-IPTV) AppleWebKit/537.36"


def dividir_fontes(raw_env: str | None) -> list[str]:
    if not raw_env:
        return []
    partes = re.split(r"[\n,;]+", raw_env)
    return [p.strip() for p in partes if p.strip()]


def url_valida(url: str) -> bool:
    if not url:
        return False
    # Evita extensões corrompidas comuns como .m3u887 ou espaços sem codificar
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


def formatar_extinf(linha_extinf: str, titulo_limpo: str) -> str:
    # Separa atributos antes da última vírgula, se houver
    if "," in linha_extinf:
        cabecalho = linha_extinf.rsplit(",", 1)[0]
    else:
        cabecalho = linha_extinf

    # Garante prefixo #EXTINF:-1
    if not cabecalho.startswith("#EXTINF:"):
        cabecalho = "#EXTINF:-1"
    else:
        cabecalho = re.sub(r"^#EXTINF:-?\d+", "#EXTINF:-1", cabecalho, count=1)

    # Remove group-title antigo para priorizar #EXTGRP no SS IPTV
    cabecalho = re.sub(r'\s*group-title="[^"]*"', "", cabecalho, flags=re.IGNORECASE)
    cabecalho = re.sub(r"\s*group-title=[^\s]+", "", cabecalho, flags=re.IGNORECASE)

    # Garante audio-track="por"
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


def parsear_e_padronizar(conteudo: str, estatisticas: dict) -> list[tuple[str, str, str]]:
    """Retorna lista de tuplas (extinf_formatado, extgrp_linha, url)."""
    entradas = []
    extinf_atual = None
    extgrp_atual = None

    linhas = conteudo.splitlines()
    for idx, raw_linha in enumerate(linhas, start=1):
        linha = raw_linha.strip()
        if not linha or linha.startswith("#EXTM3U"):
            continue

        if linha.startswith("#EXTINF:"):
            # Se já havia um #EXTINF pendente sem URL válida, descarta o anterior
            if extinf_atual is not None:
                estatisticas["descartados_sem_url"] += 1
                estatisticas["log"].append(f"Linha {idx - 1}: #EXTINF descartado por não ter URL válida.")
            extinf_atual = linha
            extgrp_atual = None
            continue

        if linha.startswith("#EXTGRP:"):
            extgrp_atual = linha
            continue

        if linha.startswith("#"):
            # Outras tags #EXTVLCOPT, #EXTHTTP etc. são ignoradas neste fluxo limpo
            continue

        # Linha candidata a URL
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
        extinf_padrao = formatar_extinf(extinf_atual, titulo_limpo)
        extgrp_padrao = f"#EXTGRP:{GRUPO_PADRAO}"

        entradas.append((extinf_padrao, extgrp_padrao, linha))
        extinf_atual = None
        extgrp_atual = None

    if extinf_atual is not None:
        estatisticas["descartados_sem_url"] += 1
        estatisticas["log"].append("Final do arquivo: último #EXTINF descartado por não ter URL.")

    return entradas


def main() -> int:
    fontes = dividir_fontes(os.environ.get("FONTE_URL"))
    estatisticas = {
        "fontes_processadas": 0,
        "entradas_lidas": 0,
        "duplicadas_removidas": 0,
        "descartados_sem_url": 0,
        "descartados_sem_extinf": 0,
        "descartados_url_invalida": 0,
        "total_final": 0,
        "log": [],
    }

    todas_entradas: list[tuple[str, str, str]] = []

    if fontes:
        for url in fontes:
            if not url_valida(url):
                estatisticas["log"].append(f"FONTE_URL inválida ignorada: {url}")
                continue
            try:
                conteudo = baixar_m3u(url)
                estatisticas["fontes_processadas"] += 1
                lidas = parsear_e_padronizar(conteudo, estatisticas)
                estatisticas["entradas_lidas"] += len(lidas)
                todas_entradas.extend(lidas)
            except (urllib.error.URLError, TimeoutError, OSError) as exc:
                estatisticas["log"].append(f"Falha ao baixar fonte {url}: {exc}")
    elif ARQUIVO_SAIDA.exists():
        # Reprocessa/padroniza o arquivo local caso nenhuma FONTE_URL seja informada
        conteudo = ARQUIVO_SAIDA.read_text(encoding="utf-8", errors="replace")
        lidas = parsear_e_padronizar(conteudo, estatisticas)
        estatisticas["entradas_lidas"] += len(lidas)
        todas_entradas.extend(lidas)
    else:
        print("Erro: FONTE_URL não definida e lançamentos.m3u inexistente.", file=sys.stderr)
        return 1

    if not todas_entradas:
        print("Erro: nenhuma entrada válida obtida para gerar lançamentos.m3u.", file=sys.stderr)
        for msg in estatisticas["log"]:
            print(" -", msg, file=sys.stderr)
        return 1

    urls_vistas: set[str] = set()
    titulos_vistos: set[str] = set()
    finais: list[tuple[str, str, str]] = []

    for extinf_padrao, extgrp_padrao, url in todas_entradas:
        titulo_limpo = extinf_padrao.rsplit(",", 1)[1]
        url_norm, titulo_norm = normalizar_chave_dedup(titulo_limpo, url)

        if url_norm in urls_vistas or (titulo_norm and titulo_norm in titulos_vistos):
            estatisticas["duplicadas_removidas"] += 1
            estatisticas["log"].append(f"Duplicada removida: '{titulo_limpo}' -> {url_norm[:80]}")
            continue

        urls_vistas.add(url_norm)
        if titulo_norm:
            titulos_vistos.add(titulo_norm)
        finais.append((extinf_padrao, extgrp_padrao, url))

    estatisticas["total_final"] = len(finais)

    linhas_saida = ["#EXTM3U"]
    for extinf_padrao, extgrp_padrao, url in finais:
        linhas_saida.append(extinf_padrao)
        linhas_saida.append(extgrp_padrao)
        linhas_saida.append(url)

    ARQUIVO_SAIDA.parent.mkdir(parents=True, exist_ok=True)
    ARQUIVO_SAIDA.write_text("\n".join(linhas_saida) + "\n", encoding="utf-8")

    ARQUIVO_LOG.parent.mkdir(parents=True, exist_ok=True)
    resumo_linhas = [
        f"fontes_processadas={estatisticas['fontes_processadas']}",
        f"entradas_lidas={estatisticas['entradas_lidas']}",
        f"duplicadas_removidas={estatisticas['duplicadas_removidas']}",
        f"descartados_sem_url={estatisticas['descartados_sem_url']}",
        f"descartados_sem_extinf={estatisticas['descartados_sem_extinf']}",
        f"descartados_url_invalida={estatisticas['descartados_url_invalida']}",
        f"total_final={estatisticas['total_final']}",
        "--- detalhes ---",
        *estatisticas["log"],
    ]
    ARQUIVO_LOG.write_text("\n".join(resumo_linhas) + "\n", encoding="utf-8")

    print("Lançamentos atualizados com sucesso:", {
        k: v for k, v in estatisticas.items() if k != "log"
    })
    return 0


if __name__ == "__main__":
    sys.exit(main())
