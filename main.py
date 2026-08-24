import tkinter as tk
from tkinter import ttk, filedialog, messagebox
import xml.etree.ElementTree as ET
import asyncio
import aiohttp
import threading
import json
import math
import os
import re

from dotenv import load_dotenv
from tiny_client.envio_tiny import EnvioDeDadosTiny
from ai.titulos_chatgpt import GeradorDeTitulos

load_dotenv()

FORNECEDORES_FILE = "data/fornecedores.json"
UNIFICACOES_FILE  = "data/unificacoes.json"

TOKENS = {
    "loja_1": os.getenv("TINY_TOKEN_LOJA_1"),
    "loja_2": os.getenv("TINY_TOKEN_LOJA_2"),
    "loja_3": os.getenv("TINY_TOKEN_LOJA_3"),
}
def carregar_fornecedores() -> list:
    if not os.path.exists(FORNECEDORES_FILE):
        return []
    with open(FORNECEDORES_FILE, "r", encoding="utf-8") as f:
        return json.load(f)


def salvar_fornecedores(lista: list):
    with open(FORNECEDORES_FILE, "w", encoding="utf-8") as f:
        json.dump(lista, f, indent=2, ensure_ascii=False)


def carregar_unificacoes() -> list:
    if not os.path.exists(UNIFICACOES_FILE):
        return []
    with open(UNIFICACOES_FILE, "r", encoding="utf-8") as f:
        return json.load(f)


def obter_sku_por_cod_fornecedor(sigla: str, cod_fornecedor: str, inf_ad_prod: str = "") -> dict | None:

    cod = str(cod_fornecedor).strip().lstrip("0")

    for fornecedor in carregar_fornecedores():
        if fornecedor.get("sigla") != sigla:
            continue

        matches = [
            (sku, dados)
            for sku, dados in fornecedor.get("SKU", {}).items()
            if str(dados.get("cod_fornecedor", "")).strip().lstrip("0") == cod
        ]

        if not matches:
            return None
        if len(matches) == 1:
            sku, dados = matches[0]
            return {"sku": sku, "ean": dados.get("ean", "")}

        if inf_ad_prod:
            for sku, dados in matches:
                if dados.get("infAdProd", "").strip() == inf_ad_prod.strip():
                    return {"sku": sku, "ean": dados.get("ean", "")}

    return None


def obter_sku_por_ean(sigla: str, ean: str) -> str | None:
    ean = str(ean).strip()
    for fornecedor in carregar_fornecedores():
        if fornecedor.get("sigla") != sigla:
            continue
        for sku, dados in fornecedor.get("SKU", {}).items():
            if str(dados.get("ean", "")).strip() == ean:
                return sku
    return None


def registrar_sku_no_fornecedor(sigla: str, cnpj: str, sku: str, ean: str, cod_fornecedor: str, nome: str = "", inf_ad_prod: str = ""):
    if not all([sku, ean, cod_fornecedor]):
        return

    fornecedores = carregar_fornecedores()
    cnpj_digits = re.sub(r"\D", "", cnpj)

    for fornecedor in fornecedores:
        if fornecedor.get("sigla") != sigla:
            continue
        cnpjs_salvos = [re.sub(r"\D", "", c) for c in fornecedor.get("cnpjs", [])]
        if cnpj_digits not in cnpjs_salvos:
            continue

        fornecedor.setdefault("SKU", {})[sku] = {
            "ean": ean,
            "cod_fornecedor": cod_fornecedor,
            "nome": nome,
            "infAdProd": inf_ad_prod,
        }
        break

    salvar_fornecedores(fornecedores)


def buscar_unificacoes_para_lista(skus: list) -> list:
    skus_set = set(skus)
    resultado = []
    for u in carregar_unificacoes():
        grupo = u.get("skus") or [u.get("sku1", ""), u.get("sku2", "")]
        if all(s in skus_set for s in grupo):
            resultado.append(u)
    return resultado

class App:
    def __init__(self, root: tk.Tk):
        self.root = root
        self.root.title("Importar XML - Artana Casa")
        self.root.geometry("1440x720")

        self.logs_sistema: list[tuple[str, str]] = []
        self.observacoes_completas: dict = {}
        self.checkboxes: dict = {}

        self._construir_ui()

    def _construir_ui(self):
        top = ttk.Frame(self.root)
        top.pack(fill="x", padx=10, pady=(10, 0))

        ttk.Button(top, text="Importar XML",          command=self.importar_xml).pack(side="left", padx=(0, 5))
        ttk.Button(top, text="Sugerir Títulos (IA)",  command=self.sugerir_titulos_ia).pack(side="left", padx=(0, 5))
        ttk.Button(top, text="Enviar para o Tiny",    command=self.enviar_para_tiny).pack(side="right", padx=(0, 10))
        ttk.Button(top, text="Ver Logs",              command=self.abrir_popup_log).pack(side="right", padx=(0, 10))

        frame = ttk.Frame(self.root)
        frame.pack(fill="both", expand=True, padx=10, pady=(5, 10))

        colunas = ("col_sku", "col_desc", "col_gtin", "col_nf", "col_status_tiny")
        self.tree = ttk.Treeview(frame, columns=colunas, show="headings", selectmode="extended")
        for col in colunas:
            self.tree.heading(col, text=col.replace("col_", "").upper())
            self.tree.column(col, width=140)

        scroll_y = ttk.Scrollbar(frame, orient="vertical",   command=self.tree.yview)
        scroll_x = ttk.Scrollbar(frame, orient="horizontal", command=self.tree.xview)
        self.tree.configure(yscrollcommand=scroll_y.set, xscrollcommand=scroll_x.set)

        scroll_y.pack(side="right",  fill="y")
        scroll_x.pack(side="bottom", fill="x")
        self.tree.pack(fill="both", expand=True)

    def registrar_log(self, msg: str, tipo: str = "normal"):
        self.logs_sistema.append((msg + "\n", tipo))
        if self.texto_logs and self.texto_logs.winfo_exists():
            self.texto_logs.configure(state="normal")
            self.texto_logs.insert("end", msg + "\n", tipo)
            self.texto_logs.configure(state="disabled")
            self.texto_logs.see("end")

    def abrir_popup_log(self):
        popup = tk.Toplevel(self.root)
        popup.title("Logs do Sistema")
        popup.geometry("750x450")

        frame = ttk.Frame(popup)
        frame.pack(fill="both", expand=True, padx=10, pady=10)

        sb = ttk.Scrollbar(frame)
        sb.pack(side="right", fill="y")

        self.texto_logs = tk.Text(
            frame, wrap="word", yscrollcommand=sb.set,
            font=("Consolas", 10), bg="#f4f4f4", fg="#2b2b2b",
        )
        self.texto_logs.pack(side="left", fill="both", expand=True)
        sb.config(command=self.texto_logs.yview)

        self.texto_logs.tag_configure("erro",    foreground="#d32f2f", font=("Consolas", 10, "bold"))
        self.texto_logs.tag_configure("sucesso", foreground="#2e7d32", font=("Consolas", 10, "bold"))
        self.texto_logs.tag_configure("aviso",   foreground="#e65100", font=("Consolas", 10, "bold"))
        self.texto_logs.tag_configure("normal",  foreground="#2b2b2b")
        self.texto_logs.tag_configure("body",    foreground="#1565c0", font=("Consolas", 9))
        self.texto_logs.tag_configure("titulo",  foreground="#6a1b9a", font=("Consolas", 10, "bold"))

        self.texto_logs.configure(state="normal")
        for mensagem, tipo in self.logs_sistema:
            self.texto_logs.insert("end", mensagem, tipo)
        self.texto_logs.configure(state="disabled")
        self.texto_logs.see("end")

        def ao_fechar():
            self.texto_logs = None
            popup.destroy()

        popup.protocol("WM_DELETE_WINDOW", ao_fechar)

    def importar_xml(self):

        caminho = filedialog.askopenfilename(filetypes=[("XML Files", "*.xml")])
        if not caminho:
            return

        try:
            xml_tree = ET.parse(caminho)
            root = xml_tree.getroot()
        except Exception as e:
            messagebox.showerror("Erro", f"Não foi possível ler o XML:\n{e}")
            return

        ns = {"nfe": "http://www.portalfiscal.inf.br/nfe"}
        cnpj_emitente = root.findtext(".//nfe:emit/nfe:CNPJ", default="", namespaces=ns)
        nome_emitente = root.findtext(".//nfe:emit/nfe:xNome", default="", namespaces=ns)
        numero_nf     = root.findtext(".//nfe:ide/nfe:nNF",   default="", namespaces=ns)
        dets          = root.findall(".//nfe:det", ns)

        self.sigla_fornecedor = self._resolver_sigla_fornecedor(cnpj_emitente)
        self.cnpj_fornecedor  = cnpj_emitente

        self.registrar_log(f"[XML] NF-e {numero_nf} | Emitente: {nome_emitente} | {len(dets)} produto(s)", tipo="titulo")

        for row in self.tree.get_children():
            self.tree.delete(row)

        self.abrir_popup_aguarde(len(dets))
        threading.Thread(
            target=self.processar_produtos,
            args=(dets, cnpj_emitente, numero_nf),
            daemon=True
        ).start()

    def _resolver_sigla_fornecedor(self, cnpj: str) -> str:
        cnpj_digits = re.sub(r"\D", "", cnpj)
        for f in carregar_fornecedores():
            cnpjs_salvos = [re.sub(r"\D", "", c) for c in f.get("cnpjs", [])]
            if cnpj_digits in cnpjs_salvos:
                return f.get("sigla", "")
        return ""

    def processar_produtos(self, dets: list, cnpj_fornecedor: str, numero_nf: str):
        asyncio.run(self._processar_async(dets, cnpj_fornecedor, numero_nf))

    async def _processar_async(self, dets: list, cnpj_fornecedor: str, numero_nf: str):
        ns = {"nfe": "http://www.portalfiscal.inf.br/nfe"}
        skus_no_xml = self._coletar_skus_do_xml(dets, ns)
        unificacoes_ativas = buscar_unificacoes_para_lista(skus_no_xml)
        skus_suprimidas = {s for u in unificacoes_ativas for s in u.get("skus", [])}
        unif_exibidos: dict = {}

        envio = EnvioDeDadosTiny(tokens=TOKENS, log_callback=self.registrar_log)

        async with aiohttp.ClientSession() as session:
            for i, det in enumerate(dets, start=1):
                prod = det.find("nfe:prod", ns)
                if prod is None:
                    continue
                
                c_prod      = prod.findtext("nfe:cProd",   default="", namespaces=ns)
                gtin_xml    = prod.findtext("nfe:cEAN",    default="", namespaces=ns).strip()
                x_prod      = prod.findtext("nfe:xProd",   default="", namespaces=ns)
                q_com_raw   = prod.findtext("nfe:qCom",    default="0", namespaces=ns)
                v_un_com    = prod.findtext("nfe:vUnCom",  default="", namespaces=ns)
                u_com       = prod.findtext("nfe:uCom",    default="UN", namespaces=ns)
                inf_ad_prod = det.findtext("nfe:infAdProd", default="", namespaces=ns)

                try:
                    qtd = str(math.floor(float(q_com_raw)))
                except ValueError:
                    qtd = "0"

                self.root.after(0, lambda i=i: self.atualizar_popup(f"Consultando produto {i}"))
                self.registrar_log(f"──────────────────────────────", tipo="normal")
                self.registrar_log(f"[XML] Produto {i}: {x_prod} | cProd={c_prod} | GTIN={gtin_xml}", tipo="aviso")

                gtin_valido = (
                    gtin_xml
                    and gtin_xml.upper() not in ("", "SEM GTIN")
                    and gtin_xml != c_prod
                    and len(gtin_xml.lstrip("0")) >= 8
                    and gtin_xml.lstrip("0").isdigit()
                )

                produto_tiny = None

                if gtin_valido:
                    produto_tiny = await envio.buscar_produto_por_sku(gtin_xml)
                    self.registrar_log(f"[XML] Produto {i}: buscando por GTIN {gtin_xml}", tipo="aviso")

                if not produto_tiny:
                    mapeamento = obter_sku_por_cod_fornecedor(
                        self.sigla_fornecedor, c_prod, inf_ad_prod=inf_ad_prod
                    )
                    if mapeamento:
                        produto_tiny = await envio.buscar_produto_por_sku(mapeamento["sku"])
                        self.registrar_log(f"[XML] Produto {i}: cod_fornecedor '{c_prod}' → SKU '{mapeamento['sku']}'", tipo="aviso")
                    else:
                        # Produto novo — não existe no Tiny ainda
                        self.registrar_log(f"[XML] Produto {i}: sem mapeamento → PRODUTO NOVO", tipo="normal")

                if produto_tiny:
                    sku   = produto_tiny.get("codigo", "")
                    nome  = produto_tiny.get("nome", x_prod)
                    gtin  = produto_tiny.get("gtin", gtin_xml)
                    saldo = sum(produto_tiny.get("saldos_por_loja", {}).values())
                    status = "Cadastrado"
                    self.registrar_log(f"[XML] Produto {i}: ✅ SKU={sku} | Saldo total={saldo}", tipo="sucesso")
                else:
                    sku   = ""
                    nome  = x_prod
                    gtin  = gtin_xml
                    saldo = 0
                    status = "Novo"

                linha = (sku, nome, gtin, qtd, status)
                self.root.after(0, lambda l=linha: self.tree.insert("", "end", values=l))

        self.root.after(0, self.fechar_popup_aguarde)

    def _coletar_skus_do_xml(self, dets: list, ns: dict) -> list:
        skus = []
        for det in dets:
            prod = det.find("nfe:prod", ns)
            if prod is None:
                continue
            c_prod  = prod.findtext("nfe:cProd", default="", namespaces=ns)
            gtin    = prod.findtext("nfe:cEAN",  default="", namespaces=ns).strip()
            inf_ad  = det.findtext("nfe:infAdProd", default="", namespaces=ns)

            mapeamento = obter_sku_por_cod_fornecedor(self.sigla_fornecedor, c_prod, inf_ad)
            if mapeamento:
                skus.append(mapeamento["sku"])
            sku_por_ean = obter_sku_por_ean(self.sigla_fornecedor, gtin) if gtin else None
            if sku_por_ean:
                skus.append(sku_por_ean)
        return skus

    def sugerir_titulos_ia(self):
        selecionados = [
            iid for iid in self.tree.get_children()
            if self.checkboxes.get(iid)
        ]

        if not selecionados:
            messagebox.showwarning("Aviso", "Selecione ao menos um produto.")
            return

        produtos = [
            {
                "iid": iid,
                "nome": self.tree.set(iid, "col_desc"),
                "infAdProd": "",  # disponível no sistema completo via coluna específica para isso
            }
            for iid in selecionados
        ]

        self.abrir_popup_aguarde(len(produtos))

        def _worker():
            gerador = GeradorDeTitulos(
                log_callback=lambda msg, tipo="normal": self.root.after(0, self.registrar_log, msg, tipo)
            )
            try:
                resultados = asyncio.run(gerador.gerar_titulos(produtos))
            except Exception as e:
                self.root.after(0, lambda: messagebox.showerror("Erro", f"Falha ao consultar a API:\n{e}"))
                resultados = []

            self.root.after(0, self.fechar_popup_aguarde)
            self.root.after(0, lambda: self._popup_revisao_titulos(resultados))

        threading.Thread(target=_worker, daemon=True).start()

    def _popup_revisao_titulos(self, resultados: list):
        sucesso = [r for r in resultados if r.get("sucesso")]
        if not sucesso:
            messagebox.showwarning("Aviso", "Nenhum título foi gerado.")
            return

        popup = tk.Toplevel(self.root)
        popup.title("Revisar Sugestões de Título (IA)")
        popup.grab_set()
        popup.geometry("640x480")

        frm = ttk.Frame(popup, padding=16)
        frm.pack(fill="both", expand=True)

        ttk.Label(frm, text="Revisar Sugestões de Título", font=("Segoe UI", 12, "bold")).pack(anchor="w")
        ttk.Label(
            frm,
            text=f"{len(sucesso)} sugestão(ões) gerada(s). Marque as que deseja aplicar:",
            font=("Segoe UI", 9), foreground="#555"
        ).pack(anchor="w", pady=(4, 10))

        canvas = tk.Canvas(frm, highlightthickness=0)
        sb = ttk.Scrollbar(frm, orient="vertical", command=canvas.yview)
        lista = ttk.Frame(canvas)
        lista.bind("<Configure>", lambda e: canvas.configure(scrollregion=canvas.bbox("all")))
        canvas.create_window((0, 0), window=lista, anchor="nw")
        canvas.configure(yscrollcommand=sb.set)
        canvas.pack(side="left", fill="both", expand=True)
        sb.pack(side="right", fill="y")

        itens: list[tuple[tk.BooleanVar, dict]] = []
        for r in sucesso:
            var = tk.BooleanVar(value=True)
            itens.append((var, r))
            bloco = ttk.Frame(lista, padding=(0, 6))
            bloco.pack(fill="x")
            ttk.Checkbutton(bloco, variable=var).grid(row=0, column=0, rowspan=2, sticky="n", padx=(0, 8))
            ttk.Label(bloco, text=f"De: {r['nome_original']}", font=("Segoe UI", 8), foreground="#999", wraplength=520, justify="left").grid(row=0, column=1, sticky="w")
            ttk.Label(bloco, text=f"Para: {r['titulo_sugerido']}", font=("Segoe UI", 9, "bold"), foreground="#1565c0", wraplength=520, justify="left").grid(row=1, column=1, sticky="w")
            ttk.Separator(lista, orient="horizontal").pack(fill="x", pady=2)

        def _aplicar():
            aplicados = [(var, r) for var, r in itens if var.get()]
            for _, r in aplicados:
                if self.tree.exists(r["iid"]):
                    self.tree.set(r["iid"], "col_desc", r["titulo_sugerido"])
            popup.destroy()
            messagebox.showinfo("Concluído", f"{len(aplicados)} título(s) aplicado(s).")

        btn_frame = ttk.Frame(frm)
        btn_frame.pack(fill="x", pady=(12, 0))
        ttk.Button(btn_frame, text="Cancelar",              command=popup.destroy).pack(side="right", padx=(6, 0))
        ttk.Button(btn_frame, text="Aplicar Selecionados",  command=_aplicar).pack(side="right")

    def enviar_para_tiny(self):
        linhas = self.linhas_selecionadas()
        if not linhas:
            messagebox.showwarning("Atenção", "Nenhum registro selecionado.")
            return

        self.abrir_popup_progresso(len(linhas))

        envio = EnvioDeDadosTiny(
            tokens=TOKENS,
            log_callback=lambda msg, tipo="normal": self.root.after(0, self.registrar_log, msg, tipo)
        )

        def _worker():
            asyncio.run(self._executar_envio_async(envio, linhas))

        threading.Thread(target=_worker, daemon=True).start()

    async def _executar_envio_async(self, envio: EnvioDeDadosTiny, linhas: list):
        produtos_novos:  dict[str, list] = {loja: [] for loja in TOKENS}
        estoques:        dict[str, list] = {loja: [] for loja in TOKENS}

        for linha in linhas:
            sku    = linha.get("col_sku", "")
            status = linha.get("col_status_tiny", "")

            self.registrar_log(f"[ENVIO] SKU: {sku or 'NOVO'} | Status: {status}", tipo="titulo")

            for loja in TOKENS:
                id_produto = linha.get(f"col_id_{loja}", "")
                qtd_nf     = self._to_int_safe(linha.get(f"col_nf_{loja}", "0"))

                if id_produto:
                    if qtd_nf > 0:
                        estoques[loja].append({
                            "id":         id_produto,
                            "quantidade": qtd_nf,
                            "obs":        linha.get("col_num_nf", ""),
                            "sku":        sku,
                        })
                else:
                    produto_payload = self._montar_payload_produto(linha, loja)
                    produtos_novos[loja].append(produto_payload)

        total_enviados = 0
        for loja in TOKENS:
            if produtos_novos[loja]:
                resultados = await envio.enviar_produtos(produtos_novos[loja], loja)
                total_enviados += sum(1 for r in resultados if r.get("sucesso"))

            if estoques[loja]:
                await envio.enviar_estoque(estoques[loja], loja)

        self.root.after(0, self.fechar_popup_progresso)
        self.root.after(0, lambda: messagebox.showinfo(
            "Concluído", f"✅ {total_enviados} produto(s) enviado(s) com sucesso."
        ))

    def _montar_payload_produto(self, linha: dict, loja: str) -> dict:
        preco = self._to_float_safe(linha.get("col_preco_venda_novo") or linha.get("col_preco_venda_atual"))
        return {
            "produtos": [{
                "produto": {
                    "codigo":              linha.get("col_sku", ""),
                    "nome":                linha.get("col_desc", ""),
                    "unidade":             linha.get("col_unidade", "UN"),
                    "preco":               math.ceil(preco),
                    "preco_custo":         linha.get("col_nf_novo", ""),
                    "gtin":                linha.get("col_gtin", ""),
                    "codigo_pelo_fornecedor": linha.get("col_cod_fornecedor", ""),
                    "situacao":            "A",
                    "tipo":                "P",
                    "origem":              "0",
                    "estoque_atual":       self._to_int_safe(linha.get(f"col_nf_{loja}", "0")),
                }
            }]
        }
    def abrir_popup_aguarde(self, total: int):
        self.popup_aguarde = tk.Toplevel(self.root)
        self.popup_aguarde.title("Aguarde")
        self.popup_aguarde.resizable(False, False)
        self.popup_aguarde.transient(self.root)
        self.popup_aguarde.grab_set()
        self.popup_aguarde.geometry("350x100")

        self.label_popup = ttk.Label(self.popup_aguarde, text="Iniciando consultas...", anchor="center")
        self.label_popup.pack(expand=True, fill="both", padx=10, pady=10)

        self.progress = ttk.Progressbar(self.popup_aguarde, mode="indeterminate")
        self.progress.pack(fill="x", padx=20, pady=(0, 10))
        self.progress.start(10)

        self.total_produtos = total
        self.produtos_processados = 0

    def atualizar_popup(self, mensagem: str = "Consultando..."):
        self.produtos_processados += 1
        self.label_popup.config(text=f"{mensagem} ({self.produtos_processados}/{self.total_produtos})")
        self.root.update_idletasks()

    def fechar_popup_aguarde(self):
        if hasattr(self, "popup_aguarde") and self.popup_aguarde.winfo_exists():
            self.popup_aguarde.destroy()

    def abrir_popup_progresso(self, total: int):
        self.popup_progresso = tk.Toplevel(self.root)
        self.popup_progresso.title("Enviando para o Tiny...")
        self.popup_progresso.resizable(False, False)
        self.popup_progresso.transient(self.root)
        self.popup_progresso.grab_set()
        self.popup_progresso.geometry("460x140")

        self.lbl_popup_status = ttk.Label(self.popup_progresso, text="Preparando envio...", anchor="center")
        self.lbl_popup_status.pack(pady=(18, 6))

        self.popup_progress = ttk.Progressbar(self.popup_progresso, length=400, maximum=max(total, 1), mode="determinate")
        self.popup_progress.pack(pady=(0, 18))
        self.popup_progress["value"] = 0

    def fechar_popup_progresso(self):
        if hasattr(self, "popup_progresso") and self.popup_progresso.winfo_exists():
            self.popup_progresso.destroy()

    def linhas_selecionadas(self) -> list[dict]:
        colunas = self.tree["columns"]
        resultado = []
        for iid, marcado in self.checkboxes.items():
            if marcado and self.tree.exists(iid):
                valores = self.tree.item(iid, "values")
                resultado.append(dict(zip(colunas, valores)))
        return resultado

    @staticmethod
    def _to_float_safe(valor) -> float:
        try:
            return float(str(valor).replace(",", "."))
        except (ValueError, TypeError):
            return 0.0

    @staticmethod
    def _to_int_safe(valor) -> int:
        try:
            return int(float(str(valor).replace(",", ".")))
        except (ValueError, TypeError):
            return 0

if __name__ == "__main__":
    root = tk.Tk()
    App(root)
    root.mainloop()
