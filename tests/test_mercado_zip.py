from io import BytesIO
from pathlib import Path
import stat
import struct
import unittest
from unittest.mock import patch
import warnings
import zipfile

from streamlit.testing.v1 import AppTest

from test_mercado import arquivos, caso
from utils.mercado_zip import _caminho, ler_pacote_mercado


def zip_bytes(files, compression=zipfile.ZIP_DEFLATED):
    buffer = BytesIO()
    with warnings.catch_warnings():
        warnings.simplefilter('ignore', UserWarning)
        with zipfile.ZipFile(buffer, 'w', compression=compression) as archive:
            for name, content in files:
                archive.writestr(name, content)
    return buffer.getvalue()


def pacote(root='OpenTES_saidas_TSDQ/', electric=True):
    files = [(root+'mercado/'+name, content) for name, content in arquivos().items()]
    if electric:
        for label, enabled in [('baseline', False), ('negociado', True)]:
            csv, topo = caso(enabled)
            files.extend([(root+f'eletrico/result_{label}.csv', csv), (root+f'eletrico/topologia_{label}.json', topo)])
    return files


class MercadoZipTest(unittest.TestCase):
    def test_direct_and_wrapped_packages_keep_exact_bytes(self):
        for root in ('', 'OpenTES_saidas_TSDQ/', 'pasta/execucao/'):
            result = ler_pacote_mercado(zip_bytes(pacote(root)))
            self.assertEqual(result.comerciais, arquivos())
            self.assertEqual(result.eletricos['Baseline']['csv'], caso()[0])
            self.assertFalse(result.avisos)
            self.assertEqual(len(result.inventario), 8)

    def test_communication_is_selected_and_readme_is_ignored(self):
        result = ler_pacote_mercado(zip_bytes(pacote()+[('OpenTES_saidas_TSDQ/comunicacao/msg_trace.csv', b'ignored'), ('LEIA-ME.md', b'not instructions')]))
        self.assertEqual(len(result.comerciais), 4)
        self.assertEqual(result.comunicacao, {'msg_trace.csv': b'ignored'})
        self.assertTrue(any('1 arquivo(s)' in warning for warning in result.avisos))

    def test_partial_packages_and_incomplete_pairs_are_available_with_warnings(self):
        result = ler_pacote_mercado(zip_bytes([('mercado/transactions.csv', arquivos()['transactions.csv'])]))
        self.assertEqual(set(result.comerciais), {'transactions.csv'})
        self.assertTrue(result.avisos)
        result = ler_pacote_mercado(zip_bytes([('eletrico/result_baseline.csv', caso()[0])]))
        self.assertIn('Baseline', result.eletricos)
        self.assertTrue(any('incompleto' in warning for warning in result.avisos))

    def test_documents_are_kept_only_for_the_execution_root(self):
        files = pacote() + [
            ('OpenTES_saidas_TSDQ/LEIA-ME.md', '# Execução'.encode()),
            ('OpenTES_saidas_TSDQ/metadados.json', b'{"tempo": "s"}'),
            ('OpenTES_saidas_TSDQ/dicionario_de_dados.md', b'\xff'),
            ('outra_execucao/LEIA-ME.md', b'not this run'),
        ]
        result = ler_pacote_mercado(zip_bytes(files))
        self.assertEqual(result.documentos, {
            'leia-me.md': '# Execução', 'metadados.json': '{"tempo": "s"}',
        })
        self.assertTrue(any('UTF-8' in message for message in result.avisos))
        self.assertEqual(result.comerciais, arquivos())

    def test_case_insensitive_paths_and_windows_separators(self):
        result = ler_pacote_mercado(zip_bytes([('PASTA\\MERCADO\\TRANSACTIONS.CSV', arquivos()['transactions.csv'])]))
        self.assertIn('transactions.csv', result.comerciais)

    def test_empty_invalid_and_unknown_archives(self):
        for content in (b'not a zip', zip_bytes([]), zip_bytes([('readme.txt', b'hello')])):
            with self.assertRaises(ValueError):
                ler_pacote_mercado(content)

    def test_traversal_absolute_drive_and_ambiguous_paths_are_rejected(self):
        for name in ('../escape.csv', '/tmp/a', 'C:/a', '\\server\\share', 'a/../b', 'a/./b', 'a//b', 'a/file:stream'):
            with self.subTest(name=name), self.assertRaises(ValueError):
                ler_pacote_mercado(zip_bytes(pacote()+[(name, b'bad')]))
        with self.assertRaises(ValueError):
            _caminho(zipfile.ZipInfo('unsafe\x00name'))

    def test_duplicate_paths_aliases_and_multiple_runs_are_rejected(self):
        for files in (pacote()+[pacote()[0]],
                      [('mercado/transactions.csv', b'a'), ('MERCADO/TRANSACTIONS.CSV', b'b')],
                      [('run1/mercado/transactions.csv', b'a'), ('run2/mercado/dlmp.csv', b'b')]):
            with self.assertRaises(ValueError):
                ler_pacote_mercado(zip_bytes(files))

    def test_known_files_in_wrong_folders_are_not_silently_ignored(self):
        with self.assertRaisesRegex(ValueError, 'local esperado'):
            ler_pacote_mercado(zip_bytes([('transactions.csv', b'content')]))

    def test_symlinks_and_special_files_rejected_even_when_unrelated(self):
        for mode in (stat.S_IFLNK, stat.S_IFIFO):
            info = zipfile.ZipInfo('unrelated'); info.create_system = 3
            info.external_attr = (mode | 0o777) << 16
            with self.assertRaises(ValueError):
                ler_pacote_mercado(zip_bytes(pacote()+[(info, b'target')]))

    def test_metadata_size_and_entry_limits_checked_before_reading(self):
        content = zip_bytes(pacote())
        for name, limit in [('MAX_COMPACTADO', 2), ('MAX_ARQUIVO', 2), ('MAX_EXPANDIDO', 2), ('MAX_ENTRADAS', 1)]:
            with patch('utils.mercado_zip.'+name, limit), patch('utils.mercado_zip._ler_membro') as reader:
                with self.assertRaises(ValueError):
                    ler_pacote_mercado(content)
                reader.assert_not_called()

    def test_ignored_files_count_toward_expanded_limit(self):
        content = zip_bytes([('mercado/transactions.csv', b'1'), ('comunicacao/large.csv', b'0'*100)])
        with patch('utils.mercado_zip.MAX_EXPANDIDO', 50), self.assertRaises(ValueError):
            ler_pacote_mercado(content)

    def test_declared_directory_payload_also_counts_toward_limit(self):
        content = zip_bytes([('mercado/transactions.csv', b'1'), ('extra/', b'0'*100)])
        with patch('utils.mercado_zip.MAX_EXPANDIDO', 50), self.assertRaises(ValueError):
            ler_pacote_mercado(content)

    def test_bad_crc_is_reported(self):
        payload = b'unique-payload-content'
        content = bytearray(zip_bytes([('mercado/transactions.csv', payload)], zipfile.ZIP_STORED))
        offset = content.index(payload); content[offset] ^= 1
        with self.assertRaisesRegex(ValueError, 'CRC'):
            ler_pacote_mercado(bytes(content))

    def test_password_and_unsupported_compression_are_reported(self):
        content = bytearray(zip_bytes([('mercado/transactions.csv', b'content')], zipfile.ZIP_STORED))
        struct.pack_into('<H', content, 6, 1)
        central = content.index(b'PK\x01\x02'); struct.pack_into('<H', content, central+8, 1)
        with self.assertRaisesRegex(ValueError, 'senha'):
            ler_pacote_mercado(bytes(content))
        with self.assertRaisesRegex(ValueError, 'Deflate'):
            ler_pacote_mercado(zip_bytes([('mercado/transactions.csv', b'content')], zipfile.ZIP_BZIP2))


class MercadoZipPaginaTest(unittest.TestCase):
    def app(self, content=None, mode='Pacote de resultados (.zip)', manual_electric=False, area=None):
        path = Path(__file__).resolve().parents[1] / 'pages/4_Resultados_da_Simulação.py'
        extras = {}
        if manual_electric:
            csv, topo = caso()
            extras = {'mercado_eletrico_Baseline_csv': csv, 'mercado_eletrico_Baseline_json': topo}
        source = f'''
from io import BytesIO
import runpy
import streamlit as st
from unittest.mock import patch
if 'mercado_modo_entrada' not in st.session_state:
    st.session_state['mercado_modo_entrada'] = {mode!r}
content = {content!r}
extras = {extras!r}
def uploaded(label, **kwargs):
    key = kwargs.get('key')
    def make(value, name):
        result = BytesIO(value); result.name = name
        return result
    if key == 'mercado_pacote_zip':
        return make(content, 'resultados.zip') if content is not None else None
    if key in extras:
        return make(extras[key], key)
    return [] if kwargs.get('accept_multiple_files') else None
with patch('streamlit.file_uploader', side_effect=uploaded):
    runpy.run_path({str(path)!r}, run_name='__main__')
'''
        app = AppTest.from_string(source, default_timeout=45).run()
        return selecionar_area(app, area) if area else app

    def test_zip_is_default_and_empty_page_is_valid(self):
        app = self.app()
        self.assertFalse(app.exception)
        self.assertEqual(app.radio[0].value, 'Pacote de resultados (.zip)')
        self.assertFalse(app.metric)
        self.assertFalse(any(w.label == 'O que você quer analisar?' for w in app.radio))

    def test_complete_zip_populates_commercial_and_electrical_analyses(self):
        app = self.app(zip_bytes(pacote()))
        self.assertFalse(app.exception)
        self.assertFalse(app.error)
        self.assertEqual(next(r.value for r in app.radio if r.label == 'O que você quer analisar?'), 'Sistema elétrico')
        self.assertIn('Cenário elétrico', [select.label for select in app.selectbox])
        self.assertNotIn('Custo líquido (EUR)', [m.label for m in app.metric])
        self.assertEqual([tab.label for tab in app.tabs], ['Análise Temporal', 'Dados de Qualidade Energética'])
        self.assertIn('Tensão de referência', [select.label for select in app.selectbox])
        self.assertTrue(any('não representam uma campanha' in c.value for c in app.caption))
        selecionar_area(app, 'Mercado transativo')
        self.assertNotIn('Tensão de referência', [select.label for select in app.selectbox])
        self.assertEqual(app.metric[3].value, '0,12')
        selecionar_area(app, 'Sistema elétrico')
        self.assertEqual([tab.label for tab in app.tabs], ['Análise Temporal', 'Dados de Qualidade Energética'])
        self.assertIn('Tensão de referência', [select.label for select in app.selectbox])

    def test_same_csv_yields_the_same_full_electrical_analysis_in_both_entry_points(self):
        csv, _ = caso()
        embedded = self.app(zip_bytes(pacote()))
        path = Path(__file__).resolve().parents[1] / 'pages' / '1_Análise_Elétrica.py'
        script = f'''
from io import BytesIO
import runpy
from unittest.mock import patch
csv = BytesIO({csv!r})
csv.name = "baseline.csv"
with patch("components.uploader.render_upload", return_value=csv):
    runpy.run_path({str(path)!r}, run_name="__main__")
'''
        standalone = AppTest.from_string(script, default_timeout=45).run()
        self.assertFalse(standalone.exception)
        self.assertFalse(embedded.exception)
        self.assertEqual(len(standalone.tabs), 2)
        self.assertEqual(len(embedded.tabs), 2)
        for a, b in zip(standalone.tabs, embedded.tabs):
            self.assertEqual(a.label, b.label)
            for kind in ('selectbox', 'checkbox', 'subheader', 'expander', 'plotly_chart', 'arrow_data_frame', 'json', 'markdown'):
                self.assertEqual(len(a.get(kind)), len(b.get(kind)), (a.label, kind))
            self.assertEqual([(s.label, s.options, s.value) for s in a.get('selectbox')],
                             [(s.label, s.options, s.value) for s in b.get('selectbox')])
            self.assertEqual([s.label for s in a.get('expander')], [s.label for s in b.get('expander')])
            self.assertEqual([f.proto.spec for f in a.get('plotly_chart')],
                             [f.proto.spec for f in b.get('plotly_chart')])
            self.assertEqual([m.value for m in a.get('markdown')], [m.value for m in b.get('markdown')])
        self.assertIn('Base completa do dataset', [w.label for w in embedded.tabs[0].get('expander')])
        self.assertIn('Indicadores do Elemento', [w.value for w in embedded.tabs[1].get('subheader')])

    def test_missing_electrical_pair_preserves_commercial_views(self):
        app = self.app(zip_bytes(pacote(electric=False)+[('OpenTES_saidas_TSDQ/eletrico/result_baseline.csv', caso()[0])]))
        self.assertFalse(app.exception)
        self.assertEqual(app.metric[3].value, '0,12')
        next(w for w in app.toggle if w.label.startswith('Consultar arquivos')).set_value(True).run()
        self.assertTrue(app.warning)
        selecionar_area(app, 'Sistema elétrico')
        self.assertNotIn('Cenário elétrico', [select.label for select in app.selectbox])

    def test_bad_electrical_hash_does_not_break_commercial_views(self):
        files = pacote()
        files = [(name, data+b'\n' if name.endswith('result_baseline.csv') else data) for name, data in files]
        app = self.app(zip_bytes(files), area='Sistema elétrico')
        self.assertFalse(app.exception)
        self.assertTrue(app.error)
        self.assertEqual(next(s.value for s in app.selectbox if s.label == 'Cenário elétrico'), 'Negociado')
        selecionar_area(app, 'Mercado transativo')
        self.assertFalse(app.error)
        self.assertEqual(app.metric[3].value, '0,12')

    def test_invalid_archive_has_no_stale_results(self):
        app = self.app(b'bad zip')
        self.assertFalse(app.exception)
        self.assertTrue(app.error)
        self.assertFalse(app.metric)

    def test_zip_and_manual_modes_do_not_share_electrical_inputs(self):
        app = self.app(zip_bytes(pacote(electric=False)), manual_electric=True)
        self.assertFalse(app.exception)
        self.assertNotIn('Cenário elétrico', [select.label for select in app.selectbox])
        app.radio[0].set_value('Arquivos avulsos').run()
        selecionar_area(app, 'Sistema elétrico')
        self.assertFalse(app.exception)
        self.assertIn('Cenário elétrico', [select.label for select in app.selectbox])
        app.radio[0].set_value('Pacote de resultados (.zip)').run()
        self.assertFalse(app.exception)
        self.assertNotIn('Cenário elétrico', [select.label for select in app.selectbox])


def selecionar_area(app, label):
    area = next(w for w in app.radio if w.label == 'O que você quer analisar?')
    return area.set_value(label).run() if area.value != label else app


if __name__ == '__main__':
    unittest.main()
