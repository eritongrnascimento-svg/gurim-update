#!/usr/bin/env python3
"""Verifica o índice OTA por HTTPS, usando uma chave previamente confiável."""
import argparse
from datetime import UTC, datetime, timedelta
import fcntl
import hashlib
import json
import os
from pathlib import Path
import subprocess
import tempfile
from urllib.parse import urlsplit
from urllib.request import HTTPRedirectHandler, build_opener


class SomenteHttps(HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        origem, destino = urlsplit(req.full_url), urlsplit(newurl)
        if (destino.scheme != "https" or destino.hostname != origem.hostname
                or destino.port != origem.port or destino.username is not None):
            raise ValueError("O servidor tentou redirecionar o OTA para outro endereço.")
        return super().redirect_request(req, fp, code, msg, headers, newurl)


def baixar(url, limite):
    if urlsplit(url).scheme != "https":
        raise ValueError("O endereço OTA precisa usar HTTPS.")
    with build_opener(SomenteHttps()).open(url, timeout=15) as resposta:
        dados = resposta.read(limite + 1)
    if len(dados) > limite:
        raise ValueError("O arquivo excede o tamanho permitido.")
    return dados


def objeto_sem_repeticao(pares):
    resultado = {}
    for chave, valor in pares:
        if chave in resultado:
            raise ValueError(f"Campo repetido no índice OTA: {chave}")
        resultado[chave] = valor
    return resultado


def verificar(indice, assinatura, chave, trabalho):
    chave = chave.resolve(strict=True)
    with tempfile.TemporaryDirectory(prefix="ota-verificar-", dir=trabalho) as pasta:
        isolado = Path(pasta)
        dados = isolado / "canais.json"
        sig = isolado / "canais.json.asc"
        dados.write_bytes(indice)
        sig.write_bytes(assinatura)
        subprocess.run(
            ["gpgv", "--homedir", pasta, "--keyring", str(chave), str(sig), str(dados)],
            check=True, capture_output=True, timeout=15,
        )
    conteudo = json.loads(indice, object_pairs_hook=objeto_sem_repeticao)
    if not isinstance(conteudo, dict) or conteudo.get("esquema") != 1:
        raise ValueError("Esquema do índice OTA desconhecido.")
    data = datetime.fromisoformat(conteudo["gerado"])
    if data.utcoffset() is None:
        raise ValueError("O índice precisa indicar o fuso horário.")
    canais = conteudo["canais"]
    for canal in ("recente", "estavel"):
        entrada = canais[canal]
        if not isinstance(entrada, dict) or not isinstance(entrada.get("versao"), str) or not entrada["versao"]:
            raise ValueError(f"Canal inválido: {canal}")
    return conteudo


def proteger_indice(conteudo, indice, estado, agora=None):
    """Recebe somente metadados já verificados com a chave local."""
    agora = agora or datetime.now(UTC)
    gerado = datetime.fromisoformat(conteudo["gerado"])
    expira = datetime.fromisoformat(conteudo["expira"])
    if gerado.utcoffset() is None or expira.utcoffset() is None:
        raise ValueError("O índice OTA precisa indicar o fuso horário.")
    if gerado > agora + timedelta(minutes=5) or expira <= agora or expira <= gerado:
        raise ValueError("O índice OTA está expirado ou tem datas inválidas.")
    atual = gerado.astimezone(UTC).isoformat()
    digest = hashlib.sha256(indice).hexdigest()
    estado.mkdir(mode=0o700, parents=True, exist_ok=True)
    with (estado / "indice.lock").open("a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        registro = estado / "indice.json"
        if registro.exists():
            anterior = json.loads(registro.read_bytes())
            if gerado < datetime.fromisoformat(anterior["gerado"]):
                raise ValueError("O servidor ofereceu um índice OTA mais antigo que o já aceito.")
            if atual == anterior["gerado"] and digest != anterior["sha256"]:
                raise ValueError("O índice OTA mudou sem uma nova data de publicação.")
            if atual == anterior["gerado"]:
                return
        with tempfile.NamedTemporaryFile(mode="w", dir=estado, prefix=".indice-", delete=False) as f:
            temporario = Path(f.name)
            try:
                json.dump({"gerado": atual, "sha256": digest}, f)
                f.flush()
                os.fsync(f.fileno())
                os.replace(temporario, registro)
            finally:
                temporario.unlink(missing_ok=True)


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--base", default="https://dl.gurimos.cloud/gurim")
    parser.add_argument("--chave", required=True, type=Path)
    parser.add_argument("--trabalho", required=True, type=Path)
    modo = parser.add_mutually_exclusive_group(required=True)
    modo.add_argument("--estado", type=Path, help="Diretório persistente do índice de produção aceito")
    modo.add_argument("--teste", action="store_true", help="Somente a rota de teste, sem estado de produção")
    args = parser.parse_args(argv)
    if args.teste and urlsplit(args.base.rstrip("/")).path != "/gurim/teste-recovery":
        parser.error("--teste só pode apontar para /gurim/teste-recovery")
    base = args.base.rstrip("/")
    try:
        indice = baixar(base + "/canais.json", 256 * 1024)
        assinatura = baixar(base + "/canais.json.asc", 32 * 1024)
        resultado = verificar(indice, assinatura, args.chave, args.trabalho)
        if args.estado:
            proteger_indice(resultado, indice, args.estado)
    except subprocess.CalledProcessError:
        parser.exit(1, "Falha: assinatura do índice OTA inválida.\n")
    except (OSError, ValueError, KeyError, TypeError, subprocess.TimeoutExpired) as erro:
        parser.exit(1, f"Falha no teste OTA: {erro}\n")
    for canal in ("recente", "estavel"):
        print(f"{canal}: {resultado['canais'][canal]['versao']}")


if __name__ == "__main__":
    main()
