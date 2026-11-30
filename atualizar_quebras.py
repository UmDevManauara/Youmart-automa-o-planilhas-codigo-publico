import gspread
from oauth2client.service_account import ServiceAccountCredentials
import pandas as pd
from datetime import datetime, timedelta
from urllib.parse import quote
import os
import time
import nest_asyncio
from playwright.sync_api import sync_playwright
import ponte_edge

nest_asyncio.apply()

# --- CONFIGURAÇÕES ---
ID_PLANILHA = "1XouF0BAd5Ouzr1VqBNbnH8SnGXrnuZgWztI37OA_kec"
NOME_ABA = "dados"
ARQUIVO_CREDENCIAIS = "credentials.json"
PASTA_DOWNLOAD = os.getcwd()
URL_PAINEL = "https://vmpay.vertitecnologia.com.br/youmart_mercado_autonomo/reports/synthetic_visitor_returns"

# --- PASTAS DE HISTÓRICO ---
PASTA_ORIGINAIS = os.path.join(PASTA_DOWNLOAD, "originais", "quebras")
PASTA_PRONTOS   = os.path.join(PASTA_DOWNLOAD, "prontos",   "quebras")

def garantir_pastas():
    os.makedirs(PASTA_ORIGINAIS, exist_ok=True)
    os.makedirs(PASTA_PRONTOS,   exist_ok=True)

def nome_arquivo(dt_ini, dt_fim, extensao):
    """Gera nome no formato dd-mm-aaaa ate dd-mm-aaaa.extensao"""
    ini = dt_ini.strftime("%d-%m-%Y")
    fim = dt_fim.strftime("%d-%m-%Y")
    return f"{ini} ate {fim}.{extensao}"

def log(mensagem):
    print(mensagem)

def conectar_sheets():
    log("🔌 Conectando ao Google Sheets...")
    scope = ["https://spreadsheets.google.com/feeds", "https://www.googleapis.com/auth/drive"]
    creds = ServiceAccountCredentials.from_json_keyfile_name(ARQUIVO_CREDENCIAIS, scope)
    client = gspread.authorize(creds)
    return client.open_by_key(ID_PLANILHA).worksheet(NOME_ABA)

def datas_ja_na_planilha(sheet):
    """Retorna um set com todas as datas que já existem na coluna A da planilha."""
    valores = sheet.col_values(1)
    datas = set()
    for v in valores:
        v = str(v).strip()
        for fmt in ("%d/%m/%Y", "%Y-%m-%d"):
            try:
                datas.add(datetime.strptime(v, fmt).date())
                break
            except:
                continue
    return datas

def calcular_datas_auto():
    try:
        sheet = conectar_sheets()
        coluna_datas = sheet.col_values(1)

        dt_ultima = None
        for valor in reversed(coluna_datas):
            valor_str = str(valor).strip()
            if not valor_str:
                continue
            try:
                dt_ultima = datetime.strptime(valor_str, "%d/%m/%Y")
                break
            except:
                continue

        if dt_ultima is None:
            log("⚠️ Nenhuma data válida encontrada na planilha. Usando base: 01/01/2024")
            dt_ultima = datetime(2024, 1, 1)

        dt_ini = dt_ultima + timedelta(days=1)
        dt_fim = datetime.now() - timedelta(days=1)
        dt_ini = dt_ini.replace(hour=0, minute=0, second=0, microsecond=0)
        dt_fim = dt_fim.replace(hour=0, minute=0, second=0, microsecond=0)

        return sheet, dt_ini, dt_fim
    except Exception as e:
        log(f"❌ Erro ao calcular datas: {e}")
        raise e

def limpar_moeda(valor):
    if pd.isna(valor): return 0.0
    s = str(valor).replace('R$', '').replace(' ', '').strip()
    if ',' in s:
        s = s.replace('.', '').replace(',', '.')
    try:
        return float(s)
    except:
        return 0.0

def processar_dados(caminho_bruto):
    log("⚙️ Processando arquivo (Filtros e Limpeza)...")

    if not os.path.exists(caminho_bruto):
        log("❌ ERRO: Arquivo não encontrado no disco.")
        return pd.DataFrame()

    if os.path.getsize(caminho_bruto) < 500:
        log("⚠️ Arquivo baixado parece vazio ou corrompido (<500 bytes).")

    df = pd.DataFrame()

    try:
        dfs = pd.read_html(caminho_bruto, header=0, decimal=',', thousands='.', encoding='utf-8')
        df = dfs[0]
        log("   ✅ Lido via HTML (UTF-8)")
    except Exception as e1:
        log(f"   ⚠️ Falha HTML UTF-8: {e1}")
        try:
            dfs = pd.read_html(caminho_bruto, header=0, decimal=',', thousands='.', encoding='latin-1')
            df = dfs[0]
            log("   ✅ Lido via HTML (Latin-1)")
        except Exception as e2:
            log(f"   ⚠️ Falha HTML Latin-1: {e2}")
            try:
                df = pd.read_excel(caminho_bruto, header=None, engine='xlrd')
                log("   ✅ Lido via XLRD")
            except Exception as e3:
                log(f"   ⚠️ Falha XLRD: {e3}")
                try:
                    df = pd.read_excel(caminho_bruto, header=None, engine='openpyxl')
                    log("   ✅ Lido via OpenPyXL")
                except Exception as e4:
                    log(f"❌ FALHA TOTAL DE LEITURA. Erro: {e4}")
                    return pd.DataFrame()

    if df.empty: return df

    df.columns = df.columns.astype(str)

    col_rota  = None
    col_valor = None

    for col in df.columns:
        c_low = col.lower()
        if "rota"  in c_low: col_rota  = col
        if "valor" in c_low or "custo" in c_low: col_valor = col

    if col_rota  is None: col_rota  = df.columns[1] if len(df.columns) > 1 else 0
    if col_valor is None: col_valor = df.columns[-1]

    log(f"   📍 Colunas identificadas -> Rota: '{col_rota}' | Valor: '{col_valor}'")

    rotas_validas = ['inventário 1', 'inventário 2', 'inventário 3']

    if col_rota in df.columns:
        df_filtrado = df[
            df[col_rota].astype(str).str.strip().str.lower().isin(rotas_validas)
        ].copy()
    else:
        df_filtrado = df.copy()

    if df_filtrado.empty:
        log("⚠️ Filtro aplicado retornou VAZIO.")
        return pd.DataFrame()

    try:
        df_limpo = df_filtrado.drop(columns=[col_rota])
    except:
        df_limpo = df_filtrado

    if col_valor in df_limpo.columns:
        try:
            df_limpo[col_valor] = df_limpo[col_valor].apply(limpar_moeda)
        except Exception as e:
            log(f"⚠️ Erro ao limpar moeda: {e}")

    return df_limpo

def worker():
    """Função principal chamada pelo app.py"""
    garantir_pastas()

    try:
        # 1. DATAS E CONEXÃO
        sheet, dt_ini, dt_fim = calcular_datas_auto()

        if dt_ini > dt_fim:
            log(f"✅ Tudo atualizado! Última data: {dt_fim.strftime('%d/%m/%Y')}")
            return

        str_ini = dt_ini.strftime("%d/%m/%Y")
        str_fim = dt_fim.strftime("%d/%m/%Y")
        log(f"📅 Período identificado: {str_ini} até {str_fim}")

        # 2. NOMES DE ARQUIVO COM PERÍODO
        nome_orig   = nome_arquivo(dt_ini, dt_fim, "xls")
        nome_pronto = nome_arquivo(dt_ini, dt_fim, "xlsx")
        caminho_original = os.path.join(PASTA_ORIGINAIS, nome_orig)
        caminho_pronto   = os.path.join(PASTA_PRONTOS,   nome_pronto)

        # 3. DOWNLOAD VIA NAVEGADOR
        if os.path.exists(caminho_original):
            os.remove(caminho_original)

        url_params = (
            f"?utf8=%E2%9C%93&synthetic_visitor_returns[period]=custom"
            f"&synthetic_visitor_returns[start_date]={quote(str_ini)}"
            f"&synthetic_visitor_returns[end_date]={quote(str_fim)}"
        )

        with sync_playwright() as p:
            log("🚀 Conectando ao navegador (Ponte Edge)...")
            browser, context, page = ponte_edge.conectar_navegador(p)

            log("🔗 Acessando painel de relatórios...")
            page.goto(URL_PAINEL + url_params, timeout=60000, wait_until="domcontentloaded")

            time.sleep(3)
            page.evaluate("window.scrollTo(0, document.body.scrollHeight)")

            log("🔧 Selecionando filtros na página...")
            try:
                sel = page.locator("select").filter(has_text="Quebra, sobras e retornos")
                if sel.count() > 0:
                    sel.select_option(label="Quebras e sobras")
                else:
                    page.select_option("select", label="Quebras e sobras")
            except Exception as e:
                log(f"⚠️ Aviso no filtro (tentando continuar): {e}")

            time.sleep(1)

            for sw in ["Rota", "Categoria", "Local", "Utilizar preço de custo"]:
                try:
                    page.locator(f"text='{sw}'").last.click(force=True)
                except:
                    pass

            log("🔎 Clicando em Pesquisar...")
            page.keyboard.press("PageUp")
            time.sleep(0.5)
            page.click("button:has-text('Pesquisar')", force=True)

            # Polling: aguarda o botão de exportar aparecer (relatório pode demorar)
            log("⏳ Aguardando geração do relatório...")
            TIMEOUT_RELATORIO = 180  # segundos máximos esperando
            INTERVALO = 5
            elapsed = 0
            botao_pronto = False
            while elapsed < TIMEOUT_RELATORIO:
                try:
                    btn = page.locator("a[title='Exportar para Excel']")
                    if btn.count() > 0 and btn.first.is_visible():
                        botao_pronto = True
                        break
                except:
                    pass
                time.sleep(INTERVALO)
                elapsed += INTERVALO
                log(f"   ⏳ Ainda aguardando... ({elapsed}s)")

            if not botao_pronto:
                raise Exception(f"Relatório não ficou pronto após {TIMEOUT_RELATORIO}s. Site pode estar lento.")

            log("✅ Relatório pronto! Iniciando download...")
            log("📥 Iniciando download...")
            with page.expect_download(timeout=120000) as download_info:
                page.locator("a[title='Exportar para Excel']").click(force=True)

            download_info.value.save_as(caminho_original)
            log(f"✅ Download concluído → originais/quebras/{nome_orig}")

        # 4. PROCESSAMENTO
        df_final = processar_dados(caminho_original)

        if df_final.empty:
            log("⚠️ O processo parou pois não há dados válidos para subir.")
            return

        # --- VALIDAÇÃO ANTI-DUPLICATA ---
        log("🔍 Verificando duplicatas contra a planilha online...")
        datas_existentes = datas_ja_na_planilha(sheet)

        def data_da_linha(row):
            v = str(row.iloc[0]).strip()
            for fmt in ("%d/%m/%Y", "%Y-%m-%d"):
                try:
                    return datetime.strptime(v, fmt).date()
                except:
                    continue
            return None

        antes = len(df_final)
        df_final = df_final[
            df_final.apply(lambda row: data_da_linha(row) not in datas_existentes, axis=1)
        ]
        depois = len(df_final)

        if antes != depois:
            log(f"⚠️ {antes - depois} linha(s) ignorada(s) por já existirem na planilha.")

        if df_final.empty:
            log("✅ Todas as datas do período já estavam na planilha. Nada a inserir.")
            return

        # Salva arquivo pronto
        df_final.to_excel(caminho_pronto, index=False)
        log(f"💾 Arquivo pronto salvo → prontos/quebras/{nome_pronto}")

        # 5. UPLOAD
        qtd = len(df_final)
        col_a = sheet.col_values(1)
        prox_linha = len(col_a) + 1

        log(f"📤 Enviando {qtd} linhas para o Google Sheets (Linha {prox_linha})...")
        dados = df_final.values.tolist()
        sheet.insert_rows(dados, row=prox_linha, value_input_option='USER_ENTERED')
        log(f"🎉 SUCESSO! {qtd} registros inseridos.")

    except Exception as e:
        log(f"❌ ERRO FATAL: {e}")
        raise e

if __name__ == "__main__":
    try:
        worker()
    except:
        pass