import unittest

import pandas as pd
import plotly.graph_objects as go

from components.graficos_mercado import figura_custos, figura_dlmp, figura_potencias, figura_precos, figura_tensoes
from components.graficos_comunicacao import (
    configurar_hover_comunicacao, criar_entrega, criar_jitter, criar_latencia, criar_mapa, criar_payload,
)
from components.paleta_mercado import aplicar_cores_comunicacao, cor_tecnologia, cores_categorias, ESTADOS, FASES, MERCADOS, PRECOS, TRACOS
from utils.comunicacao import calcular_kpis, expandir_mensagens, preparar_tabela_temporal
from utils.comunicacao_metadados import MetadadosComunicacao
from utils.mercado import ler_csv_mercado
from test_mercado import arquivos
from test_comunicacao import registros


class PaletaMercadoTest(unittest.TestCase):
    def test_market_colors_are_explicit_even_with_one_market(self):
        files = {name: ler_csv_mercado(data, name) for name, data in arquivos().items()}
        powers = figura_potencias(files['market_series.csv'], 15)
        self.assertEqual([t.marker.color for t in powers.data], [MERCADOS['bilateral'], MERCADOS['spot']])
        prices = figura_precos(files['market_series.csv'], 15)
        self.assertEqual({t.name:t.line.color for t in prices.data}, PRECOS)
        costs = figura_custos(files['transactions.csv'].query("market == 'spot'"))
        self.assertEqual(costs.data[0].marker.color, MERCADOS['spot'])
        heat = figura_dlmp(files['dlmp.csv'],15).data[0]
        self.assertEqual(heat.zmid, 0)
        self.assertEqual(heat.colorscale[1], (.5, '#FFFFFF'))

    def test_phase_and_scenario_are_not_conflated(self):
        df = pd.DataFrame([{'Cenário':s,'fase':p,'Tempo':0,'pu':1.0} for s in TRACOS for p in FASES])
        fig = figura_tensoes(df, .97, 1.03)
        for trace in fig.data:
            scenario, phase = trace.name.split(' · ')
            self.assertEqual(trace.line.color, FASES[phase])
            self.assertEqual(trace.line.dash, TRACOS[scenario])
            self.assertEqual(list(trace.y), [1.0])

    def test_communication_colors_persist_through_filtering_and_no_data_change(self):
        temporal = preparar_tabela_temporal(registros())
        messages = MetadadosComunicacao().associar(expandir_mensagens(temporal))
        colors = cores_categorias(messages)
        for create in (criar_latencia, criar_jitter, criar_payload):
            full = aplicar_cores_comunicacao(create(messages,'NodeId'),colors)
            selected = aplicar_cores_comunicacao(create(messages[messages.NodeId.eq('b')],'NodeId'),colors)
            for trace in selected.data:
                actual = trace.line.color if trace.type == 'scatter' else trace.marker.color
                self.assertEqual(actual, colors['b'])
            self.assertTrue(full.data)
        kpis = calcular_kpis(temporal,messages)
        delivery = aplicar_cores_comunicacao(criar_entrega(kpis),colors,entrega=True)
        self.assertAlmostEqual(sum(t.x[0] for t in delivery.data),100)
        for trace in delivery.data:
            self.assertEqual(trace.marker.color, ESTADOS[trace.name])

    def test_numeric_maps_and_names_matching_states_are_not_misclassified(self):
        fig = go.Figure(go.Scatter(name='Nós com medição',marker={'color':[10,20]},x=[0,1],y=[0,1]))
        aplicar_cores_comunicacao(fig,{'Nós com medição':'#FF7F0E'})
        self.assertEqual(list(fig.data[0].marker.color),[10,20])
        fig = go.Figure(go.Bar(name='Entregues',x=['Entregues'],y=[123]))
        aplicar_cores_comunicacao(fig,{'Entregues':'#1F77B4'})
        self.assertEqual(fig.data[0].marker.color,'#1F77B4')

    def test_technology_colors_agree_across_graphs_and_map_without_reclassifying(self):
        temporal = preparar_tabela_temporal(registros())
        data = MetadadosComunicacao().associar(expandir_mensagens(temporal)).assign(Tecnologia="5G")
        before = data.copy(deep=True)
        colors = cores_categorias(data, "Tecnologia")
        self.assertEqual(colors["5G"], cor_tecnologia("5G"))
        self.assertEqual(cores_categorias(data.assign(Tecnologia="RF Mesh"), "Tecnologia")["RF Mesh"], cor_tecnologia("RF Mesh"))
        self.assertEqual(cores_categorias(data.assign(Tecnologia="Outro perfil"), "Tecnologia")["Outro perfil"],
                         cores_categorias(pd.DataFrame({"Tecnologia": ["4G", "Outro perfil"]}), "Tecnologia")["Outro perfil"])
        for factory in (criar_latencia, criar_payload, criar_jitter):
            fig = aplicar_cores_comunicacao(factory(data, "Tecnologia"), colors)
            self.assertTrue(fig.data)
            for trace in fig.data:
                color = trace.line.color if trace.type == "scatter" else trace.marker.color
                self.assertEqual(color, colors["5G"])
        metadata = MetadadosComunicacao(
            posicoes=[{"id": "b", "x": 0, "y": 1}, {"id": "z", "x": 2, "y": 3}],
            links=[{"origem": "b", "destino": "z", "tipo": "5G"},
                   {"origem": "b", "destino": "não localizado", "tipo": "2G"}],
        )
        fig = criar_mapa(data, metadata, cor_enlace=cor_tecnologia)
        self.assertEqual(len(fig.data), 3)
        self.assertEqual(fig.data[0].line.color, colors["5G"])
        self.assertEqual(fig.data[0].legendgrouptitle.text, "Tecnologia do enlace")
        self.assertEqual(fig.data[0].hoverinfo, "skip")
        self.assertTrue(fig.data[1].showlegend)
        self.assertEqual(fig.data[1].name, "Sem medição no recorte")
        self.assertEqual(list(fig.data[2].marker.color), [2])
        self.assertIn("(ms)", fig.data[2].marker.colorbar.title.text)
        pd.testing.assert_frame_equal(data, before)

    def test_local_hover_preserves_boxplot_data_and_disables_hover_on_bands(self):
        temporal = preparar_tabela_temporal(registros())
        messages = MetadadosComunicacao().associar(expandir_mensagens(temporal))
        jitter = criar_jitter(messages, "NodeId")
        original = [(list(trace.x), list(trace.y)) for trace in jitter.data]
        configurar_hover_comunicacao(jitter)
        self.assertEqual(jitter.layout.hovermode, "closest")
        self.assertEqual(jitter.layout.hoverdistance, 5)
        self.assertFalse(jitter.layout.xaxis.showspikes)
        self.assertEqual(original, [(list(trace.x), list(trace.y)) for trace in jitter.data])
        self.assertTrue(all(t.hoveron == "points" and t.boxpoints == "outliers" for t in jitter.data))
        self.assertTrue(all(t.hovertemplate.endswith("<extra></extra>") for t in jitter.data))
        latencia = configurar_hover_comunicacao(criar_latencia(messages, "NodeId"))
        self.assertTrue(any(t.fill == "tonexty" and t.hoverinfo == "skip" for t in latencia.data))
        self.assertTrue(all(t.hoveron == "points" for t in latencia.data))
