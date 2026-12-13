"""Configuração comum dos testes."""

import pytest

from ipeia_academico.search import arxiv


@pytest.fixture(autouse=True)
def _arxiv_sem_espera(monkeypatch):
    """O intervalo de 3 s do arXiv é testado à parte; nos demais testes não espera."""
    monkeypatch.setattr(arxiv, "_throttle", arxiv._Throttle(0.0))
