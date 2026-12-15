"""Analises adicionais do mercado sem inferir relogios, rotas ou etapas."""

import json

import numpy as np
import pandas as pd


NAO_DECLARADO = "Não declarado"


def catalogar_mensagens(messages):
    result = messages.copy()
    records = []
    for value in result.Mensagem:
        try:
            parsed = json.loads(value)
        except (ValueError, TypeError):
            parsed = {}
        if not isinstance(parsed, dict):
            parsed = {}
        records.append({label: parsed.get(key).strip() if isinstance(parsed.get(key), str)
                        and parsed.get(key).strip() else NAO_DECLARADO
                        for key, label in (("fase", "Etapa"), ("ciclo", "Ciclo"), ("performative", "Ato"))})
    for column in ("Etapa", "Ciclo", "Ato"):
        result[column] = [record[column] for record in records]
    result["Etapa"] = result.Etapa.replace({"negociacao": "Negociação", "operacao": "Operação"})
    return result


def preparar_pares_radio(table):
    required = ["name_i", "name_j", "distance_m", "per", "adjacent"]
    missing = [name for name in required if name not in table]
    if missing:
        raise ValueError("Pares de rádio: colunas ausentes: " + ", ".join(missing))
    result = table.copy()
    for column in ("name_i", "name_j"):
        if result[column].isna().any() or result[column].str.strip().eq("").any():
            raise ValueError("Pares de rádio: identificador vazio.")
    for column in ("distance_m", "per", "adjacent"):
        result[column] = pd.to_numeric(result[column], errors="coerce")
        if not np.isfinite(result[column]).all():
            raise ValueError(f"Pares de rádio: {column} inválido.")
    if (result.distance_m.lt(0).any() or not result.per.between(0, 1).all()
            or not result.adjacent.isin([0, 1]).all()):
        raise ValueError("Pares de rádio: distância negativa, PER fora de [0, 1] ou adjacent diferente de 0/1.")
    result["Enlace"] = result.adjacent.map({1: "Adjacente", 0: "Somente avaliado"})
    return result.sort_values("distance_m").reset_index(drop=True)


def resumo_ciclos_rastreio(table):
    required = ["ciclo", "dropped"]
    if any(column not in table for column in required):
        raise ValueError("Rastreio sem as colunas ciclo e dropped.")
    result = table.copy()
    dropped = pd.to_numeric(result.dropped, errors="coerce")
    if not dropped.isin([0, 1]).all():
        raise ValueError("Rastreio: dropped deve ser 0 ou 1 em cada mensagem.")
    result["Descartadas"] = dropped
    result["Ciclo"] = result.ciclo.fillna(NAO_DECLARADO).replace("", NAO_DECLARADO)
    summary = result.groupby("Ciclo").agg(Enviadas=("Descartadas", "size"),
                                          Descartadas=("Descartadas", "sum")).reset_index()
    summary["Entregues"] = summary.Enviadas - summary.Descartadas
    return summary


def distribuicao_empirica(values):
    numeric = pd.to_numeric(values, errors="coerce")
    samples = np.sort(numeric[np.isfinite(numeric) & numeric.ge(0)].to_numpy())
    return samples, np.arange(1, len(samples) + 1) / len(samples) if len(samples) else np.array([])
