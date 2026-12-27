import json
import re
import unicodedata
from pathlib import Path


def normalizar_titulo(texto: str) -> str:
    texto = unicodedata.normalize("NFKD", texto or "")
    texto = "".join(c for c in texto if not unicodedata.combining(c))
    texto = re.sub(r"[^a-zA-Z0-9\s]", " ", texto.lower())
    return re.sub(r"\s+", " ", texto).strip()


def limpar_canais(caminho_entrada: str, caminho_saida: str) -> None:
    entrada = Path(caminho_entrada)
    if not entrada.exists():
        raise FileNotFoundError(f"Arquivo de entrada não encontrado: {caminho_entrada}")

    canais = json.loads(entrada.read_text(encoding="utf-8"))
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

    Path(caminho_saida).write_text(
        json.dumps(limpos, ensure_ascii=False, indent=2),
        encoding="utf-8",
    )


def parse_m3u_vod(caminho_m3u: str) -> dict[str, list[dict]]:
    indice: dict[str, list[dict]] = {}
    arquivo = Path(caminho_m3u)
    if not arquivo.exists():
        print(f"Aviso: {caminho_m3u} não encontrado. Os destaques ficarão sem fontes vinculadas.")
        return indice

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


def cruzar_destaques(caminho_destaques: str, caminho_m3u_vod: str, caminho_saida: str) -> None:
    entrada = Path(caminho_destaques)
    if not entrada.exists():
        raise FileNotFoundError(f"Arquivo de destaques não encontrado: {caminho_destaques}")

    dados = json.loads(entrada.read_text(encoding="utf-8"))
    indice_vod = parse_m3u_vod(caminho_m3u_vod)

    for secao in dados.get("secoes", []):
        for item in secao.get("itens", []):
            chave = normalizar_titulo(item.get("titulo", ""))
            matches = indice_vod.get(chave, [])
            item["fontes"] = matches
            item["disponivel"] = len(matches) > 0

    Path(caminho_saida).write_text(
        json.dumps(dados, ensure_ascii=False, indent=2),
        encoding="utf-8",
    )


if __name__ == "__main__":
    limpar_canais("canais_2.json", "canais_limpos.json")
    cruzar_destaques("destaques_2.json", "vod_filmes.m3u", "destaques_com_fontes.json")
    print("Processamento concluído: canais_limpos.json e destaques_com_fontes.json gerados.")
