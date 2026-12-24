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
   Por padrão, o servidor fica em 127.0.0.1:8000; não é aberto no firewall.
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
encerramento. Uma instalação existente é atualizada pelo procedimento controlado abaixo;
uma instalação incompleta é recusada, preservando os dados.

O assistente EXE nesta etapa é para instalação local por máquina. O modo
demonstração do ZIP continua independente, com dados em
%LocalAppData%\ChurchCityKids\Demo; configuração guiada desse modo e dados
fictícios pertencem a I-U05. A escolha de modo no mesmo assistente ainda não
está implementada. A atualização controlada (I-U04/P-U05B), o acesso de outros computadores,
HTTPS, firewall e backups são apresentados abaixo.

O teste do runner usa credenciais aleatórias sintéticas por stdin, verifica
preservação do administrador, tarefa, login e desinstalação. Ainda é necessário
testar interação com o diálogo de senha, usuário Windows comum, reinício do
computador, reinício após falha e instalação em Windows limpo sem ambiente de
desenvolvimento. Não desativar o SmartScreen ou outras proteções para instalar;
a distribuição ampla depende da homologação e decisão sobre assinatura.

## Acesso opcional pela rede privada (P-U04)

O modo padrão continua sendo **somente neste computador**, em
`http://127.0.0.1:8000/`. Nenhum dispositivo externo recebe acesso por HTTP.

1. Conecte o computador central a uma rede confiável da igreja, configurada
   como **Privada** no Windows. Não use redes públicas/de convidados.
2. Na última tela do instalador, marque a opção de configurar rede, ou use
   **Church City Kids > Configurar rede** no menu Iniciar. Autorize o UAC.
3. Confirme o endereço e a sub-rede apresentados. O servidor reinicia e passa
   a usar somente HTTPS na porta TCP 8443, vinculada ao IPv4 selecionado.
   O firewall deve estar ativo; não há alteração de perfil nem abertura pública.
4. Guarde o endereço exibido e o certificado público da instalação
   (`ChurchCityKids-CA.cer`, na pasta que será aberta). Confira a impressão
   SHA-256 em um canal confiável. Apenas o administrador deve instalar esse
   certificado raiz em dispositivos autorizados. No Windows, instale-o no
   repositório Autoridades de Certificação Raiz Confiáveis; no iOS/Android,
   siga os passos de confiança de certificados da versão do sistema.
   Não ignore erros de certificado. Nunca distribua arquivos de
   `ProgramData\ChurchCityKids\tls` (chaves privadas).
5. Abra o mesmo endereço HTTPS em cada dispositivo da rede. Todos usam
   o banco central e suas contas normais. Reserve o IPv4 no DHCP do roteador.
   Não encaminhe portas no roteador nem publique o endereço na internet.
6. Para desativar o acesso, use o mesmo atalho e escolha Não. O endereço
   local volta a funcionar. Alterações de modo devem ocorrer fora do culto.

O certificado de servidor é válido por 365 dias e é renovado ao
reconfigurar quando faltarem até sete dias, ou quando IP/rede/adaptador mudar.
Nessa situação há uma nova raiz: valide o novo certificado e substitua a
confiança anterior nos dispositivos. Remova manualmente os certificados
raiz antigos ao desativar ou desinstalar, se não forem mais usados.
A raiz privada usada para assinar não é gravada no disco. A configuração
e o certificado público ficam na pasta do aplicativo; as chaves ficam na
pasta de dados protegida. A desinstalação preserva os dados.
A seleção de rede não depende de internet, DNS externo ou serviços em nuvem.
O cenário de conexão de um segundo dispositivo físico deve ser validado
antes de utilizar o modo de rede com crianças ou dados reais.

## Backup e restauração (P-U05A)

Use **Church City Kids > Backup e restauracao** no menu
Iniciar do computador central. A ferramenta exige autorização de administrador
do Windows; não há endpoint de backup acessível pela rede.

- **Criar backup local agora:** cria uma cópia consistente do SQLite, sem
  interromper o atendimento. Inclui usuários, famílias, fotos, presenças,
  configurações do ministério e demais dados do banco. O backup automático
  existente continua verificando a idade das cópias a cada minuto, com meta de
  cinco minutos e retenção de até 1000 cópias válidas. Cópias manuais e de
  segurança são mantidas separadamente, sem expiração automática. Monitore o
  espaço em disco.
- **Exportar backup criptografado:** escolha um arquivo novo com extensão
  .cckb, inclusive em pendrive. Use uma senha própria, forte, com 12 a 256
  caracteres, e guarde-a em lugar seguro separado da cópia. A autenticação
  criptográfica detecta senha incorreta e alterações no arquivo. Não há
  mecanismo de recuperação de senha. O limite de exportação é 8 GiB.
  O arquivo não inclui chaves JWT, TLS, logs ou configuração de rede do host.
  Mantenha também uma cópia em dispositivo físico separado e protegido.
- **Restaurar backup:** fora do culto, selecione uma cópia local .db na pasta
  de backups protegida ou uma cópia externa .cckb. Informe a senha quando
  solicitada e confirme expressamente a substituição. A ferramenta valida o
  arquivo, a revisão do banco e a existência de um administrador ativo antes
  de parar o serviço. Cria uma cópia de segurança do banco atual, substitui a
  base e reinicia o servidor. Os dados mais recentes serão substituídos pelos
  dados da cópia; as credenciais válidas serão as da época do backup.
  Todas as sessões de login anteriores são invalidadas. A rede e os
  certificados locais não são alterados. Uma revisão de esquema diferente é
  recusada; não há migração automática de backups nesta etapa.
- Se a inicialização após a troca falhar, a ferramenta tenta recuperar a
  cópia de segurança anterior. Se a recuperação não for possível, mantém o
  servidor parado e solicita suporte. Em caso de interrupção elétrica
  durante a operação, preserve os arquivos de segurança e não tente
  reiniciar antes de revisar o estado da instalação.

As cópias locais não são criptografadas pelo aplicativo, mas ficam na pasta
NTFS protegida de dados. Proteja fisicamente o computador e utilize a
criptografia de disco do Windows quando disponível. Não envie backups com
dados reais por mensagens ou e-mail. A ferramenta não sobrescreve exportações
existentes. A homologação do diálogo gráfico, da restauração e de um backup
em pendrive de um computador físico Windows ainda é necessária; use dados
fictícios até concluí-la.

## Atualização controlada (P-U05B / I-U04)

Use o novo instalador EXE (a partir de 0.1.1) no computador central, fora do
horário de atendimento. Não desinstale a versão anterior antes de atualizar.
Feche as páginas do aplicativo em todos os dispositivos, avise os voluntários
e faça também uma exportação criptografada para um dispositivo separado.

- O instalador reconhece a pasta padrão existente, confirma a operação e
  prepara o novo runtime separadamente. Não instala Python globalmente,
  não solicita nova senha e não redefine o administrador.
- O servidor é pausado de forma controlada. A cópia consistente do banco é
  preservada em `ProgramData\ChurchCityKids\backups\upgrade\<id>\previous.db`.
  As migrações são executadas em uma segunda cópia, nunca sobre o banco ativo.
- A troca ocorre só após validação do banco e dos arquivos. As pastas de
  código são substituídas integralmente (sem DLLs/arquivos antigos misturados).
  Usuários, senhas, histórico, fotos, pagers, chave JWT, configuração de rede,
  certificados e opções da tarefa de inicialização são preservados. A versão
  anterior dos binários fica em `Program Files\ChurchCityKids-upgrade\previous`.
  Backups de atualização permanecem protegidos e não são podados automaticamente.
- Enquanto a nova versão é testada, as requisições de usuários recebem
  indisponibilidade temporária. Se uma falha ocorrer, o instalador tenta
  restaurar os binários e a cópia de segurança, reiniciar a versão anterior
  e verificar sua saúde. Um registro persistente permite repetir a recuperação
  se o processo for interrompido.
- Se a atualização for interrompida, **não desinstale nem apague arquivos**.
  Execute novamente o instalador: primeiro ele recupera a versão anterior,
  depois informa que deve ser executado outra vez para atualizar. Se a
  recuperação não concluir, mantenha o servidor parado e solicite suporte.
  Consulte `ProgramData\ChurchCityKids\logs\upgrade.log`. Não envie
  bancos de dados ou logs com dados de crianças a terceiros.
- Versões anteriores não devem ser instaladas sobre versões novas. Para cada
  novo pacote de atualização, incremente `RELEASE_VERSION` em
  `deployment/build_windows.py`. O instalador recusa versões inferiores e
  versões iguais de commits diferentes; uma revisão sem incremento não é
  uma atualização válida. O instalador antigo (0.1.0) continua recusando
  sobreposição.
- O desinstalador atualizado remove os binários, a tarefa, os atalhos e a
  configuração de rede da máquina, mas preserva o banco, as chaves privadas,
  os backups (inclusive os de atualização) e os logs em ProgramData.
  Não desinstala enquanto houver uma atualização pendente.

O teste automatizado de Windows simula uma identidade de versão anterior
sobre um runtime instalado, verifica rollback após falha de inicialização e
volta a executar o EXE para atualizar. Testes separados exercitam migração
para revisão nova e interrupções em diferentes fases. A homologação em
Windows físico, inclusive atualização de uma instalação real 0.1.0,
reinicialização/interrupção e acesso por outro dispositivo, ainda é necessária.
Não confunda rollback automático de atualização malsucedida com um downgrade
manual após novos atendimentos: esse downgrade não está habilitado.

## Demonstração local (0.1.3)

O mesmo instalador pergunta se deseja instalar **Produção** (padrão) ou
**Demonstração**. Em automação, use `/MODE=production` ou `/MODE=demo`.
As duas instalações podem coexistir:

| | Produção | Demonstração |
|---|---|---|
| Aplicativo | Program Files\ChurchCityKids | Program Files\ChurchCityKidsDemo |
| Dados | ProgramData\ChurchCityKids | LocalAppData\ChurchCityKids\Demo |
| Endereço local | http://127.0.0.1:8000 | http://127.0.0.1:8765 |
| Inicialização | Tarefa Windows conforme configuração | Somente ao abrir o atalho |
| Rede privada | Opcional | Não disponível |

Abra **Church City Kids Demonstracao** no menu Iniciar. Na primeira abertura,
o próprio usuário do Windows recebe um ambiente independente, com 24 famílias,
36 crianças, 48 responsáveis, quatro salas, 30 pagers, 12 voluntários e
histórico fictício. Não há fotos, telefones nem importação do banco real.
Os usuários de demonstração são `demo.admin` (administrador) e
`demo.recepcao` (recepção). Para ambos, a senha inicial pública de teste é
`ChurchCityDemo2026!`. A tela de login da demonstração permite preencher
as credenciais iniciais com um clique. Nunca use essa senha na produção.
Uma demonstração existente de 0.1.2 mantém suas credenciais até que o próprio
usuário confirme **Reiniciar dados de demonstracao**, que arquiva a base anterior.

A faixa DEMONSTRAÇÃO aparece em todas as páginas. Não cadastre dados reais.
Use **Encerrar demonstracao** para parar o servidor. A reinicialização dos dados
exige confirmação explícita, arquiva somente a demonstração anterior na pasta
do próprio usuário, restaura a senha inicial de teste e gera nova chave JWT.
A instalação real não
é usada por nenhuma dessas operações.

Encerre todas as sessões da demonstração antes de atualizar/desinstalar.
A atualização copia os binários da demonstração; se a versão do esquema mudar,
na abertura seguinte o ambiente migra uma cópia do banco, retendo o snapshot
anterior. A desinstalação mantém os dados. O procedimento transacional de
atualização/rollback da produção continua independente.

Backups identificados como demonstração não podem ser restaurados na
produção. O ambiente de demonstração não oferece o assistente de backup/restauração
da produção nem inicialização automática, ou configuração de firewall/TLS.
