# Church City Kids – P-U02 / I-U02

**Pacote técnico de teste.** Não é ainda o instalador EXE para distribuição aos voluntários, nem uma instalação de produção homologada. O assistente gráfico, serviço/tarefa automática, ACLs, TLS/LAN, atualização e desinstalação virão nas unidades seguintes.

## Princípios

- O frontend compilado é servido na mesma origem que a API. O Vite continua sendo usado normalmente durante o desenvolvimento; não é necessário no computador de destino.
- O novo módulo `church_city_kids.production` exige um diretório de dados absoluto, fora do programa. O banco e a chave JWT nunca integram o pacote.
- `prepare` cria apenas um banco novo, migrado até o head em arquivo temporário antes de publicar. Se o banco já existe, verifica a revisão e a chave sem alterar dados. Se a revisão for diferente, interrompe a operação. Não atualize bancos existentes manualmente por este caminho.
- `bootstrap-admin` cria o primeiro administrador utilizando a função existente, com senha solicitada de forma interativa. Não substitui administrador ou senha existente. Não há senha padrão.
- `check` valida o frontend, a revisão, a chave e a existência de administrador ativo. `serve` repete essas verificações antes de iniciar Uvicorn, com um worker, apenas em 127.0.0.1. Não há reload, acesso LAN ou firewall aberto.
- O launcher do pacote de teste usa **somente demonstração** em `%LocalAppData%\ChurchCityKids\Demo`. A pasta oficial de produção, `%ProgramData%\ChurchCityKids`, não é modificada por ele. Se faltar o banco mas houver uma chave ou backups, pare e avalie a recuperação.
- O pacote contém as dependências Python com os metadados/licenças dos wheels, avisos dos pacotes npm de execução, licença do Python e GPLv3 do projeto. O build gera também o arquivo de código-fonte correspondente ao commit. Revisar notices e condições de redistribuição antes da versão pública.

## Testar o modo de produção no Mac (dados fictícios isolados)

A partir da raiz do repositório, depois de executar `npm run build` em frontend.

```bash
TEST_DATA="$(mktemp -d "${TMPDIR:-/tmp}/church-city-pu02.XXXXXX")"
echo "Diretório isolado: $TEST_DATA"
export PYTHONPATH="$PWD/backend/src"

backend/.venv/bin/python -m church_city_kids.production prepare --data-dir "$TEST_DATA"
backend/.venv/bin/python -m church_city_kids.production bootstrap-admin --data-dir "$TEST_DATA"
backend/.venv/bin/python -m church_city_kids.production check --data-dir "$TEST_DATA" --frontend-dir "$PWD/frontend/dist"
backend/.venv/bin/python -m church_city_kids.production serve --data-dir "$TEST_DATA" --frontend-dir "$PWD/frontend/dist" --port 8765
```

Abra http://127.0.0.1:8765/ e entre com as credenciais criadas exclusivamente para este teste. A porta alternativa mantém o servidor de desenvolvimento separado. Para parar, Ctrl+C nessa janela. O teste não usa o banco normal do Mac; não copie dados reais para o diretório descartável. Se um comando falhar, não prossiga com os seguintes até identificar a causa.

## Gerar o pacote Windows

O caminho recomendado é o workflow manual **Build Windows test package** no GitHub Actions. Ele utiliza runner Windows x64, CPython 3.14.11, Node 24.24.0 e uv 0.13.15. O ZIP embutível é verificado pelo SHA-256 publicado em python.org. O uv do build também é fixado por hash na instalação do runner. O backend utiliza o `uv.lock`, requer hashes e wheels binários; o frontend usa `npm ci`.

O workflow só é acionado manualmente. Não cria release, não implanta e não utiliza dados do ministério. O artefato é disponibilizado unicamente após smoke test.

No Windows de desenvolvimento (alternativa ao runner), com Git e as versões exatas de Python/Node:
```powershell
python -m pip install --require-hashes --only-binary=:all: -r deployment/build-tool-requirements.txt
python deployment/build_windows.py
```

O build exige alterações rastreadas já commitadas e extrai o código com `git archive HEAD`, excluindo arquivos locais não versionados. Não sobrescreve um resultado existente. Constrói em pasta temporária e grava em `deployment/dist/<commit>/`:

- `ChurchCityKids-Windows-x64.zip` – arquivos prontos para a próxima etapa do instalador.
- `ChurchCityKids-source.zip` – fonte correspondente ao commit.
- `build.json` – manifesto de versões, commit e hashes de entradas.
- `SHA256SUMS.txt` – hashes dos artefatos.

O smoke test restringe PATH, lança o Python privado, importa extensões nativas, usa uma base descartável com espaço e acento no caminho e testa migração, primeiro administrador, frontend/API, login, foto fictícia, entrada/saída, reinício e histórico. Não é um teste de VM sem runtimes instalados: o runner pode possuir componentes Visual C++ pré-instalados. Validar os pré-requisitos redistribuíveis e a instalação totalmente offline em Windows limpo antes de liberar publicamente.

## Teste manual do ZIP no Windows (opcional antes do EXE)

Extraia o pacote em uma pasta de teste (não em uma instalação existente). Em PowerShell, a partir da pasta extraída:

```powershell
.\tools\local.cmd prepare
.\tools\local.cmd bootstrap-admin
.\tools\local.cmd check
.\tools\local.cmd serve
```

Abra http://127.0.0.1:8000/; Ctrl+C para parar. Se o servidor não iniciar, não encerre outro processo para liberar a porta. O launcher é uma ferramenta técnica temporária, não a experiência final para voluntários. Não precisa de Python, Node ou internet no destino. **Validação em Windows físico e offline ainda é obrigatória.** O Swagger pode depender de CDN; isso não é necessário para o funcionamento da interface de recepção.

## Referências

- Python: https://www.python.org/downloads/release/python-31411/
- Distribuição embutível: https://docs.python.org/3.14/using/windows.html#the-embeddable-package
- uv: https://docs.astral.sh/uv/concepts/projects/export/
