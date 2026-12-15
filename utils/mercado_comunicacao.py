"""Preparacao da comunicacao do pacote, sem inferir relogios ou cenarios."""

from dataclasses import dataclass
from io import BytesIO, StringIO
import csv
import math

import pandas as pd

from utils.comunicacao import (
    calcular_kpis, expandir_mensagens, ler_resultados_comunicacao,
    preparar_tabela_temporal, validar_resultados_comunicacao,
)
from utils.comunicacao_metadados import MetadadosComunicacao, ler_metadado
from utils.analises_comunicacao_mercado import catalogar_mensagens


SEGUNDOS = "Segundos"
INTERVALOS = "Índice de intervalo"


def converter_tempo_comunicacao(raw, referencia=SEGUNDOS, minutos=15):
    result = raw.copy(deep=True)
    if referencia not in (SEGUNDOS, INTERVALOS):
        raise ValueError("Referência temporal não reconhecida.")
    times = pd.to_numeric(result["Tempo"], errors="coerce")
    if referencia == INTERVALOS:
        try:
            duration = float(minutos)
        except (ValueError, TypeError):
            raise ValueError("A duração do intervalo deve ser positiva e finita.") from None
        if isinstance(minutos, bool) or not math.isfinite(duration) or duration <= 0:
            raise ValueError("A duração do intervalo deve ser positiva e finita.")
        if not times.eq(times.round()).all():
            raise ValueError("Índices de intervalo devem ser inteiros.")
        times = times * duration * 60
    if not times.map(lambda value: pd.notna(value) and math.isfinite(value) and value >= 0).all():
        raise ValueError("Tempo deve conter valores finitos e não negativos.")
    result["Tempo"] = times
    return result


def ler_tabela_comunicacao(content):
    header = next(csv.reader(StringIO(content.decode("utf-8-sig"))), [])
    if len({column.strip() for column in header}) != len(header):
        raise ValueError("Cabeçalhos duplicados na tabela de comunicação.")
    return ler_resultados_comunicacao(BytesIO(content))


def ler_adicionais_comunicacao(files):
    extras, warnings = {}, []
    for name in ("msg_trace.csv", "tscc_links.csv"):
        if name in files:
            try:
                extras[name] = ler_tabela_comunicacao(files[name])
            except (ValueError, UnicodeError) as error:
                warnings.append(f"{name}: {error} Tabela adicional não aplicada.")
    return extras, warnings


@dataclass
class ComunicacaoMercado:
    originais: pd.DataFrame
    temporal: pd.DataFrame
    mensagens: pd.DataFrame
    indicadores: dict
    metadados: MetadadosComunicacao
    avisos: list
    adicionais: dict


def preparar_comunicacao_mercado(files, referencia=SEGUNDOS, minutos=15):
    if "results_comunicacao.csv" not in files:
        raise ValueError("results_comunicacao.csv ausente da pasta comunicacao/.")
    raw = ler_tabela_comunicacao(files["results_comunicacao.csv"])
    errors = validar_resultados_comunicacao(raw)
    if errors:
        raise ValueError(" ".join(errors))
    converted = converter_tempo_comunicacao(raw, referencia, minutos)
    temporal = preparar_tabela_temporal(converted)
    messages = expandir_mensagens(temporal)
    warnings = list(messages.attrs.get("avisos", []))
    metadata = MetadadosComunicacao()
    for kind in ("config", "links", "posicoes"):
        name = kind + ".json"
        if name not in files:
            continue
        try:
            setattr(metadata, kind, ler_metadado(files[name], kind))
        except (ValueError, UnicodeError) as error:
            warnings.append(f"{name}: {error} Metadado não aplicado.")
    messages = catalogar_mensagens(metadata.associar(messages))
    kpis = calcular_kpis(temporal, messages)
    warnings.extend(kpis["avisos"])
    warnings.extend(metadata.diagnosticar(temporal, messages))
    if not metadata.links:
        warnings.append("Sem enlaces declarados em links.json; tecnologias não foram inferidas de nomes, barras ou tscc_links.csv.")
    if not metadata.posicoes:
        warnings.append("Sem coordenadas declaradas em posicoes.json; mapa de comunicação indisponível.")
    extras, extra_warnings = ler_adicionais_comunicacao(files)
    warnings.extend(extra_warnings)
    return ComunicacaoMercado(raw, temporal, messages, kpis, metadata, list(dict.fromkeys(warnings)), extras)
