# Changelog

Formato baseado em [Keep a Changelog](https://keepachangelog.com/pt-BR/1.1.0/). Versionamento
[SemVer](https://semver.org/lang/pt-BR/).

## [Não lançado]

### Alterado

- Documentado o uso de duas máquinas (notebook de desenvolvimento verificado e desktop de uso
  definitivo) e a decisão TD-15: configuração por máquina, sem modelos fixos no código.

## [0.1.0] - 2026-12-16 · M0 Pesquisa e Fundação

### Adicionado

- Relatório de pesquisa: TECHO5 / TECHO5 Dot (incluindo o Echo Dot 4 `brownie`), faster-whisper,
  Piper, Kokoro, openWakeWord e Ollama, com licenças e riscos.
- Documentação de arquitetura, decisões técnicas, modelo de segurança, roteiro, componentes de
  terceiros, instalação e guia do usuário.
- Projeto Python 3.12 com `uv` e `uv.lock`.
- Backend FastAPI mínimo: `GET /api/health`, configuração validada (`JARVIS_*`), trava contra
  exposição na rede, logs estruturados com ID de correlação, headers de segurança.
- `jarvis-doctor`: diagnóstico de Python, Git, GPU NVIDIA, CUDA (STT), áudio e Ollama.
- `scripts/fetch_references.py` e `references/manifest.toml`: referências em commits auditados.
- CI no GitHub Actions (Windows e Ubuntu): ruff, mypy strict e pytest.
