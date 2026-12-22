"""Gurim Update: transforma a simulação do apt em uma explicação que qualquer pessoa entende.

explicar(res, contexto) não toca no sistema: recebe o que simular_selecao() achou e devolve
  {"situacao": "certo" | "atencao" | "impede", "titulo", "frase", "blocos": [(titulo, [linhas])],
   "problemas": [...], "botao": texto ou "", "resumo": uma linha para o rodapé}
A lista técnica (pacotes e versões) continua disponível, fechada, na janela.
"""
import glob
import json
import os
import subprocess

SNAPSHOTS = "/run/gurim-snapshots.json"
# grupo -> o que a pessoa vai notar
EFEITO = {
    "kernel": "Kernel: o núcleo do sistema. O atual continua guardado; se o novo não ligar bem, escolha o anterior em "
              "“Opções avançadas” ao ligar o computador.",
    "nvidia": "Driver NVIDIA: jogos e vídeo usam o novo só depois de reiniciar.",
    "plasma": "Área de trabalho: painéis e janelas podem piscar ou ficar estranhos até você reiniciar.",
    "graficos": "Vídeo: vale para os programas abertos depois da atualização.",
    "base": "Base do sistema: partida, rede e som. A internet ou o som podem cair por alguns segundos.",
    "integrados": "Gurim Teclado e Gurim Jogos: suas preferências ficam.",
    "apps": "Programas: feche e abra de novo os que estiverem em uso para pegar a versão nova.",
}
REINICIA = {"kernel": "o kernel", "nvidia": "o driver de vídeo", "plasma": "a área de trabalho",
            "graficos": "o vídeo", "base": "a base do sistema"}


def tamanho(b):
    b = max(0, b)
    for limite, nome in ((2 ** 30, "GB"), (2 ** 20, "MB")):
        if b >= limite:
            return f"{b / limite:.1f} {nome}".replace(".", ",")
    return f"{b / 1024:.0f} KB"


def quantos(n, um, varios):
    return f"{n} {um if n == 1 else varios}"


def bateria():
    """Porcentagem se o notebook está descarregando, ou None."""
    for pasta in glob.glob("/sys/class/power_supply/*"):
        def ler(nome):
            try:
                with open(os.path.join(pasta, nome), encoding="utf-8") as f:
                    return f.read().strip()
            except OSError:
                return ""
        if ler("type") == "Battery" and ler("scope") != "Device" and ler("status") == "Discharging":
            return int(ler("capacity")) if ler("capacity").isdigit() else None
    return None


def rede():
    """full, portal, limited, none ou unknown (NetworkManager)."""
    try:
        return subprocess.run(["nmcli", "-t", "networking", "connectivity"], capture_output=True, text=True,
                              timeout=10, env={**os.environ, "LC_ALL": "C"}).stdout.strip() or "unknown"
    except (OSError, subprocess.SubprocessError):
        return "unknown"


def snapshot_ligado():
    try:
        with open(SNAPSHOTS, encoding="utf-8") as f:
            return bool(json.load(f).get("automatico"))
    except (OSError, ValueError):
        return False


def contexto():
    return {"bateria": bateria(), "rede": rede(), "snapshot": snapshot_ligado(),
            "reinicio": os.path.exists("/run/reboot-required")}


def _problema(ident, titulo, texto, acoes=()):
    return {"id": ident, "titulo": titulo, "texto": texto, "acoes": list(acoes), "pacotes": [], "consertado": False}


def explicar(res, ctx):
    """res: simular_selecao(); ctx: contexto()."""
    impede, atencao = list(res.get("problemas", [])), []
    itens = [(g, i) for g, lista in res["mudancas"].items() for i in lista]
    novos = [i for _g, i in itens if not i[1]]
    mais_novos = len(itens) - len(novos)
    apps = len(res["flatpak"]) + len(res["gurim"])
    baixa, usa, livre = res["download"], res.get("espaco", 0), res.get("livre")

    if ctx["rede"] in ("none", "limited", "portal") and (baixa or apps):
        portal = ctx["rede"] == "portal"
        impede.append(_problema(
            "rede", "A rede pede login" if portal else "O computador está sem internet",
            "Abra o navegador, entre na rede e tente de novo." if portal else
            "É preciso baixar arquivos. Confira o Wi-Fi ou o cabo.", [("Abrir as configurações de rede", ("abrir", "rede"))]))
    # o apt guarda o download e descompacta ao lado: precisa caber tudo, com folga
    if livre is not None and itens and livre < baixa + max(0, usa) + 500 * 2 ** 20:
        impede.append(_problema(
            "espaco", "Não vai caber no disco",
            f"Precisa de cerca de {tamanho(baixa + max(0, usa) + 500 * 2 ** 20)} livres e há {tamanho(livre)}. Use a aba "
            "Limpeza, esvazie a lixeira ou apague snapshots antigos.",
            [("Abrir a aba Limpeza", ("aba", "Limpeza")), ("Ver os snapshots", ("aba", "Snapshots"))]))
    if ctx["bateria"] is not None and ctx["bateria"] < 30:
        atencao.append(f"A bateria está em {ctx['bateria']}%. Ligue o carregador: se o computador apagar no meio, a "
                       "atualização fica pela metade.")
    if ctx["reinicio"] and "kernel" in res["mudancas"]:
        atencao.append("Uma atualização anterior ainda espera você reiniciar. O ideal é reiniciar antes desta.")
    atencao += [f"{a['titulo']}. {a['texto']}" for a in res.get("avisos", [])]
    if res.get("deixados"):
        atencao.append("Ficaram de fora, porque não dá para atualizar agora: " + ", ".join(res["deixados"]) +
                       ". Isso costuma se resolver em alguns dias; o que você já tem continua funcionando.")
    if res["fora"]:
        nomes = res.get("nomes", {})
        atencao.append("Os programas escolhidos precisam atualizar junto peças de: " +
                       ", ".join(sorted({nomes.get(g, g) for _n, g in res["fora"]})) + ".")

    muda = []
    if mais_novos:
        muda.append(quantos(mais_novos, "item do sistema fica mais novo", "itens do sistema ficam mais novos") + ".")
    if novos:
        muda.append(quantos(len(novos), "item novo entra", "itens novos entram") + " porque os programas atualizados "
                    "precisam " + ("dele" if len(novos) == 1 else "deles") + ".")
    if apps:
        muda.append(quantos(apps, "aplicativo atualizado: ", "aplicativos atualizados: ") +
                    ", ".join(i[0] for i in (res["gurim"] + res["flatpak"])[:6]) + (" e outros" if apps > 6 else "") + ".")
    muda += ["Nenhum programa é removido.", "Seus arquivos, senhas e configurações não mudam."]
    blocos = [("O que vai mudar", muda)]
    notar = [EFEITO[g] for g in EFEITO if g in res["mudancas"]]
    if notar:
        blocos.append(("O que você vai notar", notar))
    if itens:
        disco = (f"Baixa {tamanho(baixa)}" if baixa else "Já está tudo baixado") + (
            f" e ocupa mais {tamanho(usa)}" if usa > 2 ** 20 else f" e libera {tamanho(-usa)}" if usa < -2 ** 20 else "")
        blocos.append(("Download e espaço", [disco + (f". Você tem {tamanho(livre)} livres." if livre is not None else ".")]))
    partes = [REINICIA[g] for g in REINICIA if g in res["mudancas"]]
    blocos.append(("Precisa reiniciar?", [
        "Sim, quando puder: muda " + ", ".join(partes) + ". O Gurim não reinicia sozinho." if partes else "Não."]))
    if itens:
        blocos.append(("Se algo der errado", [
            "O Gurim tira um snapshot antes de começar. Dá para voltar tudo na aba Snapshots." if ctx["snapshot"] else
            "Os snapshots automáticos estão desligados: não haverá cópia do sistema para voltar. Ligue na aba Snapshots.",
            "As falhas mais comuns são consertadas sozinhas. Se sobrar alguma, uma janela explica e mostra os botões."]))

    total = mais_novos + len(novos) + apps
    if impede:
        r = {"situacao": "impede", "titulo": "Ainda não dá para atualizar",
             "frase": "Resolva o que está abaixo primeiro. Nada foi alterado.", "botao": "",
             "resumo": "Não dá para atualizar ainda: " + impede[0]["titulo"][0].lower() + impede[0]["titulo"][1:] + "."}
    elif not total:
        r = {"situacao": "impede", "titulo": "Não há nada para atualizar",
             "frase": "Marque pelo menos um grupo na lista.", "botao": "", "resumo": "Nada selecionado."}
    elif atencao or "kernel" in res["mudancas"] or "nvidia" in res["mudancas"] or "plasma" in res["mudancas"]:
        r = {"situacao": "atencao", "titulo": "Pode atualizar, com atenção",
             "frase": "Conferi tudo e a atualização deve dar certo. Leia os pontos abaixo antes.",
             "botao": "Atualizar agora", "resumo": "Conferido: pode atualizar, com atenção"}
    else:
        r = {"situacao": "certo", "titulo": "Tudo certo para atualizar",
             "frase": "Conferi a seleção, o disco e a internet. Nenhum problema encontrado.",
             "botao": "Atualizar agora", "resumo": "Conferido: tudo certo para atualizar"}
    if r["botao"] and baixa:
        r["resumo"] += f" · baixa {tamanho(baixa)}"
    return {**r, "atencao": atencao, "problemas": impede, "blocos": blocos if total else []}


def em_texto(e):
    """Para o terminal e o registro."""
    linhas = [e["titulo"].upper(), e["frase"]]
    for p in e["problemas"]:
        linhas += ["", "✗ " + p["titulo"], "  " + p["texto"]]
    linhas += (["", "Atenção:"] + ["  ! " + a for a in e["atencao"]]) if e["atencao"] else []
    for titulo, itens in e["blocos"]:
        linhas += ["", titulo] + ["  • " + i for i in itens]
    return "\n".join(linhas)
