<!DOCTYPE html>
<html lang="pt-BR">
<head>
  <meta charset="UTF-8" />
  <meta name="viewport" content="width=device-width, initial-scale=1.0" />
  <title>PlayTV - Canais e Filmes</title>
  <link rel="stylesheet" href="style.css" />
  <script src="https://cdn.jsdelivr.net/npm/hls.js@latest"></script>
</head>
<body>
  <header class="topbar">
    <div class="brand">
      <span class="brand-dot"></span>
      <h1>Play<span>TV</span></h1>
    </div>

    <div class="search-box">
      <input
        type="text"
        id="searchInput"
        placeholder="Buscar canais, categorias ou filmes..."
        autocomplete="off"
      />
      <button id="clearSearch" class="hidden" title="Limpar busca">✕</button>
    </div>

    <nav class="nav-tabs">
      <button class="nav-tab active" data-tab="canais">Canais</button>
      <button class="nav-tab" data-tab="filmes">Filmes &amp; Séries</button>
      <button class="nav-tab" data-tab="favoritos">
        Favoritos <span id="favsCount" class="tab-badge">0</span>
      </button>
    </nav>
  </header>

  <main class="container">
    <!-- ABA: CANAIS -->
    <section id="tabCanais" class="tab-pane active">
      <div class="section-header">
        <div id="categoriesBar" class="categories-bar"></div>
        <span id="canaisCount" class="items-count">0 canais</span>
      </div>

      <div id="historySection" class="history-section hidden">
        <h3 class="history-title">Assistidos recentemente</h3>
        <div id="historyGrid" class="history-grid"></div>
      </div>

      <div id="channelsGrid" class="channels-grid"></div>
    </section>

    <!-- ABA: FILMES -->
    <section id="tabFilmes" class="tab-pane">
      <div id="destaquesContainer"></div>
    </section>

    <!-- ABA: FAVORITOS -->
    <section id="tabFavoritos" class="tab-pane">
      <div class="section-header">
        <h2 class="pane-title">Meus Favoritos</h2>
      </div>
      <div id="favoritesGrid" class="channels-grid"></div>
    </section>
  </main>

  <!-- MODAL DO PLAYER -->
  <div id="playerModal" class="player-modal hidden" role="dialog" aria-modal="true">
    <div class="player-backdrop"></div>
    <div class="player-wrapper">
      <div class="player-header">
        <div class="player-info">
          <h2 id="playerTitle">Carregando...</h2>
          <span id="playerSourceBadge" class="source-badge">Fonte 1</span>
        </div>

        <div class="player-actions">
          <div class="dropdown">
            <button id="btnSources" class="icon-btn" title="Trocar fonte">Fontes ▾</button>
            <div id="sourcesMenu" class="dropdown-menu hidden"></div>
          </div>

          <button id="btnFavModal" class="icon-btn star-btn" title="Favoritar">★</button>
          <button id="btnPip" class="icon-btn" title="Picture-in-Picture">PiP</button>
          <button id="btnFullscreen" class="icon-btn" title="Tela cheia (F)">⛶</button>
          <button id="btnClosePlayer" class="icon-btn close-btn" title="Fechar (Esc)">✕</button>
        </div>
      </div>

      <div class="video-container">
        <video id="videoElement" controls autoplay playsinline></video>

        <div id="playerLoader" class="player-loader hidden">
          <div class="spinner"></div>
          <p id="loaderMessage">Conectando...</p>
        </div>

        <div id="playerToast" class="player-toast hidden"></div>
      </div>
    </div>
  </div>

  <script src="app.js"></script>
</body>
</html>
