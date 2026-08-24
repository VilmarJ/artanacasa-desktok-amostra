import requests
import json
import os
from dotenv import load_dotenv
load_dotenv()

FORNECEDORES_FILE = "data/fornecedores.json"
TOKEN = os.getenv("TINY_TOKEN_LOJA_1")
BASE_URL = "https://api.tiny.com.br/api2/produtos.pesquisa.php"

def carregar_fornecedores() -> list:
    if not os.path.exists(FORNECEDORES_FILE):
        return []
    with open(FORNECEDORES_FILE, "r", encoding="utf-8") as f:
        return json.load(f)

def salvar_fornecedores(dados: list):
    with open(FORNECEDORES_FILE, "w", encoding="utf-8") as f:
        json.dump(dados, f, ensure_ascii=False, indent=2)

def coletar_skus() -> set:
    params = {"formato": "json", "token": TOKEN, "pesquisa": "A", "pagina": 1}

    resp = requests.get(BASE_URL, params=params, timeout=30).json()
    total_paginas = int(resp.get("retorno", {}).get("numero_paginas", 1))

    skus = set()

    def extrair_skus(dados):
        for item in dados.get("retorno", {}).get("produtos", []):
            codigo = item.get("produto", {}).get("codigo")
            if codigo:
                skus.add(codigo.strip().upper())

    extrair_skus(resp)
    print(f"Página 1/{total_paginas} processada.")

    for pagina in range(2, total_paginas + 1):
        params["pagina"] = pagina
        resp = requests.get(BASE_URL, params=params, timeout=30).json()

        if resp.get("retorno", {}).get("status_processamento") != "3":
            print(f"Erro na página {pagina}, pulando...")
            continue

        extrair_skus(resp)
        print(f"Página {pagina}/{total_paginas} processada.")

    return skus

def main():
    print("Iniciando coleta de SKUs...")
    fornecedores = carregar_fornecedores()

    bloco_skus = next((i for i in fornecedores if isinstance(i, dict) and "skus" in i), None)
    if bloco_skus is None:
        bloco_skus = {"skus": []}
        fornecedores.append(bloco_skus)

    skus_existentes = set(sku.strip().upper() for sku in bloco_skus.get("skus", []))
    skus_novos = coletar_skus()

    todos = skus_existentes | skus_novos
    bloco_skus["skus"] = sorted(todos)

    salvar_fornecedores(fornecedores)
    print(f"\n✅ Total de SKUs únicos armazenados: {len(bloco_skus['skus'])}")

if __name__ == "__main__":
    main()
