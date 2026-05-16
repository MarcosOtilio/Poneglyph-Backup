import os
import shutil
import pytest
import sys
sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), '..')))
from datetime import datetime, timedelta
from src.core.scheduler import RetentionEngine

# Path temporário blindado para os testes de I/O em disco
TEST_STORAGE_DIR = os.path.join(os.environ.get("TEMP", "C:\\temp"), "poneglyph_test_gfs")

@pytest.fixture
def setup_mock_backups():
    # Setup - Limpa rastros antigos
    if os.path.exists(TEST_STORAGE_DIR):
        shutil.rmtree(TEST_STORAGE_DIR)
    os.makedirs(TEST_STORAGE_DIR)
    
    base_date = datetime.now()
    
    # Criaremos 15 backups mockados recuando no tempo (1 por dia)
    for i in range(15):
        past_date = base_date - timedelta(days=i)
        date_str = past_date.strftime("%Y%m%d_%H%M%S")
        
        # Padrão formal: poneglyph_BANCO_YYYYMMDD_HHMMSS.pgb
        filename = f"poneglyph_TestDB_{date_str}.pgb"
        filepath = os.path.join(TEST_STORAGE_DIR, filename)
        
        with open(filepath, "w") as f:
            f.write("DUMP FALSO DO SQL SERVER")
            
    yield
    
    # Teardown - Despolui a máquina após o teste
    if os.path.exists(TEST_STORAGE_DIR):
        shutil.rmtree(TEST_STORAGE_DIR)

def test_gfs_retention_logic(setup_mock_backups):
    """
    Testa se o Motor GFS consegue varrer um diretório superlotado 
    e purgar APENAS os backups corretos, retendo pais e filhos recentes.
    """
    # Condição Inicial: 15 Arquivos existem fisicamente
    initial_files = len(os.listdir(TEST_STORAGE_DIR))
    assert initial_files == 15
    
    # Configurando o motor GFS de forma altamente restritiva:
    # Ele só tem permissão para manter os últimos 3 Diários (Filhos), 1 Semanal (Pai), 1 Mensal (Avô)
    engine = RetentionEngine()
    mock_cfg = {"retention_type": "GFS", "gfs_daily": 3, "gfs_weekly": 1, "gfs_monthly": 1}
    engine.apply_retention(TEST_STORAGE_DIR, "TestDB", mock_cfg)
    
    remaining_files = os.listdir(TEST_STORAGE_DIR)
    
    # Validação 1: O expurgo aconteceu e apagou lixo antigo?
    assert len(remaining_files) < 15
    assert len(remaining_files) <= 5 # (No máximo 3 diarios + 1 semanal + 1 mensal)
    
    # Validação 2: O backup de HOJE (O mais vital) foi preservado?
    now_date_str = datetime.now().strftime("%Y%m%d")
    recent_exists = any(now_date_str in f for f in remaining_files)
    assert recent_exists == True
