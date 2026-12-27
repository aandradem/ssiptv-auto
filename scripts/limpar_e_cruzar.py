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


def carregar_json_seguro(caminho: Path | None):
    if not caminho or not caminho.is_file():
        return None
    if caminho.stat().st_size < 2:
        print(f"Aviso: {caminho} está vazio/truncado ({caminho.stat().st_size} bytes). Ignorando.")
        return None
    try:
        return json.loads(caminho.read_text(encoding="utf-8"))
    except Exception as exc:
        print(f"Aviso: falha ao ler JSON {caminho}: {exc}. Ignorando.")
        return None


def localizar_arquivo(nomes: list[str]) -> Path | None:
    for pasta in (Path("data"), Path(".")):
        if not pasta.exists():
            continue
        for nome in nomes:
            candidato = pasta / nome
            if candidato.is_file() and candidato.stat().st_size >= 2:
                return candidato

    for nome in nomes:
        encontrados = [
            p for p in Path(".").rglob(nome)
            if p.is_file() and p.stat().st_size >= 2 and ".git" not in p.parts and ".github" not in p.parts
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
                if len(canais_map[chave]["fontes"]) < 5:
                    canais_map[chave]["fontes"].append(
                        classificar_fonte(linha, {"nome": "M3U", "latencia_ms": None})
                    )
            meta_atual = None

    return list(canais_map.values())


def limpar_canais(caminho_json: Path | None, caminho_m3u: Path | None, caminho_saida: Path) -> None:
    dados_json = carregar_json_seguro(caminho_json)
    canais = []

    if isinstance(dados_json, list):
        canais = dados_json
        print(f"Lendo canais JSON de: {caminho_json}")
    elif isinstance(dados_json, dict) and isinstance(dados_json.get("canais"), list):
        canais = dados_json["canais"]
        print(f"Lendo canais JSON (chave canais) de: {caminho_json}")
    elif caminho_m3u and caminho_m3u.is_file():
        canais = parse_m3u_canais(caminho_m3u)
        print(f"Usando fallback M3U: {caminho_m3u}")
    else:
        print("Aviso: nenhuma fonte de canais válida encontrada.")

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

    caminho_saida.write_text(json.dumps(limpos, ensure_ascii=False), encoding="utf-8")
    print(f"OK: {len(limpos)} canais salvos em {caminho_saida}")


def encontrar_arquivos_vod() -> list[Path]:
    candidatos: list[Path] = []
    for nome in ("filmes.m3u", "vod.m3u", "lançamentos.m3u"):
        p = Path(nome)
        if p.is_file() and p.stat().st_size >= 2:
            candidatos.append(p)
    pasta_vod = Path("vod")
    if pasta_vod.is_dir():
        for arq in sorted(pasta_vod.glob("filmes-*.txt")):
            if arq.is_file() and arq.stat().st_size >= 2:
                candidatos.append(arq)
    return candidatos


def parse_m3u_em_indice(arquivos: list[Path], max_matches_por_titulo: int = 3) -> dict[str, list[dict]]:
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
                lista = indice.setdefault(chave, [])
                if len(lista) < max_matches_por_titulo:
                    lista.append({"nome": titulo_atual, "url": linha})
                titulo_atual = None
    return indice


def normalizar_secoes(dados) -> dict:
    if isinstance(dados, dict) and isinstance(dados.get("secoes"), list):
        return dados
    if isinstance(dados, list):
        return {"secoes": [{"titulo": "Destaques", "itens": dados}]}
    if isinstance(dados, dict):
        for chave in ("itens", "destaques", "filmes", "catalogo"):
            if isinstance(dados.get(chave), list):
                return {"secoes": [{"titulo": chave.capitalize(), "itens": dados[chave]}]}
    return {"secoes": []}


def cruzar_destaques(caminho_destaques: Path | None, caminho_saida: Path) -> None:
    arquivos_vod = encontrar_arquivos_vod()
    print(f"Arquivos VOD encontrados: {[str(a) for a in arquivos_vod]}")
    indice_vod = parse_m3u_em_indice(arquivos_vod)

    bruto = carregar_json_seguro(caminho_destaques)
    dados = normalizar_secoes(bruto)

    vinculados = 0
    for secao in dados.get("secoes", []):
        itens = secao.get("itens")
        if not isinstance(itens, list):
            continue
        for item in itens:
            if not isinstance(item, dict):
                continue
            titulo = item.get("titulo") or item.get("nome") or ""
            chave = normalizar_titulo(titulo)
            matches = indice_vod.get(chave, [])
            item["fontes"] = matches
            item["disponivel"] = len(matches) > 0
            if matches:
                vinculados += 1

    caminho_saida.write_text(json.dumps(dados, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"OK: {vinculados} itens vinculados salvos em {caminho_saida}")


if __name__ == "__main__":
    arq_canais_json = localizar_arquivo(["canais_2.json", "canais2.json"])
    arq_canais_m3u = localizar_arquivo(["canais.m3u"])
    arq_destaques = localizar_arquivo(["destaques_2.json", "destaques.json"])

    print(
        f"Entradas detectadas -> canais_json={arq_canais_json} | "
        f"canais_m3u={arq_canais_m3u} | destaques={arq_destaques}"
    )

    limpar_canais(arq_canais_json, arq_canais_m3u, BASE_DATA / "canais_limpos.json")
    cruzar_destaques(arq_destaques, BASE_DATA / "destaques_com_fontes.json")
