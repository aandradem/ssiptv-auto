import json
import re
import unicodedata
from pathlib import Path

BASE_DATA = Path("data")
BASE_DATA.mkdir(parents=True, exist_ok=True)


def normalizar_titulo(texto: str) -> str:
    texto = unicodedata.normalize("NFKD", texto or "")
    texto = "".join(c for c in texto if not unicodedata.combining(c))
    texto = re.sub(r"[^a-zA-Z0-9\s]", " ", texto.lower())
    return re.sub(r"\s+", " ", texto).strip()


def localizar_arquivo(nomes: list[str]) -> Path | None:
    # 1) Procura primeiro em data/ e na raiz
    for pasta in (Path("data"), Path(".")):
        if not pasta.exists():
            continue
        for nome in nomes:
            candidato = pasta / nome
            if candidato.is_file():
                return candidato

    # 2) Fallback recursivo (ignora .git e .github)
    for nome in nomes:
        encontrados = [
            p for p in Path(".").rglob(nome)
            if p.is_file() and ".git" not in p.parts and ".github" not in p.parts
        ]
        if encontrados:
            return sorted(encontrados)[0]

    return None


def classificar_fonte(url: str, fonte_base: dict | None = None) -> dict:
    fonte = dict(fonte_base or {})
    url = (url or "").strip()
    fonte["url"] = url

    is_mpd = ".mpd" in url or "cenc.mpd" in url
    is_http = url.startswith("http://")
    tags = list(fonte.get("tags") or [])

    if is_mpd or is_http:
        fonte["ativo"] = False
        if is_mpd and "drm_mpd" not in tags:
            tags.append("drm_mpd")
        if is_http and "mixed_content" not in tags:
            tags.append("mixed_content")
    else:
        fonte.setdefault("ativo", True)

    fonte["tags"] = tags
    return fonte


def parse_m3u_canais(caminho_m3u: Path) -> list[dict]:
    linhas = caminho_m3u.read_text(encoding="utf-8", errors="ignore").splitlines()
    canais_map: dict[str, dict] = {}
    meta_atual: dict | None = None

    for linha in linhas:
        linha = linha.strip()
        if linha.startswith("#EXTINF:"):
            logo_match = re.search(r'tvg-logo="([^"]*)"', linha)
            grupo_match = re.search(r'group-title="([^"]*)"', linha)
            nome_match = re.search(r",\s*(.+)$", linha)
            nome = nome_match.group(1).strip() if nome_match else "Canal sem nome"
            categoria = (grupo_match.group(1).strip() if grupo_match else "Geral") or "Geral"
            if categoria == "Músicas":
                categoria = "Música"
            logo = logo_match.group(1).strip() if logo_match else ""
            meta_atual = {"nome": nome, "categoria": categoria, "logo": logo}
        elif linha and not linha.startswith("#") and meta_atual:
            if "error.txt" not in linha:
                chave = normalizar_titulo(meta_atual["nome"]) or linha
                if chave not in canais_map:
                    canais_map[chave] = {
                        "id": chave.replace(" ", "_"),
                        "nome": meta_atual["nome"],
                        "logo": meta_atual["logo"],
                        "categoria": meta_atual["categoria"],
                        "fontes": [],
                    }
                canais_map[chave]["fontes"].append(
                    classificar_fonte(linha, {"nome": "M3U", "latencia_ms": None})
                )
            meta_atual = None

    return list(canais_map.values())


def limpar_canais(caminho_json: Path | None, caminho_m3u: Path | None, caminho_saida: Path) -> None:
    canais = []

    if caminho_json and caminho_json.exists():
        canais = json.loads(caminho_json.read_text(encoding="utf-8"))
        print(f"Lendo canais JSON de: {caminho_json}")
    elif caminho_m3u and caminho_m3u.exists():
        canais = parse_m3u_canais(caminho_m3u)
        print(f"JSON não encontrado. Usando fallback M3U: {caminho_m3u}")
    else:
        print("Aviso: nenhum arquivo de canais encontrado (canais_2.json / canais.m3u). Gerando lista vazia.")

    limpos = []
    for canal in canais:
        categoria = canal.get("categoria", "Geral")
        if categoria == "Músicas":
            categoria = "Música"

        fontes_validas = []
        for fonte in canal.get("fontes", []):
            url = (fonte.get("url") or "").strip()
            if not url or "error.txt" in url:
                continue
            fontes_validas.append(classificar_fonte(url, fonte))

        fontes_validas.sort(
            key=lambda f: (
                0 if f.get("ativo") else 1,
                f.get("latencia_ms") if isinstance(f.get("latencia_ms"), (int, float)) else 999999,
            )
        )

        canal_limpo = dict(canal)
        canal_limpo["categoria"] = categoria
        canal_limpo["fontes"] = fontes_validas
        limpos.append(canal_limpo)

    caminho_saida.write_text(
        json.dumps(limpos, ensure_ascii=False, indent=2),
        encoding="utf-8",
    )
    print(f"OK: {len(limpos)} canais salvos em {caminho_saida}")


def encontrar_arquivos_vod() -> list[Path]:
    candidatos = []
    for ext in ("*.m3u", "*.m3u8", "*.txt"):
        for arq in Path(".").rglob(ext):
            if not arq.is_file() or ".git" in arq.parts or ".github" in arq.parts:
                continue
            nome_low = arq.name.lower()
            pasta_low = str(arq.parent).lower()
            if nome_low == "canais.m3u":
                continue
            if any(k in nome_low or k in pasta_low for k in ("vod", "filme", "serie")):
                candidatos.append(arq)
    return sorted(set(candidatos))


def parse_m3u_em_indice(arquivos: list[Path]) -> dict[str, list[dict]]:
    indice: dict[str, list[dict]] = {}
    for arquivo in arquivos:
        linhas = arquivo.read_text(encoding="utf-8", errors="ignore").splitlines()
        titulo_atual = None
        for linha in linhas:
            linha = linha.strip()
            if linha.startswith("#EXTINF:"):
                m = re.search(r",\s*(.+)$", linha)
                titulo_atual = m.group(1).strip() if m else None
            elif linha and not linha.startswith("#") and titulo_atual:
                chave = normalizar_titulo(titulo_atual)
                indice.setdefault(chave, []).append({"nome": titulo_atual, "url": linha})
                titulo_atual = None
    return indice


def cruzar_destaques(caminho_destaques: Path | None, caminho_saida: Path) -> None:
    arquivos_vod = encontrar_arquivos_vod()
    print(f"Arquivos VOD encontrados: {[str(a) for a in arquivos_vod]}")
    indice_vod = parse_m3u_em_indice(arquivos_vod)

    if caminho_destaques and caminho_destaques.exists():
        print(f"Lendo destaques de: {caminho_destaques}")
        dados = json.loads(caminho_destaques.read_text(encoding="utf-8"))
    else:
        print("Aviso: destaques_2.json não encontrado. Gerando estrutura vazia.")
        dados = {"secoes": []}

    vinculados = 0
    for secao in dados.get("secoes", []):
        for item in secao.get("itens", []):
            chave = normalizar_titulo(item.get("titulo", ""))
            matches = indice_vod.get(chave, [])
            item["fontes"] = matches
            item["disponivel"] = len(matches) > 0
            if matches:
                vinculados += 1

    caminho_saida.write_text(
        json.dumps(dados, ensure_ascii=False, indent=2),
        encoding="utf-8",
    )
    print(f"OK: {vinculados} itens de destaque com fonte vinculada salvos em {caminho_saida}")


if __name__ == "__main__":
    arq_canais_json = localizar_arquivo(["canais_2.json"])
    arq_canais_m3u = localizar_arquivo(["canais.m3u"])
    arq_destaques = localizar_arquivo(["destaques_2.json"])

    print(
        f"Entradas detectadas -> canais_json={arq_canais_json} | "
        f"canais_m3u={arq_canais_m3u} | destaques={arq_destaques}"
    )

    limpar_canais(arq_canais_json, arq_canais_m3u, BASE_DATA / "canais_limpos.json")
    cruzar_destaques(arq_destaques, BASE_DATA / "destaques_com_fontes.json")
