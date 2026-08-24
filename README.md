# Tiny ERP Integration

Sistema de integração com o [Tiny ERP](https://tiny.com.br/) para automação de cadastro de produtos, controle de estoque e geração de títulos via IA.

Desenvolvido para gerenciar múltiplas lojas de forma centralizada, com leitura de XMLs de NF-e e envio automatizado dos dados ao ERP.

---

## Funcionalidades

- **Cadastro de produtos** via XML de NF-e, com envio automático ao Tiny
- **Controle de estoque** em múltiplas lojas e depósitos
- **Mapeamento de fornecedores** — associa SKUs a EANs e códigos de fornecedor
- **Coleta de SKUs** — percorre toda a base do Tiny via paginação da API
- **Geração de títulos com IA** — usa o Gemini para criar títulos comerciais a partir dos dados da NF-e
- **Retry automático** com backoff exponencial para lidar com rate limits da API
- **Interface desktop** (Tkinter) com log em tempo real e edição inline

---

## Estrutura

```
tiny-integration/
├── ai/
│   └── titulos_chatgpt.py     # Geração de títulos via Gemini API
├── data/
│   └── fornecedores.example.json  # Exemplo de estrutura do JSON de fornecedores
├── tiny_client/
│   ├── envio_tiny.py          # Cliente assíncrono para a API do Tiny
│   └── mapeamento_geral.py    # Mapeamento de SKUs por fornecedor
├── utils/
│   └── salvar_skus.py         # Coleta e armazena SKUs do Tiny
├── .env.example
├── .gitignore
├── requirements.txt
└── README.md
```

---

## Tecnologias

- **Python 3.11+**
- `aiohttp` — requisições assíncronas à API do Tiny
- `asyncio` — concorrência com semáforo e controle de rate limit
- `requests` — coleta paginada de SKUs
- `python-dotenv` — gerenciamento de variáveis de ambiente
- `tkinter` — interface gráfica desktop (não incluída neste repositório)
- Gemini API (via endpoint compatível com OpenAI)

---

## Configuração

**1. Clone o repositório e instale as dependências:**

```bash
pip install -r requirements.txt
```

**2. Configure as variáveis de ambiente:**

```bash
cp .env.example .env
# edite o .env com seus tokens do Tiny e a chave do Gemini
```

**3. Configure o arquivo de fornecedores:**

```bash
cp data/fornecedores.example.json data/fornecedores.json
# edite com seus fornecedores reais
```

---

## Uso

**Coletar SKUs do Tiny:**
```bash
python utils/salvar_skus.py
```

**Mapear EANs e códigos de fornecedor:**
```bash
python tiny_client/mapeamento_geral.py
```

---

## Destaques de implementação

- **Retry com backoff** — todas as chamadas à API do Tiny tratam rate limit (`codigo_erro == 6`) e erros de rede com tentativas progressivas
- **Semáforo assíncrono** — controla a concorrência para evitar estourar os limites da API
- **Busca paralela** — `buscar_produto_por_sku` consulta todas as lojas simultaneamente com `asyncio.gather`
- **Salvamento incremental** — o mapeamento salva o JSON a cada fornecedor concluído, evitando perda de progresso

---

## Segurança

Tokens e credenciais são carregados exclusivamente via variáveis de ambiente (`.env`).  
O arquivo `.env` e os JSONs com dados reais estão no `.gitignore` e nunca são commitados.
