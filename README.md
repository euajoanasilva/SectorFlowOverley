# SectorFlow Overley

Overlay de telemetria para **Le Mans Ultimate (LMU)** no Windows. O SectorFlow lê dados locais do jogo, apresenta informações da corrida em janelas transparentes e permite configurar cada elemento pelo menu principal.

> Versão atual: **1.3**<br>
> Plataforma: **Windows 10/11 x64**<br>
> O programa permite somente uma instância por usuário.

## O que o SectorFlow faz

O SectorFlow é um overlay de telemetria profissional para o **Le Mans
Ultimate**: ele lê os dados locais do jogo e mostra as informações da
corrida em janelas transparentes sobre a tela, cada uma configurável
pelo menu principal e pelo modo de edição (tecla **F11**).

### Widgets

- **Standings e Relative** — classificação completa e carros ao redor,
  com categorias, gaps, tempos, pneus, pit, penalidades e badges.
  Larguras de coluna reais do editor, nome do piloto à esquerda e o
  resto centralizado, animação de troca de posição e aba Pit própria
  (largura, fonte e volta da parada alternando com o tempo do pit).
- **Delta** — ganho/perda contra a sua melhor volta na mesma pista,
  mesmo carro/categoria e mesma posição da pista (método TinyPedal),
  com cabeçalho de sessão, setores, histórico e anúncio de volta mais
  rápida. Cada parte é opcional e independente.
- **Mapa, Flags e Radar** — pista pré-renderizada com carros suaves na
  cor da categoria, número azul ao sair do box, bolinha amarela no
  causador da bandeira amarela, bandeira azul só com o sinal oficial
  do jogo e radar de proximidade com cores de categoria.
- **Clima, Pneus, Bateria, Danos, Fuel Time, Driver Panel, Lap Timer e
  Telemetria** — previsão e condições da pista, desgaste e
  temperaturas, energia, danos, estratégia de pit com fator limitante,
  painel do piloto, tempos de volta e pedais com destaque de TC/ABS
  no histórico.

### Temas e idiomas

Quatro temas uniformes para menu, editores e widgets — **Alto
contraste** (padrão), SectorFlow Dark, Broadcast e Minimalista — com
troca imediata e sem apagar o layout salvo. Interface completa em 8
idiomas, com o idioma escolhido mantido como padrão ao abrir.

### Compartilhamento de rede e OBS

Na mesma rede Wi-Fi ou cabeada, outro computador pode pegar os widgets
para a transmissão no OBS (ou outro programa), e o celular vira uma
tela extra de telemetria. O editor de rede traz QR code, link direto
de cada widget em ordem alfabética, autoteste do servidor e ajuda
guiada para rede privada e firewall.

Para quem transmite, a **proteção para streamer** esconde o setup
automaticamente: na sessão e na garagem, a tela compartilhada mostra
só uma imagem (padrão do programa ou a escolhida pelo jogador,
centralizada em 60% da tela ou tela cheia); ao sair da garagem ou
pegar o carro, os widgets voltam. O link direto da tela de proteção
pode ficar fixo como fonte no OBS.

### Desempenho e atualização

Widget desativado não consome processamento, e o programa foi
otimizado para usar menos CPU e RAM sem perder funcionalidades. Ao
abrir, o SectorFlow verifica se há versão nova e avisa no rodapé do
menu.

### Links oficiais

- Repositório principal:
  <https://github.com/RomarioSantos-Oficial/SectorFlowOverley>
- Versões publicadas:
  <https://github.com/RomarioSantos-Oficial/SectorFlowOverley/releases>
- Overtake:
  <https://www.overtake.gg/downloads/sector-flow-overley.89265/updates>
- Histórico de versões: [`CHANGELOG.md`](CHANGELOG.md)

## Aviso de uso comercial e licenças

**É proibido vender, cobrar pelo acesso ou redistribuir como produto próprio a compilação oficial, o instalador, a marca, o nome e os logotipos do SectorFlow sem autorização prévia e escrita do titular desses materiais.**

Partes do código contêm avisos da **GNU General Public License versão 3** e código derivado do TinyPedal. A regra acima não elimina os direitos concedidos pela GPL aos componentes cobertos por ela. A GPL permite distribuição, modificação e atividade comercial quando suas condições são cumpridas. Marcas, nomes e materiais gráficos podem ter regras distintas. Preserve sempre os avisos de autoria e identifique a licença de cada componente.

Este projeto não é afiliado, patrocinado ou aprovado pelos responsáveis pelo Le Mans Ultimate.

## Requisitos

- Windows 10 ou 11 x64;
- Le Mans Ultimate instalado;
- aproximadamente 700 MB livres após a instalação;
- LMU e SectorFlow executados no mesmo usuário do Windows.

Python, PySide6 e Inno Setup **não são necessários** no computador do usuário. As dependências acompanham o instalador e o pacote portátil.

## Versão portátil

1. Copie `SectorFlow_Portable_1.3.zip` para o computador.
2. Extraia o ZIP para uma pasta nova.
3. Execute `SectorFlow.exe` dentro da pasta extraída.

Para atualizar a versão portátil, feche o SectorFlow, remova a pasta antiga e extraia o novo ZIP. Isso substitui os arquivos e limpa os caches da instalação. As configurações e o arquivo pessoal de voltas em `%LOCALAPPDATA%\SectorFlow` ficam preservados.

## Instalação normal

1. Copie `SectorFlow_Setup_1.3.exe` para o computador.
2. Feche versões antigas pela bandeja: botão direito no ícone e **Sair**.
3. Execute o instalador.
4. Escolha **Português Brasileiro** ou **English**.
5. Avance pelas telas, escolha os atalhos e conclua.
6. Abra o SectorFlow pelo Menu Iniciar.

Pasta padrão do programa:

```text
%LOCALAPPDATA%\Programs\SectorFlow ALFA
```

Configurações pessoais:

```text
%LOCALAPPDATA%\SectorFlow\widgets.json
```

As configurações ficam separadas para que uma atualização não apague o layout do usuário.

## Instalação pelo CMD

Abra o **Prompt de Comando** na pasta do instalador.

Assistente visual:

```bat
SectorFlow_Setup_1.3.exe
```

Instalação silenciosa:

```bat
SectorFlow_Setup_1.3.exe /VERYSILENT /SUPPRESSMSGBOXES /NORESTART /CLOSEAPPLICATIONS
```

Instalação silenciosa com log:

```bat
SectorFlow_Setup_1.3.exe /VERYSILENT /SUPPRESSMSGBOXES /NORESTART /CLOSEAPPLICATIONS /LOG="%TEMP%\SectorFlow-install.log"
```

Verifique o resultado:

```bat
echo %ERRORLEVEL%
```

O código `0` indica sucesso.

## Execução pelo CMD

```bat
"%LOCALAPPDATA%\Programs\SectorFlow ALFA\SectorFlow.exe"
```

Se já estiver aberto, o comando não cria outro processo: a janela existente é trazida para frente.

Verificar o processo:

```bat
tasklist /FI "IMAGENAME eq SectorFlow.exe"
```

Encerramento emergencial, apenas se **Sair** não responder:

```bat
taskkill /IM SectorFlow.exe /F
```

## Atualização

Não desinstale a versão anterior. Execute o instalador novo por cima dela. O instalador remove os arquivos da instalação anterior e instala o pacote completo atualizado.

- O mesmo `AppId` identifica a instalação existente.
- A pasta e as tarefas escolhidas anteriormente são reutilizadas.
- O instalador remove o pacote anterior antes de copiar todos os arquivos da versão nova.
- A pasta interna de desinstalação é mantida para que o Inno Setup possa concluir a atualização.
- O instalador detecta o mutex do SectorFlow e pede que ele seja fechado.
- Os caches da instalação e o histórico temporário da telemetria são limpos.
- As configurações, o idioma, o arquivo de voltas e as credenciais em `%LOCALAPPDATA%\SectorFlow` são preservados.

Exemplo para uma versão futura:

```bat
SectorFlow_Setup_NOVA_VERSAO.exe /VERYSILENT /SUPPRESSMSGBOXES /NORESTART /CLOSEAPPLICATIONS
```

## Verificação do arquivo

```bat
powershell -NoProfile -Command "Get-FileHash '.\SectorFlow_Setup_1.3.exe' -Algorithm SHA256"
```

Compare o hash do instalador com o valor publicado junto ao pacote de distribuição antes de executá-lo.

## Primeira utilização

1. Abra o SectorFlow.
2. Abra o LMU e entre em uma sessão na pista.
3. Aguarde o estado de conexão no menu.
4. Ative os widgets desejados.
5. Ligue o **Modo edição** para mover, redimensionar e configurar.
6. Desligue o modo edição antes de dirigir.
7. Feche a janela principal para mantê-lo na bandeja.

Menu da bandeja, perto do relógio:

- **Abrir SectorFlow**;
- **Ativar overlays** ou **Desativar overlays**;
- **Sair**.

### Deixar seu layout como padrão para novos usuários

Posição, tamanho, fundo, cores e opções ficam no perfil salvo do seu PC.
Para um usuário novo já abrir o programa com o seu layout:

1. Deixe os widgets do jeito que você quer (posição, tamanho, fundo).
2. No menu principal, grupo **Perfil**, clique em **Exportar padrão** e
   salve o arquivo `padrao_novos_usuarios.json`.
3. Coloque esse arquivo ao lado do programa (na mesma pasta do
   `SectorFlow.exe`). Para ele entrar no instalador, coloque o arquivo
   em `src/config` antes de gerar o build.
4. Quem abrir o SectorFlow pela primeira vez, ainda sem configuração
   salva, já nasce com esse layout. Quem já usa o programa não é
   alterado.

Quem já usa o programa também pode receber o arquivo e clicar em
**Importar padrão** no grupo **Perfil**: o layout entra como um perfil
novo, sem apagar nem sobrescrever o perfil atual. O compartilhamento de
rede não viaja ligado no arquivo exportado: cada usuário liga o seu se
quiser.

## Desinstalação

Use **Configurações > Aplicativos > Aplicativos instalados > SectorFlow ALFA > Desinstalar** ou execute:

```bat
"%LOCALAPPDATA%\Programs\SectorFlow ALFA\uninstall\unins000.exe"
```

A configuração pessoal pode permanecer em `%LOCALAPPDATA%\SectorFlow` para permitir uma reinstalação sem perder o layout.

## Usar uma versão pelo Git

Esta seção é para quem deseja executar o programa diretamente pelo código-fonte. Quem usa `SectorFlow_Setup_1.3.exe` não precisa instalar Git, Python nem criar `.venv`.

### 1. Instalar as ferramentas

Instale:

- [Git para Windows](https://git-scm.com/download/win);
- Python 3.10 ou superior, com a opção **Add Python to PATH** marcada.

Confirme pelo CMD:

```bat
git --version
python --version
```

### 2. Clonar o repositório

No CMD, escolha uma pasta e execute:

```bat
git clone https://github.com/RomarioSantos-Oficial/SectorFlowOverley.git
cd SectorFlowOverley
```

### 3. Escolher a versão

Usar a versão mais recente da branch principal:

```bat
git switch main
git pull --ff-only origin main
```

Listar tags disponíveis:

```bat
git tag --list
```

Usar uma tag específica, quando o projeto possuir tags:

```bat
git switch --detach NOME_DA_TAG
```

Usar um commit específico:

```bat
git switch --detach CODIGO_DO_COMMIT
```

O modo `detached HEAD` é normal quando se escolhe uma tag ou commit somente para uso. Para editar o código a partir dele, crie uma branch:

```bat
git switch -c minha-versao
```

### 4. Criar o ambiente virtual

Dentro da raiz do repositório:

```bat
python -m venv .venv
```

Ativar no **CMD**:

```bat
.venv\Scripts\activate.bat
```

Ativar no **PowerShell**:

```powershell
.\.venv\Scripts\Activate.ps1
```

Quando estiver ativo, normalmente aparece `(.venv)` no começo da linha do terminal.

Se o PowerShell bloquear a ativação, use o CMD ou libere apenas a sessão atual:

```powershell
Set-ExecutionPolicy -Scope Process -ExecutionPolicy Bypass
.\.venv\Scripts\Activate.ps1
```

### 5. Instalar os requisitos

Com o `.venv` ativado:

```bat
python -m pip install --upgrade pip
python -m pip install -r requirements.txt
```

As bibliotecas são instaladas somente dentro de `.venv`, sem alterar o Python global do computador.

### 6. Executar pelo código-fonte

```bat
python run.py
```

Também é possível executar sem ativar o ambiente:

```bat
.venv\Scripts\python.exe run.py
```

Para encerrar o ambiente virtual depois de fechar o programa:

```bat
deactivate
```

### 7. Atualizar o código clonado

Se estiver usando a `main`:

```bat
git switch main
git pull --ff-only origin main
.venv\Scripts\python.exe -m pip install -r requirements.txt
```

Execute novamente porque uma atualização pode modificar `requirements.txt`.

Para trocar para outra tag ou commit:

```bat
git fetch --all --tags --prune
git switch --detach NOME_DA_TAG_OU_COMMIT
.venv\Scripts\python.exe -m pip install -r requirements.txt
```

### 8. Voltar para a versão mais recente

```bat
git switch main
git pull --ff-only origin main
```

## Gerar o executável e o instalador

Além do ambiente descrito acima, o build do instalador exige o Inno Setup 6 e
as dependências de build:

```bat
.venv\Scripts\python.exe -m pip install -r requirements-build.txt
```

Build completo:

```bat
powershell -ExecutionPolicy Bypass -File build\build_all.ps1
```

Somente o aplicativo:

```bat
.venv\Scripts\python.exe -m PyInstaller --clean --noconfirm --workpath build\work build\SectorFlow.spec
```

Somente o instalador, depois de gerar `dist\SectorFlow`:

```bat
"C:\Program Files (x86)\Inno Setup 6\ISCC.exe" build\sectorflow_installer.iss
```

O resultado é criado em `app`:

- `SectorFlow\` — pasta portátil pronta para executar;
- `SectorFlow_Portable_1.3.zip` — pacote portátil para copiar para outro PC;
- `SectorFlow_Setup_1.3.exe` — instalador que substitui os arquivos antigos e limpa os caches da instalação.

## Problemas comuns

### O Windows bloqueia o instalador

O instalador ainda não possui assinatura digital reconhecida. Em computadores pessoais, o SmartScreen pode oferecer **Mais informações > Executar assim mesmo**. Em computadores administrados, somente o administrador pode autorizar. Não contorne políticas corporativas.

### Não aparece telemetria

- Confirme que o LMU está aberto e o carro está na pista.
- Execute LMU e SectorFlow no mesmo usuário.
- Overlays podem ficar ocultos no menu, replay, garagem, pausa ou fim da sessão.
- Reinicie os dois programas.

### Fechei a janela e continua aberto

É intencional: ele continua na bandeja. Use botão direito no ícone e **Sair**.

### Tentei abrir novamente e nada aconteceu

Somente uma instância é permitida. Procure o ícone na bandeja, inclusive dentro da seta `^`. A segunda abertura deve mostrar a janela existente.

### Restaurar toda a configuração

Saia do SectorFlow, faça backup e renomeie a configuração:

```bat
copy "%LOCALAPPDATA%\SectorFlow\widgets.json" "%USERPROFILE%\Desktop\widgets-backup.json"
ren "%LOCALAPPDATA%\SectorFlow\widgets.json" widgets-antigo.json
```

Na próxima abertura, os padrões serão recriados.

## Documentação adicional

Consulte a pasta [`docs/`](docs/) para a documentação do projeto, incluindo o
[plano de melhorias](docs/ROADMAP.md). Os avisos de licença e marca estão em
[`LICENSE`](LICENSE) e [`NOTICE.md`](NOTICE.md).


 # Romario Santos