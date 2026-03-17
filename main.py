import os
import requests
from bs4 import BeautifulSoup
from fastapi import FastAPI, Depends, HTTPException, Security, status
from fastapi.security import APIKeyHeader
from pydantic import BaseModel
from pymongo import MongoClient
from datetime import datetime
from dotenv import load_dotenv

# Carrega variáveis de ambiente (como MONGO_URI) de um arquivo .env se existir
load_dotenv()

# ==========================================
# CONFIGURAÇÕES DA API E BANCO DE DADOS
# ==========================================
app = FastAPI(
    title="Custom AI Search API",
    description="API de pesquisa inspirada na estrutura do Gemini/Google com scraping proprietário.",
    version="1.0.0"
)

MONGO_URI = os.getenv("MONGO_URI", "mongodb://localhost:27017")
DB_NAME = "ai_search_api"

# Inicialização do cliente MongoDB (Idealmente em um bloco lifespan, mas global para simplificar o script)
try:
    mongo_client = MongoClient(MONGO_URI)
    db = mongo_client[DB_NAME]
    api_keys_collection = db["api_keys"]
    search_logs_collection = db["search_logs"]
except Exception as e:
    print(f"Erro ao conectar ao MongoDB: {e}")

# Definição do Header de Segurança
api_key_header = APIKeyHeader(name="x-api-key", auto_error=False)

# ==========================================
# MODELOS DE DADOS (PYDANTIC)
# ==========================================
class SearchRequest(BaseModel):
    query: str

class Candidate(BaseModel):
    text: str
    source: str

class SearchResponse(BaseModel):
    query: str
    candidates: list[Candidate]
    metadata: dict

# ==========================================
# FUNÇÕES DE SERVIÇO (WEB SCRAPING)
# ==========================================
def scrape_web(query: str) -> list[dict]:
    """
    Motor de busca manual. Tenta o DuckDuckGo HTML primeiro.
    Se falhar, faz fallback para a Wikipedia.
    """
    headers = {
        "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36",
        "Accept-Language": "pt-BR,pt;q=0.9,en-US;q=0.8,en;q=0.7"
    }
    
    resultados = []

    # TENTATIVA 1: DuckDuckGo HTML
    try:
        url_ddg = "https://html.duckduckgo.com/html/"
        response = requests.post(url_ddg, data={"q": query}, headers=headers, timeout=5)
        
        if response.status_code == 200:
            soup = BeautifulSoup(response.text, 'html.parser')
            # Extrai os snippets (resumos) dos resultados
            snippets = soup.find_all('a', class_='result__snippet')
            
            for snippet in snippets[:3]: # Pega os 3 primeiros resultados
                texto_limpo = snippet.get_text(strip=True)
                if texto_limpo:
                    resultados.append({
                        "text": texto_limpo,
                        "source": "DuckDuckGo Web Search"
                    })
    except Exception as e:
        print(f"Erro no scraping do DDG: {e}")

    # TENTATIVA 2: Fallback para Wikipedia se o DDG falhar ou não retornar nada
    if not resultados:
        try:
            url_wiki = f"https://pt.wikipedia.org/w/index.php?search={requests.utils.quote(query)}&title=Especial:Pesquisa&profile=advanced&fulltext=1"
            response = requests.get(url_wiki, headers=headers, timeout=5)
            
            if response.status_code == 200:
                soup = BeautifulSoup(response.text, 'html.parser')
                # Encontra os blocos de resultados da pesquisa da Wikipedia
                search_results = soup.find_all('div', class_='mw-search-result-heading')
                
                for res in search_results[:2]:
                    link = res.find('a')
                    if link:
                        titulo = link.get_text(strip=True)
                        # Busca o artigo para um resumo rápido (simulando uma IA lendo o artigo)
                        artigo_url = "https://pt.wikipedia.org" + link['href']
                        artigo_resp = requests.get(artigo_url, headers=headers, timeout=5)
                        artigo_soup = BeautifulSoup(artigo_resp.text, 'html.parser')
                        
                        # Pega o primeiro parágrafo relevante
                        paragrafos = artigo_soup.find_all('p')
                        for p in paragrafos:
                            texto = p.get_text(strip=True)
                            if len(texto) > 50: # Ignora parágrafos vazios ou muito curtos
                                resultados.append({
                                    "text": f"[{titulo}] {texto}",
                                    "source": "Wikipedia"
                                })
                                break
        except Exception as e:
            print(f"Erro no scraping da Wikipedia: {e}")

    # Fallback final se nada for encontrado
    if not resultados:
        resultados.append({
            "text": "Não foi possível extrair informações relevantes da web para esta consulta no momento.",
            "source": "System"
        })

    return resultados

# ==========================================
# DEPENDÊNCIAS (VALIDAÇÃO DE API KEY)
# ==========================================
async def get_api_key(api_key: str = Security(api_key_header)):
    if not api_key:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Header x-api-key ausente."
        )
    
    # Busca a chave no MongoDB
    key_doc = api_keys_collection.find_one({"key": api_key, "status": "active"})
    
    if not key_doc:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="API Key inválida ou inativa."
        )
    
    return key_doc

# ==========================================
# ROTAS DA API
# ==========================================
@app.post("/v1/search", response_model=SearchResponse)
async def perform_search(request: SearchRequest, key_doc: dict = Depends(get_api_key)):
    query = request.query
    
    # 1. Executa o Web Scraping
    scraped_data = scrape_web(query)
    
    # 2. Prepara a resposta estruturada
    candidates = [Candidate(text=item["text"], source=item["source"]) for item in scraped_data]
    
    response_data = SearchResponse(
        query=query,
        candidates=candidates,
        metadata={
            "processed_at": datetime.utcnow().isoformat(),
            "results_count": len(candidates)
        }
    )
    
    # 3. Salva o Log no MongoDB de forma assíncrona (ou sincrona dependendo do driver)
    log_entry = {
        "api_key": key_doc["key"],
        "owner": key_doc["owner"],
        "query": query,
        "response_summary": candidates[0].text if candidates else "No result",
        "timestamp": datetime.utcnow()
    }
    search_logs_collection.insert_one(log_entry)
    
    return response_data

# Para rodar localmente: uvicorn main:app --reload