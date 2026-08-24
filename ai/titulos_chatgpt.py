import aiohttp
import asyncio
import json
import os
from dotenv import load_dotenv

load_dotenv()


class GeradorDeTitulos:
    BASE_URL = "https://generativelanguage.googleapis.com/v1beta/openai/chat/completions"

    def __init__(self, modelo="gemini-flash-latest", log_callback=None, requests_por_minuto=15):
        self.api_key = os.getenv("GEMINI_API_KEY")
        self.modelo = modelo
        self.log = log_callback or (lambda msg, tipo="normal": None)
        self.semaphore = asyncio.Semaphore(2)

        self._intervalo_minimo = 60 / requests_por_minuto
        self._lock_rate = asyncio.Lock()
        self._ultimo_envio = 0.0

    async def _aguardar_rate_limit(self):
        """Garante o intervalo mínimo entre requisições."""
        async with self._lock_rate:
            agora = asyncio.get_event_loop().time()
            espera = (self._ultimo_envio + self._intervalo_minimo) - agora
            if espera > 0:
                await asyncio.sleep(espera)
            self._ultimo_envio = asyncio.get_event_loop().time()

    def _montar_prompt(self, nome: str, inf_ad_prod: str) -> str:
        return (
            "Você é um especialista em cadastro de produtos para e-commerce. "
            "Com base nas informações abaixo, extraídas de uma Nota Fiscal (XML), "
            "reescreva um título de produto claro, padronizado e comercial, "
            "mantendo marca, modelo e principais características (medidas, cor, voltagem, se houver). "
            "Não invente informações. Responda APENAS com o título final, sem aspas, "
            "sem explicações e sem pontuação final.\n\n"
            f"Nome do produto (XML): {nome}\n"
            f"Informações adicionais (infAdProd): {inf_ad_prod or 'não informado'}"
        )

    async def _com_retry(self, chamada, descricao="requisição", max_tentativas=4):
        for tentativa in range(1, max_tentativas + 1):
            try:
                return await chamada()
            except Exception as e:
                espera = 5 * tentativa
                print(f"[RETRY] Erro em '{descricao}' ({tentativa}/{max_tentativas}): {e} — aguardando {espera}s...")
                if tentativa == max_tentativas:
                    raise
                await asyncio.sleep(espera)

    async def _gerar_um_titulo(self, session, iid, nome: str, inf_ad_prod: str) -> dict:
        prompt = self._montar_prompt(nome, inf_ad_prod)
        headers = {
            "Authorization": f"Bearer {self.api_key}",
            "Content-Type": "application/json",
        }
        body = {
            "model": self.modelo,
            "messages": [{"role": "user", "content": prompt}],
            "temperature": 0.3,
        }

        async def _post():
            await self._aguardar_rate_limit()
            async with session.post(self.BASE_URL, headers=headers, json=body) as resp:
                texto = await resp.text()
                dados = json.loads(texto)

                if isinstance(dados, list):
                    raise Exception(f"Resposta inesperada (lista): {texto[:200]}")
                if isinstance(dados, dict) and "error" in dados:
                    raise Exception(dados["error"].get("message", texto[:200]))

                return dados

        async with self.semaphore:
            try:
                dados = await self._com_retry(_post, descricao=f"título '{nome[:30]}'")
                titulo = dados["choices"][0]["message"]["content"].strip()
                self.log(f"✅ Título gerado para '{nome[:30]}': {titulo}", tipo="sucesso")
                return {"iid": iid, "sucesso": True, "titulo_sugerido": titulo, "nome_original": nome}
            except Exception as e:
                self.log(f"❌ Falha ao gerar título para '{nome[:30]}': {e}", tipo="erro")
                return {"iid": iid, "sucesso": False, "erro": str(e), "nome_original": nome}

    async def gerar_titulos(self, produtos: list) -> list:
        if not produtos:
            return []

        async with aiohttp.ClientSession() as session:
            tarefas = [
                self._gerar_um_titulo(session, p["iid"], p.get("nome", ""), p.get("infAdProd", ""))
                for p in produtos
            ]
            return await asyncio.gather(*tarefas)
