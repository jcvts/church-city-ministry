# Instalador Windows — prévia 0.1.0 (P-U03 / I-U03)

Destinado a homologação em Windows 11 Intel/AMD x64. Não é uma versão final
nem um instalador assinado. Use somente dados fictícios nesta fase.

## Gerar

No GitHub Actions, selecionar **Build Windows installer** e executar em main.
O workflow reutiliza o build e o smoke do pacote privado, compila o instalador
com Inno Setup 7.1.1 e testa o EXE em um runner Windows descartável. O compilador
é baixado apenas na máquina de build e validado com SHA-256 fixado. A lista de
verificação do artefato inclui o EXE, a distribuição ZIP, código-fonte e metadados.
Não é necessário instalar Python, Node, Git nem Inno Setup no computador de destino.

## Instalar em um computador limpo

1. Descompactar o artefato e conferir o SHA-256 publicado. Executar
   ChurchCityKids-Setup-0.1.0.exe como administrador Windows.
2. Aceitar os termos, manter a opção de iniciar com o Windows e, opcionalmente,
   criar atalho na Área de Trabalho.
3. O instalador prepara a pasta de dados e executa as migrações de uma base nova.
   Se não existir administrador, informar usuário, senha de pelo menos 12
   caracteres e confirmação. Não existe senha padrão. A senha segue por stdin
   ao bootstrap da aplicação; não é passada como argumento nem registrada no log.
4. Após o servidor ficar pronto, abrir a interface e entrar com as credenciais.
   O servidor fica em 127.0.0.1:8000; não é aberto no firewall.
5. Se não for possível inicializar, o instalador mostra erro e não abre o
   navegador. Nenhum banco existente é apagado. Em caso de instalação incompleta,
   preservar os dados e solicitar suporte antes de repetir.

Arquivos em %ProgramFiles%\ChurchCityKids. Banco, chave JWT e logs em
%ProgramData%\ChurchCityKids. A tarefa **ChurchCityKids-Server** usa LocalService,
com reinício em falha, apenas uma instância e início no boot quando selecionado.
O atalho solicita início da tarefa e abre o navegador somente após /health.
As ACLs limitam os dados a Administradores, SYSTEM e LocalService. A política de
execução PowerShell é definida apenas para o processo que executa o script local;
nenhuma política de máquina é alterada.

## Desinstalar e limitações

O desinstalador desabilita e para a tarefa de forma controlada antes de remover
os binários. Não remove a pasta de dados, banco, fotografias, histórico, chave
JWT ou backups. Se o servidor não parar, aborta a desinstalação sem forçar o
encerramento. Uma nova instalação não substitui uma anterior no mesmo diretório.
Base existente de outra revisão é recusada, sem atualização automática.

O assistente EXE nesta etapa é para instalação local por máquina. O modo
demonstração do ZIP continua independente, com dados em
%LocalAppData%\ChurchCityKids\Demo; configuração guiada desse modo e dados
fictícios pertencem a I-U05. A escolha de modo no mesmo assistente ainda não
está implementada. Atualização controlada/restauração pertencem a I-U04/P-U05;
acesso de outros computadores, HTTPS e firewall pertencem a P-U04.

O teste do runner usa credenciais aleatórias sintéticas por stdin, verifica
preservação do administrador, tarefa, login e desinstalação. Ainda é necessário
testar interação com o diálogo de senha, usuário Windows comum, reinício do
computador, reinício após falha e instalação em Windows limpo sem ambiente de
desenvolvimento. Não desativar o SmartScreen ou outras proteções para instalar;
a distribuição ampla depende da homologação e decisão sobre assinatura.
