import customtkinter as ctk
import sys
import threading
import io
from datetime import datetime
from PIL import Image

# Importando seus módulos de lógica
import atualizar_vendas
import atualizar_quebras
import ponte_edge

# --- CONFIGURAÇÕES VISUAIS ---
ctk.set_appearance_mode("Dark")
ctk.set_default_color_theme("green")

class RedirectText(io.StringIO):
    """Classe utilitária para capturar prints e jogar na tela do app."""
    def __init__(self, text_widget):
        super().__init__()
        self.text_widget = text_widget

    def write(self, string):
        self.text_widget.after(0, self._append_text, string)

    def _append_text(self, string):
        try:
            self.text_widget.configure(state="normal")
            self.text_widget.insert("end", string)
            self.text_widget.see("end")
            self.text_widget.configure(state="disabled")
        except:
            pass

    def flush(self):
        pass

class BlocoRetratil(ctk.CTkFrame):
    """Componente que cria o efeito de 'Accordion'."""
    def __init__(self, master, title, button_text, command_func, color_status="#3B8ED0"):
        super().__init__(master, fg_color="transparent")
        
        # Garante que o bloco estique horizontalmente
        self.grid_columnconfigure(0, weight=1)
        self.command_func = command_func
        self.is_expanded = False

        # --- CABEÇALHO DO BLOCO ---
        self.header_frame = ctk.CTkFrame(self, fg_color="#2B2B2B", corner_radius=6)
        self.header_frame.grid(row=0, column=0, sticky="ew", pady=5)
        self.header_frame.grid_columnconfigure(1, weight=1)

        self.btn_toggle = ctk.CTkButton(
            self.header_frame, 
            text="▶", 
            width=30, 
            fg_color="transparent", 
            hover_color="#404040",
            command=self.toggle,
            font=("Arial", 14, "bold")
        )
        self.btn_toggle.grid(row=0, column=0, padx=5, pady=5)

        self.lbl_title = ctk.CTkLabel(self.header_frame, text=title, font=("Segoe UI", 16, "bold"))
        self.lbl_title.grid(row=0, column=1, sticky="w", padx=10)

        self.status_indicator = ctk.CTkLabel(self.header_frame, text="●", text_color=color_status, font=("Arial", 20))
        self.status_indicator.grid(row=0, column=2, padx=15)

        # --- CORPO DO BLOCO ---
        self.content_frame = ctk.CTkFrame(self, fg_color="#1E1E1E", corner_radius=6)
        self.content_frame.grid_columnconfigure(0, weight=1) # Estica conteúdo interno

        self.btn_action = ctk.CTkButton(
            self.content_frame, 
            text=button_text, 
            command=self.iniciar_tarefa,
            fg_color="#27ae60", 
            hover_color="#2ecc71",
            height=45, # Botão um pouco mais alto
            font=("Segoe UI", 13, "bold")
        )
        # Pack com fill='x' garante que o botão ocupe a largura
        self.btn_action.pack(pady=15, padx=20, fill="x")

        self.console = ctk.CTkTextbox(self.content_frame, height=200, font=("Consolas", 12), activate_scrollbars=True)
        self.console.pack(padx=10, pady=(0, 10), fill="both", expand=True)
        self.console.configure(state="disabled")

    def toggle(self):
        if self.is_expanded:
            self.content_frame.grid_forget()
            self.btn_toggle.configure(text="▶")
        else:
            self.content_frame.grid(row=1, column=0, sticky="ew", padx=10, pady=(0, 10))
            self.btn_toggle.configure(text="▼")
        self.is_expanded = not self.is_expanded

    def log_msg(self, msg):
        timestamp = datetime.now().strftime('%H:%M:%S')
        full_msg = f"[{timestamp}] {msg}\n"
        self.console.configure(state="normal")
        self.console.insert("end", full_msg)
        self.console.see("end")
        self.console.configure(state="disabled")

    def iniciar_tarefa(self):
        self.btn_action.configure(state="disabled", text="Executando...")
        self.status_indicator.configure(text_color="#f1c40f")
        t = threading.Thread(target=self.wrapper_execucao)
        t.start()

    def wrapper_execucao(self):
        old_stdout = sys.stdout
        sys.stdout = RedirectText(self.console)

        try:
            self.log_msg("--- Iniciando Processo ---")
            self.command_func()
            self.log_msg("--- Fim do Processo ---")
            self.status_indicator.configure(text_color="#2ecc71")
        except Exception as e:
            self.log_msg(f"❌ ERRO CRÍTICO: {str(e)}")
            self.status_indicator.configure(text_color="#e74c3c")
        finally:
            sys.stdout = old_stdout
            self.btn_action.configure(state="normal", text="Executar Novamente")

class AppYoumart(ctk.CTk):
    def __init__(self):
        super().__init__()

        # --- CORREÇÃO DE TAMANHO ---
        self.title("Painel de Controle - Youmart 2.0")
        # Define tamanho inicial maior (Wide)
        self.geometry("1000x800") 
        # Permite redimensionar tanto largura quanto altura
        self.resizable(True, True) 

        # Grid principal configurado para expandir
        self.grid_columnconfigure(0, weight=1)
        self.grid_rowconfigure(2, weight=1) # Onde fica o scroll

        # Título
        lbl_main = ctk.CTkLabel(self, text="YOUMART AUTOMAÇÃO", font=("Montserrat", 24, "bold"))
        lbl_main.grid(row=0, column=0, pady=(20, 5), sticky="ew")
        
        lbl_sub = ctk.CTkLabel(self, text="Painel de Integração e Dados", text_color="gray")
        lbl_sub.grid(row=1, column=0, pady=(0, 20), sticky="ew")

        # Container Scroll (Expansível)
        self.scroll_frame = ctk.CTkScrollableFrame(self, fg_color="transparent")
        self.scroll_frame.grid(row=2, column=0, sticky="nsew", padx=20, pady=10)
        self.scroll_frame.grid_columnconfigure(0, weight=1) # Força os filhos a esticarem

        # --- BLOCOS ---
        self.block_vendas = BlocoRetratil(
            self.scroll_frame,
            title="Atualizar Vendas",
            button_text="ATUALIZAR VENDAS (Google Sheets)",
            command_func=self.run_vendas_logic,
            color_status="#3498db"
        )
        self.block_vendas.grid(row=0, column=0, sticky="ew", pady=10)
        
        self.block_quebras = BlocoRetratil(
            self.scroll_frame,
            title="Atualizar Quebras",
            button_text="ATUALIZAR QUEBRAS (Painel Web)",
            command_func=self.run_quebras_logic,
            color_status="#9b59b6"
        )
        self.block_quebras.grid(row=1, column=0, sticky="ew", pady=10)

        # Rodapé
        lbl_footer = ctk.CTkLabel(self, text="v1.1 - Desktop Mode", font=("Arial", 10), text_color="gray")
        lbl_footer.grid(row=3, column=0, pady=10)

    def run_vendas_logic(self):
        atualizar_vendas.executar_ciclo()

    def run_quebras_logic(self):
        try:
            atualizar_quebras.worker() 
        except AttributeError:
            print("Erro: Verifique se 'atualizar_quebras.py' está limpo.")

if __name__ == "__main__":
    app = AppYoumart()
    app.mainloop()