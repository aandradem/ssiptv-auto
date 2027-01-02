// Estado Global da Aplicação
const state = {
  canais: [],
  destaques: [],
  favoritos: JSON.parse(localStorage.getItem('play_favs') || '[]'),
  historico: JSON.parse(localStorage.getItem('play_history') || '[]'),
  categoriaAtiva: 'Todos',
  abaAtiva: 'canais',
  buscaQuery: '',
  canalAtual: null,
  fonteIndex: 0,
  hlsInstance: null,
  failoverTimer: null,
  toastTimer: null,
  cacheVodTextos: new Map(),
  fichasMapa: null
};

const FALLBACK_LOGO = 'https://cdn-icons-png.flaticon.com/512/3075/3075908.png';

// Elementos DOM
const dom = {
  tabCanais: document.getElementById('tabCanais'),
  tabFilmes: document.getElementById('tabFilmes'),
  tabFavoritos: document.getElementById('tabFavoritos'),
  channelsGrid: document.getElementById('channelsGrid'),
  destaquesContainer: document.getElementById('destaquesContainer'),
  favoritesGrid: document.getElementById('favoritesGrid'),
  historySection: document.getElementById('historySection'),
  historyGrid: document.getElementById('historyGrid'),
  categoriesBar: document.getElementById('categoriesBar'),
  searchInput: document.getElementById('searchInput'),
  clearSearch: document.getElementById('clearSearch'),
  canaisCount: document.getElementById('canaisCount'),
  favsCount: document.getElementById('favsCount'),
  playerModal: document.getElementById('playerModal'),
  videoElement: document.getElementById('videoElement'),
  playerTitle: document.getElementById('playerTitle'),
  playerSourceBadge: document.getElementById('playerSourceBadge'),
  playerLoader: document.getElementById('playerLoader'),
  loaderMessage: document.getElementById('loaderMessage'),
  playerToast: document.getElementById('playerToast'),
  btnSources: document.getElementById('btnSources'),
  sourcesMenu: document.getElementById('sourcesMenu'),
  btnFavModal: document.getElementById('btnFavModal'),
  btnClosePlayer: document.getElementById('btnClosePlayer'),
  btnPip: document.getElementById('btnPip'),
  btnFullscreen: document.getElementById('btnFullscreen')
};

function escapeHtml(str) {
  return String(str ?? '')
    .replace(/&/g, '&amp;')
    .replace(/</g, '&lt;')
    .replace(/>/g, '&gt;')
    .replace(/"/g, '&quot;')
    .replace(/'/g, '&#39;');
}

function normalizarTexto(str) {
  return String(str ?? '')
    .normalize('NFD')
    .replace(/[\u0300-\u036f]/g, '')
    .replace(/\s*\(\d{4}\)\s*/g, ' ')
    .replace(/[^a-zA-Z0-9]+/g, ' ')
    .trim()
    .toLowerCase();
}

// Inicialização
document.addEventListener('DOMContentLoaded', async () => {
  setupTabs();
  setupSearch();
  setupPlayerControls();
  setupKeyboardShortcuts();
  await carregarDados();
});

// 1. Carregamento de Dados
async function carregarDados() {
  try {
    const [resCanais, resDest] = await Promise.all([
      fetch('data/canais.json'),
      fetch('data/destaques.json')
    ]);

    if (!resCanais.ok || !resDest.ok) {
      throw new Error('Falha ao carregar arquivos JSON');
    }

    state.canais = await resCanais.json();
    state.destaques = await resDest.json();

    renderCategories();
    renderHistorico();
    renderCanais();
    renderFilmes();
    renderFavoritos();
    atualizarContadorFavoritos();
  } catch (err) {
    console.error('Erro ao carregar dados:', err);
    dom.channelsGrid.innerHTML = `<p class="empty-state">Erro ao carregar lista de canais. Verifique sua conexão.</p>`;
  }
}

// 2. Navegação entre Abas
function setupTabs() {
  document.querySelectorAll('.nav-tab').forEach(tab => {
    tab.addEventListener('click', () => {
      document.querySelectorAll('.nav-tab').forEach(t => t.classList.remove('active'));
      tab.classList.add('active');
      const target = tab.dataset.tab;
      state.abaAtiva = target;

      document.querySelectorAll('.tab-pane').forEach(p => p.classList.remove('active'));
      if (target === 'canais') dom.tabCanais.classList.add('active');
      if (target === 'filmes') dom.tabFilmes.classList.add('active');
      if (target === 'favoritos') {
        dom.tabFavoritos.classList.add('active');
        renderFavoritos();
      }
    });
  });
}

// 3. Categorias
function renderCategories() {
  const catsSet = new Set(['Todos']);
  state.canais.forEach(c => {
    if (c.categoria) catsSet.add(c.categoria);
  });

  dom.categoriesBar.innerHTML = '';
  catsSet.forEach(cat => {
    const btn = document.createElement('button');
    btn.className = `category-pill ${cat === state.categoriaAtiva ? 'active' : ''}`;
    btn.textContent = cat;
    btn.addEventListener('click', () => {
      document.querySelectorAll('.category-pill').forEach(p => p.classList.remove('active'));
      btn.classList.add('active');
      state.categoriaAtiva = cat;
      renderCanais();
    });
    dom.categoriesBar.appendChild(btn);
  });
}

// 4. Histórico
function salvarHistorico(item) {
  if (!item || !item.id) return;
  state.historico = state.historico.filter(h => h.id !== item.id);
  state.historico.unshift({
    id: item.id,
    nome: item.nome,
    logo: item.logo || FALLBACK_LOGO,
    categoria: item.categoria || 'Geral',
    fontes: item.fontes || []
  });
  state.historico = state.historico.slice(0, 6);
  localStorage.setItem('play_history', JSON.stringify(state.historico));
  renderHistorico();
}

function renderHistorico() {
  if (!state.historico.length) {
    dom.historySection.classList.add('hidden');
    return;
  }

  dom.historySection.classList.remove('hidden');
  dom.historyGrid.innerHTML = '';

  state.historico.forEach(item => {
    const chip = document.createElement('button');
    chip.className = 'history-chip';
    chip.innerHTML = `
      <img src="${escapeHtml(item.logo)}" alt="${escapeHtml(item.nome)}" onerror="this.src='${FALLBACK_LOGO}'">
      <span>${escapeHtml(item.nome)}</span>
    `;
    chip.addEventListener('click', () => {
      const original = state.canais.find(c => c.id === item.id) || item;
      if (Array.isArray(original.fontes) && original.fontes.length > 0) {
        abrirPlayer(original, 0);
      } else {
        abrirFilme({ titulo: original.nome, poster: original.logo, tipo: 'filme' });
      }
    });
    dom.historyGrid.appendChild(chip);
  });
}

// 5. Canais
function renderCanais() {
  let filtrados = state.canais;

  if (state.categoriaAtiva !== 'Todos') {
    filtrados = filtrados.filter(c => c.categoria === state.categoriaAtiva);
  }

  if (state.buscaQuery) {
    const q = state.buscaQuery.toLowerCase();
    filtrados = filtrados.filter(c =>
      (c.nome || '').toLowerCase().includes(q) ||
      (c.categoria || '').toLowerCase().includes(q)
    );
  }

  dom.canaisCount.textContent = `${filtrados.length} canais`;
  dom.channelsGrid.innerHTML = '';

  if (filtrados.length === 0) {
    dom.channelsGrid.innerHTML = `<p class="empty-state">Nenhum canal encontrado.</p>`;
    return;
  }

  filtrados.forEach(c => {
    const isFav = state.favoritos.includes(c.id);
    const card = document.createElement('div');
    card.className = 'channel-card';
    card.innerHTML = `
      <button class="channel-fav-btn ${isFav ? 'active' : ''}" title="${isFav ? 'Remover dos favoritos' : 'Favoritar'}">★</button>
      <div class="channel-logo-wrapper">
        <img class="channel-logo" src="${escapeHtml(c.logo || FALLBACK_LOGO)}" alt="${escapeHtml(c.nome)}" loading="lazy" onerror="this.src='${FALLBACK_LOGO}'">
      </div>
      <div class="channel-name" title="${escapeHtml(c.nome)}">${escapeHtml(c.nome)}</div>
      <div class="channel-category">${escapeHtml(c.categoria || 'Geral')}</div>
    `;

    card.querySelector('.channel-fav-btn').addEventListener('click', e => {
      e.stopPropagation();
      toggleFavorito(c.id);
      renderCanais();
      renderFavoritos();
    });

    card.addEventListener('click', () => abrirPlayer(c, 0));
    dom.channelsGrid.appendChild(card);
  });
}

// 6. Filmes e Séries
function obterTodosFilmes() {
  const mapa = new Map();
  state.destaques.forEach(secao => {
    (secao.itens || []).forEach(item => {
      const id = `vod_${normalizarTexto(item.titulo || item.nome || '')}`;
      if (!mapa.has(id)) {
        mapa.set(id, {
          id,
          nome: item.titulo || item.nome || 'Sem título',
          categoria: item.tipo === 'serie' ? 'Séries' : 'Filmes',
          logo: item.poster || item.logo || FALLBACK_LOGO,
          letra: item.letra || '',
          fontes: item.fontes || []
        });
      }
    });
  });
  return Array.from(mapa.values());
}

function renderFilmes() {
  dom.destaquesContainer.innerHTML = '';
  if (!state.destaques || state.destaques.length === 0) {
    dom.destaquesContainer.innerHTML = `<p class="empty-state">Carregando catálogo de filmes...</p>`;
    return;
  }

  const q = state.buscaQuery.toLowerCase();
  let totalExibido = 0;

  state.destaques.forEach(secao => {
    const itens = (secao.itens || []).filter(item =>
      !q || (item.titulo || '').toLowerCase().includes(q)
    );

    if (itens.length === 0) return;
    totalExibido += itens.length;

    const row = document.createElement('div');
    row.className = 'movie-row';
    row.innerHTML = `
      <h2 class="movie-row-title">${escapeHtml(secao.nome)}</h2>
      <div class="movie-carousel"></div>
    `;

    const carousel = row.querySelector('.movie-carousel');
    itens.forEach(item => {
      const card = document.createElement('div');
      card.className = 'movie-card';
      card.innerHTML = `
        <div class="movie-poster-box">
          <img class="movie-poster" src="${escapeHtml(item.poster || FALLBACK_LOGO)}" alt="${escapeHtml(item.titulo)}" loading="lazy" onerror="this.src='${FALLBACK_LOGO}'">
          ${item.ano ? `<span class="movie-year-badge">${escapeHtml(item.ano)}</span>` : ''}
        </div>
        <div class="movie-card-title" title="${escapeHtml(item.titulo)}">${escapeHtml(item.titulo)}</div>
      `;
      card.addEventListener('click', () => abrirFilme(item));
      carousel.appendChild(card);
    });

    dom.destaquesContainer.appendChild(row);
  });

  if (totalExibido === 0) {
    dom.destaquesContainer.innerHTML = `<p class="empty-state">Nenhum filme encontrado para "${escapeHtml(state.buscaQuery)}".</p>`;
  }
}

// Parser do formato: "Titulo   dub=...   leg=...,http://.../filme.mp4"
function extrairFontesDaLinhaVod(linha) {
  const fontes = [];
  const matches = linha.match(/https?:\/\/[^\s,]+/gi) || [];

  matches.forEach((rawUrl, i) => {
    const url = rawUrl.replace(/[)\]]+$/, '');
    const idx = linha.indexOf(url);
    const prefixo = linha.slice(0, idx).toLowerCase();
    const isLeg = url.includes('lang=leg') || (prefixo.includes('leg=') && !prefixo.includes('dub='));
    const rotulo = isLeg ? `Legendado ${i + 1}` : `Dublado ${i + 1}`;
    fontes.push({ nome: rotulo, url });
  });

  return fontes;
}

function buscarLinhaNoTextoVod(texto, tituloAlvo) {
  const alvoNorm = normalizarTexto(tituloAlvo);
  const linhas = texto.split(/\r?\n/);

  for (const linha of linhas) {
    if (!linha.trim() || linha.trim().startsWith('#')) continue;
    const tituloLinha = linha.split(/\s{2,}|\t/)[0] || linha;
    const linhaNorm = normalizarTexto(tituloLinha);

    if (linhaNorm === alvoNorm || (alvoNorm.length >= 4 && linhaNorm.includes(alvoNorm))) {
      const fontes = extrairFontesDaLinhaVod(linha);
      if (fontes.length > 0) return fontes;
    }
  }
  return null;
}

function resolverLetraVod(item) {
  const raw = (item.letra || item.titulo || '#').trim().toUpperCase();
  const semAcento = raw.normalize('NFD').replace(/[\u0300-\u036f]/g, '');
  const primeira = semAcento[0];
  return /^[A-Z]$/.test(primeira) ? primeira : '#';
}

async function lerTextoComCache(caminho) {
  if (state.cacheVodTextos.has(caminho)) {
    return state.cacheVodTextos.get(caminho);
  }
  const res = await fetch(caminho);
  if (!res.ok) {
    state.cacheVodTextos.set(caminho, null);
    return null;
  }
  const texto = await res.text();
  state.cacheVodTextos.set(caminho, texto);
  return texto;
}

async function carregarFichasVod() {
  if (state.fichasMapa) return state.fichasMapa;
  const mapa = new Map();
  const caminhos = ['vod/fichas.txt', 'data/vod/fichas.txt'];

  for (const caminho of caminhos) {
    const texto = await lerTextoComCache(caminho);
    if (!texto) continue;

    let baseCapa = 'https://image.tmdb.org/t/p/w342';
    const linhas = texto.split(/\r?\n/);

    for (const linha of linhas) {
      const trimmed = linha.trim();
      if (!trimmed || trimmed.startsWith('#')) continue;

      if (trimmed.toLowerCase().startsWith('capa:')) {
        baseCapa = trimmed.slice(5).trim();
        continue;
      }

      const partes = linha.split(/\s{2,}|\t/).map(p => p.trim());
      if (partes.length >= 3) {
        const titulo = partes[1];
        const tmdbId = partes[2];
        const posterPath = partes[3] || '';
        const posterUrl = posterPath
          ? (posterPath.startsWith('http') ? posterPath : `${baseCapa}${posterPath.startsWith('/') ? '' : '/'}${posterPath}`)
          : '';
        mapa.set(normalizarTexto(titulo), { id: tmdbId, poster: posterUrl });
      }
    }
    break;
  }

  state.fichasMapa = mapa;
  return mapa;
}

// Reproduzir filme buscando em vod/filmes-<LETRA>.txt e vod/busca.txt
async function abrirFilme(item) {
  const titulo = item.titulo || item.nome || 'Sem título';
  const idVod = `vod_${normalizarTexto(titulo)}`;

  if (Array.isArray(item.fontes) && item.fontes.length > 0) {
    abrirPlayer({
      id: idVod,
      nome: titulo,
      categoria: item.tipo === 'serie' ? 'Séries' : 'Filmes',
      logo: item.poster || item.logo || FALLBACK_LOGO,
      fontes: item.fontes
    }, 0);
    return;
  }

  const letra = resolverLetraVod(item);
  const caminhos = [
    `vod/filmes-${letra}.txt`,
    `data/vod/filmes-${letra}.txt`,
    'vod/busca.txt',
    'data/vod/busca.txt'
  ];

  mostrarToast(`Buscando stream de "${titulo}"...`);

  for (const caminho of caminhos) {
    try {
      const texto = await lerTextoComCache(caminho);
      if (!texto) continue;

      const fontes = buscarLinhaNoTextoVod(texto, titulo);
      if (fontes && fontes.length > 0) {
        const fichas = await carregarFichasVod();
        const ficha = fichas.get(normalizarTexto(titulo));
        abrirPlayer({
          id: idVod,
          nome: titulo,
          categoria: item.tipo === 'serie' ? 'Séries' : 'Filmes',
          logo: item.poster || item.logo || ficha?.poster || FALLBACK_LOGO,
          fontes
        }, 0);
        return;
      }
    } catch (_) {}
  }

  mostrarToast(`⚠️ Nenhum link HTTP direto encontrado para "${titulo}" no vod/.`);
}

// 7. Player com Failover
function abrirPlayer(item, fonteIndex = 0) {
  clearTimeout(state.failoverTimer);
  state.canalAtual = item;
  state.fonteIndex = fonteIndex;
  dom.playerTitle.textContent = item.nome;
  dom.playerModal.classList.remove('hidden');

  salvarHistorico(item);
  atualizarMenuFontes();
  atualizarBotaoFavModal();
  iniciarReproducao();
}

function iniciarReproducao() {
  const item = state.canalAtual;
  if (!item || dom.playerModal.classList.contains('hidden')) return;

  const fontes = item.fontes || [];
  if (fontes.length === 0) {
    dom.playerLoader.classList.add('hidden');
    mostrarToast('Nenhuma fonte cadastrada para este título.');
    return;
  }

  if (state.fonteIndex >= fontes.length) {
    state.fonteIndex = 0;
  }

  const fonte = fontes[state.fonteIndex];
  const url = fonte.url;
  const rotuloFonte = fonte.nome || `Fonte ${state.fonteIndex + 1}`;
  dom.playerSourceBadge.textContent = `${rotuloFonte} ${state.fonteIndex === 0 ? '(Principal)' : '(Reserva)'}`;

  dom.playerLoader.classList.remove('hidden');
  dom.loaderMessage.textContent = `Conectando à ${rotuloFonte}...`;

  if (state.hlsInstance) {
    state.hlsInstance.destroy();
    state.hlsInstance = null;
  }

  const video = dom.videoElement;
  video.onerror = null;
  video.onloadeddata = null;

  const isHls = /\.m3u8($|\?)/i.test(url);

  if (isHls && video.canPlayType('application/vnd.apple.mpegurl')) {
    video.src = url;
    video.play().catch(e => console.log('Play aguardando interação:', e));
    video.onerror = () => {
      if (!dom.playerModal.classList.contains('hidden')) {
        tentarProximaFonte('Falha na reprodução nativa');
      }
    };
    video.onloadeddata = () => dom.playerLoader.classList.add('hidden');
  } else if (isHls && window.Hls && Hls.isSupported()) {
    const hls = new Hls({
      enableWorker: true,
      manifestLoadingTimeOut: 6000,
      manifestLoadingMaxRetry: 1,
      levelLoadingTimeOut: 6000
    });
    state.hlsInstance = hls;

    hls.loadSource(url);
    hls.attachMedia(video);

    hls.on(Hls.Events.MANIFEST_PARSED, () => {
      dom.playerLoader.classList.add('hidden');
      video.play().catch(e => console.log('Play bloqueado pelo navegador:', e));
    });

    hls.on(Hls.Events.ERROR, (event, data) => {
      if (data.fatal) {
        switch (data.type) {
          case Hls.ErrorTypes.NETWORK_ERROR:
            tentarProximaFonte('Fonte instável ou erro 404/403');
            break;
          case Hls.ErrorTypes.MEDIA_ERROR:
            hls.recoverMediaError();
            break;
          default:
            tentarProximaFonte('Erro crítico na transmissão');
            break;
        }
      }
    });
  } else {
    video.src = url;
    video.onloadeddata = () => dom.playerLoader.classList.add('hidden');
    video.onerror = () => {
      if (!dom.playerModal.classList.contains('hidden')) {
        tentarProximaFonte('Stream indisponível ou bloqueado pelo navegador');
      }
    };
    video.play().catch(() => {});
  }
}

function tentarProximaFonte(motivo) {
  clearTimeout(state.failoverTimer);
  const item = state.canalAtual;
  const fontes = item?.fontes || [];

  if (fontes.length <= 1) {
    mostrarToast('⚠️ O sinal está fora do ar ou bloqueado no navegador.');
    dom.playerLoader.classList.add('hidden');
    return;
  }

  state.fonteIndex++;
  if (state.fonteIndex >= fontes.length) {
    mostrarToast('⚠️ Todas as fontes deste título falharam no momento.');
    dom.playerLoader.classList.add('hidden');
    state.fonteIndex = 0;
    return;
  }

  const proxima = fontes[state.fonteIndex].nome || `Fonte ${state.fonteIndex + 1}`;
  mostrarToast(`⚡ ${motivo}. Alternando para ${proxima}...`);

  state.failoverTimer = setTimeout(() => {
    if (dom.playerModal.classList.contains('hidden')) return;
    iniciarReproducao();
    atualizarMenuFontes();
  }, 1000);
}

function atualizarMenuFontes() {
  const fontes = state.canalAtual?.fontes || [];
  dom.sourcesMenu.innerHTML = '';

  fontes.forEach((f, idx) => {
    const btn = document.createElement('button');
    btn.className = `dropdown-item ${idx === state.fonteIndex ? 'active' : ''}`;
    btn.textContent = `${f.nome || `Fonte ${idx + 1}`} ${idx === state.fonteIndex ? '✓' : ''}`;
    btn.addEventListener('click', () => {
      clearTimeout(state.failoverTimer);
      state.fonteIndex = idx;
      dom.sourcesMenu.classList.add('hidden');
      iniciarReproducao();
      atualizarMenuFontes();
    });
    dom.sourcesMenu.appendChild(btn);
  });
}

function mostrarToast(msg) {
  clearTimeout(state.toastTimer);
  dom.playerToast.textContent = msg;
  dom.playerToast.classList.remove('hidden');
  state.toastTimer = setTimeout(() => {
    dom.playerToast.classList.add('hidden');
  }, 4000);
}

// 8. Controles do Player e Atalhos
function setupPlayerControls() {
  dom.btnClosePlayer.addEventListener('click', fecharPlayer);
  dom.playerModal.querySelector('.player-backdrop').addEventListener('click', fecharPlayer);

  dom.btnSources.addEventListener('click', e => {
    e.stopPropagation();
    dom.sourcesMenu.classList.toggle('hidden');
  });

  document.addEventListener('click', () => {
    dom.sourcesMenu.classList.add('hidden');
  });

  dom.btnPip.addEventListener('click', async () => {
    try {
      if (document.pictureInPictureElement) {
        await document.exitPictureInPicture();
      } else if (dom.videoElement.requestPictureInPicture) {
        await dom.videoElement.requestPictureInPicture();
      }
    } catch (e) {
      console.log('PiP não suportado:', e);
    }
  });

  dom.btnFullscreen.addEventListener('click', toggleFullscreen);

  dom.btnFavModal.addEventListener('click', () => {
    if (state.canalAtual) {
      toggleFavorito(state.canalAtual.id);
      atualizarBotaoFavModal();
      renderCanais();
      renderFavoritos();
    }
  });
}

function toggleFullscreen() {
  if (!document.fullscreenElement) {
    dom.playerModal.requestFullscreen().catch(() => {});
  } else {
    document.exitFullscreen().catch(() => {});
  }
}

function setupKeyboardShortcuts() {
  document.addEventListener('keydown', e => {
    if (dom.playerModal.classList.contains('hidden')) return;
    if (['INPUT', 'TEXTAREA'].includes(document.activeElement?.tagName)) return;

    if (e.key === 'Escape') {
      fecharPlayer();
    } else if (e.key.toLowerCase() === 'f') {
      toggleFullscreen();
    } else if (e.code === 'Space') {
      e.preventDefault();
      if (dom.videoElement.paused) {
        dom.videoElement.play().catch(() => {});
      } else {
        dom.videoElement.pause();
      }
    }
  });
}

function fecharPlayer() {
  clearTimeout(state.failoverTimer);
  clearTimeout(state.toastTimer);

  dom.playerModal.classList.add('hidden');
  dom.playerToast.classList.add('hidden');
  dom.sourcesMenu.classList.add('hidden');

  if (state.hlsInstance) {
    state.hlsInstance.destroy();
    state.hlsInstance = null;
  }

  const video = dom.videoElement;
  video.onerror = null;
  video.onloadeddata = null;
  video.pause();
  video.removeAttribute('src');
  video.load();

  if (document.fullscreenElement) {
    document.exitFullscreen().catch(() => {});
  }
}

// 9. Busca
function setupSearch() {
  dom.searchInput.addEventListener('input', e => {
    state.buscaQuery = e.target.value.trim();
    dom.clearSearch.classList.toggle('hidden', !state.buscaQuery);
    renderCanais();
    renderFilmes();
    renderFavoritos();
  });

  dom.clearSearch.addEventListener('click', () => {
    dom.searchInput.value = '';
    state.buscaQuery = '';
    dom.clearSearch.classList.add('hidden');
    renderCanais();
    renderFilmes();
    renderFavoritos();
  });
}

// 10. Favoritos
function toggleFavorito(id) {
  const idx = state.favoritos.indexOf(id);
  if (idx >= 0) {
    state.favoritos.splice(idx, 1);
  } else {
    state.favoritos.push(id);
  }
  localStorage.setItem('play_favs', JSON.stringify(state.favoritos));
  atualizarContadorFavoritos();
}

function atualizarContadorFavoritos() {
  dom.favsCount.textContent = state.favoritos.length;
}

function atualizarBotaoFavModal() {
  const isFav = state.canalAtual && state.favoritos.includes(state.canalAtual.id);
  dom.btnFavModal.style.color = isFav ? '#ffd700' : '#ffffff';
}

function renderFavoritos() {
  const catalogo = [...state.canais, ...obterTodosFilmes()];
  let favs = catalogo.filter(item => state.favoritos.includes(item.id));

  if (state.buscaQuery) {
    const q = state.buscaQuery.toLowerCase();
    favs = favs.filter(item =>
      (item.nome || '').toLowerCase().includes(q) ||
      (item.categoria || '').toLowerCase().includes(q)
    );
  }

  dom.favoritesGrid.innerHTML = '';

  if (favs.length === 0) {
    dom.favoritesGrid.innerHTML = `<p class="empty-state">Nenhum favorito encontrado. Clique na estrela (★) para salvar!</p>`;
    return;
  }

  favs.forEach(item => {
    const card = document.createElement('div');
    card.className = 'channel-card';
    card.innerHTML = `
      <button class="channel-fav-btn active" title="Remover dos favoritos">★</button>
      <div class="channel-logo-wrapper">
        <img class="channel-logo" src="${escapeHtml(item.logo || FALLBACK_LOGO)}" alt="${escapeHtml(item.nome)}" loading="lazy" onerror="this.src='${FALLBACK_LOGO}'">
      </div>
      <div class="channel-name" title="${escapeHtml(item.nome)}">${escapeHtml(item.nome)}</div>
      <div class="channel-category">${escapeHtml(item.categoria || 'Geral')}</div>
    `;

    card.querySelector('.channel-fav-btn').addEventListener('click', e => {
      e.stopPropagation();
      toggleFavorito(item.id);
      renderFavoritos();
      renderCanais();
    });

    card.addEventListener('click', () => {
      if (Array.isArray(item.fontes) && item.fontes.length > 0) {
        abrirPlayer(item, 0);
      } else {
        abrirFilme({ titulo: item.nome, poster: item.logo, letra: item.letra, tipo: 'filme' });
      }
    });
    dom.favoritesGrid.appendChild(card);
  });
}
