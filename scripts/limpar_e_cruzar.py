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


def limpar_canais(caminho_entrada: Path, caminho_saida: Path) -> None:
    if not caminho_entrada.exists():
        print(f"Aviso: {caminho_entrada} não encontrado. Pulando limpeza de canais.")
        return

    canais = json.loads(caminho_entrada.read_text(encoding="utf-8"))
    limpos = []

    for canal in canais:
        categoria = canal.get("categoria", "")
        if categoria == "Músicas":
            categoria = "Música"

        fontes_validas = []
        for fonte in canal.get("fontes", []):
            url = (fonte.get("url") or "").strip()
            if not url or "error.txt" in url:
                continue

            fonte_nova = dict(fonte)
            is_mpd = ".mpd" in url or "cenc.mpd" in url
            is_http = url.startswith("http://")

            if is_mpd or is_http:
                fonte_nova["ativo"] = False
                tags = list(fonte_nova.get("tags") or [])
                if is_mpd and "drm_mpd" not in tags:
                    tags.append("drm_mpd")
                if is_http and "mixed_content" not in tags:
                    tags.append("mixed_content")
                fonte_nova["tags"] = tags

            fontes_validas.append(fonte_nova)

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


def parse_m3u_em_indice(arquivos: list[Path]) -> dict[str, list[dict]]:
    indice: dict[str, list[dict]] = {}
    for arquivo in arquivos:
        if not arquivo.exists():
            continue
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


def encontrar_arquivos_vod() -> list[Path]:
    candidatos = []
    for pasta in [Path("data"), Path("vod")]:
        if not pasta.exists():
            continue
        for ext in ("*.m3u", "*.m3u8", "*.txt"):
            for arq in pasta.rglob(ext):
                if arq.name.lower() == "canais.m3u":
                    continue
                if "vod" in arq.name.lower() or "filme" in arq.name.lower() or "serie" in arq.name.lower() or "vod" in str(arq.parent).lower():
                    candidatos.append(arq)
    return sorted(set(candidatos))


def cruzar_destaques(caminho_destaques: Path, caminho_saida: Path) -> None:
    if not caminho_destaques.exists():
        print(f"Aviso: {caminho_destaques} não encontrado. Pulando cruzamento de destaques.")
        return

    arquivos_vod = encontrar_arquivos_vod()
    print(f"Arquivos VOD encontrados: {[str(a) for a in arquivos_vod]}")
    indice_vod = parse_m3u_em_indice(arquivos_vod)

    dados = json.loads(caminho_destaques.read_text(encoding="utf-8"))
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
    limpar_canais(BASE_DATA / "canais_2.json", BASE_DATA / "canais_limpos.json")
    cruzar_destaques(BASE_DATA / "destaques_2.json", BASE_DATA / "destaques_com_fontes.json")
