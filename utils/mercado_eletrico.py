"""Comparacao eletrica do mercado sem modificar os calculos QEE da ARGOS."""

from dataclasses import dataclass
from io import BytesIO
import re

import numpy as np
import pandas as pd

from modules.network.cosim_loader import load_topology_json
from utils.vinculo_arquivos import calcular_sha256_upload, carregar_json_upload, validar_vinculo


VOLTAGE = re.compile(r"^DSS-[^.]+\.Bus-(.+)-V([123])_pu$", re.I)
POWER = re.compile(r"^DSS-[^.]+\.Load-(.+)-P_kw$", re.I)
TAP = re.compile(r"^DSS-[^.]+\.RegControl-(.+)-tap$", re.I)


@dataclass
class CasoEletricoMercado:
    tensoes: pd.DataFrame
    potencias: pd.DataFrame
    taps: pd.DataFrame
    ausentes: list
    dados: pd.DataFrame


def ler_caso_eletrico(csv_content, json_content):
    data = carregar_json_upload(BytesIO(json_content))
    validar_vinculo(data, calcular_sha256_upload(BytesIO(csv_content)))
    graph = load_topology_json(BytesIO(json_content))
    df = pd.read_csv(BytesIO(csv_content), encoding="utf-8-sig")
    if df.empty:
        raise ValueError("CSV elétrico sem amostras.")
    # This contract exports calendar timestamps, not the market interval index.
    if pd.to_numeric(df.iloc[:, 0], errors="coerce").notna().all():
        raise ValueError("A comparação elétrica requer datas na primeira coluna, não índices numéricos.")
    dates = pd.to_datetime(df.iloc[:, 0], format="mixed", errors="coerce")
    if dates.isna().any() or dates.duplicated().any() or not dates.is_monotonic_increasing:
        raise ValueError("Datas elétricas inválidas, duplicadas ou fora de ordem.")
    elements = {item["name"].casefold(): item for item in graph.metadata.get("elements", []) if item.get("type", "").casefold() == "load"}
    voltages, powers, taps, absent = [], [], [], []
    for column in df.columns[1:]:
        vm, pm, tm = VOLTAGE.match(column), POWER.match(column), TAP.match(column)
        if not (vm or pm or tm):
            continue
        values = pd.to_numeric(df[column], errors="coerce")
        if (df[column].notna() & values.isna()).any() or np.isinf(values).any():
            raise ValueError(f"{column}: amostra numérica inválida.")
        if vm:
            node, phase = vm.group(1).lower(), int(vm.group(2))
            if node not in graph.nodes:
                raise ValueError(f"Barra {node} ausente da topologia.")
            declared = graph.nodes[node].metadata.get("nodes")
            if values.isna().all():
                if declared is not None and phase in declared:
                    raise ValueError(f"Barra {node}, fase {phase}: declarada existente, mas sem medições.")
                absent.append((node, "ABC"[phase-1]))
                continue
            if declared is not None and phase not in declared:
                raise ValueError(f"Barra {node}: medição em fase não declarada na topologia.")
            if values.lt(0).any():
                raise ValueError(f"{column}: magnitude de tensão negativa.")
            voltages.append(pd.DataFrame({"Tempo": dates, "node": node, "fase": "ABC"[phase-1], "pu": values}))
        elif pm:
            name = pm.group(1)
            element = elements.get(name.casefold())
            # Port_* and Load_* are explicit TTESO naming conventions, not generic DSS classes.
            kind = "Armazenamento" if name.lower().startswith("port_") else "Demanda líquida" if name.lower().startswith("load_") else "Carga"
            powers.append(pd.DataFrame({"Tempo": dates, "node": str(element["bus"]) if element else "Não vinculada",
                                        "elemento": name, "tipo": kind, "kW": values}))
        else:
            taps.append(pd.DataFrame({"Tempo": dates, "regulador": tm.group(1), "tap": values}))
    if not voltages:
        raise ValueError("Nenhuma magnitude de tensão em pu reconhecida.")
    concat = lambda items, cols: pd.concat(items, ignore_index=True) if items else pd.DataFrame(columns=cols)
    return CasoEletricoMercado(concat(voltages, []), concat(powers, ["Tempo", "node", "elemento", "tipo", "kW"]),
                              concat(taps, ["Tempo", "regulador", "tap"]), absent,
                              df)


def comparar_tensoes(casos, nodes=None, fases=None, inicio=None, fim=None):
    frames = []
    for name, case in casos.items():
        df = case.tensoes.copy()
        if nodes is not None:
            df = df[df.node.isin(nodes)]
        if fases is not None:
            df = df[df.fase.isin(fases)]
        if inicio is not None:
            df = df[df.Tempo.ge(inicio)]
        if fim is not None:
            df = df[df.Tempo.le(fim)]
        df["Cenário"] = name
        frames.append(df)
    return pd.concat(frames, ignore_index=True) if frames else pd.DataFrame(columns=["Tempo", "node", "fase", "pu", "Cenário"])


def resumo_tensoes(df, minimo=.97, maximo=1.03):
    if minimo >= maximo:
        raise ValueError("Limite inferior deve ser menor que o superior.")
    rows = []
    for scenario, values in df.groupby("Cenário"):
        v = values.pu
        rows.append({"Cenário": scenario, "Mínima (pu)": v.min(), "Máxima (pu)": v.max(),
                     "Amostras válidas": int(v.notna().sum()), "Amostras ausentes": int(v.isna().sum()),
                     "Abaixo da faixa": int(v.lt(minimo-1e-9).sum()), "Acima da faixa": int(v.gt(maximo+1e-9).sum())})
    return pd.DataFrame(rows)


def diagnosticar_comparacao(casos):
    if len(casos) < 2:
        return []
    sets = [set(case.tensoes[["Tempo", "node", "fase"]].itertuples(index=False, name=None)) for case in casos.values()]
    return [] if all(keys == sets[0] for keys in sets) else ["Os cenários têm cobertura diferente de barras, fases ou instantes. As contagens não têm a mesma base de comparação."]


def compor_potencias(potencias, por_barra=True):
    """Soma apenas grupos completos; nao substitui componente ausente por zero."""
    keys = ["Cenário"] + (["node"] if por_barra else [])
    records = []
    selected = potencias[potencias.tipo.isin(["Demanda líquida", "Armazenamento"])
                          & potencias.node.ne("Não vinculada")]
    for group, data in selected.groupby(keys + ["tipo"]):
        pivot = data.pivot(index="Tempo", columns="elemento", values="kW")
        total = pivot.sum(axis=1, min_count=len(pivot.columns))
        frame = total.rename("kW").reset_index()
        for column, value in zip(keys + ["tipo"], group):
            frame[column] = value
        records.append(frame)
    if not records:
        return pd.DataFrame(columns=keys + ["Tempo", "Demanda líquida", "Armazenamento", "Total operacional"])
    result = pd.concat(records).pivot(index=keys + ["Tempo"], columns="tipo", values="kW")
    for column in ("Demanda líquida", "Armazenamento"):
        if column not in result:
            result[column] = np.nan
    result["Total operacional"] = result[["Demanda líquida", "Armazenamento"]].sum(axis=1, min_count=2)
    return result.reset_index()
