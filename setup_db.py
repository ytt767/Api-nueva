import os
import pymongo
from datetime import datetime

# Substitua pela sua string de conexão do MongoDB real
# Exemplo: mongodb+srv://usuario:senha@cluster0.mongodb.net/?retryWrites=true&w=majority
MONGO_URI = os.getenv("MONGO_URI", "mongodb://localhost:27017")
DB_NAME = "ai_search_api"

def setup_database():
    try:
        print("Conectando ao MongoDB...")
        client = pymongo.MongoClient(MONGO_URI)
        db = client[DB_NAME]
        
        # Criação das coleções
        api_keys_col = db["api_keys"]
        
        # Chave de teste que vamos inserir
        test_key = "sk-live-1234567890abcdef"
        
        # Verifica se a chave já existe para não duplicar
        if api_keys_col.find_one({"key": test_key}):
            print("A chave de teste já existe no banco de dados.")
        else:
            # Insere a nova chave de API
            nova_chave = {
                "key": test_key,
                "owner": "Admin Teste",
                "status": "active",
                "created_at": datetime.utcnow()
            }
            api_keys_col.insert_one(nova_chave)
            print(f"✅ Chave de API inserida com sucesso!\nSua chave: {test_key}")
            
        print("\nBanco de dados preparado! Agora você pode rodar a sua API.")
        
    except Exception as e:
        print(f"❌ Erro ao conectar ou configurar o MongoDB: {e}")

if __name__ == "__main__":
    setup_database()