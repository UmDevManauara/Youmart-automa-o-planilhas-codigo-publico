import gspread
from oauth2client.service_account import ServiceAccountCredentials
import pandas as pd
from datetime import datetime, timedelta
from playwright.sync_api import sync_playwright
import os
import time
from urllib.parse import quote
import ponte_edge

# --- CONFIGURAÇÕES ---
ID_PLANILHA = "1XouF0BAd5Ouzr1VqBNbnH8SnGXrnuZgWztI37OA_kec"
NOME_ABA = "Vendas"
ARQUIVO_CREDENCIAIS = "credentials.json"
PASTA_DOWNLOAD = os.getcwd()

# --- PASTAS DE HISTÓRICO ---
PASTA_ORIGINAIS = os.path.join(PASTA_DOWNLOAD, "originais", "vendas")
PASTA_PRONTOS   = os.path.join(PASTA_DOWNLOAD, "prontos",   "vendas")

def garantir_pastas():
    os.makedirs(PASTA_ORIGINAIS, exist_ok=True)
    os.makedirs(PASTA_PRONTOS,   exist_ok=True)

def nome_arquivo(dt_ini, dt_fim, extensao):
    """Gera nome no formato dd-mm-aaaa ate dd-mm-aaaa.extensao"""
    ini = dt_ini.strftime("%d-%m-%Y")
    fim = dt_fim.strftime("%d-%m-%Y")
    return f"{ini} ate {fim}.{extensao}"

def log(msg):
    print(msg)

def conectar_google_sheets():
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

def limpar_e_formatar_dados(caminho_arquivo):
    log(f"   (Processando arquivo: {os.path.basename(caminho_arquivo)})")

    try:
        df = pd.read_excel(caminho_arquivo, header=None, dtype=object, engine='openpyxl')
    except Exception as e:
        log(f"❌ Erro ao ler Excel baixado: {e}")
        return pd.DataFrame()

    if len(df) <= 15:
        return pd.DataFrame()

    # Ignora as 15 primeiras linhas de cabeçalho e a última linha de totais
    df_recorte = df.iloc[15:-1]

    # O sistema exporta do mais novo pro mais velho — invertemos
    df_final = df_recorte.iloc[::-1]
    df_final = df_final.fillna("")

    return df_final

def executar_ciclo():
    log("--- 🤖 ROBÔ YOUMART: SINCRONIZAÇÃO DE VENDAS ---")
    garantir_pastas()

    # 1. DESCOBRE ÚLTIMA DATA NA PLANILHA
    log("📊 Lendo planilha online para descobrir última data...")
    try:
        sheet = conectar_google_sheets()

        coluna_total = sheet.col_values(1)
        while len(coluna_total) > 0 and str(coluna_total[-1]).strip() == "":
            coluna_total.pop()

        ultima_linha_com_texto = len(coluna_total)
        proxima_linha = ultima_linha_com_texto + 1

        if ultima_linha_com_texto == 0:
            data_ultima = datetime(2024, 1, 1)
            log("⚠️ Planilha vazia. Baixando desde 01/01/2024.")
        else:
            ultima_data_str = coluna_total[-1]
            try:
                data_ultima = datetime.strptime(ultima_data_str, "%d/%m/%Y")
            except:
                try:
                    data_ultima = datetime.strptime(ultima_data_str, "%Y-%m-%d")
                except:
                    raise Exception(f"Erro na data da linha {ultima_linha_com_texto}: '{ultima_data_str}' não é válida.")

        log(f"📅 Última data registrada: {data_ultima.strftime('%d/%m/%Y')}")

    except Exception as e:
        log(f"❌ Erro de conexão/leitura: {e}")
        raise e

    # 2. DEFINE PERÍODO
    data_inicio = data_ultima + timedelta(days=1)
    data_fim    = datetime.now() - timedelta(days=1)
    data_inicio = data_inicio.replace(hour=0, minute=0, second=0, microsecond=0)
    data_fim    = data_fim.replace(hour=0, minute=0, second=0, microsecond=0)

    if data_inicio > data_fim:
        log("✅ Nada a fazer! A planilha já está atualizada até ontem.")
        return

    str_inicio = data_inicio.strftime("%d/%m/%Y") + " 00:00"
    str_fim    = data_fim.strftime("%d/%m/%Y")    + " 23:59"
    log(f"🚀 Baixando novos dados: {str_inicio} até {str_fim}")

    # 3. NOMES DE ARQUIVO COM PERÍODO
    nome_orig   = nome_arquivo(data_inicio, data_fim, "xlsx")
    nome_pronto = nome_arquivo(data_inicio, data_fim, "xlsx")
    caminho_original = os.path.join(PASTA_ORIGINAIS, nome_orig)
    caminho_pronto   = os.path.join(PASTA_PRONTOS,   nome_pronto)

    # 4. DOWNLOAD VIA EDGE
    url_base = "https://vmpay.vertitecnologia.com.br/youmart_mercado_autonomo/reports/vends"
    params = (
        f"?vend[occurred_at]=custom"
        f"&vend[occurred_at_start]={quote(str_inicio)}"
        f"&vend[occurred_at_end]={quote(str_fim)}"
        f"&vend[groups][]=day"
        f"&vend[groups][]=location"
        f"&per_page=50000"
    )

    download_ok = False
    try:
        with sync_playwright() as p:
            browser, context, page = ponte_edge.conectar_navegador(p)
            log("🔗 Acessando relatório de vendas...")
            try:
                page.goto(url_base + params, timeout=90000, wait_until="domcontentloaded")
            except Exception as e_goto:
                # Timeout de load não é crítico — o conteúdo pode já estar na página
                log(f"⚠️ Aviso no carregamento (tentando continuar): {e_goto}")

            # Aguarda o botão de exportar aparecer (confirma que o relatório gerou)
            log("⏳ Aguardando relatório carregar...")
            try:
                page.wait_for_selector("a[title='Exportar para Excel']", timeout=90000)
            except:
                log("⚠️ Botão de exportar não apareceu no tempo esperado, tentando mesmo assim...")

            log("📥 Clicando para baixar...")
            with page.expect_download(timeout=120000) as download_info:
                page.locator("a[title='Exportar para Excel']").click()

            download_info.value.save_as(caminho_original)
            log(f"✅ Download concluído → originais/vendas/{nome_orig}")
            download_ok = True

    except Exception as e:
        log(f"❌ Erro no navegador: {e}")
        raise e

    if not download_ok:
        raise Exception("O download falhou, abortando processamento.")

    # 5. TRATAMENTO
    log("🧹 Limpando e formatando dados...")
    try:
        df_limpo = limpar_e_formatar_dados(caminho_original)

        if df_limpo.empty:
            log("⚠️ Arquivo processado não gerou dados (verifique se há vendas no período).")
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

        antes = len(df_limpo)
        df_limpo = df_limpo[
            df_limpo.apply(lambda row: data_da_linha(row) not in datas_existentes, axis=1)
        ]
        depois = len(df_limpo)

        if antes != depois:
            log(f"⚠️ {antes - depois} linha(s) ignorada(s) por já existirem na planilha.")

        if df_limpo.empty:
            log("✅ Todas as datas do período já estavam na planilha. Nada a inserir.")
            return

        # Salva arquivo pronto
        df_limpo.to_excel(caminho_pronto, index=False, header=False)
        log(f"💾 Arquivo pronto salvo → prontos/vendas/{nome_pronto}")

        # 6. INSERÇÃO
        qtd_linhas = len(df_limpo)
        dados = df_limpo.values.tolist()

        log(f"📤 Inserindo {qtd_linhas} linhas na posição {proxima_linha}...")
        sheet.insert_rows(dados, row=proxima_linha, value_input_option='USER_ENTERED')
        log(f"🎉 SUCESSO! Vendas sincronizadas.")

    except Exception as e:
        log(f"❌ Erro ao processar dados: {e}")
        raise e

if __name__ == "__main__":
    executar_ciclo()