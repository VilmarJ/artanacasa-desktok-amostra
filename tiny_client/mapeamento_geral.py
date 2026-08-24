import asyncio
import aiohttp
import json
import os
from dotenv import load_dotenv

load_dotenv()

FORNECEDORES_FILE = "data/fornecedores.json"
BASE_URL = "https://api.tiny.com.br/api2"
DELAY = 1  # segundos entre requisições (respeita o ratelimit do Tiny) 

TOKENS = {
    "loja_1": os.getenv("TINY_TOKEN_LOJA_1"),
    "loja_2": os.getenv("TINY_TOKEN_LOJA_2"),
}

SIGLA_FILTRO = None

def carregar_fornecedores() -> list:
    if not os.path.exists(FORNECEDORES_FILE):
        raise FileNotFoundError(f"Arquivo '{FORNECEDORES_FILE}' não encontrado.")
    with open(FORNECEDORES_FILE, "r", encoding="utf-8") as f:
        return json.load(f)


def salvar_fornecedores(dados: list):
    with open(FORNECEDORES_FILE, "w", encoding="utf-8") as f:
        json.dump(dados, f, indent=2, ensure_ascii=False)
    print("[OK] fornecedores.json salvo.")


def obter_lista_global_skus(fornecedores: list) -> list:
    for item in fornecedores:
        if isinstance(item, dict) and "skus" in item:
            return item["skus"]
    return []


async def buscar_produto_por_sku(session, token: str, sku: str) -> dict | None:
    url = f"{BASE_URL}/produtos.pesquisa.php"
    params = {"token": token, "formato": "json", "pesquisa": sku}

    try:
        async with session.get(url, params=params) as resp:
            dados = json.loads(await resp.text())
            retorno = dados.get("retorno", {})
            if retorno.get("status") != "OK":
                return None
            for item in retorno.get("produtos", []):
                produto = item.get("produto", {})
                if str(produto.get("codigo", "")).strip() == sku:
                    return produto
    except Exception as e:
        print(f"  [ERRO busca sku={sku}] {e}")

    return None


async def obter_detalhes_produto(session, token: str, id_produto: str) -> dict:
    url = f"{BASE_URL}/produto.obter.php"
    params = {"token": token, "formato": "json", "id": id_produto}

    try:
        async with session.get(url, params=params) as resp:
            dados = json.loads(await resp.text())
            retorno = dados.get("retorno", {})
            if retorno.get("status") == "OK":
                return retorno.get("produto", {})
    except Exception as e:
        print(f"  [ERRO obter id={id_produto}] {e}")

    return {}


async def mapear_fornecedor(session, fornecedor: dict, skus_globais: list) -> dict:
    sigla = fornecedor.get("sigla", "").strip()
    if not sigla:
        return {}

    skus_mapeados = set(fornecedor.get("SKU", {}).keys())
    skus_da_sigla = [s for s in skus_globais if str(s).strip().upper().startswith(sigla.upper())]
    skus_pendentes = [s for s in skus_da_sigla if s not in skus_mapeados]

    print(f"\n{'='*50}")
    print(f"Fornecedor: {sigla} | {fornecedor.get('nome', '')}")
    print(f"  SKUs na lista global  : {len(skus_da_sigla)}")
    print(f"  Já mapeados           : {len(skus_mapeados)}")
    print(f"  Pendentes para buscar : {len(skus_pendentes)}")

    if not skus_pendentes:
        print("  ✅ Nenhum SKU pendente.")
        return {}

    novos = {}

    for sku in skus_pendentes:
        encontrado = False

        for loja, token in TOKENS.items():
            if not token:
                continue

            produto = await buscar_produto_por_sku(session, token, sku)
            await asyncio.sleep(DELAY)

            if not produto:
                continue

            id_produto = str(produto.get("id", "")).strip()
            if not id_produto:
                continue

            detalhes = await obter_detalhes_produto(session, token, id_produto)
            await asyncio.sleep(DELAY)

            ean = str(detalhes.get("gtin") or detalhes.get("codigo_gtin") or "").strip()
            cod_forn = str(detalhes.get("codigo_pelo_fornecedor") or "").strip()

            if not ean and not cod_forn:
                print(f"  ⚠️  [{sku}] Encontrado mas sem EAN e sem cod_fornecedor — ignorando.")
                encontrado = True
                break

            novos[sku] = {"ean": ean, "cod_fornecedor": cod_forn}
            print(f"  ✅ [{sku}] EAN={ean} | COD_FORN={cod_forn} ({loja})")
            encontrado = True
            break

        if not encontrado:
            print(f"  ❌ [{sku}] Não encontrado em nenhuma loja.")

    print(f"\n  Novos mapeamentos: {len(novos)}")
    return novos

async def main():
    fornecedores = carregar_fornecedores()
    skus_globais = obter_lista_global_skus(fornecedores)
    print(f"Total de SKUs na lista global: {len(skus_globais)}")

    fornecedores_validos = [
        f for f in fornecedores
        if isinstance(f, dict)
        and f.get("sigla", "").strip()
        and (SIGLA_FILTRO is None or f["sigla"].strip().upper() == SIGLA_FILTRO.upper())
    ]
    print(f"Fornecedores a processar: {len(fornecedores_validos)}")

    total_novos = 0

    async with aiohttp.ClientSession() as session:
        for fornecedor in fornecedores_validos:
            novos = await mapear_fornecedor(session, fornecedor, skus_globais)

            if novos:
                fornecedor.setdefault("SKU", {}).update(novos)
                total_novos += len(novos)
                salvar_fornecedores(fornecedores)

    print(f"\n{'='*50}")
    print(f"✅ Mapeamento concluído! Novos SKUs adicionados: {total_novos}")


if __name__ == "__main__":
    asyncio.run(main())
