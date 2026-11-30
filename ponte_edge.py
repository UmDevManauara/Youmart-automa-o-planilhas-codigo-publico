# Arquivo: ponte_edge.py
# Função: Padronizar a conexão com o navegador Edge (Porta 9222)

def conectar_navegador(playwright_instance):
    """
    Tenta conectar ao Edge na porta 9222.
    Retorna uma tupla: (browser, context, page)
    Se falhar, levanta uma exceção explicativa.
    """
    print("🔌 [PONTE] Iniciando conexão com o Edge...")
    
    try:
        # Tenta a conexão padrão
        browser = playwright_instance.chromium.connect_over_cdp("http://localhost:9222")
        
        # Validações de segurança
        if not browser.contexts:
            raise Exception("Navegador conectado, mas sem contexto (janela fechada?).")
            
        context = browser.contexts[0]
        
        if not context.pages:
            raise Exception("Navegador aberto, mas nenhuma aba encontrada.")
            
        page = context.pages[0]
        
        print(f"✅ [PONTE] Sucesso! Controlando aba: {page.title()}")
        return browser, context, page

    except Exception as e:
        # Se der erro, tratamos a mensagem para ficar legível
        erro_msg = str(e)
        if "Connection refused" in erro_msg:
            raise Exception("O Edge não foi encontrado na porta 9222.\nVerifique se ele está aberto pelo atalho correto.")
        else:
            raise Exception(f"Erro na Ponte: {erro_msg}")