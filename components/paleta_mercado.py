"""Cores semânticas dos gráficos do Mercado Transativo."""

import hashlib

MERCADOS = {"bilateral": "#1F77B4", "spot": "#FF7F0E"}
PRECOS = {"Bilateral": "#D81F1F", "Spot": "#2F7D32"}
FASES = {"A": "#1F77B4", "B": "#FF7F0E", "C": "#2F7D32"}
TRACOS = {"Baseline": "dash", "Negociado": "solid"}
POTENCIAS = {"Demanda líquida": "#1F77B4", "Armazenamento": "#FF7F0E"}
CORES = ["#1F77B4", "#FF7F0E", "#2F7D32", "#D81F1F", "#1F4FD8", "#00B878",
         "#9467BD", "#17BECF", "#E377C2", "#BCBD22"]
ESTADOS = {"Entregues": "#00B878", "Recebidos": "#00B878", "Descartados": "#D81F1F",
           "Enviados": "#1F4FD8", "Sem desfecho registrado": "#899396"}

TECNOLOGIAS_COMUNICACAO = {
    "cabeada": "#275A91",
    "fibra": "#284476",
    "5g": "#087C61",
    "4g": "#B4550A",
    "2g": "#744EAB",
    "wireless": "#087F9A",
    "plc": "#825342",
    "rf mesh": "#AA3255",
    "6tisch com tsch": "#0C6875",
    "wi-sun": "#563BB1",
    "não identificada": "#64748B",
}
_CORES_TECNOLOGIAS_ADICIONAIS = ("#42658A", "#8C4F15", "#3F683E", "#AC4C75", "#5862A0", "#4D777F")


def cor_tecnologia(nome):
    """Só escolhe uma cor; não normaliza nem atribui tecnologia aos dados."""
    key = " ".join(str(nome).split()).casefold()
    if key in TECNOLOGIAS_COMUNICACAO:
        return TECNOLOGIAS_COMUNICACAO[key]
    digest = hashlib.sha256(key.encode("utf-8")).digest()
    return _CORES_TECNOLOGIAS_ADICIONAIS[int.from_bytes(digest[:2], "big") % len(_CORES_TECNOLOGIAS_ADICIONAIS)]


def cores_categorias(mensagens, grupo="NodeId"):
    """Separa nomes de receptores, remetentes e camadas de nomes de tecnologias."""
    if grupo not in mensagens:
        return {}
    valores = sorted(str(value) for value in mensagens[grupo].dropna().unique())
    if grupo == "Tecnologia":
        return {value: cor_tecnologia(value) for value in valores}
    return {value: CORES[index % len(CORES)] for index, value in enumerate(valores)}


def aplicar_cores_comunicacao(fig, categorias, entrega=False):
    for trace in fig.data:
        name = str(trace.legendgroup or trace.name or "")
        color = categorias.get(name)
        if entrega and trace.type == "bar" and trace.name in ESTADOS:
            color = ESTADOS[trace.name]
        if entrega and trace.type == "bar" and not trace.name and trace.x is not None:
            labels = list(trace.x)
            if labels and all(label in ESTADOS for label in labels):
                trace.marker.color = [ESTADOS[label] for label in labels]
        if color is None:
            continue
        if trace.type == "scatter":
            # Numeric node colors encode latency; never replace them with category colors.
            numeric = trace.marker.color is not None and not isinstance(trace.marker.color, str)
            if not numeric:
                trace.line.color = color
                trace.marker.color = color
            if trace.fill == "tonexty":
                rgb = ",".join(str(int(color[i:i+2], 16)) for i in (1, 3, 5))
                trace.fillcolor = f"rgba({rgb},0.12)"
        elif trace.type in ("bar", "box"):
            trace.marker.color = color
            if trace.type == "box":
                trace.line.color = color
    return fig
