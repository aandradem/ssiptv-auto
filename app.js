const state = {
  canais: [],
  destaques: [],
  favoritos: JSON.parse(localStorage.getItem('play_favs') || '[]'),
  categoriaAtiva: 'Todos',
  filtroMidia: 'todos',
  abaAtiva: 'canais',
  buscaQuery: '',
  canalAtual: null,
  fonteIndex: 0,
  hlsInstance: null
};

const dom = {
  tabCanais: document.getElementById('tabCanais'),
  tabFilmes: document.getElementById('tabFilmes'),
  tabFavoritos: document.getElementById('tabFavoritos'),
  channelsGrid: document.getElementById('channelsGrid'),
  destaquesContainer: document.getElementById('destaquesContainer'),
  favoritesGrid: document.getElementById('favoritesGrid'),
  categoriesBar: document.getElementById('categoriesBar'),
  searchInput: document.getElementById('searchInput'),
  clearSearch: document.getElementById('clearSearch'),
  canaisCount: document.getElementById('canaisCount'),
  favsCount: document.getElementById('favsCount'),
  playerModal: document.getElementById('playerModal'),
  videoElement: document.getElementById('videoElement'),
  embedFrame: document.getElementById('embedFrame'),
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

document.addEventListener('DOMContentLoaded', async () => {
  setupTabs();
  setupSearch();
  setupPlayerControls();
  await carregarDados();
});

async function fetchJsonSeguro(url) {
  const res = await fetch(url);
  if (!res.ok) throw new Error(`HTTP ${res.status} em ${url}`);
  const texto = await res.text();
  try {
    return JSON.parse(texto);
  } catch (err) {
    const limpo = texto.replace(/[\u0000-\u0008\u000B\u000C\u000E-\u001F]/g, '');
    return JSON.parse(limpo);
  }
}

async function carregarDados() {
  const [resCanais, resDest] = await Promise.allSettled([
    fetchJsonSeguro('data/canais.json'),
    fetchJsonSeguro('data/destaques.json')
  ]);

  if (resCanais.status === 'fulfilled' && Array.isArray(resCanais.value)) {
    state.canais = resCanais.value;
    renderCategories();
    renderCanais();
  } else {
    console.error('Erro em data/canais.json:', resCanais.reason);
    dom.channelsGrid.innerHTML = `<p class="empty-state">Erro ao carregar data/canais.json. Verifique o Console.</p>`;
  }

  if (resDest.status === 'fulfilled' && Array.isArray(resDest.value)) {
    state.destaques = resDest.value;
    renderFilmes();
  } else {
    console.error('Erro em data/destaques.json:', resDest.reason);
    dom.destaquesContainer.innerHTML = `<p class="empty-state">Erro ao carregar data/destaques.json. Verifique o Console.</p>`;
  }

  renderFavoritos();
}

function setupTabs() {
  document.querySelectorAll('.nav-tab').forEach(tab => {
    tab.addEventListener('click', () => {
      document.querySelectorAll('.nav-tab').forEach(t => t.classList.remove('active'));
      tab.classList.add('active');
      const target = tab.dataset.tab;
      state.abaAtiva = target;

      document.querySelectorAll('.tab-pane').forEach(p => p.classList.remove('active'));
      if (target === 'canais') dom.tabCanais.classList.add('active');
      if (target === 'filmes') {
        dom.tabFilmes.classList.add('active');
        renderFilmes();
      }
      if (target === 'favoritos') {
        dom.tabFavoritos.classList.add('active');
        renderFavoritos();
      }
    });
  });
}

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

function renderCanais() {
  let filtrados = state.canais;

  if (state.categoriaAtiva !== 'Todos') {
    filtrados = filtrados.filter(c => c.categoria === state.categoriaAtiva);
  }

  if (state.buscaQuery) {
    const q = state.buscaQuery.toLowerCase();
    filtrados = filtrados.filter(
      c => c.nome.toLowerCase().includes(q) || (c.categoria && c.categoria.toLowerCase().includes(q))
    );
  }

  dom.canaisCount.textContent = `${filtrados.length} canais`;
  dom.channelsGrid.innerHTML = '';

  if (filtrados.length === 0) {
    dom.channelsGrid.innerHTML = `<p class="empty-state">Nenhum canal encontrado.</p>`;
    return;
  }

  filtrados.forEach(c => {
    const favId = `canal_${c.id}`;
    const isFav = state.favoritos.includes(favId) || state.favoritos.includes(c.id);
    const card = document.createElement('div');
    card.className = 'channel-card';
    card.innerHTML = `
      <button class="channel-fav-btn ${isFav ? 'active' : ''}" title="Favoritar">★</button>
      <div class="channel-logo-wrapper">
        <img class="channel-logo" src="${c.logo}" alt="${c.nome}" loading="lazy" onerror="this.src='https://cdn-icons-png.flaticon.com/512/3075/3075908.png'">
      </div>
      <div class="channel-name" title="${c.nome}">${c.nome}</div>
      <div class="channel-category">${c.categoria || 'Geral'}</div>
    `;

    card.querySelector('.channel-fav-btn').addEventListener('click', e => {
      e.stopPropagation();
      toggleFavorito(favId);
      renderCanais();
      renderFavoritos();
    });

    card.addEventListener('click', () => abrirPlayer({ ...c, id: favId, isCanal: true }, 0));
    dom.channelsGrid.appendChild(card);
  });
}

function renderFiltroMidia() {
  if (!dom.tabFilmes) return;

  let bar = document.getElementById('mediaFilterBar');
  if (!bar) {
    bar = document.createElement('div');
    bar.id = 'mediaFilterBar';
    bar.className = 'media-filter-bar';
    dom.tabFilmes.insertBefore(bar, dom.destaquesContainer);
  }

  const opcoes = [
    { valor: 'todos', rotulo: 'Todos' },
    { valor: 'filme', rotulo: 'Filmes' },
    { valor: 'serie', rotulo: 'Séries' }
  ];

  bar.innerHTML = '';
  opcoes.forEach(op => {
    const btn = document.createElement('button');
    btn.type = 'button';
    btn.className = `category-pill ${state.filtroMidia === op.valor ? 'active' : ''}`;
    btn.textContent = op.rotulo;
    btn.addEventListener('click', () => {
      state.filtroMidia = op.valor;
      renderFilmes();
    });
    bar.appendChild(btn);
  });
}

function renderFilmes() {
  renderFiltroMidia();
  dom.destaquesContainer.innerHTML = '';

  if (!state.destaques || state.destaques.length === 0) {
    dom.destaquesContainer.innerHTML = `<p class="empty-state">Carregando catálogo...</p>`;
    return;
  }

  const q = state.buscaQuery ? state.buscaQuery.toLowerCase() : '';
  let totalExibidos = 0;

  state.destaques.forEach((secao, secaoIdx) => {
    const itensOriginais = Array.isArray(secao.itens) ? secao.itens : [];
    const itensFiltrados = itensOriginais.filter(item => {
      const tipoItem = (item.tipo || 'filme').toLowerCase();
      const bateTipo =
        state.filtroMidia === 'todos' ||
        (state.filtroMidia === 'filme' && (tipoItem === 'filme' || tipoItem === 'movie')) ||
        (state.filtroMidia === 'serie' && (tipoItem === 'serie' || tipoItem === 'series' || tipoItem === 'tv'));
      const bateBusca = !q || (item.titulo || '').toLowerCase().includes(q);
      return bateTipo && bateBusca;
    });

    if (itensFiltrados.length === 0) return;
    totalExibidos += itensFiltrados.length;

    const row = document.createElement('div');
    row.className = 'movie-row';
    row.innerHTML = `
      <h2 class="movie-row-title">${secao.nome}</h2>
      <div class="movie-carousel">
        ${itensFiltrados
          .map(item => {
            const origIdx = itensOriginais.indexOf(item);
            return `
              <div class="movie-card" data-secao="${secaoIdx}" data-item="${origIdx}">
                <div class="movie-poster-box">
                  <img class="movie-poster" src="${item.poster}" alt="${item.titulo}" loading="lazy" onerror="this.src='https://images.unsplash.com/photo-1489599849927-2ee91cede3ba'">
                  ${item.ano ? `<span class="movie-year-badge">${item.ano}</span>` : ''}
                </div>
                <div class="movie-card-title" title="${item.titulo}">${item.titulo}</div>
              </div>
            `;
          })
          .join('')}
      </div>
    `;

    row.querySelectorAll('.movie-card').forEach(card => {
      card.addEventListener('click', () => {
        const sIdx = Number(card.dataset.secao);
        const iIdx = Number(card.dataset.item);
        const item = state.destaques[sIdx]?.itens?.[iIdx];
        if (item) abrirFilme(item);
      });
    });

    dom.destaquesContainer.appendChild(row);
  });

  if (totalExibidos === 0) {
    const msg = q
      ? `Nenhum título encontrado para "${state.buscaQuery}".`
      : 'Nenhum título disponível neste filtro.';
    dom.destaquesContainer.innerHTML = `<p class="empty-state">${msg}</p>`;
  }
}

function isHlsUrl(url = '') {
  return /\.m3u8(\?.*)?$/i.test(url) || url.includes('m3u8');
}

function isDirectVideoUrl(url = '') {
  return isHlsUrl(url) || /\.(mp4|webm|ogg|m4v)(\?.*)?$/i.test(url);
}

function isMixedContent(url = '') {
  return window.location.protocol === 'https:' && /^http:\/\//i.test(url);
}

function abrirPlayer(item, fonteIndex = 0) {
  state.canalAtual = item;
  state.fonteIndex = fonteIndex;
  dom.playerTitle.textContent = item.nome;
  dom.playerModal.classList.remove('hidden');

  atualizarMenuFontes();
  atualizarBotaoFavModal();
  iniciarReproducao();
}

function iniciarReproducao() {
  const item = state.canalAtual;
  const fontes = item?.fontes || [];

  if (fontes.length === 0) {
    mostrarToast('⚠️ Nenhuma fonte cadastrada para este título.');
    dom.playerLoader.classList.add('hidden');
    return;
  }

  if (state.fonteIndex >= fontes.length) state.fonteIndex = 0;

  const fonte = fontes[state.fonteIndex];
  const url = fonte.url;
  const rotuloFonte = fonte.nome || `Fonte ${state.fonteIndex + 1}`;
  dom.playerSourceBadge.textContent = `${rotuloFonte} ${state.fonteIndex === 0 ? '(Principal)' : '(Reserva)'}`;

  if (isMixedContent(url)) {
    dom.playerLoader.classList.add('hidden');
    mostrarToast('🔒 Link HTTP bloqueado em página HTTPS.');
    return;
  }

  dom.playerLoader.classList.remove('hidden');
  dom.loaderMessage.textContent = `Conectando à ${rotuloFonte}...`;

  if (state.hlsInstance) {
    state.hlsInstance.destroy();
    state.hlsInstance = null;
  }

  const video = dom.videoElement;
  const iframe = dom.embedFrame;
  video.onloadeddata = null;
  video.onerror = null;

  const usarEmbed = fonte.tipo === 'embed' || (!isDirectVideoUrl(url) && !item.isCanal);

  if (usarEmbed && iframe) {
    video.pause();
    video.removeAttribute('src');
    video.classList.add('hidden');
    iframe.classList.remove('hidden');
    iframe.src = url;
    iframe.onload = () => dom.playerLoader.classList.add('hidden');
    setTimeout(() => dom.playerLoader.classList.add('hidden'), 1500);
    return;
  }

  if (iframe) {
    iframe.src = '';
    iframe.classList.add('hidden');
  }
  video.classList.remove('hidden');

  const usarHls = isHlsUrl(url);

  if (usarHls && video.canPlayType('application/vnd.apple.mpegurl')) {
    video.src = url;
    video.onloadeddata = () => dom.playerLoader.classList.add('hidden');
    video.onerror = () => tentarProximaFonte('Falha na reprodução nativa');
    video.play().catch(() => {});
  } else if (usarHls && typeof Hls !== 'undefined' && Hls.isSupported()) {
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
      video.play().catch(() => {});
    });

    hls.on(Hls.Events.ERROR, (_event, data) => {
      if (!data.fatal) return;
      if (data.type === Hls.ErrorTypes.MEDIA_ERROR) {
        hls.recoverMediaError();
      } else {
        tentarProximaFonte('Fonte instável ou erro na transmissão');
      }
    });
  } else {
    video.src = url;
    video.onloadeddata = () => dom.playerLoader.classList.add('hidden');
    video.onerror = () => tentarProximaFonte('Falha ao carregar vídeo');
    video.play().catch(() => {});
  }
}

function tentarProximaFonte(motivo) {
  const fontes = state.canalAtual?.fontes || [];
  if (fontes.length <= 1) {
    mostrarToast('⚠️ O sinal está fora do ar no momento.');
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
  setTimeout(() => {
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
      state.fonteIndex = idx;
      dom.sourcesMenu.classList.add('hidden');
      iniciarReproducao();
    });
    dom.sourcesMenu.appendChild(btn);
  });
}

let toastTimer = null;
function mostrarToast(msg) {
  clearTimeout(toastTimer);
  dom.playerToast.textContent = msg;
  dom.playerToast.classList.remove('hidden');
  toastTimer = setTimeout(() => dom.playerToast.classList.add('hidden'), 4000);
}

function setupPlayerControls() {
  dom.btnClosePlayer.addEventListener('click', fecharPlayer);

  dom.btnSources.addEventListener('click', e => {
    e.stopPropagation();
    dom.sourcesMenu.classList.toggle('hidden');
  });

  document.addEventListener('click', () => dom.sourcesMenu.classList.add('hidden'));

  dom.btnPip.addEventListener('click', async () => {
    try {
      if (document.pictureInPictureElement) {
        await document.exitPictureInPicture();
      } else if (dom.videoElement.requestPictureInPicture) {
        await dom.videoElement.requestPictureInPicture();
      }
    } catch (_) {}
  });

  dom.btnFullscreen.addEventListener('click', () => {
    if (!document.fullscreenElement) {
      dom.playerModal.requestFullscreen().catch(() => {});
    } else {
      document.exitFullscreen().catch(() => {});
    }
  });

  dom.btnFavModal.addEventListener('click', () => {
    if (!state.canalAtual) return;
    toggleFavorito(state.canalAtual.id);
    atualizarBotaoFavModal();
    renderCanais();
    renderFavoritos();
  });
}

function fecharPlayer() {
  dom.playerModal.classList.add('hidden');
  if (state.hlsInstance) {
    state.hlsInstance.destroy();
    state.hlsInstance = null;
  }
  dom.videoElement.pause();
  dom.videoElement.removeAttribute('src');
  if (dom.embedFrame) {
    dom.embedFrame.src = '';
    dom.embedFrame.classList.add('hidden');
  }
}

function setupSearch() {
  dom.searchInput.addEventListener('input', e => {
    state.buscaQuery = e.target.value.trim();
    dom.clearSearch.classList.toggle('hidden', !state.buscaQuery);
    renderCanais();
    renderFilmes();
  });

  dom.clearSearch.addEventListener('click', () => {
    dom.searchInput.value = '';
    state.buscaQuery = '';
    dom.clearSearch.classList.add('hidden');
    renderCanais();
    renderFilmes();
  });
}

function toggleFavorito(id) {
  const idx = state.favoritos.indexOf(id);
  if (idx >= 0) state.favoritos.splice(idx, 1);
  else state.favoritos.push(id);
  localStorage.setItem('play_favs', JSON.stringify(state.favoritos));
}

function atualizarBotaoFavModal() {
  const isFav = state.canalAtual && state.favoritos.includes(state.canalAtual.id);
  dom.btnFavModal.style.color = isFav ? '#ffd700' : '#ffffff';
}

function renderFavoritos() {
  const canaisFav = state.canais
    .filter(c => state.favoritos.includes(`canal_${c.id}`) || state.favoritos.includes(c.id))
    .map(c => ({ ...c, id: `canal_${c.id}`, isCanal: true }));

  const filmesFav = [];
  const vistos = new Set();
  (state.destaques || []).forEach(secao => {
    (secao.itens || []).forEach(item => {
      const fid = `filme_${item.tmdbId || item.id || item.titulo}`;
      if (state.favoritos.includes(fid) && !vistos.has(fid)) {
        vistos.add(fid);
        filmesFav.push({
          id: fid,
          nome: item.titulo,
          categoria: item.categoria || 'Filmes',
          logo: item.poster || 'https://images.unsplash.com/photo-1489599849927-2ee91cede3ba',
          rawFilme: item
        });
      }
    });
  });

  const todosFavs = [...canaisFav, ...filmesFav];
  dom.favsCount.textContent = `${todosFavs.length} itens`;
  dom.favoritesGrid.innerHTML = '';

  if (todosFavs.length === 0) {
    dom.favoritesGrid.innerHTML = `<p class="empty-state">Nenhum favorito salvo ainda. Clique na estrela (★) para favoritar!</p>`;
    return;
  }

  todosFavs.forEach(item => {
    const card = document.createElement('div');
    card.className = 'channel-card';
    card.innerHTML = `
      <button class="channel-fav-btn active" title="Remover dos favoritos">★</button>
      <div class="channel-logo-wrapper">
        <img class="channel-logo" src="${item.logo}" alt="${item.nome}" loading="lazy" onerror="this.src='https://cdn-icons-png.flaticon.com/512/3075/3075908.png'">
      </div>
      <div class="channel-name" title="${item.nome}">${item.nome}</div>
      <div class="channel-category">${item.categoria || 'Geral'}</div>
    `;

    card.querySelector('.channel-fav-btn').addEventListener('click', e => {
      e.stopPropagation();
      toggleFavorito(item.id);
      renderFavoritos();
      renderCanais();
    });

    card.addEventListener('click', () => (item.rawFilme ? abrirFilme(item.rawFilme) : abrirPlayer(item, 0)));
    dom.favoritesGrid.appendChild(card);
  });
}

async function resolverFontesFilme(item) {
  if (Array.isArray(item.fontes) && item.fontes.length > 0) return item.fontes;
  if (typeof item.fontes === 'string' && item.fontes.trim()) {
    return [{ nome: 'Principal', url: item.fontes.trim(), tipo: 'video' }];
  }
  if (item.url) {
    return [{ nome: 'Principal', url: item.url, tipo: isDirectVideoUrl(item.url) ? 'video' : 'embed' }];
  }
  return [];
}

async function abrirFilme(item) {
  const titulo = typeof item === 'string' ? item : item.titulo;
  const fontes = typeof item === 'string' ? [] : await resolverFontesFilme(item);

  abrirPlayer({
    id: `filme_${item?.tmdbId || item?.id || titulo}`,
    nome: titulo,
    categoria: item?.categoria || 'Filmes',
    logo: item?.poster || 'https://images.unsplash.com/photo-1489599849927-2ee91cede3ba',
    fontes
  }, 0);
}
