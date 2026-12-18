"""Pacotes de resultados TTESO. Nao extrai arquivos nem executa conteudo."""

from dataclasses import dataclass, field
from io import BytesIO
import json
import re
import stat
import zipfile
import zlib

from utils.mercado import ARQUIVOS
from utils.mercado_figuras import validar_figura_png


MAX_COMPACTADO = 200 * 1024 * 1024
MAX_EXPANDIDO = 256 * 1024 * 1024
MAX_ARQUIVO = 128 * 1024 * 1024
MAX_ENTRADAS = 512
MAX_DOCUMENTO = 1024 * 1024
DOCUMENTOS = {"leia-me.md", "dicionario_de_dados.md", "metadados.json"}
CENARIOS = {"baseline": "Baseline", "negociado": "Negociado"}
ELETRICOS = {
    f"{prefix}_{case}.{extension}": (label, extension)
    for case, label in CENARIOS.items()
    for prefix, extension in (("result", "csv"), ("topologia", "json"))
}
COMUNICACAO = {
    "results_comunicacao.csv", "msg_trace.csv", "tscc_links.csv",
    "config.json", "links.json", "posicoes.json",
}


@dataclass
class PacoteMercado:
    comerciais: dict = field(default_factory=dict)
    eletricos: dict = field(default_factory=dict)
    avisos: list = field(default_factory=list)
    inventario: list = field(default_factory=list)
    comunicacao: dict = field(default_factory=dict)
    figuras: dict = field(default_factory=dict)
    documentos: dict = field(default_factory=dict)


def nome_execucao_declarado(texto):
    """Identifica a execução somente quando há um nome textual em metadados.json."""
    if texto is None:
        return None
    try:
        metadata = json.loads(texto)
    except (ValueError, RecursionError):
        return None
    value = metadata.get("execucao") if isinstance(metadata, dict) else None
    if not isinstance(value, str) or not value.strip() or not value.strip().isprintable():
        return None
    return value.strip()


def _caminho(info):
    raw = info.orig_filename
    if "\x00" in raw:
        raise ValueError("ZIP contém nome de arquivo com caractere nulo.")
    name = raw.replace("\\", "/")
    if name.startswith("/") or re.match(r"^[A-Za-z]:", name):
        raise ValueError(f"Caminho absoluto não permitido no ZIP: {raw}")
    parts = name.rstrip("/").split("/")
    if any(part in ("", ".", "..") or ":" in part for part in parts):
        raise ValueError(f"Caminho inseguro ou ambíguo no ZIP: {raw}")
    mode = stat.S_IFMT(info.external_attr >> 16)
    if mode not in (0, stat.S_IFREG, stat.S_IFDIR):
        raise ValueError(f"Links e arquivos especiais não são permitidos no ZIP: {raw}")
    if info.flag_bits & 1:
        raise ValueError("ZIP protegido por senha não é aceito.")
    if info.compress_type not in (zipfile.ZIP_STORED, zipfile.ZIP_DEFLATED):
        raise ValueError("ZIP deve utilizar armazenamento sem compressão ou Deflate.")
    return tuple(parts), info.is_dir() or name.endswith("/")


def _ler_membro(archive, info):
    result = BytesIO()
    with archive.open(info) as stream:
        while True:
            chunk = stream.read(min(1024 * 1024, MAX_ARQUIVO + 1 - result.tell()))
            if not chunk:
                break
            result.write(chunk)
            if result.tell() > MAX_ARQUIVO:
                raise ValueError("Arquivo excede o limite de tamanho descompactado.")
    if result.tell() != info.file_size:
        raise ValueError(f"Tamanho inconsistente no ZIP: {info.filename}")
    return result.getvalue()


def ler_pacote_mercado(content):
    if len(content) > MAX_COMPACTADO:
        raise ValueError("ZIP excede o limite de 200 MiB compactados.")
    result = PacoteMercado()
    try:
        with zipfile.ZipFile(BytesIO(content)) as archive:
            entries = archive.infolist()
            if len(entries) > MAX_ENTRADAS:
                raise ValueError("ZIP excede o limite de 512 entradas.")
            paths, recognized, roots = set(), [], set()
            documents = []
            expanded, ignored = 0, 0
            for info in entries:
                parts, directory = _caminho(info)
                path = "/".join(parts).casefold()
                if path in paths:
                    raise ValueError(f"Caminho duplicado ou ambíguo no ZIP: {info.filename}")
                paths.add(path)
                expanded += info.file_size
                if info.file_size > MAX_ARQUIVO or expanded > MAX_EXPANDIDO:
                    raise ValueError("ZIP excede os limites descompactados: 128 MiB por arquivo e 256 MiB no total.")
                if directory:
                    continue
                # Raw copies are not inputs, but still undergo all safety/size checks.
                if "bruto" in {part.casefold() for part in parts[:-1]}:
                    ignored += 1
                    continue
                name = parts[-1].casefold()
                if name in DOCUMENTOS:
                    documents.append((info, name, tuple(part.casefold() for part in parts[:-1])))
                    continue
                parent = parts[-2].casefold() if len(parts) >= 2 else ""
                figure = parent == "figuras" and name.endswith(".png")
                known = name in ARQUIVOS or name in ELETRICOS or name in COMUNICACAO or figure
                expected = "figuras" if figure else "mercado" if name in ARQUIVOS else "eletrico" if name in ELETRICOS else "comunicacao"
                # Generic metadata names outside comunicacao/ are not communication inputs.
                if name in COMUNICACAO and parent != "comunicacao":
                    ignored += 1
                    continue
                if known and parent != expected:
                    raise ValueError(f"{info.filename}: local esperado {expected}/{name}.")
                if known:
                    roots.add(tuple(part.casefold() for part in parts[:-2]))
                    recognized.append((info, name, parent))
                else:
                    ignored += 1
            if len(roots) > 1:
                raise ValueError("ZIP contém mais de uma pasta de resultados. Envie somente uma execução por pacote.")
            if not recognized:
                raise ValueError("Nenhum resultado reconhecido. O ZIP deve conter mercado/, eletrico/ ou comunicacao/ com os nomes esperados.")
            # Validate every member's metadata before decompressing any selected file.
            for info, name, parent in recognized:
                data = _ler_membro(archive, info)
                if parent == "figuras":
                    try:
                        result.figuras[name] = validar_figura_png(data)
                    except ValueError as error:
                        result.avisos.append(f"{info.filename}: {error} Figura não aplicada.")
                        continue
                    role = "Figura exportada"
                elif parent == "mercado":
                    result.comerciais[name] = data
                    role = "Comercial"
                elif parent == "comunicacao":
                    result.comunicacao[name] = data
                    role = "Comunicação"
                else:
                    label, extension = ELETRICOS[name]
                    result.eletricos.setdefault(label, {})[extension] = data
                    role = label
                result.inventario.append({"Arquivo": info.filename, "Uso": role, "Bytes": len(data)})
            for info, name, root in documents:
                if root not in roots:
                    ignored += 1
                    continue
                if info.file_size > MAX_DOCUMENTO:
                    result.avisos.append(f"{info.filename}: documento excede 1 MiB e não foi exibido.")
                    continue
                try:
                    data = _ler_membro(archive, info)
                    result.documentos[name] = data.decode("utf-8-sig")
                except (ValueError, zipfile.BadZipFile, EOFError, OSError, zlib.error):
                    result.avisos.append(f"{info.filename}: documento inválido ou não legível em UTF-8.")
                    continue
                result.inventario.append({"Arquivo": info.filename, "Uso": "Documentação da execução", "Bytes": len(data)})
            missing = [name for name in ARQUIVOS if name not in result.comerciais]
            if missing:
                result.avisos.append("Arquivos comerciais ausentes: " + ", ".join(missing) + ". As análises correspondentes permanecem indisponíveis.")
            for label, pair in result.eletricos.items():
                if set(pair) != {"csv", "json"}:
                    result.avisos.append(f"{label}: par CSV/JSON incompleto no pacote.")
            if not result.eletricos:
                result.avisos.append("Pacote sem cenários elétricos; a comparação elétrica está indisponível.")
            if ignored:
                result.avisos.append(f"{ignored} arquivo(s) fora dos caminhos de análise foram ignorados, incluindo eventuais cópias em bruto/. Nenhum conteúdo adicional foi executado.")
    except (zipfile.BadZipFile, zipfile.LargeZipFile, EOFError, RuntimeError, NotImplementedError, OSError, zlib.error) as error:
        raise ValueError(f"Não foi possível ler o pacote ZIP: {error}") from error
    return result
