import aiohttp
import asyncio
import json


class EnvioDeDadosTiny:
    BASE_URL = "https://api.tiny.com.br/api2"

    def __init__(self, tokens: dict, log_callback=None):
        self.tokens = tokens
        self.log = log_callback or (lambda msg, tipo="normal": None)
        self.semaphore = asyncio.Semaphore(1)

    async def _com_retry(self, chamada, descricao="requisição", max_tentativas=5):
        for tentativa in range(1, max_tentativas + 1):
            try:
                dados = await chamada()

                codigo_erro = (
                    dados.get("retorno", {}).get("codigo_erro")
                    if isinstance(dados, dict)
                    else None
                )
                if codigo_erro == 6:
                    espera = 10 * tentativa
                    print(f"[RETRY] Rate limit em '{descricao}' — aguardando {espera}s... ({tentativa}/{max_tentativas})")
                    self.log(f"[RETRY] Rate limit — aguardando {espera}s... ({tentativa}/{max_tentativas})", tipo="aviso")
                    await asyncio.sleep(espera)
                    continue

                return dados

            except Exception as e:
                espera = 5 * tentativa
                print(f"[RETRY] Erro de rede em '{descricao}' ({tentativa}/{max_tentativas}): {e} — aguardando {espera}s...")
                if tentativa == max_tentativas:
                    raise
                await asyncio.sleep(espera)

        return {}

    def _token(self, loja: str) -> str:
        token = self.tokens.get(loja)
        if not token:
            raise ValueError(f"Loja '{loja}' não encontrada nos tokens configurados.")
        return token

    async def enviar_produtos(self, produtos: list, loja: str) -> list:
        if not produtos:
            return []

        token = self._token(loja)
        url = f"{self.BASE_URL}/produto.incluir.php"
        resultados = []

        async with aiohttp.ClientSession() as session:
            for produto in produtos:
                sku = produto.get("produtos", [{}])[0].get("produto", {}).get("codigo", "?")
                params = {
                    "token": token,
                    "formato": "json",
                    "produto": json.dumps(produto, ensure_ascii=False),
                }

                self.log(f"[ENVIO] SKU: {sku} → {loja.upper()}", tipo="normal")

                async def _post():
                    async with session.post(url, params=params) as resp:
                        return json.loads(await resp.text())

                async with self.semaphore:
                    try:
                        dados = await self._com_retry(_post, descricao=f"enviar produto {sku} [{loja}]")
                        retorno = dados.get("retorno", {})

                        if retorno.get("status") == "OK":
                            ids = [
                                r.get("registro", {}).get("id")
                                for r in retorno.get("registros", [])
                                if r.get("registro", {}).get("id")
                            ]
                            resultados.append({"sucesso": True, "ids": ids})
                            self.log(f"[{loja.upper()}] ✅ Produto cadastrado. ID(s): {ids}", tipo="sucesso")
                        else:
                            resultados.append({"sucesso": False, "erro": retorno})
                            self.log(f"[{loja.upper()}] ❌ Erro: {retorno}", tipo="erro")

                    except Exception as e:
                        resultados.append({"sucesso": False, "erro": str(e)})

                    await asyncio.sleep(5)  # respeita o rate limit do Tiny

        return resultados

    async def enviar_estoque(self, estoques: list, loja: str) -> list:
        if not estoques:
            return []

        token = self._token(loja)
        url = f"{self.BASE_URL}/produto.atualizar.estoque.php"
        resultados = []

        async with aiohttp.ClientSession() as session:
            for item in estoques:
                num_nf = item.get("obs", "")
                obs = f"NF {num_nf}" if num_nf else "Sem NF"

                estoque_payload = {
                    "estoque": {
                        "idProduto": item["id"],
                        "tipo": "E",
                        "quantidade": str(item["quantidade"]),
                        "observacoes": obs,
                    }
                }
                params = {
                    "token": token,
                    "formato": "json",
                    "estoque": json.dumps(estoque_payload, ensure_ascii=False),
                }

                async def _post():
                    async with session.post(url, params=params) as resp:
                        return json.loads(await resp.text())

                async with self.semaphore:
                    try:
                        dados = await self._com_retry(_post, descricao=f"estoque id={item['id']} [{loja}]")
                        retorno = dados.get("retorno", {})
                        sucesso = retorno.get("status") == "OK"
                        resultados.append({"sucesso": sucesso, "sku": item.get("sku", "?")})

                        tipo_log = "sucesso" if sucesso else "erro"
                        self.log(f"[ESTOQUE] {'✅' if sucesso else '❌'} SKU {item.get('sku', '?')} → {loja}", tipo=tipo_log)

                    except Exception as e:
                        resultados.append({"sucesso": False, "sku": item.get("sku", "?"), "erro": str(e)})

                    await asyncio.sleep(2)

        return resultados

    async def buscar_produto_por_sku(self, sku: str) -> dict | None:

        if not sku:
            return None

        sku = str(sku).strip()

        async def _buscar_id(session, token, nome_loja):
            url = f"{self.BASE_URL}/produtos.pesquisa.php"
            params = {"token": token, "formato": "json", "pesquisa": sku}

            async def _get():
                async with session.get(url, params=params) as resp:
                    return json.loads(await resp.text())

            try:
                dados = await self._com_retry(_get, descricao=f"buscar SKU {sku} [{nome_loja}]")
                for item in dados.get("retorno", {}).get("produtos", []):
                    produto = item.get("produto", {})
                    if str(produto.get("codigo", "")).strip() == sku:
                        return produto.get("id")
            except Exception as e:
                print(f"[{nome_loja}] Erro na busca: {e}")
            return None

        async def _obter_detalhes(session, token, id_produto):
            url = f"{self.BASE_URL}/produto.obter.php"
            params = {"token": token, "formato": "json", "id": id_produto}
            try:
                async with session.get(url, params=params) as resp:
                    dados = json.loads(await resp.text())
                    if dados.get("retorno", {}).get("status") == "OK":
                        return dados["retorno"].get("produto", {})
            except Exception as e:
                print(f"[OBTER] Erro: {e}")
            return {}

        async def _obter_saldo(session, token, id_produto, nome_loja):
            url = f"{self.BASE_URL}/produto.obter.estoque.php"
            params = {"token": token, "formato": "json", "id": id_produto}
            saldo = 0.0
            try:
                async with session.get(url, params=params) as resp:
                    dados = json.loads(await resp.text())
                    for dep in dados.get("retorno", {}).get("produto", {}).get("depositos", []):
                        saldo += float(dep.get("deposito", {}).get("saldo", 0))
            except Exception as e:
                print(f"[ESTOQUE {nome_loja}] Erro: {e}")
            return saldo

        async with aiohttp.ClientSession() as session:
            async with self.semaphore:
                # Busca IDs em todas as lojas ao mesmo tempo
                ids = await asyncio.gather(*[
                    _buscar_id(session, token, nome)
                    for nome, token in self.tokens.items()
                ])

                ids_por_loja = dict(zip(self.tokens.keys(), ids))

                if not any(ids_por_loja.values()):
                    print(f"[AVISO] SKU '{sku}' não encontrado em nenhuma loja.")
                    return None

                loja_ref, id_ref = next(
                    (nome, id_) for nome, id_ in ids_por_loja.items() if id_
                )
                token_ref = self._token(loja_ref)
                detalhes = await _obter_detalhes(session, token_ref, id_ref)

                # Saldo de cada loja
                saldos = {}
                for nome, id_ in ids_por_loja.items():
                    if id_:
                        saldos[nome] = await _obter_saldo(session, self._token(nome), id_, nome)
                    else:
                        saldos[nome] = 0.0

                detalhes["ids_por_loja"] = ids_por_loja
                detalhes["saldos_por_loja"] = saldos
                return detalhes

    async def lancar_movimentacao_estoque(
        self,
        token: str,
        id_produto: str,
        tipo: str,
        quantidade: float,
        nome_deposito: str,
        observacoes: str = "",
    ) -> dict:

        url = f"{self.BASE_URL}/produto.atualizar.estoque.php"
        payload = {
            "estoque": {
                "idProduto": str(id_produto),
                "tipo": tipo,
                "quantidade": str(quantidade),
                "deposito": nome_deposito,
                "observacoes": observacoes or "Movimentação de depósito",
            }
        }
        params = {
            "token": token,
            "formato": "json",
            "estoque": json.dumps(payload, ensure_ascii=False),
        }

        async def _post():
            async with aiohttp.ClientSession() as session:
                async with self.semaphore:
                    async with session.post(url, params=params) as resp:
                        return json.loads(await resp.text())

        try:
            dados = await self._com_retry(
                _post,
                descricao=f"movimentação {tipo} depósito '{nome_deposito}' produto {id_produto}",
            )
            sucesso = dados.get("retorno", {}).get("status") == "OK"
            return {"sucesso": sucesso, "resposta": dados}
        except Exception as e:
            return {"sucesso": False, "erro": str(e)}
