#!/usr/bin/python3
"""Gurim Update: catálogo das falhas de atualização. É a mesma lista para os dois lados:

  * o ajudante root (gurim-update-instalar) pergunta quais consertos pode fazer sozinho e tenta de novo:
        gurim_reparo.py automaticos REGISTRO     uma linha por conserto: "TIPO pacote pacote..."
  * a janela mostra o que sobrou, em português simples, com um botão para cada solução (diagnosticar()).

Só é automático o que não remove programa, não troca configuração e não afrouxa segurança. Chave de repositório,
troca de dono de arquivo, repositório que mudou de identidade e disco travado sempre dependem da pessoa.

Ações: ("reparar", tipo, pacotes) roda gurim-update-instalar --reparar; "pular" tira os pacotes e segue com o resto;
"repetir" tenta de novo; ("aba", nome) abre uma aba do app; ("abrir", "rede"|"data") abre as Configurações;
"registro" mostra a mensagem completa.
"""
import json
import re
import sys

NOVA_TENTATIVA = "gurim-reparo: tentando instalar de novo"
_NOME = r"[a-z0-9][a-z0-9+.-]*"

REPETIR = ("Tentar de novo", ("repetir",))
PULAR = ("Pular e atualizar o resto", ("pular",))
REGISTRO = ("Ver o registro", ("registro",))
FONTES = ("Abrir a aba Fontes", ("aba", "Fontes"))
LIMPEZA = ("Abrir a aba Limpeza", ("aba", "Limpeza"))
KERNELS = ("Abrir a aba Kernels", ("aba", "Kernels"))
DRIVERS = ("Abrir a aba Drivers", ("aba", "Drivers"))
SNAPSHOTS = ("Ver os snapshots", ("aba", "Snapshots"))


def _reparo(rotulo, tipo):
    return (rotulo, ("reparar", tipo, None))   # None: entra a lista de pacotes achada


# (id, padrão, título, explicação, ações, padrões dos pacotes citados, conserto automático, ids que ele substitui)
CATALOGO = [
    ("rede-portal", r"does the network require authentication",
     "A rede pede login antes de liberar a internet",
     "Este Wi-Fi (hotel, escola, shopping) mostra uma página de entrada. Abra o navegador, entre na rede e tente de novo.",
     [REPETIR], (), "", ("assinatura", "download")),
    ("proxy", r"Proxy Authentication Required|SOCKS proxy .*(?:fail|could not|reported)|Reading from proxy failed|"
              r"ProxyAutoDetect command .* failed",
     "O proxy da rede recusou a conexão",
     "A internet passa por um proxy (comum em empresa ou VPN) que não respondeu ou pediu senha. Confira o proxy nas "
     "configurações de rede, ou desligue a VPN, e tente de novo.",
     [("Abrir as configurações de rede", ("abrir", "rede")), REPETIR], (), "", ("download",)),
    ("sem-internet", r"Temporary failure resolving|Falha temporária ao resolver|Could not resolve|Não foi possível "
                     r"resolver|Network is unreachable|No route to host|A rede está inacessível|tipo de erro no-network",
     "O computador está sem internet",
     "Não foi possível achar o servidor das atualizações. Confira o Wi-Fi ou o cabo e tente de novo. O que já foi "
     "baixado é aproveitado.",
     [("Abrir as configurações de rede", ("abrir", "rede")), REPETIR], (), "", ("download",)),
    ("relogio", r"is not valid yet|ainda não é válido|not yet valid|certificate is not yet activated",
     "A data ou a hora do computador está errada",
     "Com o relógio atrasado, o sistema recusa as atualizações por segurança. O Gurim pode acertar pela internet. Se "
     "o erro voltar sempre que ligar, a bateria da placa-mãe pode ter acabado.",
     [_reparo("Acertar o relógio e tentar de novo", "relogio"), ("Abrir data e hora", ("abrir", "data"))], (),
     "relogio", ("assinatura", "download")),
    ("repo-vencido", r"Release file .* is expired|A lista de versões do servidor está vencida",
     "Um repositório está desatualizado",
     "A lista publicada por ele passou da validade: ou ele ficou parado, ou o relógio do computador está adiantado. "
     "Confira a data; se estiver certa, espere ou desligue esse repositório na aba Fontes.",
     [_reparo("Acertar o relógio e tentar de novo", "relogio"), FONTES], (), "", ("download",)),
    ("assinatura", r"NO_PUBKEY|EXPKEYSIG|REVKEYSIG|BADSIG|is not signed|não está assinado|signatures? (?:couldn't be "
                   r"verified|were invalid)|signature verification failed|could not be authenticated|"
                   r"A assinatura da lista|tipo de erro (?:gpg-failure|bad-gpg-signature|missing-gpg-signature|"
                   r"cannot-(?:install|update)-repo-unsigned)",
     "Não deu para confirmar a origem de um repositório",
     "Falta a chave dele, ou ela venceu ou não confere. O Gurim não instala nada sem essa confirmação. Na aba Fontes dá "
     "para buscar a chave que falta ou desligar o repositório; os outros continuam funcionando.",
     [FONTES, REPETIR], (), "", ("download",)),
    ("repo-mudou", r"changed its '[^']+' value from",
     "Um repositório mudou de identidade",
     "Ele agora se apresenta com outro nome ou versão. Pode ser normal (troca de versão), mas confira se você "
     "conhece esse repositório antes de aceitar.",
     [_reparo("Conheço, pode aceitar", "aceitar-mudanca"), FONTES], (), "", ()),
    ("repo-sem-versao", r"does not have a Release file|não tem um arquivo Release|no longer has a Release file",
     "Um repositório não serve para esta versão do sistema",
     "O endereço não existe mais ou ainda não tem programas para esta versão. Desligue esse repositório ou acerte a "
     "versão dele na aba Fontes. Os outros não são afetados.",
     [FONTES, REPETIR], (), "", ("download",)),
    ("fontes-invalidas", r"Malformed (?:entry|line|stanza)|The list of sources could not be read|Type '[^']*' is not "
                         r"known on line|tipo de erro (?:repo-configuration-error|failed-config-parsing)",
     "A lista de repositórios tem um erro de escrita",
     "Uma linha em /etc/apt não pode ser lida, e isso trava todas as atualizações. A aba Fontes mostra os repositórios "
     "para corrigir ou desligar.",
     [FONTES, REGISTRO], (), "", ()),
    ("listas-ruins", r"package lists or status file could not be parsed|Problem with MergeList|Encountered a section "
                     r"with no Package|Splitting up .* into data and signature failed",
     "As listas de programas estão danificadas",
     "Um download interrompido deixou as listas com erro. Elas são só índices: o Gurim baixa de novo, sem mexer em "
     "nenhum programa.",
     [_reparo("Baixar as listas de novo", "listas")], (), "listas", ("download",)),
    ("pacote-corrompido", r"is truncated or corrupt|compressed data is corrupt|corrupted filesystem tarfile|unexpected "
                          r"end of file|tipo de erro package-corrupt|lzma error|not a Debian format archive",
     "Um arquivo baixado chegou estragado",
     "O Gurim apaga esse download e baixa outra vez. Se repetir sempre, teste a memória e o disco do computador.",
     [_reparo("Baixar de novo", "cache")], (), "cache", ("pendente",)),
    ("versao-sumiu", r"404\s+Not Found|HttpError404|it cannot be downloaded",
     "A lista de programas ficou velha",
     "O servidor já trocou o arquivo por um mais novo. O Gurim atualiza a lista e tenta de novo.",
     [_reparo("Atualizar a lista e tentar de novo", "cache")], (), "cache", ("download",)),
    ("download", r"Hash Sum mismatch|Soma de verificação|Falha ao buscar|Falhou ao obter|Failed to fetch|"
                 r"Connection (?:failed|timed out)|Conexão falhou|(?:File has unexpected size|Size mismatch)|Arquivo tem "
                 r"tamanho inesperado|Some (?:index )?files failed to download|O download não terminou|o download não "
                 r"terminou|download incompleto|não confere \(SHA-256\)|certificate verif|Não deu para ler o servidor|"
                 r"tipo de erro (?:package-download-failed|no-more-mirrors-to-try|repo-not-available|cannot-fetch-sources)",
     "O download não terminou",
     "A internet caiu no meio, o servidor estava ocupado ou um arquivo chegou errado. O que já foi baixado certo é "
     "aproveitado. Se repetir, troque o espelho na aba Fontes.",
     [_reparo("Baixar de novo", "cache"), FONTES], (), "cache", ()),
    ("trava", r"Could not get lock|Não foi possível obter (?:o )?(?:trava|lock)|is another process using it|outro "
              r"processo (?:está )?usando|has locked the database|dpkg frontend lock|já há uma atualização de sistema em "
              r"andamento|tipo de erro (?:cannot-get-lock|lock-required)",
     "Outro instalador está usando o sistema",
     "Só um programa pode instalar por vez (Discover, Gurim Store, um terminal ou a atualização automática). O Gurim já "
     "esperou 2 minutos. Espere o outro terminar, ou feche-o, e tente de novo.",
     [REPETIR], (), "", ()),
    ("boot-cheio", r"(?:/boot/[^\n]*|update-initramfs[^\n]*\n[^\n]*)No space left on device|cannot copy extracted data for "
                   r"'\./boot/|gzip: stdout: No space left",
     "A partição de inicialização (/boot) está cheia",
     "Não coube o kernel novo. Remova kernels antigos na aba Kernels (o que está em uso e o de reserva são protegidos) "
     "e tente de novo. Não reinicie antes de terminar.",
     [KERNELS, _reparo("Terminar a instalação", "pendentes")], (), "", ("espaco", "pendente", "inicializacao")),
    ("espaco", r"No space left on device|Sem espaço disponível|não há espaço|You don't have enough free space|Você não tem "
               r"espaço livre suficiente|Disk quota exceeded|espaço insuficiente|precisa de (?:pelo menos )?[\d.]+ (?:MB|GB) "
               r"livres|disk full error|min-free-space|tipo de erro no-space-on-device",
     "Falta espaço no disco",
     "Apagar os downloads antigos não remove nenhum programa. Se ainda faltar, use a aba Limpeza, esvazie a lixeira ou "
     "apague snapshots antigos.",
     [_reparo("Apagar downloads antigos e tentar de novo", "cache"), LIMPEZA, SNAPSHOTS], (), "cache", ("pendente",)),
    ("disco-erro", r"Input/output error|Erro de entrada/saída|Structure needs cleaning|dpkg I/O error",
     "O disco falhou ao ler ou gravar",
     "Pode ser defeito no disco ou no cabo. Copie seus arquivos importantes para outro disco agora. Depois reinicie: ao "
     "ligar, o Linux confere o disco. Não force a atualização antes disso.",
     [REGISTRO], (), "", ("pendente", "download")),
    ("disco-leitura", r"Read-only file system|Sistema de arquivos somente (?:para )?leitura|(?:está|passou a) somente leitura",
     "O disco do sistema está em modo somente leitura",
     "O Linux parou de gravar nele, quase sempre para proteger seus arquivos depois de um erro ou de um desligamento "
     "forçado. O Gurim confere o motivo e só libera se não houver erro no disco.",
     [("Conferir e liberar o disco", ("reparar", "gravacao", ["/"])), REGISTRO], (), "", ("pendente",)),
    ("memoria", r"Cannot allocate memory|failed to allocate memory|Não é possível alocar memória|out of memory|signal "
                r"\(Killed\)|tipo de erro (?:oom|process-kill)",
     "Faltou memória",
     "O computador ficou sem memória e o instalador foi interrompido. Feche o navegador, jogos e outros programas "
     "pesados. O reparo continua de onde parou.",
     [_reparo("Continuar a instalação", "pendentes")], (), "", ("pendente",)),
    ("dpkg-banco", r"parsing file '/var/lib/dpkg/(?:status|available)'|/var/lib/dpkg/status[^\n]*(?:No such file|Arquivo ou "
                   r"diretório)",
     "O registro dos programas instalados está danificado",
     "Costuma acontecer depois de uma queda de energia. O sistema guarda cópias diárias desse registro: o Gurim confere e "
     "usa a mais nova que estiver boa. O arquivo atual fica guardado ao lado.",
     [_reparo("Recuperar o registro", "banco"), SNAPSHOTS], (), "", ("listas-ruins", "pendente")),
    ("reinstalar", r"very bad inconsistent state|should reinstall it before|needs to be reinstalled",
     "Um programa ficou incompleto",
     "A instalação dele foi cortada no meio. Reinstalar refaz os arquivos sem perder suas configurações.",
     [_reparo("Reinstalar e continuar", "reinstalar"), PULAR],
     (rf"error processing package ({_NOME})", rf"The package ({_NOME}) needs to be reinstalled"), "reinstalar",
     ("pendente",)),
    ("conflito", r"trying to overwrite|tentando sobrescrever|tipo de erro file-conflicts",
     "Dois pacotes querem o mesmo arquivo",
     "Um pacote novo traz um arquivo que já é de outro programa. Costuma ser corrigido em poucos dias. O mais seguro é "
     "pular esse pacote agora.",
     [PULAR, _reparo("Deixar substituir e tentar de novo", "sobrescrever")],
     (rf"(?:processing archive|processando o arquivo) [^\n]*?/({_NOME})_",), "", ("pendente", "dependencias")),
    ("dkms", r"Bad return status for module build|dkms[^\n]*(?:failed|exit status|Error)|module build[^\n]*failed",
     "Um driver não foi montado para o kernel novo",
     "O kernel novo foi instalado, mas um driver extra (placa de vídeo, Wi-Fi ou webcam virtual) não funciona nele ainda. "
     "Você pode continuar no kernel atual: ao ligar, escolha-o em “Opções avançadas”. O reparo tenta montar de novo.",
     [_reparo("Tentar montar de novo", "pendentes"), DRIVERS, KERNELS],
     (rf"error processing package ({_NOME})",), "", ("pendente",)),
    ("inicializacao", r"update-initramfs: failed|grub-(?:install|probe|mkconfig|editenv): error|mkinitramfs[^\n]*fail",
     "A preparação da inicialização falhou",
     "Os programas foram instalados, mas a parte que liga o computador não ficou pronta. Não reinicie ainda: refaça agora.",
     [_reparo("Refazer a inicialização", "inicializacao"), SNAPSHOTS], (), "inicializacao", ("pendente",)),
    ("retidos", r"Held packages were changed|may be caused by held packages",
     "Há programas marcados para não atualizar",
     "Alguém travou a versão de um pacote (apt-mark hold) e a seleção precisa mudá-lo. O Gurim respeita essa escolha: "
     "pule ou tire a trava você mesmo.",
     [PULAR, REGISTRO], (), "", ("dependencias",)),
    ("remocao", r"Packages need to be removed but remove is disabled|remov\w* (?:está|foi) desabilitad",
     "Esta atualização obrigaria a remover um programa",
     "O Gurim nunca remove programas para atualizar outros. Atualize o resto agora; normalmente isso se resolve sozinho "
     "em alguns dias.",
     [PULAR], (), "", ("dependencias",)),
    ("dependencias", r"unmet dep|dependências desencontradas|held broken packages|pacotes quebrados retidos|Unable to correct "
                     r"problems|Impossível corrigir problemas|cannot satisfy pre-dependencies|cannot see how to satisfy|"
                     r"Some packages could not be installed|tipo de erro dep-resolution-failed",
     "Falta uma peça que ainda não chegou ao repositório",
     "Um programa da lista precisa de outro em uma versão que ainda não foi publicada. É comum logo depois de uma "
     "atualização grande. Atualize o resto e deixe este para daqui a alguns dias.",
     [PULAR, _reparo("Reparar dependências", "pendentes")],
     (rf"(?m)^\s*({_NOME}) *: *(?:Depende|Depends|PreDepends)",), "pendentes", ()),
    ("permissao", r"(?:dpkg|E|Erro?): [^\n]*(?:Operation not permitted|Permission denied|Operação não permitida|Permissão "
                  r"negada)|unable to [^\n]*Operation not permitted",
     "Um arquivo do sistema está protegido contra mudança",
     "Nem o administrador consegue trocá-lo: algum programa ou comando (chattr +i) o bloqueou. O registro mostra qual é. O "
     "Gurim não tira essa proteção sozinho.",
     [REGISTRO, REPETIR], (), "", ("pendente",)),
    ("flatpak", r"error: (?:While pulling|Failed to install|Runtime .* not installed|.*Flatpak)|No such ref|Error (?:pulling|"
                r"deploying|updating)|flatpak[^\n]*corrupt",
     "Um app Flatpak não foi atualizado",
     "Os arquivos dele podem ter ficado incompletos. O reparo do Flatpak confere tudo e baixa o que falta. Os dados dos "
     "apps não são tocados.",
     [_reparo("Reparar o Flatpak", "flatpak"), REPETIR], (), "", ()),
    ("senha", r"Not authorized|Request dismissed|No authentication agent found|textual authentication agent|"
              r"tipo de erro not-authorized",
     "A senha de administrador não foi confirmada",
     "Nada foi alterado. Tente de novo e digite a sua senha de usuário. Se a janela da senha não aparece, saia da sessão "
     "e entre outra vez.",
     [REPETIR], (), "", ()),
    ("kernel-antigo", r"reinicie com o kernel mais recente|inicialização fora do padrão",
     "Reinicie antes de trocar de versão",
     "O computador ainda está usando um kernel anterior ao último instalado. Reinicie normalmente e repita. Nada foi "
     "alterado.",
     [REGISTRO], (), "", ()),
    ("ja-preparada", r"já existe uma (?:atualização|troca) preparada",
     "Já há uma versão nova pronta",
     "Ela entra quando você reiniciar o computador. Salve seu trabalho e reinicie.",
     [REGISTRO], (), "", ()),
    ("pendente", r"dpkg was interrupted|dpkg foi interrompido|dpkg --configure -a|(?:erro processando pacote|error processing "
                 r"package) |installed \S+ package \S+ script subprocess returned error|termine a instalação de pacotes "
                 r"pendentes|packages left unconfigured|tipo de erro (?:package-failed-to-configure|unfinished-transaction)",
     "Uma instalação ficou pela metade",
     "Os arquivos foram copiados, mas falta terminar a configuração. Enquanto isso, nenhuma outra atualização passa. O "
     "reparo termina sem remover nada.",
     [_reparo("Reparar e tentar de novo", "pendentes"), _reparo("Reinstalar os programas citados", "reinstalar"), PULAR],
     (rf"(?:erro processando pacote|error processing package) ({_NOME})(?::\w+)? \(",
      rf"/var/lib/dpkg/info/({_NOME})(?::\w+)?\.(?:postinst|preinst|prerm|postrm)"), "pendentes", ()),
]


def _pacotes(texto, padroes):
    achados = []
    for padrao in padroes:
        for m in re.finditer(padrao, texto):
            if m.group(1) not in achados:
                achados.append(m.group(1))
    return achados


def _dos_discos(texto):
    """Achados do gurim_saude.py ("gurim-disco: {json}") viram problemas com botão."""
    for linha in re.findall(r"(?m)^gurim-disco: (\{.*\})$", texto):
        try:
            a = json.loads(linha)
        except ValueError:
            continue
        if a.get("nivel") == "impede":
            yield problema_do_disco(a)


def problema_do_disco(a):
    acoes = []
    if a["acao"] == "liberar":
        acoes.append(("Conferir e liberar a gravação", ("reparar", "gravacao", [a["ponto"]])))
    if a["acao"] == "banco":
        acoes += [("Recuperar o registro", ("reparar", "banco", [])), SNAPSHOTS]
    if a["id"] in ("espaco", "arquivos"):
        acoes += [KERNELS if a["ponto"] == "/boot" else LIMPEZA, SNAPSHOTS]
    return {"id": a["id"], "titulo": a["titulo"], "texto": a["texto"], "acoes": acoes or [REPETIR], "pacotes": [],
            "auto": "", "consertado": False}


def diagnosticar(registro):
    """Problemas da última tentativa, o mais específico no lugar do genérico. Sem nada conhecido: reparo geral."""
    registro = registro or ""
    ultima = registro.rsplit(NOVA_TENTATIVA, 1)[-1]
    discos = list(_dos_discos(registro))
    if discos:
        return discos
    achados = _procurar(ultima) or _procurar(registro)
    if not achados and re.search(r"(?m)^(?:E|Erro?|dpkg|error):", registro):
        achados = [{"id": "desconhecido", "titulo": "O instalador parou com um erro que o Gurim não conhece",
                    "texto": "O reparo geral termina o que ficou pela metade e acerta dependências, sem remover nada. A "
                             "mensagem completa está na aba Registro: copie-a se for pedir ajuda.",
                    "acoes": [_acao(_reparo("Reparar e tentar de novo", "pendentes"), []), REGISTRO, SNAPSHOTS],
                    "pacotes": [], "auto": "pendentes", "consertado": False}]
    if "gurim-reparo: consertado" in registro:
        for p in achados:
            p["consertado"] = True
    return achados


def _acao(par, pacotes):
    rotulo, acao = par
    if acao[0] == "reparar" and acao[2] is None:
        acao = ("reparar", acao[1], pacotes if acao[1] in ("reinstalar", "sobrescrever") else [])
    return rotulo, acao


def _procurar(texto):
    achados, fora = [], set()
    for ident, padrao, titulo, explica, acoes, padroes, auto, substitui in CATALOGO:
        if not re.search(padrao, texto):
            continue
        fora.update(substitui)
        pacotes = _pacotes(texto, padroes)
        botoes = [_acao(a, pacotes) for a in acoes
                  if pacotes or a[1][0] != "reparar" or a[1][1] not in ("reinstalar", "sobrescrever")]
        if not pacotes:   # sem saber quais, "pular" não tem o que tirar
            botoes = [b for b in botoes if b[1][0] != "pular"] or [REPETIR]
        achados.append({"id": ident, "titulo": titulo, "texto": explica, "acoes": botoes, "pacotes": pacotes,
                        "auto": auto, "consertado": False})
    return [p for p in achados if p["id"] not in fora]


def automaticos(registro):
    """Consertos que o ajudante pode fazer sozinho, em ordem, sem repetir."""
    saida = []
    for p in diagnosticar(registro):
        if p["auto"]:
            item = " ".join([p["auto"], *(p["pacotes"] if p["auto"] == "reinstalar" else [])])
            if item != "reinstalar" and item not in saida:
                saida.append(item)
    return saida


if __name__ == "__main__":
    if len(sys.argv) == 3 and sys.argv[1] == "automaticos":
        with open(sys.argv[2], encoding="utf-8", errors="replace") as f:
            print("\n".join(automaticos(f.read())))
    else:
        print(__doc__, file=sys.stderr)
        sys.exit(2)
