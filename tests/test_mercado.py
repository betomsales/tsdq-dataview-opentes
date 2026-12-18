import hashlib
import json
from pathlib import Path
import unittest

import numpy as np
import pandas as pd
from streamlit.testing.v1 import AppTest

from components.graficos_mercado import figura_dlmp, figura_potencias, figura_precos
from utils.mercado import coluna_valor, diagnosticar_mercado, filtrar_mercado, ler_csv_mercado, resumo_contratos, rotulo_intervalo
from utils.mercado_eletrico import comparar_tensoes, diagnosticar_comparacao, ler_caso_eletrico, resumo_tensoes


def arquivos():
    return {
        'market_series.csv': b'node,t,bilateral_kw,spot_kw,spot_eur_mwh,bilateral_eur_mwh\n001,0,5,-2,10,38\n001,1,5,4,30,38\n',
        'transactions.csv': b'node,market,energy_kwh,price_eur_mwh,cost_eur\n001,bilateral,2.5,38,0.095\n001,spot,0.5,20,0.025\n',
        'dlmp.csv': b'node,fase,t,dlmp_signal,spot_eur_mwh,adder_signal\n001,A,0,10,10,0\n001,A,1,20,30,-10\n',
        'flexibility.csv': b'node,fase,energy_shifted_kwh,net_shift_kwh,value_signal,dlmp_mean_signal,dlmp_max_signal\n001,A,2,0.25,5,15,20\n',
    }


def caso(negociado=False):
    df = pd.DataFrame({'date': ['2026-01-01', '2026-01-01 00:15:00', '2026-01-01 00:30:00'],
                       'DSS-0.Bus-1-V1_pu': [1, .98, 1.02] if negociado else [0, .96, 1.02],
                       'DSS-0.Bus-1-V2_pu': [float('nan')]*3,
                       'DSS-0.Bus-1-V3_pu': [1.02, 1, 1.01] if negociado else [1.1, 1, 1.05],
                       'DSS-0.Load-Port_1_1-P_kw': [1, -1, 0], 'DSS-0.Load-Load_1-P_kw': [2, 3, 4],
                       'DSS-0.RegControl-r-tap': [0, 1, 2]})
    if negociado:
        df = df[['date']+list(reversed(list(df.columns[1:])))]
    content = df.to_csv(index=False).encode()
    data = {'version': 2, 'nodes': [{'name': '1', 'nodes': [1, 3], 'kv_base': 1, 'x': 0, 'y': 0}], 'edges': [],
            'elements': [{'type': 'Load', 'name': name, 'bus': '1', 'nodes': [1], 'phases': 1} for name in ('port_1_1', 'load_1')],
            'results_sha256': hashlib.sha256(content).hexdigest()}
    return content, json.dumps(data).encode()


class MercadoTest(unittest.TestCase):
    def tables(self):
        return {name: ler_csv_mercado(content, name) for name, content in arquivos().items()}

    def test_schema_preserves_node_identifier_and_has_no_cross_errors(self):
        tables = self.tables()
        self.assertEqual(tables['market_series.csv'].node.iloc[0], '001')
        self.assertFalse(diagnosticar_mercado(tables))

    def test_energy_buy_sell_and_cost_are_integrated_per_interval(self):
        summary = resumo_contratos(self.tables()['market_series.csv'])
        spot = summary[summary.market.eq('spot')].iloc[0]
        self.assertEqual(spot.energy_kwh, .5)
        self.assertEqual(spot.compras_kwh, 1)
        self.assertEqual(spot.vendas_kwh, .5)
        self.assertAlmostEqual(spot.cost_eur, .025)
        self.assertNotAlmostEqual(spot.cost_eur, .5*20/1000)

    def test_time_filter_does_not_apply_to_aggregate_transactions(self):
        tables = self.tables()
        self.assertEqual(len(filtrar_mercado(tables['market_series.csv'], periodo=(1, 1))), 1)
        self.assertEqual(len(filtrar_mercado(tables['transactions.csv'], periodo=(1, 1))), 2)
        self.assertTrue(filtrar_mercado(tables['dlmp.csv'], fases=[]).empty)

    def test_signal_and_calibrated_units_are_not_mixed(self):
        df = self.tables()['dlmp.csv']
        self.assertEqual(coluna_valor(df, 'dlmp'), ('dlmp_signal', 'sinal não monetário'))
        calibrated = df.rename(columns={'dlmp_signal': 'dlmp_eur_mwh', 'adder_signal': 'adder_eur_mwh'})
        parsed = ler_csv_mercado(calibrated.to_csv(index=False).encode(), 'dlmp.csv')
        self.assertEqual(coluna_valor(parsed, 'dlmp')[1], 'EUR/MWh')
        calibrated['dlmp_signal'] = 3
        with self.assertRaises(ValueError):
            ler_csv_mercado(calibrated.to_csv(index=False).encode(), 'dlmp.csv')

    def test_bad_numeric_time_duplicate_and_bilateral_sale(self):
        for column, value in [('t', -1), ('t', .5), ('spot_kw', 'bad'), ('spot_kw', float('inf')), ('bilateral_kw', -1)]:
            df = self.tables()['market_series.csv'].astype(object)
            df.loc[0, column] = value
            with self.assertRaises(ValueError):
                ler_csv_mercado(df.to_csv(index=False).encode(), 'market_series.csv')
        df = self.tables()['market_series.csv']
        with self.assertRaises(ValueError):
            ler_csv_mercado(pd.concat([df, df.iloc[:1]]).to_csv(index=False).encode(), 'market_series.csv')

    def test_invalid_phase_and_impossible_flexibility(self):
        for column, value in [('fase', 'D'), ('energy_shifted_kwh', -1), ('net_shift_kwh', 3)]:
            df = self.tables()['flexibility.csv'].astype(object)
            df.loc[0, column] = value
            with self.assertRaises(ValueError):
                ler_csv_mercado(df.to_csv(index=False).encode(), 'flexibility.csv')

    def test_partial_upload_and_mismatched_files_diagnose_not_fabricate(self):
        t = self.tables()
        self.assertFalse(diagnosticar_mercado({'transactions.csv': t['transactions.csv']}))
        t['transactions.csv'].loc[0, 'cost_eur'] = 99
        self.assertTrue(any('divergem' in warning for warning in diagnosticar_mercado(t)))
        self.assertTrue(any('divergem' in warning for warning in diagnosticar_mercado(self.tables(), 30)))

    def test_positive_duration_and_clock(self):
        with self.assertRaises(ValueError):
            resumo_contratos(self.tables()['market_series.csv'], 0)
        self.assertEqual(rotulo_intervalo(95), '23:45')
        self.assertEqual(rotulo_intervalo(96), 'D+1 00:00')

    def test_graphs_preserve_power_and_unit_labels(self):
        t = self.tables()
        power = figura_potencias(t['market_series.csv'], 15)
        self.assertEqual(list(power.data[1].y), [-2, 4])
        self.assertEqual(power.layout.yaxis.title.text, 'Potência (kW)')
        self.assertEqual(figura_precos(t['market_series.csv'], 15).layout.yaxis.title.text, 'Preço (EUR/MWh)')
        self.assertIn('Não monetário', figura_dlmp(t['dlmp.csv'], 15).layout.title.text)

    def test_incomplete_node_coverage_is_not_plotted_as_zero(self):
        df = self.tables()['market_series.csv']
        extra = df.iloc[:1].assign(node='002')
        df = pd.concat([df, extra], ignore_index=True)
        fig = figura_potencias(df, 15)
        self.assertTrue(np.isnan(fig.data[0].y[1]))


class MercadoEletricoTest(unittest.TestCase):
    def test_hash_and_electrical_case_preserve_zero_and_nan(self):
        result = ler_caso_eletrico(*caso())
        self.assertEqual(result.ausentes, [('1', 'B')])
        self.assertTrue(result.tensoes.pu.eq(0).any())
        self.assertEqual(set(result.potencias.node), {'1'})
        self.assertEqual(set(result.potencias.tipo), {'Armazenamento', 'Demanda líquida'})

    def test_invalid_hash_is_rejected(self):
        content, topology = caso()
        with self.assertRaisesRegex(ValueError, 'hash'):
            ler_caso_eletrico(content+b'\n', topology)

    def test_comparison_joins_by_identifiers_not_column_order(self):
        cases = {'Baseline': ler_caso_eletrico(*caso()), 'Negociado': ler_caso_eletrico(*caso(True))}
        self.assertFalse(diagnosticar_comparacao(cases))
        summary = resumo_tensoes(comparar_tensoes(cases)).set_index('Cenário')
        self.assertEqual(summary.loc['Baseline', 'Abaixo da faixa'], 2)
        self.assertEqual(summary.loc['Negociado', 'Abaixo da faixa'], 0)
        self.assertEqual(summary.loc['Baseline', 'Acima da faixa'], 2)

    def test_present_phase_all_zero_is_not_absent(self):
        content, topology = caso()
        df = pd.read_csv(__import__('io').BytesIO(content))
        df['DSS-0.Bus-1-V1_pu'] = 0
        content = df.to_csv(index=False).encode()
        topo = json.loads(topology); topo['results_sha256'] = hashlib.sha256(content).hexdigest()
        result = ler_caso_eletrico(content, json.dumps(topo).encode())
        self.assertEqual(resumo_tensoes(comparar_tensoes({'Baseline': result})).iloc[0]['Abaixo da faixa'], 3)

    def test_missing_existing_phase_conflict_is_rejected(self):
        content, topology = caso()
        topo = json.loads(topology); topo['nodes'][0]['nodes'] = [1, 2, 3]
        with self.assertRaisesRegex(ValueError, 'existente'):
            ler_caso_eletrico(content, json.dumps(topo).encode())


class MercadoPaginaTest(unittest.TestCase):
    def app(self, files=None, electric=False):
        root = Path(__file__).resolve().parents[1]
        extra = {}
        if electric:
            for name, enabled in [('Baseline', False), ('Negociado', True)]:
                content, topo = caso(enabled)
                extra[f'mercado_eletrico_{name}_csv'] = content
                extra[f'mercado_eletrico_{name}_json'] = topo
        script = f'''
from io import BytesIO
import runpy
from unittest.mock import patch
import streamlit as st
st.session_state['mercado_modo_entrada'] = 'Arquivos avulsos'
files = {files or {}!r}
electric = {extra!r}
def upload(label, **kwargs):
    def make(name, content):
        result = BytesIO(content); result.name = name
        return result
    if kwargs.get('accept_multiple_files'):
        return [make(name, content) for name, content in files.items()]
    key = kwargs.get('key')
    return make(key, electric[key]) if key in electric else None
with patch('streamlit.file_uploader', side_effect=upload):
    runpy.run_path({str(root / 'pages/4_Resultados_da_Simulação.py')!r}, run_name='__main__')
'''
        return AppTest.from_string(script, default_timeout=45).run()

    def test_empty_page_and_home(self):
        self.assertFalse(self.app().exception)
        path = Path(__file__).resolve().parents[1] / 'Home.py'
        app = AppTest.from_file(str(path), default_timeout=30).run()
        self.assertFalse(app.exception)
        self.assertIn('Abrir resultados da simulação', [button.label for button in app.button])

    def test_four_files_and_phase_filter(self):
        app = self.app(arquivos())
        self.assertFalse(app.exception)
        self.assertEqual(app.metric[3].value, '0,12')
        next(r for r in app.radio if r.label == 'Resultados comerciais').set_value('Flexibilidade e sinais').run()
        app.multiselect[0].set_value([]).run()
        self.assertFalse(app.exception)

    def test_transactions_only_have_no_time_slider(self):
        app = self.app({'transactions.csv': arquivos()['transactions.csv']})
        self.assertFalse(app.exception)
        self.assertEqual(len(app.select_slider), 0)
        self.assertEqual(app.metric[3].value, '0,12')

    def test_invalid_file_does_not_break_valid_flexibility(self):
        app = self.app({'market_series.csv': b'bad\n1\n', 'flexibility.csv': arquivos()['flexibility.csv']})
        self.assertFalse(app.exception)
        self.assertTrue(app.error)

    def test_electrical_comparison_and_filters(self):
        app = self.app(arquivos(), electric=True)
        self.assertFalse(app.exception)
        app.toggle[0].set_value(False).run()
        self.assertFalse(app.exception)
        self.assertEqual(app.multiselect[0].value, [])
        next(r for r in app.radio if r.label == 'O que você quer analisar?').set_value('Sistema elétrico').run()
        next(r for r in app.radio if r.label == 'Visualização do sistema elétrico').set_value('Comparar cenários').run()
        self.assertFalse(app.exception)
        self.assertIn('Barra elétrica', [s.label for s in app.selectbox])


if __name__ == '__main__':
    unittest.main()
