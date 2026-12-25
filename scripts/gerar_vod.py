#!/usr/bin/env python3
"""
Gera o catálogo VOD fatiado (pasta vod/) + exporta vod.m3u a partir do catálogo
oficial Saimo fundido com os servidores pessoais ativos de Filmes e Séries.
"""

import json
import os
import re
import time
import unicodedata
import urllib.parse
import urllib.request
from collections import Counter, defaultdict
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone

REPO_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
VOD_M3U = os.path.join(REPO_DIR, "vod.m3u")
VOD_DIR = os.path.join(REPO_DIR, "vod")
CAPA_BASE = "https://image.tmdb.org/t/p/w342"
CAPA_BASE_600 = "https://image.tmdb.org/t/p/w600_and_h900_bestv2"

HEADERS = {
    "User-Agent": "Mozilla/5.0 (Linux; Android 13; TV) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124.0.0.0 Safari/537.36",
    "Accept": "*/*",
}

RE_ATTR = re.compile(r'([a-zA-Z0-9_-]+)="([^"]*)"')
RE_SE = re.compile(
    r'^(.*?)\s*(?:[-–:|]\s*)?(?:[\(\[]\s*(Dublado|Legendado|LEG|DUB)[^\)\]]*[\)\]]\s*)?(?:[ST](\d{1,2})\s*[-–]?\s*E(\d{1,3})|(\d{1,2})x(\d{1,3}))\b',
    re.IGNORECASE,
)
RE_ANO_PAREN = re.compile(r'\s*\((\d{4})\)\s*$')
RE_TAGS_BRACKET = re.compile(r'\s*\[[^\]]*\]')
RE_VERSAO_DISPLAY = re.compile(
    r'\s*[\(\[]\s*(?:Dublado|Legendado|LEG|DUB|Dual|Nacional|4K|FHD|HD|UHD|CAM|CINE|Opção\s*\d*)[^\)\]]*[\)\]]',
    re.IGNORECASE,
)
RE_LEG_HINT = re.compile(r'\[leg\]|\(leg\)|\b(?:leg|legendad[oa]?)\b', re.IGNORECASE)
RE_ADULT = re.compile(
    r'\b(?:XXX|\+18|ADULTO|ADULTOS|PORN|PORNO|SEXO|EROTICO|PLAYBOY|SEXY HOT|BRAZZERS|ONLYFANS|HENTAI)\b',
    re.IGNORECASE,
)
RE_PREFIXO_ARTIGO = re.compile(r'^(?:O |A |Os |As |The )', re.IGNORECASE)

SERIES_POR_PEDACO = 100
LETTERS = ["#"] + [chr(c) for c in range(ord("A"), ord("Z") + 1)]

EXTRA_USER_XTREAM = [
    ("http://telaplay93.top:80", "LuizDavi@", "fBkvnKe5Mq"),
    ("http://aponteiecair.lat:80", "65689527", "29278256"),
    ("http://dbonline.tech-cdn.top:80", "ke-vin-0928392083", "PZjF6XATTZ"),
]

DEAD_HOST_PATTERNS = (
    "desativado.invalid",
    "tjtor8411.com",
    "proxy.nr3.xyz",
    "tvonhdbr.com",
    "vaiagora.vip",
    "vivlar.me",
)


def normalizar_chave(texto: str) -> str:
    s = unicodedata.normalize("NFD", texto or "")
    s = "".join(ch for ch in s if unicodedata.category(ch) != "Mn")
    return re.sub(r"[^a-z0-9]+", " ", s.lower()).strip()


def limpar_titulo(t: str) -> str:
    s = RE_TAGS_BRACKET.sub("", t or "")
    s = RE_VERSAO_DISPLAY.sub("", s).strip()
    s = re.sub(r"^\s*\d+\s*[-–.]\s*", "", s).strip()
    s = re.sub(r"\s*[-–:|]+\s*$", "", s).strip()
    return re.sub(r"\s+", " ", s)


def norm_t(t: str) -> str:
    return normalizar_chave(limpar_titulo(t))


def norm_ny(t: str) -> str:
    return normalizar_chave(RE_ANO_PAREN.sub("", limpar_titulo(t)).strip())


def gaveta_letra(titulo: str) -> str:
    sem_ano = RE_ANO_PAREN.sub("", titulo).strip()
    limpo = RE_PREFIXO_ARTIGO.sub("", sem_ano).strip()
    if not limpo:
        return "#"
    c = limpo[0].upper()
    return c if "A" <= c <= "Z" else "#"


def limpar_poster(logo: str) -> str:
    logo = (logo or "").strip()
    if not logo:
        return ""
    if logo.startswith(CAPA_BASE):
        return logo[len(CAPA_BASE):]
    if logo.startswith(CAPA_BASE_600):
        return logo[len(CAPA_BASE_600):]
    return logo


def expandir_url(comp: str, bases: list[str]) -> str:
    if ":" in comp and not comp.startswith(("http://", "https://")):
        p = comp.split(":", 1)
        if p[0].isdigit():
            idx = int(p[0])
            if 0 <= idx < len(bases):
                rest = p[1]
                if "." not in rest.split("?", 1)[0]:
                    rest += ".mp4"
                return bases[idx] + rest
    return comp


def eh_host_pessoal(url: str, user_hosts: set[str]) -> bool:
    try:
        h = urllib.parse.urlsplit(url).netloc.lower()
        return h in user_hosts or h.split(":")[0] in user_hosts
    except Exception:
        return False


def carregar_contas_pessoais() -> list[tuple[str, str, str]]:
    contas = []
    vistas = set()

    extras_path = os.path.join(REPO_DIR, "data", "listas_extras.txt")
    if os.path.exists(extras_path):
        with open(extras_path, "r", encoding="utf-8", errors="ignore") as f:
            for l in f:
                s = l.strip()
                if not s or s.startswith("#"):
                    continue
                m = re.match(r"^(https?://[^/]+)/get\.php\?username=([^&]+)&password=([^&]+)", s)
                if m:
                    chave = (m.group(1).rstrip("/"), m.group(2), m.group(3))
                    if chave not in vistas:
                        vistas.add(chave)
                        contas.append(chave)

    for item in EXTRA_USER_XTREAM:
        chave = (item[0].rstrip("/"), item[1], item[2])
        if chave not in vistas:
            vistas.add(chave)
            contas.append(chave)

    return contas


def testar_conta_xtream(conta: tuple[str, str, str]) -> dict:
    base, u, p = conta
    api_url = f"{base}/player_api.php?username={urllib.parse.quote(u)}&password={urllib.parse.quote(p)}"
    t0 = time.monotonic()
    try:
        req = urllib.request.Request(api_url, headers=HEADERS)
        with urllib.request.urlopen(req, timeout=10) as r:
            d = json.loads(r.read().decode("utf-8", errors="ignore"))
            ui = d.get("user_info", {})
            ok = str(ui.get("auth", 0)) == "1" and str(ui.get("status", "")).lower() == "active"
            ms = int((time.monotonic() - t0) * 1000)
            return {"conta": conta, "ok": ok, "ms": ms, "status": ui.get("status", "?")}
    except Exception as e:
        return {"conta": conta, "ok": False, "ms": 99999, "status": str(e)[:60]}


def snapshot_fontes_pessoais_existentes(out_dir: str, user_hosts: set[str]) -> tuple[dict, dict]:
    snap_movies = defaultdict(lambda: {"dub": [], "leg": []})
    snap_series = defaultdict(lambda: defaultdict(list))

    indice_path = os.path.join(out_dir, "indice.txt")
    if not os.path.exists(indice_path):
        return snap_movies, snap_series

    bases = []
    with open(indice_path, "r", encoding="utf-8", errors="ignore") as f:
        for line in f:
            if line.startswith("base:"):
                parts = line[5:].strip().split(" ", 1)
                if len(parts) == 2:
                    bases.append(parts[1].strip())

    for letra in LETTERS:
        fpath = os.path.join(out_dir, f"filmes-{letra}.txt")
        if os.path.exists(fpath):
            with open(fpath, "r", encoding="utf-8", errors="ignore") as f:
                for line in f:
                    cols = line.strip().split("\t")
                    if len(cols) < 2:
                        continue
                    tit = cols[0].strip()
                    for c in cols[1:]:
                        if c.startswith("dub=") or c.startswith("leg="):
                            ver = c[:3]
                            for raw_u in c[4:].split(","):
                                if not raw_u:
                                    continue
                                u = expandir_url(raw_u, bases)
                                if eh_host_pessoal(u, user_hosts) and u not in snap_movies[tit][ver]:
                                    snap_movies[tit][ver].append(u)

        idx_s = os.path.join(out_dir, f"series-{letra}.txt")
        if not os.path.exists(idx_s):
            continue
        chunks = set()
        with open(idx_s, "r", encoding="utf-8", errors="ignore") as f:
            for l in f:
                cols = l.rstrip("\r\n").split("\t")
                if len(cols) >= 3 and cols[2].isdigit():
                    chunks.add(int(cols[2]))
        for c in sorted(chunks):
            cpath = os.path.join(out_dir, f"series-{letra}-{c}.txt")
            if not os.path.exists(cpath):
                continue
            cur_key = None
            with open(cpath, "r", encoding="utf-8", errors="ignore") as f:
                for line in f:
                    s = line.rstrip("\r\n")
                    if not s:
                        continue
                    if s.startswith("@"):
                        p = s[1:].split("\t", 1)
                        cur_key = (p[0].strip(), p[1].strip() if len(p) > 1 else "")
                        continue
                    if not cur_key:
                        continue
                    cols = s.split("\t")
                    if len(cols) < 4:
                        continue
                    try:
                        t_num = int(cols[0])
                        e_num = int(cols[1])
                    except ValueError:
                        continue
                    ver = cols[2].strip() or "dub"
                    for raw_u in cols[3].split(","):
                        if not raw_u:
                            continue
                        u = expandir_url(raw_u, bases)
                        if eh_host_pessoal(u, user_hosts):
                            lst = snap_series[cur_key][(t_num, e_num, ver)]
                            if u not in lst:
                                lst.append(u)

    return snap_movies, snap_series


def baixar_m3u_conta(conta: tuple[str, str, str]) -> tuple[list, list]:
    base, u, p = conta
    m3u_url = f"{base}/get.php?username={urllib.parse.quote(u)}&password={urllib.parse.quote(p)}&type=m3u_plus&output=m3u8"
    movies = []
    episodes = []

    t0 = time.monotonic()
    extinf = None
    try:
        req = urllib.request.Request(m3u_url, headers=HEADERS)
        with urllib.request.urlopen(req, timeout=120) as resp:
            for raw_line in resp:
                line = raw_line.decode("utf-8", errors="ignore").strip()
                if not line:
                    continue
                if line.startswith("#EXTINF"):
                    extinf = line
                    continue
                if not line.startswith("http") or not extinf:
                    continue

                url = line
                curr = extinf
                extinf = None

                is_movie = "/movie/" in url
                is_series = "/series/" in url
                if not is_movie and not is_series:
                    continue

                attrs = dict(RE_ATTR.findall(curr))
                display = curr.rsplit(",", 1)[-1].strip() if "," in curr else ""
                tvg_name = (attrs.get("tvg-name") or display).strip()
                grupo = (attrs.get("group-title") or "").strip()

                if RE_ADULT.search(tvg_name) or RE_ADULT.search(grupo):
                    continue

                poster = limpar_poster(attrs.get("tvg-logo") or "")
                versao = "leg" if (RE_LEG_HINT.search(tvg_name) or RE_LEG_HINT.search(display) or RE_LEG_HINT.search(grupo)) else "dub"

                if is_movie:
                    movies.append((tvg_name or display, url, versao, poster))
                else:
                    m_se = RE_SE.match(tvg_name) or RE_SE.match(display)
                    if not m_se:
                        continue
                    nome_bruto = m_se.group(1).strip()
                    if m_se.group(2):
                        versao = "leg" if m_se.group(2).lower().startswith("leg") else "dub"
                    temp = int(m_se.group(3) or m_se.group(5))
                    ep = int(m_se.group(4) or m_se.group(6))
                    m_ano = RE_ANO_PAREN.search(nome_bruto)
                    ano = m_ano.group(1) if m_ano else ""
                    tit_limpo = limpar_titulo(RE_ANO_PAREN.sub("", nome_bruto).strip())
                    if tit_limpo and len(tit_limpo) >= 2:
                        episodes.append((tit_limpo, ano, temp, ep, versao, url, poster))

        dt = time.monotonic() - t0
        print(f"  [M3U OK] {base} ({u}): {len(movies)} filmes, {len(episodes)} episódios em {dt:.1f}s")
    except Exception as e:
        print(f"  [M3U AVISO] {base} ({u}): {e}")

    return movies, episodes


def sincronizar_vod_oficial(out_dir: str = VOD_DIR) -> bool:
    base_url = "https://filmes-saimo.pages.dev/"
    contas = carregar_contas_pessoais()
    user_hosts = set()
    for b, _, _ in contas:
        net = urllib.parse.urlsplit(b).netloc.lower()
        user_hosts.add(net)
        user_hosts.add(net.split(":")[0])

    snap_movies, snap_series = snapshot_fontes_pessoais_existentes(out_dir, user_hosts)
    print(f"Snapshot preventivo VOD pessoal: {len(snap_movies)} filmes, {len(snap_series)} séries preservadas em memória.")

    def _fetch(fname: str) -> bytes:
        url = base_url + urllib.parse.quote(fname)
        req = urllib.request.Request(url, headers=HEADERS)
        with urllib.request.urlopen(req, timeout=25) as r:
            return r.read()

    try:
        indice_bytes = _fetch("indice.txt")
        indice_txt = indice_bytes.decode("utf-8", errors="ignore")
        if "base:" not in indice_txt:
            return False
    except Exception as e:
        print(f"Aviso ao consultar {base_url}indice.txt: {e}")
        return False

    os.makedirs(out_dir, exist_ok=True)
    for fname in os.listdir(out_dir):
        if fname.endswith(".txt"):
            try:
                os.remove(os.path.join(out_dir, fname))
            except Exception:
                pass

    with open(os.path.join(out_dir, "indice.txt"), "wb") as f:
        f.write(indice_bytes)

    arquivos_base = ["destaques.txt", "fichas.txt", "busca.txt", "colecoes.txt", "marcas.txt"]
    series_indices = []
    for line in indice_txt.splitlines():
        line = line.strip()
        if not line or line.startswith("base:"):
            continue
        parts = line.split("\t")
        if len(parts) >= 3:
            letra = parts[0]
            if int(parts[1]) > 0:
                arquivos_base.append(f"filmes-{letra}.txt")
            if int(parts[2]) > 0:
                series_indices.append(f"series-{letra}.txt")

    def _baixar_salvar(fname: str) -> bool:
        try:
            dados = _fetch(fname)
            with open(os.path.join(out_dir, fname), "wb") as f:
                f.write(dados)
            return True
        except Exception:
            return False

    with ThreadPoolExecutor(max_workers=16) as pool:
        list(pool.map(_baixar_salvar, arquivos_base + series_indices))

    pedacos_series = []
    for s_idx in series_indices:
        caminho_s = os.path.join(out_dir, s_idx)
        if not os.path.exists(caminho_s):
            continue
        letra = s_idx.split("-")[1].split(".")[0]
        chunks = set()
        with open(caminho_s, "r", encoding="utf-8", errors="ignore") as f:
            for l in f:
                cols = l.rstrip("\r\n").split("\t")
                if len(cols) >= 3 and cols[2].isdigit():
                    chunks.add(int(cols[2]))
        for c in sorted(chunks):
            pedacos_series.append(f"series-{letra}-{c}.txt")

    with ThreadPoolExecutor(max_workers=16) as pool:
        list(pool.map(_baixar_salvar, pedacos_series))

    print(f"Catálogo VOD oficial Saimo sincronizado ({1 + len(arquivos_base) + len(series_indices) + len(pedacos_series)} arquivos).")
    fundir_servidores_filmes_usuario(out_dir, snap_movies=snap_movies, snap_series=snap_series)
    return True


def fundir_servidores_filmes_usuario(
    out_dir: str = VOD_DIR,
    snap_movies: dict | None = None,
    snap_series: dict | None = None,
):
    indice_path = os.path.join(out_dir, "indice.txt")
    if not os.path.exists(indice_path):
        return

    with open(indice_path, "r", encoding="utf-8", errors="ignore") as f:
        indice_lines = f.read().splitlines()

    bases = []
    letter_counts = {}
    for line in indice_lines:
        if line.startswith("base:"):
            parts = line[5:].strip().split(" ", 1)
            if len(parts) == 2:
                bases.append(parts[1].strip())
        elif line.strip():
            cols = line.split("\t")
            if len(cols) >= 3:
                letter_counts[cols[0]] = [int(cols[1]), int(cols[2]), int(cols[3]) if len(cols) > 3 else 0]

    contas = carregar_contas_pessoais()

    print(f"Testando {len(contas)} servidores pessoais VOD (Filmes + Séries)...")
    with ThreadPoolExecutor(max_workers=8) as pool:
        testes = list(pool.map(testar_conta_xtream, contas))

    contas_ativas = []
    hosts_ativos_agora = set()
    saude_hosts = []
    for res in testes:
        b, u, _ = res["conta"]
        net = urllib.parse.urlsplit(b).netloc.lower()
        saude_hosts.append({"servidor": f"{net} ({u})", "ativo": res["ok"], "ms": res["ms"], "status": res["status"]})
        print(f"  [{'ATIVO' if res['ok'] else 'OFF  '}] {net} ({u}) -> {res['status']} ({res['ms']}ms)")
        if res["ok"]:
            contas_ativas.append(res["conta"])
            hosts_ativos_agora.add(net)
            hosts_ativos_agora.add(net.split(":")[0])

    for b, u, p in contas:
        for tipo in ("movie", "series"):
            pref = f"{b}/{tipo}/{u}/{p}/"
            if pref not in bases:
                bases.append(pref)

    base_to_idx = {b: i for i, b in enumerate(bases)}
    dead_base_idxs = {i for i, b in enumerate(bases) if any(d in b.lower() for d in DEAD_HOST_PATTERNS)}
    desativado_idxs = {i for i, b in enumerate(bases) if "desativado.invalid" in b.lower()}

    def _compact(url: str) -> str:
        u_norm = url.replace(":80/", "/") if url.startswith("http://") else url
        for b, idx in base_to_idx.items():
            b_norm = b.replace(":80/", "/") if b.startswith("http://") else b
            if u_norm.startswith(b_norm):
                rest = u_norm[len(b_norm):]
                if "," not in rest and rest:
                    if rest.endswith(".mp4") and rest.count(".") == 1:
                        rest = rest[:-4]
                    return f"{idx}:{rest}"
        return url

    def _is_desativado(src: str) -> bool:
        if "desativado.invalid" in src:
            return True
        if ":" in src and not src.startswith(("http://", "https://")):
            p = src.split(":", 1)[0]
            if p.isdigit() and int(p) in desativado_idxs:
                return True
        return False

    def _rank(src: str) -> int:
        full = src
        if ":" in src and not src.startswith(("http://", "https://")):
            p = src.split(":", 1)[0]
            if p.isdigit():
                idx = int(p)
                if idx in dead_base_idxs:
                    return 9
                if 0 <= idx < len(bases):
                    full = bases[idx]
        fl = full.lower()
        if "nixplay.lat" in fl or "newlive.cfd" in fl:
            return 0
        if "telaplay93.top" in fl:
            return 1
        if "4t75eg.cloud" in fl:
            if "/enioromano22/" in fl:
                return 2
            if "/fernando935/" in fl:
                return 3
            return 4
        if "aponteiecair.lat" in fl:
            return 5
        if "dbonline.tech-cdn.top" in fl:
            return 6
        if any(h in fl for h in ("embedplayer2", "classotaku", "fenixhub", "vdcdpstop", "corruptx")):
            return 7
        if "/api/stream" in fl or any(d in fl for d in DEAD_HOST_PATTERNS):
            return 9
        return 8

    def _selecionar_fontes(urls: list[str], limite: int = 10) -> list[str]:
        unicas = list(dict.fromkeys(urls))
        ordenadas = sorted(unicas, key=_rank)
        out = []
        por_base = Counter()
        for u in ordenadas:
            if ":" in u and not u.startswith(("http://", "https://")):
                chave = u.split(":", 1)[0]
            else:
                chave = urllib.parse.urlsplit(u).netloc.lower()
            if por_base[chave] >= 2:
                continue
            por_base[chave] += 1
            out.append(u)
            if len(out) >= limite:
                break
        return out

    movies_by_letter = defaultdict(dict)
    m_norm_to_can = {}
    m_norm_ny_to_can = {}

    for letra in LETTERS:
        fpath = os.path.join(out_dir, f"filmes-{letra}.txt")
        if not os.path.exists(fpath):
            continue
        with open(fpath, "r", encoding="utf-8", errors="ignore") as f:
            for line in f:
                cols = line.strip().split("\t")
                if len(cols) < 2:
                    continue
                tit = cols[0].strip()
                entry = {"dub": [], "leg": []}
                for c in cols[1:]:
                    if c.startswith("dub=") or c.startswith("leg="):
                        ver = c[:3]
                        for x in c[4:].split(","):
                            if x and not _is_desativado(x):
                                cx = _compact(x)
                                if cx not in entry[ver]:
                                    entry[ver].append(cx)
                movies_by_letter[letra][tit] = entry
                nt = norm_t(tit)
                nt_ny = norm_ny(tit)
                m_norm_to_can[nt] = (letra, tit)
                if nt_ny not in m_norm_ny_to_can:
                    m_norm_ny_to_can[nt_ny] = (letra, tit)

    series_by_letter = defaultdict(dict)
    s_norm_to_can = {}
    s_norm_ny_to_can = {}

    for letra in LETTERS:
        idx_s = os.path.join(out_dir, f"series-{letra}.txt")
        if not os.path.exists(idx_s):
            continue
        chunks = set()
        with open(idx_s, "r", encoding="utf-8", errors="ignore") as f:
            for l in f:
                cols = l.rstrip("\r\n").split("\t")
                if len(cols) >= 3 and cols[2].isdigit():
                    chunks.add(int(cols[2]))
        for c in sorted(chunks):
            cpath = os.path.join(out_dir, f"series-{letra}-{c}.txt")
            if not os.path.exists(cpath):
                continue
            cur_key = None
            with open(cpath, "r", encoding="utf-8", errors="ignore") as f:
                for line in f:
                    s = line.rstrip("\r\n")
                    if not s:
                        continue
                    if s.startswith("@"):
                        p = s[1:].split("\t", 1)
                        tit = p[0].strip()
                        ano = p[1].strip() if len(p) > 1 else ""
                        cur_key = (tit, ano)
                        if cur_key not in series_by_letter[letra]:
                            series_by_letter[letra][cur_key] = defaultdict(list)
                        nt = norm_t(f"{tit} ({ano})" if ano else tit)
                        nt_ny = norm_ny(tit)
                        s_norm_to_can[nt] = (letra, cur_key)
                        if nt_ny not in s_norm_ny_to_can:
                            s_norm_ny_to_can[nt_ny] = (letra, cur_key)
                        continue
                    if not cur_key:
                        continue
                    cols = s.split("\t")
                    if len(cols) < 4:
                        continue
                    try:
                        t_num = int(cols[0])
                        e_num = int(cols[1])
                    except ValueError:
                        continue
                    ver = cols[2].strip() or "dub"
                    lst = series_by_letter[letra][cur_key][(t_num, e_num, ver)]
                    for x in cols[3].split(","):
                        if x and not _is_desativado(x):
                            cx = _compact(x)
                            if cx not in lst:
                                lst.append(cx)

    extra_movie_posters = {}
    extra_series_posters = {}
    m_merged = 0
    m_new = 0
    s_ep_merged = 0
    s_new = 0

    def _add_movie(raw_title: str, url: str, versao: str = "dub", poster: str = ""):
        nonlocal m_merged, m_new
        if RE_ADULT.search(raw_title):
            return
        ct = limpar_titulo(raw_title)
        if not ct or len(ct) < 2:
            return
        comp = _compact(url)
        nt = norm_t(ct)
        nt_ny = norm_ny(ct)
        target = m_norm_to_can.get(nt) or m_norm_ny_to_can.get(nt_ny)
        if target:
            letra, can_tit = target
            entry = movies_by_letter[letra][can_tit]
            if comp not in entry[versao]:
                entry[versao].append(comp)
                m_merged += 1
            if poster and can_tit not in extra_movie_posters:
                extra_movie_posters[can_tit] = poster
        else:
            letra = gaveta_letra(ct)
            entry = {"dub": [], "leg": []}
            entry[versao].append(comp)
            movies_by_letter[letra][ct] = entry
            m_norm_to_can[nt] = (letra, ct)
            if nt_ny not in m_norm_ny_to_can:
                m_norm_ny_to_can[nt_ny] = (letra, ct)
            if poster:
                extra_movie_posters[ct] = poster
            m_new += 1

    def _add_series_ep(tit: str, ano: str, temp: int, ep: int, versao: str, url: str, poster: str = ""):
        nonlocal s_ep_merged, s_new
        if RE_ADULT.search(tit):
            return
        ct = limpar_titulo(tit)
        if not ct or len(ct) < 2:
            return
        comp = _compact(url)
        nt = norm_t(f"{ct} ({ano})" if ano else ct)
        nt_ny = norm_ny(ct)
        target = s_norm_to_can.get(nt) or s_norm_ny_to_can.get(nt_ny)
        if target:
            letra, can_key = target
            lst = series_by_letter[letra][can_key][(temp, ep, versao)]
            if comp not in lst:
                lst.append(comp)
                s_ep_merged += 1
            if poster and can_key[0] not in extra_series_posters:
                extra_series_posters[can_key[0]] = poster
        else:
            letra = gaveta_letra(ct)
            new_key = (ct, ano)
            series_by_letter[letra][new_key] = defaultdict(list)
            series_by_letter[letra][new_key][(temp, ep, versao)].append(comp)
            s_norm_to_can[nt] = (letra, new_key)
            if nt_ny not in s_norm_ny_to_can:
                s_norm_ny_to_can[nt_ny] = (letra, new_key)
            if poster:
                extra_series_posters[ct] = poster
            s_new += 1

    if contas_ativas:
        print(f"Baixando catálogos completos (Filmes + Séries) de {len(contas_ativas)} contas ativas em paralelo...")
        with ThreadPoolExecutor(max_workers=min(6, len(contas_ativas))) as pool:
            resultados_m3u = list(pool.map(baixar_m3u_conta, contas_ativas))

        for movies_lst, eps_lst in resultados_m3u:
            for raw_t, url, ver, poster in movies_lst:
                _add_movie(raw_t, url, ver, poster)
            for tit, ano, temp, ep, ver, url, poster in eps_lst:
                _add_series_ep(tit, ano, temp, ep, ver, url, poster)

    if snap_movies:
        for tit, vers in snap_movies.items():
            for ver in ("dub", "leg"):
                for u in vers[ver]:
                    host = urllib.parse.urlsplit(u).netloc.lower()
                    if host not in hosts_ativos_agora and host.split(":")[0] not in hosts_ativos_agora:
                        _add_movie(tit, u, ver)
    if snap_series:
        for (tit, ano), eps_map in snap_series.items():
            for (temp, ep, ver), urls in eps_map.items():
                for u in urls:
                    host = urllib.parse.urlsplit(u).netloc.lower()
                    if host not in hosts_ativos_agora and host.split(":")[0] not in hosts_ativos_agora:
                        _add_series_ep(tit, ano, temp, ep, ver, u)

    for letra in LETTERS:
        fmap = movies_by_letter.get(letra, {})
        sorted_titles = sorted(fmap.keys(), key=lambda x: norm_t(x))
        out_lines = []
        for tit in sorted_titles:
            entry = fmap[tit]
            parts = [tit]
            for ver in ("dub", "leg"):
                if entry[ver]:
                    ranked = _selecionar_fontes(entry[ver], 10)
                    parts.append(f"{ver}=" + ",".join(ranked))
            if len(parts) > 1:
                out_lines.append("\t".join(parts))
        with open(os.path.join(out_dir, f"filmes-{letra}.txt"), "w", encoding="utf-8") as f:
            f.write("\n".join(out_lines) + ("\n" if out_lines else ""))
        prev = letter_counts.get(letra, [0, 0, 0])
        letter_counts[letra] = [len(out_lines), prev[1], prev[2]]

    for letra in LETTERS:
        smap = series_by_letter.get(letra, {})
        for fname in os.listdir(out_dir):
            if fname.startswith(f"series-{letra}-") and fname.endswith(".txt"):
                try:
                    os.remove(os.path.join(out_dir, fname))
                except Exception:
                    pass
        if not smap:
            prev = letter_counts.get(letra, [0, 0, 0])
            letter_counts[letra] = [prev[0], 0, prev[2]]
            continue

        sorted_keys = sorted(smap.keys(), key=lambda x: (norm_t(x[0]), x[1]))
        out_s_idx = []
        pedacos = defaultdict(list)

        valid_idx = 0
        for tit, ano in sorted_keys:
            eps_map = smap[(tit, ano)]
            if not eps_map:
                continue
            pedaco = valid_idx // SERIES_POR_PEDACO
            valid_idx += 1

            eps_itens = sorted(eps_map.items(), key=lambda x: (x[0][0], x[0][1], 0 if x[0][2] == "dub" else 1))
            qtd_eps = len({(t, e) for (t, e, _) in eps_map.keys()})
            out_s_idx.append(f"{tit}\t{ano}\t{pedaco}\t{qtd_eps}")

            bloco = [f"@{tit}\t{ano}" if ano else f"@{tit}"]
            for (temp, ep, ver), urls in eps_itens:
                ranked = _selecionar_fontes(urls, 10)
                if ranked:
                    bloco.append(f"{temp}\t{ep}\t{ver}\t" + ",".join(ranked))
            pedacos[pedaco].append("\n".join(bloco))

        with open(os.path.join(out_dir, f"series-{letra}.txt"), "w", encoding="utf-8") as f:
            f.write("\n".join(out_s_idx) + ("\n" if out_s_idx else ""))
        for p_idx, blocos in pedacos.items():
            with open(os.path.join(out_dir, f"series-{letra}-{p_idx}.txt"), "w", encoding="utf-8") as f:
                f.write("\n".join(blocos) + ("\n" if blocos else ""))

        prev = letter_counts.get(letra, [0, 0, 0])
        letter_counts[letra] = [prev[0], len(out_s_idx), prev[2]]

    indice_out = [f"base: {i} {b}" for i, b in enumerate(bases)]
    for letra in LETTERS:
        if letra in letter_counts:
            fc, sc, rc = letter_counts[letra]
            indice_out.append(f"{letra}\t{fc}\t{sc}\t{rc}")
    with open(indice_path, "w", encoding="utf-8") as f:
        f.write("\n".join(indice_out) + "\n")

    busca_path = os.path.join(out_dir, "busca.txt")
    existing_busca = set()
    busca_lines = []
    if os.path.exists(busca_path):
        with open(busca_path, "r", encoding="utf-8", errors="ignore") as f:
            for l in f:
                s = l.strip()
                if s:
                    parts = s.split("\t")
                    if len(parts) >= 2:
                        busca_lines.append(s)
                        existing_busca.add((parts[0], parts[1]))
    for letra in LETTERS:
        for tit in movies_by_letter.get(letra, {}):
            if (tit, "f") not in existing_busca:
                busca_lines.append(f"{tit}\tf\t{letra}")
                existing_busca.add((tit, "f"))
        for tit, ano in series_by_letter.get(letra, {}):
            if (tit, "s") not in existing_busca:
                busca_lines.append(f"{tit}\ts\t{letra}\t{ano}" if ano else f"{tit}\ts\t{letra}")
                existing_busca.add((tit, "s"))
    with open(busca_path, "w", encoding="utf-8") as f:
        f.write("\n".join(busca_lines) + "\n")

    fichas_path = os.path.join(out_dir, "fichas.txt")
    if os.path.exists(fichas_path):
        existing_fichas = set()
        fichas_lines = []
        with open(fichas_path, "r", encoding="utf-8", errors="ignore") as f:
            for l in f:
                s = l.rstrip("\r\n")
                if s:
                    fichas_lines.append(s)
                    cols = s.split("\t")
                    if len(cols) >= 2:
                        existing_fichas.add((cols[0], cols[1].lower()))
        for tit, poster in extra_movie_posters.items():
            if poster and ("f", tit.lower()) not in existing_fichas:
                fichas_lines.append(f"f\t{tit}\t0\t{poster}\t")
                existing_fichas.add(("f", tit.lower()))
        for tit, poster in extra_series_posters.items():
            if poster and ("s", tit.lower()) not in existing_fichas:
                fichas_lines.append(f"s\t{tit}\t0\t{poster}\t")
                existing_fichas.add(("s", tit.lower()))
        with open(fichas_path, "w", encoding="utf-8") as f:
            f.write("\n".join(fichas_lines) + "\n")

    try:
        ativos = sum(1 for h in saude_hosts if h["ativo"])
        caidos = [h["servidor"] for h in saude_hosts if not h["ativo"]]
        saude_vod = os.path.join(REPO_DIR, "data", "saude_vod.json")
        os.makedirs(os.path.dirname(saude_vod), exist_ok=True)
        with open(saude_vod, "w", encoding="utf-8") as fp:
            json.dump({
                "data": datetime.now(timezone.utc).isoformat(),
                "servidores_testados": len(saude_hosts),
                "servidores_ativos": ativos,
                "servidores_caidos": len(caidos),
                "hosts_caidos": caidos,
                "detalhes": saude_hosts,
            }, fp, ensure_ascii=False, indent=2)
    except Exception as e:
        print(f"Aviso ao salvar saude_vod.json: {e}")

    print(
        f"Fusão completa VOD concluída: "
        f"+{m_merged} fontes em filmes (+{m_new} filmes novos) | "
        f"+{s_ep_merged} fontes em episódios de séries (+{s_new} séries novas)!"
    )


def _carregar_bases_vod(out_dir: str) -> list[str]:
    bases = []
    idx_path = os.path.join(out_dir, "indice.txt")
    if not os.path.exists(idx_path):
        return bases
    with open(idx_path, "r", encoding="utf-8", errors="ignore") as f:
        for line in f:
            if line.startswith("base:"):
                parts = line[5:].strip().split(" ", 1)
                if len(parts) == 2:
                    bases.append(parts[1].strip())
    return bases


def _carregar_posters(out_dir: str) -> dict[tuple[str, str], str]:
    posters = {}
    fichas_path = os.path.join(out_dir, "fichas.txt")
    if not os.path.exists(fichas_path):
        return posters
    with open(fichas_path, "r", encoding="utf-8", errors="ignore") as f:
        for line in f:
            cols = line.rstrip("\r\n").split("\t")
            if len(cols) >= 4 and cols[3]:
                p = cols[3].strip()
                if not p.startswith("http"):
                    p = f"{CAPA_BASE}{p if p.startswith('/') else '/' + p}"
                posters[(cols[0].strip(), cols[1].strip().lower())] = p
    return posters


def exportar_vod_m3u(out_dir: str = VOD_DIR, m3u_path: str = VOD_M3U) -> int:
    bases = _carregar_bases_vod(out_dir)
    posters = _carregar_posters(out_dir)
    linhas = ["#EXTM3U"]
    total = 0

    for letra in LETTERS:
        fpath = os.path.join(out_dir, f"filmes-{letra}.txt")
        if os.path.exists(fpath):
            with open(fpath, "r", encoding="utf-8", errors="ignore") as f:
                for line in f:
                    cols = line.strip().split("\t")
                    if len(cols) < 2:
                        continue
                    tit = cols[0].strip()
                    logo = posters.get(("f", tit.lower()), "")
                    for c in cols[1:]:
                        if not (c.startswith("dub=") or c.startswith("leg=")):
                            continue
                        ver = c[:3].upper()
                        for raw_u in c[4:].split(","):
                            if not raw_u:
                                continue
                            url = expandir_url(raw_u, bases)
                            if not url.startswith("http"):
                                continue
                            linhas.append(f'#EXTINF:-1 tvg-logo="{logo}" group-title="Filmes ({ver})",{tit} [{ver}]')
                            linhas.append(url)
                            total += 1
                            break

        idx_s = os.path.join(out_dir, f"series-{letra}.txt")
        if os.path.exists(idx_s):
            chunks = set()
            with open(idx_s, "r", encoding="utf-8", errors="ignore") as f:
                for l in f:
                    cols = l.rstrip("\r\n").split("\t")
                    if len(cols) >= 3 and cols[2].isdigit():
                        chunks.add(int(cols[2]))
            for c in sorted(chunks):
                cpath = os.path.join(out_dir, f"series-{letra}-{c}.txt")
                if not os.path.exists(cpath):
                    continue
                cur_tit = ""
                with open(cpath, "r", encoding="utf-8", errors="ignore") as f:
                    for line in f:
                        s = line.rstrip("\r\n")
                        if not s:
                            continue
                        if s.startswith("@"):
                            cur_tit = s[1:].split("\t", 1)[0].strip()
                            continue
                        cols = s.split("\t")
                        if len(cols) < 4 or not cur_tit:
                            continue
                        t_num, e_num, ver = cols[0], cols[1], cols[2].upper()
                        raw_u = cols[3].split(",", 1)[0]
                        url = expandir_url(raw_u, bases)
                        if not url.startswith("http"):
                            continue
                        logo = posters.get(("s", cur_tit.lower()), "")
                        nome = f"{cur_tit} S{int(t_num):02d}E{int(e_num):02d} [{ver}]"
                        linhas.append(f'#EXTINF:-1 tvg-logo="{logo}" group-title="Séries",{nome}')
                        linhas.append(url)
                        total += 1

    tmp_path = m3u_path + ".tmp"
    with open(tmp_path, "w", encoding="utf-8") as f:
        f.write("\n".join(linhas) + "\n")
    os.replace(tmp_path, m3u_path)
    print(f"Exportado {m3u_path} com {total} entradas.")
    return total


def gerar_vod_fatiado(m3u_path: str = VOD_M3U, out_dir: str = VOD_DIR, testar_velocidade: bool = True):
    if sincronizar_vod_oficial(out_dir):
        exportar_vod_m3u(out_dir, m3u_path)
        return
    if os.path.exists(os.path.join(out_dir, "indice.txt")):
        exportar_vod_m3u(out_dir, m3u_path)
        return
    print("Aviso: não foi possível sincronizar catálogo oficial; mantendo vod/ existente intacto.")


if __name__ == "__main__":
    gerar_vod_fatiado()
