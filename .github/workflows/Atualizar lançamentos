name: Atualizar Lançamentos (M3U)

on:
  schedule:
    # Executa todo dia às 06:00 (horário de Brasília / 09:00 UTC)
    - cron: "0 9 * * *"
  workflow_dispatch:
    inputs:
      fonte_url:
        description: "URL opcional de nova lista M3U para atualizar lançamentos.m3u"
        required: false
        type: string

permissions:
  contents: write

concurrency:
  group: atualizar-lancamentos-m3u
  cancel-in-progress: false

jobs:
  atualizar:
    runs-on: ubuntu-latest
    timeout-minutes: 10

    steps:
      - name: Clonar repositório
        uses: actions/checkout@v4
        with:
          ref: main
          fetch-depth: 0

      - name: Configurar Python
        uses: actions/setup-python@v5
        with:
          python-version: "3.11"

      - name: Executar atualização e validação de lançamentos.m3u
        env:
          FONTE_URL: ${{ github.event.inputs.fonte_url || secrets.M3U_LANCAMENTOS_URL }}
        run: |
          python scripts/atualizar_lancamentos.py

      - name: Verificar mudanças e fazer commit seguro
        run: |
          ARQUIVO="lançamentos.m3u"

          if [ ! -s "$ARQUIVO" ]; then
            echo "Erro: $ARQUIVO está vazio ou não foi gerado."
            exit 1
          fi

          # Garante que o arquivo começa com cabeçalho M3U válido
          if ! head -n 1 "$ARQUIVO" | grep -q "^#EXTM3U"; then
            echo "Erro: $ARQUIVO não inicia com #EXTM3U."
            exit 1
          fi

          # Verifica se houve alteração real em relação ao último commit
          if git diff --quiet -- "$ARQUIVO" && [ -z "$(git ls-files --others --exclude-standard -- "$ARQUIVO")" ]; then
            echo "Nenhuma mudança detectada em $ARQUIVO. Encerrando sem commit."
            exit 0
          fi

          git config user.name "github-actions[bot]"
          git config user.email "41898282+github-actions[bot]@users.noreply.github.com"

          git add -- "$ARQUIVO"
          git commit -m "chore(m3u): atualizar lançamentos.m3u automaticamente"

          # Sincroniza com a main antes do push caso outro workflow tenha comitado
          git pull --rebase origin main
          git push origin main
