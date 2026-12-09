"""Cores das figuras exportadas, aplicadas somente aos graficos do mercado."""

MERCADOS = {"bilateral": "#1F77B4", "spot": "#FF7F0E"}
PRECOS = {"Bilateral": "#D81F1F", "Spot": "#2F7D32"}
FASES = {"A": "#1F77B4", "B": "#FF7F0E", "C": "#2F7D32"}
TRACOS = {"Baseline": "dash", "Negociado": "solid"}
POTENCIAS = {"Demanda líquida": "#1F77B4", "Armazenamento": "#FF7F0E"}
CORES = ["#1F77B4", "#FF7F0E", "#2F7D32", "#D81F1F", "#1F4FD8", "#00B878",
         "#9467BD", "#17BECF", "#E377C2", "#BCBD22"]
ESTADOS = {"Entregues": "#00B878", "Recebidos": "#00B878", "Descartados": "#D81F1F",
           "Enviados": "#1F4FD8", "Sem desfecho registrado": "#899396"}


def cores_categorias(mensagens):
    """Fixa o cadastro de cores antes dos filtros, sem inferir papeis dos agentes."""
    valores = sorted({str(value) for column in ("NodeId", "Agente", "Tecnologia", "Camada")
                      if column in mensagens for value in mensagens[column].dropna().unique()})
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
