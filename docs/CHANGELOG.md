# Changelog

Formato baseado em [Keep a Changelog](https://keepachangelog.com/pt-BR/1.1.0/). Versionamento
[SemVer](https://semver.org/lang/pt-BR/).

## [Não lançado]

### Adicionado

- M1, passo 1 (áudio): serviço `app/services/audio` com listagem de dispositivos (só WASAPI no
  Windows), escolha por nome com fallback para o padrão, captura push-to-talk em memória convertida
  para 16 kHz mono, medição de nível (dBFS) e reprodução interrompível com volume.
- `GET /api/audio/devices`.
- `jarvis-mic-test`: grava com medidor de nível ao vivo, diagnostica o sinal (silêncio, volume
  baixo, saturação, privacidade do Windows) e reproduz a gravação.
- `jarvis-doctor` passa a listar os dispositivos reais com o mesmo serviço.
- Dependências: `numpy`, `sounddevice`.
- M1, passo 2 (STT): serviço `app/services/stt` com faster-whisper, detecção de GPU, aquecimento
  na carga (falta de DLL CUDA aparece na hora) e fallback automático para CPU; modelo padrão
  `large-v3-turbo` na GPU e `small` na CPU, configuráveis por `JARVIS_STT_*`.
- `jarvis-stt-test`: grava ou lê um arquivo, transcreve com um ou vários modelos (`--models`) e
  mostra dispositivo, tempos e fator de tempo real; `--save`/`--file` repetem o mesmo áudio em
  outra máquina.
- Grupo de dependências `cuda` (cuBLAS e cuDNN da NVIDIA, só no Windows), instalado por padrão
  pelo `uv sync`.
- `jarvis-doctor` avisa quando a GPU é visível mas faltam cuBLAS ou cuDNN.
- M1, passo 3 (LLM): serviço `app/services/ai` com o contrato `ChatModel` e o provider Ollama
  (API nativa `/api/chat` com streaming, `think` desligado, `keep_alive` configurável). Escolhe o
  modelo configurado em `JARVIS_LLM_MODEL` ou, sem configuração, o primeiro instalado. Erros viram
  mensagens em português (Ollama fechado, modelo ausente com o `ollama pull` certo, resposta
  incompleta).
- Instruções do assistente em pt-BR (respostas curtas, sem markdown, sem inventar fatos) com data e
  hora locais, e histórico limitado por turnos e por tamanho.
- `jarvis-chat`: conversa por texto no terminal, com a resposta aparecendo enquanto é gerada e
  tempos (primeira palavra, tokens/s). `--once` faz uma única pergunta.
- `jarvis-doctor` acusa erro quando o modelo configurado não está instalado e mostra o modelo em uso.

### Adicionado (voz)

- M1, passo 4 (TTS): serviço `app/services/tts` com o contrato `TextToSpeech` e o Piper rodando na
  CPU. A resposta é dividida em frases enquanto chega, e cada frase é sintetizada enquanto a
  anterior toca. A fala pode ser interrompida a qualquer momento.
- Vozes pt-BR baixadas na primeira vez, de um commit fixo do repositório oficial, com o nome
  validado. A licença declarada no MODEL_CARD aparece no teste e no `jarvis-doctor`.
- Voz padrão `pt_BR-cadu-medium` (CC0 de ponta a ponta), configurável por `JARVIS_TTS_*`.
- `jarvis-tts-test`: testa e compara vozes, mede a velocidade e salva o áudio com `--save`.
- `jarvis-chat --speak`: as respostas também são faladas.
- `jarvis-doctor` verifica o Piper e a voz instalada.
- Saída de áudio configurável por nome (`JARVIS_AUDIO_OUTPUT_DEVICE`).
- Dependência: `piper-tts` (GPL-3.0; ver TD-05 e TD-12).

### Adicionado (troca de voz)

- Painel "Voz" na interface: escolher a voz (Cadu, Faber, Jeff, Edresson e Tugão, com sotaque
  de Portugal), a velocidade e a pausa entre frases, e ouvir um exemplo. Vozes ainda não
  instaladas são baixadas na hora, do commit fixado.
- A troca não interrompe nada: a voz nova carrega em segundo plano e vale a partir da próxima
  resposta; se falhar, a atual continua.
- As escolhas ficam em `data/preferences.json` e voltam ao reiniciar.
- Pausa entre frases (`JARVIS_TTS_SENTENCE_PAUSE`, padrão 0,2 s): a fala fica menos corrida.
- Protocolo: evento `voice_settings`; comandos `set_voice`, `set_speech` e `preview_voice`.
- `jarvis-talk` mostra a voz em uso e as trocas.

### Alterado

- O evento `ready` não traz mais a voz (agora está em `voice_settings`).
- A velocidade da fala é escolhida a cada síntese, não mais ao carregar a voz.

### Adicionado (interface)

- M1, passo 6: interface em `frontend/` (React, TypeScript, Vite), servida pelo backend em
  http://127.0.0.1:8765. Botão de falar (tocar ou segurar, também com Espaço), pergunta escrita,
  resposta aparecendo enquanto é gerada, cancelar, esquecer conversa, medidor do microfone real,
  modelos e dispositivos em uso, memória da GPU e atividade com os tempos de cada resposta.
- `GET /api/system`: uso da GPU (nvidia-smi), com cache de 2 s.
- Páginas da interface com Content-Security-Policy estrita; `Permissions-Policy` bloqueia o
  microfone no navegador (quem grava é o backend).
- Teste de contrato: o protocolo em TypeScript precisa bater com os eventos do Python.
- CI: job do frontend (tipos, lint, testes e build).

### Adicionado (orquestrador)

- M1, passo 5: serviço `app/services/assistant` com a máquina de estados do assistente (ouvir,
  transcrever, pensar, falar), comandos serializados, interrupção ao falar por cima, limite de
  gravação e eventos para todos os clientes. Carrega microfone com reconhecimento, voz e modelo em
  paralelo e funciona pela metade quando uma parte falta.
- WebSocket `/api/ws` e `GET /api/session`, com `Host` e `Origin` validados, token por
  inicialização, comandos validados sem eco e limites de tamanho, conexões e erros.
- `jarvis-talk`: conversa por voz no terminal (Enter para falar e para parar, Enter durante a
  resposta para interromper), com medidor do microfone real.
- Configurações `JARVIS_AUDIO_INPUT_DEVICE`, `JARVIS_MAX_RECORD_SECONDS`,
  `JARVIS_ASSISTANT_AUTOLOAD`, `JARVIS_ALLOWED_HOSTS` e `JARVIS_ALLOWED_ORIGINS`.
- Dependência: `websockets` (BSD-3-Clause), sem a qual o uvicorn recusava conexões WebSocket.

### Alterado (LLM)

- Modelo padrão fixo: `qwen3:4b-instruct-2507-q4_K_M`, validado no notebook. Antes, sem configuração, o Jarvis usava o
  primeiro modelo em ordem alfabética, que podia ser um modelo que sempre raciocina.
- Data e hora saíram das instruções do sistema e vão numa nota junto da pergunta nova. As
  instruções e a conversa anterior chegam idênticas a cada turno, e o Ollama reaproveita o que já
  leu em vez de reler tudo quando o minuto muda.
- `jarvis-chat` mostra quanto tempo o modelo levou para ler o pedido.

### Corrigido

- Uma fala nova logo depois de uma interrompida podia falhar com "already playing", porque a
  anterior ainda liberava o dispositivo. Agora a nova espera até 1 s pela anterior, que termina
  em um bloco de áudio.

- O Jarvis dizia conseguir ler arquivos, pastas e mensagens, o que é falso. A regra de acesso era
  uma linha genérica no meio das regras de estilo. Agora as instruções trazem uma lista fechada do
  que ele faz e do que não acessa, com um exemplo de resposta, geradas de listas no código
  (`CAPABILITIES` e `UNAVAILABLE`), que mudam junto com as ferramentas no M5.

- `jarvis-chat --speak` falhava no notebook ao tocar a fala ("Unanticipated host error"; o texto
  "WDM-KS" da mensagem é um erro antigo que o PortAudio guarda de forma global). O PortAudio não é
  thread-safe, e no Windows o WASAPI usa objetos COM da thread que o inicializou, mas a fala era
  tocada a partir de outras threads. Agora toda chamada ao PortAudio, inclusive a inicialização,
  roda numa única thread dedicada.
- Uma falha de áudio no `jarvis-chat` aparecia como traceback e encerrava o programa. Agora vira
  uma mensagem clara, e a conversa continua.

- O aviso do Hugging Face sobre downloads anônimos voltava a aparecer duas vezes, porque a
  biblioteca reconfigura o próprio log quando é importada, depois do Jarvis. Agora ele é
  silenciado por `HF_HUB_VERBOSITY`, que vale na importação (o valor escolhido pelo usuário é
  respeitado).

- `jarvis-chat` parecia travado: não avisava durante a carga do modelo e ignorava o raciocínio do
  modelo, que chegava num campo separado ou, nos modelos que sempre raciocinam, misturado à
  resposta antes de um `</think>`. Agora o modelo é carregado antes, com o tempo mostrado; o
  raciocínio aparece só como `(pensando…)`, fica fora do histórico e gera um aviso, uma vez por
  sessão. A velocidade (tokens/s) passou a usar os tempos medidos pelo próprio Ollama.

- O teste de microfone acusava "som saturado" por um único pico em escala cheia, comum com ganho
  automático. Agora só acusa quando mais de 0,1% das amostras saturam (`Recording.clipped_ratio`).
- O aviso do Hugging Face sobre downloads anônimos aparecia duas vezes; o duplicado via logging
  foi silenciado.

- PyAV fixado em `<19`: a versão 19 removeu um parâmetro que o faster-whisper 1.2.1 usa para ler
  arquivos de áudio. Um teste com o decodificador real protege contra a regressão.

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
