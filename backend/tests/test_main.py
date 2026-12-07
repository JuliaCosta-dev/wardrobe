from app import main


def test_root_endpoint(client):
    # simula uma requisição para a rota
    response = client.get("/")
    # verificamos se a api respondeu com sucesso.
    assert response.status_code == 200
    # verificamos se o conteudo retornado é exatamente o esperado
    assert response.json() == {
        "message": "Hello, World! Wardrobe AI API está funcionando!",
        "status": "online",
    }


def test_health_endpoint(client, monkeypatch, test_database_engine):
    monkeypatch.setattr(main, "engine", test_database_engine)

    response = client.get("/health")

    assert response.status_code == 200
    assert response.json() == {"status": "healthy", "database": "connected"}
