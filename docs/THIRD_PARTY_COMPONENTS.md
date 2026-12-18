# Componentes de Terceiros

## 1. Repositórios de referência (estudo, não incluídos)

Baixados por `scripts/fetch_references.py` para `references/` (ignorado pelo Git). **Nenhum código
deles foi copiado para o Jarvis.**

| Nome | URL | Commit auditado | Data | Licença |
|---|---|---|---|---|
| techo5-dot | https://github.com/HuskerMinion/techo5-dot | `6099fccae68912714c62a938f0f3909123e5eb36` | 2026-12-15 | MIT (NOTICE: EchoLocal, EchoMuse, echo-dot-assist e outros) |
| techo5 | https://github.com/HuskerMinion/techo5 | `ff550b527cb323117a341ea8cf724d1ae456c072` | 2026-12-15 | MIT (com NOTICE) |
| openWakeWord | https://github.com/dscripka/openWakeWord | `368c03716d1e92591906a84949bc477f3a834455` | 2025-12-30 | Apache-2.0; modelos CC BY-NC-SA 4.0 |
| faster-whisper | https://github.com/SYSTRAN/faster-whisper | `6cb639e70786aea42b9233006ae60eaf07190bdb` | 2026-11-12 | MIT |
| piper1-gpl | https://github.com/OHF-Voice/piper1-gpl | `d38c23a6bfcd8f35341a01f44136883a622402bd` | 2026-12-15 | GPL-3.0-or-later |
| piper (arquivado) | https://github.com/rhasspy/piper | `73c04d81d5590ecc46e522de3601ce7fb29fc2be` | 2025-08-26 | MIT |
| kokoro | https://github.com/hexgrad/kokoro | `dfb907a02bba8152ca444717ca5d78747ccb4bec` | 2025-08-06 | Apache-2.0 |

O Ollama (https://github.com/ollama/ollama, MIT) é usado como **serviço externo** instalado por
você. Não é clonado como referência.

## 2. Dependências Python em uso

Versões exatas no `uv.lock`.

| Pacote | Licença | Uso |
|---|---|---|
| fastapi | MIT | Framework web |
| starlette | BSD-3-Clause | Base ASGI do FastAPI (middlewares) |
| uvicorn | BSD-3-Clause | Servidor ASGI |
| websockets | BSD-3-Clause | Protocolo WebSocket do uvicorn (`/api/ws`) |
| pydantic, pydantic-settings | MIT | Validação e configuração |
| httpx | BSD-3-Clause | Cliente HTTP (Ollama) |
| numpy | BSD-3-Clause | Processamento de áudio |
| sounddevice | MIT | Captura e reprodução; o wheel do Windows inclui o PortAudio (MIT) |
| faster-whisper | MIT | Reconhecimento de fala; inclui o Silero VAD v6 (MIT) |
| ctranslate2 | MIT | Motor de inferência do faster-whisper |
| av (PyAV) | BSD-3-Clause | Leitura de arquivos de áudio; os wheels incluem o FFmpeg (LGPL) |
| onnxruntime | MIT | Executa o VAD e as vozes Piper |
| huggingface-hub | Apache-2.0 | Download dos modelos Whisper e das vozes Piper |
| piper-tts | **GPL-3.0-or-later** | Síntese de voz; o wheel inclui o espeak-ng (GPL-3.0) e seus dados. Importado só por `app/services/tts/piper_engine.py` (ver TD-05 e TD-12) |
| pathvalidate | MIT | Dependência do piper-tts |
| nvidia-cublas-cu12, nvidia-cudnn-cu12 *(grupo cuda, Windows)* | **NVIDIA Software License** (proprietária) | Bibliotecas CUDA baixadas pelo `uv` na máquina do usuário; não são redistribuídas pelo Jarvis |
| pytest *(dev)* | MIT | Testes |
| ruff *(dev)* | MIT | Lint e formatação |
| mypy *(dev)* | MIT | Checagem de tipos |

## 3. Interface (npm)

Versões exatas em `frontend/package-lock.json`. Só o React e o React DOM vão para o navegador; o
resto é ferramenta de desenvolvimento.

| Pacote | Licença | Uso |
|---|---|---|
| react, react-dom | MIT | Interface (incluídos no build) |
| vite, @vitejs/plugin-react | MIT | Servidor de desenvolvimento e build |
| typescript | Apache-2.0 | Tipos |
| vitest, jsdom, @testing-library/* | MIT | Testes |
| eslint, @eslint/js, typescript-eslint, eslint-plugin-react-hooks, globals | MIT | Lint |
| @types/react, @types/react-dom | MIT | Tipos |

## 4. Dependências previstas (entram quando forem usadas e testadas)

| Pacote | Licença | Marco | Observação |
|---|---|---|---|
| kokoro | Apache-2.0 | M1 (avaliação) | Puxa torch (BSD) e transformers (Apache-2.0) |
| openwakeword | Apache-2.0 | M4 | Modelos CC BY-NC-SA 4.0 (não comercial) |
| sqlalchemy, alembic | MIT | M2 | |
| argon2-cffi | MIT | M2 | |

## 4. Modelos (baixados em tempo de execução, nunca versionados)

| Modelo | Licença | Marco |
|---|---|---|
| Whisper (OpenAI), convertido pela SYSTRAN | MIT | M1 |
| Voz Piper `pt_BR-cadu-medium` (**padrão**) | Dados CC0; modelo-base `rdh` CC0 | M1 |
| Voz Piper `pt_BR-faber-medium` | Dados CC0; modelo-base treinado com o Hi-Fi TTS (leitora 92) | M1 |
| Voz Piper `pt_BR-jeff-medium` | Dados CC0; modelo-base `rdh` CC0 | M1 |
| Voz Piper `pt_BR-edresson-low` | Dados **CC BY 4.0** (TTS-Portuguese-Corpus, de Edresson Casanova): uso com atribuição; 16 kHz | Troca de voz |
| Voz Piper `pt_PT-tugão-medium` (sotaque de Portugal) | Dados CC0; modelo-base treinado com o Hi-Fi TTS (leitora 92) | Troca de voz |

As vozes vêm de https://huggingface.co/rhasspy/piper-voices (repositório declarado MIT), fixadas no
commit `890beba2eedb4aa016bdea94cd4f8b0b47dfd359`. As licenças acima foram lidas no `MODEL_CARD` de cada voz nesse commit, em
2026-12-18. O `jarvis-tts-test` mostra a licença declarada de cada voz que baixa, e a interface
mostra a da voz em uso. Nenhuma voz é distribuída com o Jarvis: cada uma é baixada pelo usuário.
| LLMs do Ollama | Por modelo (Qwen3: Apache-2.0; Llama: licença própria da Meta; Gemma: termos do Google). Nenhum peso fica no repositório: o Ollama baixa e guarda | M1, fixar ao escolher o padrão |
| openWakeWord "hey jarvis" | CC BY-NC-SA 4.0 | M4 |

## 5. Regras para reaproveitar código

1. Ler LICENSE e NOTICE; confirmar compatibilidade com a licença do Jarvis (TD-12).
2. Manter o aviso de copyright no arquivo copiado.
3. Registrar aqui: origem, commit, arquivo, alterações.
4. Nunca incluir firmware da Amazon, chaves ou binários proprietários.
