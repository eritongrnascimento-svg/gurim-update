## Gurim Update 1.6.3

- **Menus do LibreOffice no menu global.** Quem tem o LibreOffice instalado pelo APT recebe sozinho o módulo dele para o
  Plasma, e os menus voltam a aparecer. Nada é removido nem trocado. Não vale para a versão do Flathub.
- **Só acontece uma vez.** Se você remover o módulo, ele não volta.

## Gurim Update 1.6.2

- **As atualizações terminam.** O Gurim Update não fica mais esperando para sempre depois que tudo já foi instalado.
- **Flatpak com andamento.** A barra mostra qual aplicativo está sendo atualizado e a porcentagem.
- **Um Flatpak com problema não trava os outros.** Se um parar de responder, ele fica para depois e a janela avisa.
- **A barra não volta mais ao zero** entre baixar e instalar.
- **Preparado para um servidor de reserva.** Quando ele entrar no ar, a versão nova do sistema poderá vir dele se o
  principal cair, continuando de onde o download parou.
- **A janela não cresce mais na altura** quando o texto do andamento é comprido.

## Gurim Update 1.6.1

- **Trocar de versão ficou bem mais rápido.** O sistema novo é copiado com todos os núcleos do processador.
- **Seus programas voltam de uma vez só.** Se um não puder voltar, os outros não esperam mais por ele.
- **Download menor** para quem não tem placa NVIDIA: o driver dela, de cerca de 580 MB, não é mais baixado.
- **Mostra quanto tempo levou** cada etapa e a troca inteira.

## Gurim Update 1.6.0

- **Conserta sozinho e tenta de novo.** Download estragado, lista velha, relógio errado, instalação pela metade e outras
  falhas comuns são consertadas sem você fazer nada. O que depende de você vira uma explicação simples com botões.
- **Confere os discos antes de mexer.** Disco em modo somente leitura, cheio, protegido ou com erro é avisado antes. Se não
  houver erro no disco, um botão confere e libera a gravação.
- **Recupera o registro de programas** estragado por queda de energia, usando a cópia boa mais nova.
- **“O que vai mudar” sempre aparece antes de instalar**, em português simples: quanto baixa, se precisa reiniciar e se
  está tudo certo para começar.
- **Snapshots do sistema.** Na aba nova você cria, vê, restaura e apaga cópias do sistema, uma a uma. Sua pasta pessoal
  não entra e não muda.
- **Um snapshot antes de cada atualização.** Em Btrfs vem ligado e é instantâneo. Em EXT4 é uma cópia que leva alguns
  minutos, então só fica automático se você ligar.
- **Restaurar não apaga nada.** O sistema que estava em uso fica guardado, e dá para voltar a ele.
- **Nada sai sozinho.** Snapshot só é apagado quando você manda, ou se você escolher um limite de automáticos.
- **Drivers:** a instalação não pode remover nenhum pacote que não esteja no plano mostrado antes.

## Gurim Update 1.5.7

- **Trocar de versão não perde mais configurações**. Tudo que você criou ou mudou em `/etc` vem junto (WireGuard,
  OpenVPN, Samba, variáveis de ambiente e o que mais houver), e também tarefas agendadas, bancos de dados, sites em
  `/var/www`, pastas criadas na raiz do disco e o histórico de instalações. Antes só vinha uma lista fixa de pastas.
- **Seus programas continuam instalados**. O que saiu da ISO (Firefox, Kate...) não é mais retirado de quem já tinha.
- **Trazer de volta o que ficou na versão anterior**. Para quem já trocou de versão: em "Versão do sistema", o Gurim
  mostra o que ficou na cópia antiga e traz de volta, sem trocar o que você já refez.
- **Aviso antes de apagar as cópias antigas** quando ainda há algo seu que só existe nelas.
- **Nada seu é apagado sem perguntar**. A limpeza depois de atualizar não tira mais programas nem configurações. Pelo
  pendrive, as cópias do sistema anterior ficam. Cancelar uma troca preparada não apaga mais a cópia anterior.
- **Atualização interrompida**. Se faltar energia no meio, é só tentar de novo: o Gurim continua com as suas
  configurações originais.
- **Disco com problema**. Se o disco estiver somente leitura, a troca de versão para antes de mexer no sistema.

## Gurim Update 1.5.6

- **Listas APT:** verifica o resultado da atualização do PackageKit e avisa quando a operação termina com falha, mesmo sem exceção do D-Bus. A consulta de atualizações continua usando os índices locais e informa a idade disponível.

## Gurim Update 1.5.5

- **Atualização prioritária:** o Gurim Update atualiza a si próprio antes de outros programas, com `--no-remove`; se a atualização dele falhar, a sequência é interrompida.
- **Correção de execução após a 0.5.4:** o instalador repara permissões de execução de componentes Gurim afetados e tenta reativar o agente Polkit da sessão.

## Gurim Update 1.4.3

- **Apps do Gurim pelo repositório assinado**. O Gurim Update, a Gurim Store e o Nexus Boot se atualizam pelo
  APT do Gurim, junto com o resto do sistema. O GitHub tem só o código-fonte.
- **Janela em paisagem**. O Gurim Update abre largo, como os outros apps do Gurim; as abas rolam por dentro.

## Gurim Update 1.4.2

- **Segurança: só instala o que veio do repositório assinado**. Ao atualizar um app do Gurim, o ajudante de
  administrador confere nome, versão e SHA-256 do .deb com o índice assinado do repositório APT. Um arquivo
  diferente é recusado.
- **Segurança: nada é removido sem você ver**. A instalação de um .deb baixado não remove outros pacotes do
  sistema (`--no-remove`).
- **Segurança: a senha é pedida em toda ação** de administrador; ela não fica mais lembrada por alguns minutos.
- **Chave do repositório**: o pacote passa a depender do `gurim-archive-keyring`, que mantém a chave do
  repositório do Gurim atualizada.
- **Instalar pelo terminal**: `gurim-update --instalar NOME...` e `--instalar-tudo` instalam itens da lista sem
  abrir a janela, com a mesma senha e as mesmas travas (a Ilha usa).

## Gurim Update 1.4.1

- **EXT4: voltar e limpar**. “Voltar para a versão anterior” e “Apagar as cópias antigas do sistema” agora valem
  também no EXT4. Voltar usa a mesma troca no próximo boot. Limpar apaga as cópias `/.gurim-anterior-*` e cancela
  uma troca preparada que ainda não aconteceu.
- **EXT4 em UEFI**: o preparo não mexe mais na partição EFI. O GRUB definitivo é instalado no primeiro boot do
  sistema novo, já com os caminhos certos.
- **EXT4: kernel novo antes de reiniciar** não cancela mais a troca. Ela fica em qualquer initramfs gerado depois.
- **EXT4: Flatpak, Docker, Podman e VMs** não são mais copiados. As pastas mudam de lugar na troca, sem gastar o
  dobro do espaço.

## Gurim Update 1.4.0

- **EXT4**. Em instalações com /boot na raiz EXT4, prepare uma versão nova pelo servidor ou por uma ISO local. O Update confere o espaço e a inicialização antes de agendar a troca. Salve o trabalho e reinicie. O computador reinicia de novo automaticamente para carregar o novo sistema. Mantenha uma cópia externa dos dados importantes.
- **Métodos existentes**. Btrfs continua com a opção de desfazer. O pendrive continua disponível para Btrfs, EXT4 e XFS.
- **Sobre**. Consulte a versão e o código-fonte do aplicativo.
- **Aplicativos da ISO**. O Update oferece a primeira atualização APT do Gurim Teclado e do Gurim Jogos para quem já tem os aplicativos. Os dois recebem ícones próprios e a aba Sobre.
- **Luz do teclado**. O instalador corrige a permissão de execução do serviço original em instalações afetadas. A preferência de iluminação é preservada.

## Gurim Update 1.3.4

- **Versão do sistema**: programas que você instalou por arquivo `.deb` (RustDesk, Iriun, plugins do OBS...)
  voltam depois da atualização. Antes da troca, o Gurim Update refaz o `.deb` de cada um a partir do sistema
  antigo e reinstala por ele quando o pacote não está em repositório nenhum.
- **Reinstalar o que faltou**: para quem já atualizou antes desta versão, o `.deb` é refeito da cópia do
  sistema anterior guardada (`@antes-*`).

## Gurim Update 1.3.3

- **Fontes**: repositórios de fora que usam “/ubuntu” no endereço (ex.: Insync, `apt.insync.io/ubuntu`) não aparecem
  mais como espelho do Ubuntu. Eles voltam para **Outros repositórios**, com a chave de ligar/desligar e a lixeira.
- **Fontes**: aviso quando um repositório foi feito para outra versão do Ubuntu (ex.: `xenial`, de 2016) e botão
  **Usar resolute**, que confere se o repositório tem a versão do sistema antes de trocar.
- **Segurança**: “Buscar chaves que faltam” guarda cada chave em `/etc/apt/keyrings` e a liga só ao repositório
  que pediu por ela (antes ia para as chaves globais e valia para todos). A chave baixada precisa ser a que o
  repositório pede, e o Gurim Update só aceita chaves em pastas do sistema.

## Gurim Update 1.0.1

- O aviso "programas que ainda não voltaram" reconhece o mesmo app reinstalado como Flatpak pela loja
  (ex.: Chrome, OBS, GIMP, Steam): ele não aparece mais como faltando.
- Botão **Não quero de volta** no aviso: some com os itens que você não quer reinstalar (nada é instalado
  nem removido).

## Gurim Update 1.0.0

Primeira versão publicada separada do Gurim OS, em três formatos:

- **`.deb`**: para o Gurim OS (e Ubuntu 26.04). Instala em `/usr` e passa a se atualizar sozinho pelo próprio Gurim Update.
- **AppImage** e **executável**: portáteis, sem instalar. Usam o Python e o GTK 3 do sistema (`python3-gi`, `gir1.2-gtk-3.0`).

Novidades:

- A atualização por ISO traz as chaves dos repositórios extras (Chrome, Claude…). Antes, sem elas, o `apt` recusava tudo e os seus programas não voltavam.
- Aviso na página inicial com os programas que não voltaram depois de uma atualização, e o botão **Reinstalar agora**.
- Página inicial com as etapas, a última linha do registro e o tempo durante "Versão do sistema".
- A reinstalação nunca remove pacotes (`--no-remove`).

Confira os arquivos com o `SHA256SUMS` desta release.
