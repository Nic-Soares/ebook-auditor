# ebook-auditor

Auditor somente-leitura para bibliotecas locais usadas no KOReader. Varre EPUB, PDF, AZW3 e MOBI, extrai o que for possível, identifica lacunas e produz um catálogo CSV compatível com Excel.

O comando `scan` nunca renomeia, move, remove, converte ou corrige arquivos. Pastas _torrents, _corrompidos, .cache, arquivos ocultos e formatos não suportados são ignorados. Acrescente outras com --ignore-dir.

## Requisitos e instalação no macOS

Requer Python 3.12 ou superior. Na pasta do projeto, crie um ambiente virtual
isolado para não depender dos pacotes globais:

    python3 -m venv .venv
    source .venv/bin/activate
    python -m pip install -e .

Para executar testes e verificações de desenvolvimento, instale a opção `dev`:

    python -m pip install -e '.[dev]'

## Uso

    .venv/bin/python -m ebook_auditor scan "/caminho/para/e-Books"
    .venv/bin/python -m ebook_auditor scan "/caminho/para/e-Books" --output catalogo.csv
    .venv/bin/python -m ebook_auditor scan "/caminho/para/e-Books" --ignore-dir "_temporarios" --verbose
    .venv/bin/python -m ebook_auditor corrigir "/caminho/para/e-Books"
    .venv/bin/python -m ebook_auditor organizar "/caminho/para/e-Books" --dry-run
    .venv/bin/python -m ebook_auditor organizar "/caminho/para/e-Books"

## Organização de arquivos soltos

`organizar` move apenas os livros (.epub, .pdf, .azw3) soltos na raiz da biblioteca para pastas no padrão "Sobrenome, Nome". O autor é extraído do nome do arquivo quando aparece entre parênteses ou colchetes, ex.: "As meninas (Lygia Fagundes Telles).epub" vai para "Telles, Lygia Fagundes". Marcações de sites de download, como "(z-library.sk)", são ignoradas; com vários autores, o primeiro define a pasta; nomes já no formato "Sobrenome, Nome" são mantidos.

Subpastas existentes (inclusive _torrents), arquivos ocultos, .csv e .txt nunca são tocados. Se já houver um arquivo com o mesmo nome na pasta destino, nada é sobrescrito e o caso é listado como "NÃO MOVIDO". Livros sem autor identificável vão para "_Autor Desconhecido". Use `--dry-run` para ver o plano completo antes de mover qualquer coisa. Os comandos `scan` e `corrigir` continuam sem mover arquivos.

## Correção assistida

`corrigir` consulta Google Books e Open Library para cada obra, apresenta os resultados e compara cada metadado com o valor atual. Além dos resultados numerados, o menu sempre oferece `[m]` para digitar os metadados você mesmo, `[p]` para pesquisar com outro termo e Enter para pular o livro. Nada é alterado sem confirmação no terminal: cada campo é anunciado pelo nome antes da pergunta e pode ser aceito (`s`), recusado (`n`) ou digitado manualmente (`e`), com uma confirmação final antes de gravar.

Quando nenhuma fonte encontra a obra, o mesmo menu aparece sem resultados: `p` pesquisa com outro título, autor ou ISBN e `m` abre a entrada manual. Na entrada manual cada campo é perguntado individualmente, identificado por nome e posição (ex.: "Campo 2/6: Autores"), mostrando o valor atual; Enter mantém o que já está gravado. A descrição aceita texto colado com várias linhas; encerre com um "." sozinho na linha. A busca automática tenta primeiro o ISBN dos metadados (normalizado, na sintaxe isbn: das APIs) e, se a edição não for encontrada, repete a consulta pelo título. O Google Books funciona sem chave, mas pode limitar consultas anônimas. Para uma cota própria, informe uma chave gratuita do Google Books com `--google-api-key` ou pela variável de ambiente `EBOOK_AUDITOR_GOOGLE_API_KEY`; a chave nunca é salva no histórico.

Atualmente a gravação é suportada apenas para EPUB. Capas aprovadas são baixadas e embutidas no EPUB; o terminal mostra a URL e a origem antes da confirmação. Para PDF, MOBI e AZW3, escolhas são registradas no histórico mas não são gravadas no arquivo. Use `--history caminho.jsonl` para definir o arquivo de histórico (o padrão é `historico_correcoes.jsonl`). Cada linha registra data, arquivo, fonte, valores escolhidos e resultado, inclusive cancelamentos e erros.

Sem --output, cria catalogo_ebooks.csv na pasta atual. Sempre cria relatorio_auditoria.txt e revisao_metadados.csv ao lado do CSV. O arquivo de revisão traz somente obras com metadados incompletos, inconsistentes ou duplicados, com os valores atuais, os problemas a corrigir e as inferências da organização das pastas. Os CSVs usam UTF-8 com BOM, ; e | para listas.

## Conteúdo do catálogo

As colunas seguem a especificação: metadados internos (título, autores, série, idioma, ISBN, descrição, tags etc.), dados do arquivo (tamanho, datas, caminhos, SHA-256), inferências separadas e resultados de validação, duplicatas e erro de leitura.

As inferências usam a estrutura Autor/Série/01 - Livro.ext, mas jamais substituem metadados confirmados. A validação aponta campos ausentes, ISBN inválido, diferenças relevantes entre pasta e metadados, ausência de capa em EPUB, arquivos vazios e duplicatas.

## Limitações

EPUB é lido pelo OPF interno. PDF usa apenas os metadados do documento, sem OCR. MOBI e AZW3 recebem validação segura do contêiner; seus metadados frequentemente variam entre versões e ficam vazios quando não forem confiáveis. Isso é intencional: o auditor não inventa informação.

## Qualidade

    pytest
    ruff check .
    mypy src

O relatório mostra total, contagens por formato e status, duplicatas e caminhos que exigem revisão manual.
